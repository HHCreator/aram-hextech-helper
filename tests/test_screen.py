"""截图和进程优先级。真正调用系统函数的部分只能在 Windows 上测（CI 的 windows-latest）。"""

from __future__ import annotations

import sys

import pytest
from PIL import Image

from aram_helper.priority import yield_to_game
from aram_helper.vision.screen import Rect, cover_areas, own_window_rects

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="只在 Windows 上有")


def test_rect_sub():
    band = Rect(100, 50, 1920, 1080).sub(0.08, 0.33, 0.92, 0.45)
    assert band == Rect(254, 406, 1613, 130)


def test_cover_areas_only_paints_what_is_inside_the_capture():
    image = Image.new("RGB", (100, 40), (200, 10, 10))
    origin = Rect(1000, 500, 100, 40)
    cover_areas(image, origin, [
        Rect(1090, 400, 300, 300),   # 右边露出来一截
        Rect(1000, 530, 5, 5),       # 整个在里面
        Rect(0, 0, 50, 50),          # 完全不在截图里
        Rect(1100, 500, 10, 10),     # 刚好贴着外边
    ])
    black = {(x, y) for x in range(100) for y in range(40) if image.getpixel((x, y)) == (0, 0, 0)}
    assert black == {(x, y) for x in range(90, 100) for y in range(40)} | {
        (x, y) for x in range(5) for y in range(30, 35)}


@pytest.mark.skipif(sys.platform == "win32", reason="别的系统上没有这些函数")
def test_own_windows_are_unknown_elsewhere():
    assert own_window_rects() == ()


@windows_only
def test_own_window_rects_lists_only_our_topmost_opaque_windows():
    """真的建几个窗口：只有置顶、可见、鼠标点得到的才算（小窗就是这样）。"""
    import ctypes
    import threading
    from ctypes import wintypes

    from aram_helper.vision.screen import _set_dpi_aware

    _set_dpi_aware()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    popup, visible = 0x80000000, 0x10000000
    topmost, transparent, tool, layered, no_activate = 0x8, 0x20, 0x80, 0x80000, 0x08000000
    quiet = tool | no_activate
    before = set(own_window_rects())
    windows = [
        user32.CreateWindowExW(ex, "STATIC", "test", style, x, 40, 60, 30, None, None, None, None)
        for x, ex, style in (
            (10, quiet | topmost | layered, popup | visible),         # 小窗
            (110, quiet, popup | visible),                            # 主窗口：不置顶，在游戏后面
            (210, quiet | topmost | layered | transparent, popup | visible),   # 评级标签：鼠标能穿透
            (310, quiet | topmost, popup),                            # 藏起来的
        )
    ]
    try:
        assert all(windows), ctypes.get_last_error()
        found = []
        # 程序里是后台线程来查的
        thread = threading.Thread(target=lambda: found.extend(own_window_rects()))
        thread.start()
        thread.join()
        assert set(found) - before == {Rect(10, 40, 60, 30)}
    finally:
        for hwnd in windows:
            if hwnd:
                user32.DestroyWindow(hwnd)


@windows_only
def test_gdi_grabber_copies_screen_regions():
    from aram_helper.vision.screen import GdiGrabber

    grabber = GdiGrabber()
    try:
        first = grabber.grab(Rect(0, 0, 64, 32))
        assert first.mode == "RGB" and first.size == (64, 32)
        assert grabber.grab(Rect(0, 0, 64, 32)).size == (64, 32)   # 同样大小：复用内存
        assert grabber.grab(Rect(8, 8, 40, 20)).size == (40, 20)   # 换了大小：重新分配
        with pytest.raises(ValueError):
            grabber.grab(Rect(0, 0, 0, 10))
    finally:
        grabber.close()
    grabber.close()  # 关两次也没事
    with pytest.raises(OSError):
        grabber.grab(Rect(0, 0, 8, 8))


@windows_only
def test_make_grabber_prefers_gdi():
    from aram_helper.vision.screen import GdiGrabber, make_grabber

    grabber = make_grabber()
    try:
        assert isinstance(grabber, GdiGrabber)
    finally:
        grabber.close()


def test_yield_to_game():
    applied = yield_to_game()
    if sys.platform != "win32":
        assert applied == []
        return
    import psutil

    assert "低优先级" in applied
    assert psutil.Process().nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS
