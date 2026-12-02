"""找游戏窗口、截取画面。只读：只调用查询窗口位置的系统函数和截图，不向游戏发送任何消息。

游戏需要设置为“无边框”或“窗口”模式，悬浮窗才能盖在游戏上面。
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PIL import Image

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


class ScreenGrabber:
    def __init__(self) -> None:
        import mss

        self._mss = mss.mss()

    def grab(self, rect: Rect) -> Image.Image:
        shot = self._mss.grab({"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height})
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def close(self) -> None:
        self._mss.close()
