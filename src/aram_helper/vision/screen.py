"""找游戏窗口、截取画面。只读：只调用查询窗口位置的系统函数和截图，不向游戏发送任何消息。

游戏需要设置为“无边框”或“窗口”模式，悬浮窗才能盖在游戏上面。

截图用 GDI 从屏幕上复制一块区域（和截图工具一样读的是屏幕，不是游戏窗口），
不带 CAPTUREBLT 标志，频繁截图时鼠标指针不会闪。

截到的画面里**有**盖在游戏上面的窗口，包括本程序自己的小窗和评级标签。按文档，不带 CAPTUREBLT 时
分层窗口应该截不到，但 Windows 11 上实际截得到（2026-12-28 Hao 的诊断截图），小窗里的装备名就被认成过
海克斯。所以识别之前要把自己的窗口涂黑（own_window_rects、cover_areas）。
不用 SetWindowDisplayAffinity 让自己的窗口不被截到：那样玩家自己截图、录屏、直播时也看不到小窗，
而且躲开截图是外挂常用的办法，不值得让反作弊误会。
"""

from __future__ import annotations

import logging
import sys
import threading
from dataclasses import dataclass
from functools import cache
from typing import Iterable, Protocol

from PIL import Image

from aram_helper.i18n import tr

logger = logging.getLogger(__name__)

GAME_WINDOW_CLASS = "RiotWindowClass"
GAME_WINDOW_TITLE = "League of Legends (TM) Client"


@dataclass(frozen=True)
class Rect:
    """屏幕物理像素坐标。"""

    left: int
    top: int
    width: int
    height: int

    def sub(self, x0: float, y0: float, x1: float, y1: float) -> "Rect":
        """按比例取一块子区域，例如 sub(0.1, 0.3, 0.9, 0.5)。"""
        return Rect(
            self.left + round(self.width * x0),
            self.top + round(self.height * y0),
            round(self.width * (x1 - x0)),
            round(self.height * (y1 - y0)),
        )


@dataclass(frozen=True)
class GameWindow:
    rect: Rect          # 客户区（不含标题栏）
    foreground: bool    # 是否是当前前台窗口（切出去时不识别）


def find_game_window() -> GameWindow | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(GAME_WINDOW_CLASS, GAME_WINDOW_TITLE) or user32.FindWindowW(None, GAME_WINDOW_TITLE)
    if not hwnd or user32.IsIconic(hwnd):
        return None
    client = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(client)):
        return None
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    width, height = client.right - client.left, client.bottom - client.top
    if width <= 0 or height <= 0:
        return None
    return GameWindow(Rect(origin.x, origin.y, width, height), user32.GetForegroundWindow() == hwnd)


def cursor_position() -> tuple[int, int] | None:
    """鼠标现在在屏幕上的位置（物理像素），拿不到返回 None。

    只是问一下系统鼠标在哪（和截图工具显示坐标一样），不挂钩子、不拦截点击。
    用来推测海克斯选择界面关掉前，鼠标停在哪张卡上（多半就是选了那张）。
    """
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    point = wintypes.POINT()
    try:
        if not ctypes.windll.user32.GetPhysicalCursorPos(ctypes.byref(point)):
            return None
    except (AttributeError, OSError):
        return None
    return point.x, point.y


# ---- 自己的窗口 ---------------------------------------------------------------

_GWL_EXSTYLE = -20
_WS_EX_TOPMOST = 0x00000008
_WS_EX_TRANSPARENT = 0x00000020
COVER_COLOR = (0, 0, 0)


