"""截图和进程优先级。真正调用系统函数的部分只能在 Windows 上测（CI 的 windows-latest）。"""

from __future__ import annotations

import sys

import pytest

from aram_helper.priority import yield_to_game
from aram_helper.vision.screen import Rect

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="只在 Windows 上有")


def test_rect_sub():
    band = Rect(100, 50, 1920, 1080).sub(0.08, 0.33, 0.92, 0.45)
    assert band == Rect(254, 406, 1613, 130)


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