@cache
def _window_api():
    """查自己的窗口用的几个系统函数：(user32, EnumThreadWindows 的回调类型)。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumThreadWindows.argtypes = [wintypes.DWORD, callback, wintypes.LPARAM]
    user32.EnumThreadWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    return user32, callback


def own_window_rects() -> tuple[Rect, ...]:
    """本程序盖在游戏上面的窗口（选人 / 对局小窗、它的提示文字等）现在在屏幕上的位置，物理像素。

    只列自己界面线程的窗口，不看别的程序。只算置顶的：游戏在前台时，主窗口这种普通窗口在游戏后面，
    不会挡住画面，涂掉那块反而会把真的卡涂没。鼠标能穿透的评级标签也不算：它的窗口是一整条，
    标签之间露出来的画面还要用，标签的位置由它自己给（AugmentOverlay.areas）。
    """
    if sys.platform != "win32":
        return ()
    import ctypes
    from ctypes import wintypes

    user32, callback = _window_api()
    rects: list[Rect] = []

    def visit(hwnd, _param) -> bool:
        style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        if not user32.IsWindowVisible(hwnd) or not style & _WS_EX_TOPMOST or style & _WS_EX_TRANSPARENT:
            return True
        r = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(r)) and r.right > r.left and r.bottom > r.top:
            rects.append(Rect(r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True

    # 界面都在主线程里
    user32.EnumThreadWindows(threading.main_thread().native_id, callback(visit), 0)
    return tuple(rects)


def cover_areas(image: Image.Image, origin: Rect, areas: Iterable[Rect]) -> None:
    """把截图（截的是屏幕上 origin 这块）里的几块区域涂黑。areas 是屏幕物理像素坐标。"""
    for area in areas:
        x0, y0 = max(0, area.left - origin.left), max(0, area.top - origin.top)
        x1 = min(image.width, area.left + area.width - origin.left)
        y1 = min(image.height, area.top + area.height - origin.top)
        if x1 > x0 and y1 > y0:
            image.paste(COVER_COLOR, (x0, y0, x1, y1))


class ScreenGrabber(Protocol):
    def grab(self, rect: Rect) -> Image.Image: ...

    def close(self) -> None: ...


def make_grabber() -> ScreenGrabber:
    if sys.platform == "win32":
        try:
            return GdiGrabber()
        except Exception as exc:
            logger.warning(tr("GDI 截图不可用，改用 mss：%s"), exc)
    return MssGrabber()


class MssGrabber:
    """备用：mss 截图（它会带上 CAPTUREBLT，截图里有悬浮层）。"""

    def __init__(self) -> None:
        import mss

        self._mss = mss.mss()

    def grab(self, rect: Rect) -> Image.Image:
        shot = self._mss.grab({"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def close(self) -> None:
        self._mss.close()


_SRCCOPY = 0x00CC0020
_BI_RGB = 0
_DIB_RGB_COLORS = 0


def _set_dpi_aware() -> None:
    """窗口位置和截图都要用物理像素。界面程序启动时 Qt 已经设置过（再设会失败，没关系）。"""
    import ctypes

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except Exception:
        pass


class GdiGrabber:
    """GDI BitBlt 截屏（Windows）。同样大小的截图复用同一块内存。只在创建它的线程里使用。"""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
            ]

        class BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

        self._ctypes = ctypes
        self._header_type, self._info_type = BITMAPINFOHEADER, BITMAPINFO
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        user32.GetDC.argtypes = [wintypes.HWND]
        user32.GetDC.restype = wintypes.HDC
        user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        user32.ReleaseDC.restype = ctypes.c_int
        gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        gdi32.CreateCompatibleDC.restype = wintypes.HDC
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        gdi32.DeleteDC.restype = wintypes.BOOL
        gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                           ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        gdi32.SelectObject.restype = wintypes.HGDIOBJ
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteObject.restype = wintypes.BOOL
        gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
        gdi32.BitBlt.restype = wintypes.BOOL
        gdi32.GdiFlush.argtypes = []
        gdi32.GdiFlush.restype = wintypes.BOOL
        self._user32, self._gdi32 = user32, gdi32

        _set_dpi_aware()
        self._bitmap = None
        self._previous = None
        self._bits = ctypes.c_void_p()
        self._size = (0, 0)
        self._memdc = None
        self._screen = user32.GetDC(None)
        if not self._screen:
            raise OSError(ctypes.get_last_error(), tr("GetDC 失败"))
        self._memdc = gdi32.CreateCompatibleDC(self._screen)
        if not self._memdc:
            error = ctypes.get_last_error()
            self.close()
            raise OSError(error, tr("CreateCompatibleDC 失败"))

    def _make_bitmap(self, width: int, height: int) -> None:
        ctypes = self._ctypes
        self._free_bitmap()
        info = self._info_type()
        info.bmiHeader.biSize = ctypes.sizeof(self._header_type)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height  # 负数：第一行在最上面
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = _BI_RGB
        bits = ctypes.c_void_p()
        bitmap = self._gdi32.CreateDIBSection(self._memdc, ctypes.byref(info), _DIB_RGB_COLORS,
                                              ctypes.byref(bits), None, 0)
        if not bitmap or not bits.value:
            raise OSError(ctypes.get_last_error(), tr("CreateDIBSection 失败"))
        self._previous = self._gdi32.SelectObject(self._memdc, bitmap)
        self._bitmap, self._bits, self._size = bitmap, bits, (width, height)

    def _free_bitmap(self) -> None:
        if self._bitmap:
            self._gdi32.SelectObject(self._memdc, self._previous)
            self._gdi32.DeleteObject(self._bitmap)
        self._bitmap, self._previous, self._size = None, None, (0, 0)

    def grab(self, rect: Rect) -> Image.Image:
        width, height = rect.width, rect.height
        if width <= 0 or height <= 0:
            raise ValueError(tr("截图区域是空的：{rect}", rect=rect))
        if not self._memdc:
            raise OSError(tr("截图器已经关闭"))
        if (width, height) != self._size:
            self._make_bitmap(width, height)
        if not self._gdi32.BitBlt(self._memdc, 0, 0, width, height, self._screen, rect.left, rect.top, _SRCCOPY):
            raise OSError(self._ctypes.get_last_error(), tr("BitBlt 失败"))
        self._gdi32.GdiFlush()
        data = self._ctypes.string_at(self._bits.value, width * height * 4)
        return Image.frombytes("RGB", (width, height), data, "raw", "BGRX")

    def close(self) -> None:
        if self._memdc:
            self._free_bitmap()
            self._gdi32.DeleteDC(self._memdc)
            self._memdc = None
        if self._screen:
            self._user32.ReleaseDC(None, self._screen)
            self._screen = None
