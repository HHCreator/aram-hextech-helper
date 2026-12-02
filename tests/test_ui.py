"""界面总控的逻辑：小窗什么时候出现、收起，托盘相关的行为。用 Qt 的 offscreen 模式跑，不弹真窗口。"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)

from aram_helper.game.augment_watcher import AugmentSnapshot, CardView  # noqa: E402
from aram_helper.game.watcher import Snapshot  # noqa: E402
from aram_helper.vision.screen import Rect  # noqa: E402

CHAMP_SELECT = Snapshot(True, "ChampSelect", "选人中")
IN_GAME = Snapshot(True, "InProgress", "对局进行中", locale="en_US")
LOBBY = Snapshot(True, "Lobby", "在房间里")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def helper(qapp):
    from aram_helper.ui.app import HelperApp

    h = HelperApp(qapp, start_worker=False)
    yield h
    for w in (h.main, h.tier, h.overlay):
        w.hide()
        w.deleteLater()


def test_tier_window_follows_champ_select(helper):
    helper.on_snapshot(LOBBY)
    assert not helper.tier.isVisible()
    helper.on_snapshot(CHAMP_SELECT)
    assert helper.tier.isVisible()
    helper.on_snapshot(IN_GAME)
    assert not helper.tier.isVisible()


def test_dismissed_tier_window_comes_back_next_champ_select(helper):
    helper.on_snapshot(CHAMP_SELECT)
    helper.tier.hide_requested.emit()   # 点了 ×
    helper.on_snapshot(CHAMP_SELECT)
    assert not helper.tier.isVisible()  # 这次选人不再弹
    helper.on_snapshot(LOBBY)
    helper.on_snapshot(CHAMP_SELECT)
    assert helper.tier.isVisible()


def test_tier_option_off(helper):
    helper.main.tier_option_changed.emit(False)
    helper.on_snapshot(CHAMP_SELECT)
    assert not helper.tier.isVisible() and not helper.show_tier


def test_overlay_option(helper, fake):
    client = fake.client()
    cards = tuple(CardView(r, Rect(0, 0, 10, 10)) for r in client.rate_augments(157, [3048, 1095]))
    aug = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), cards=cards)
    helper.on_snapshot(IN_GAME)
    helper.on_augments(aug)
    assert helper.overlay.isVisible()
    assert "已认出 2 张" in helper.main.diagnostics_text()
    helper.set_show_overlay(False)
    assert not helper.overlay.isVisible()
    helper.on_augments(aug)
    assert not helper.overlay.isVisible()


def test_closing_main_window_goes_to_tray(helper):
    quits = []
    helper.main.quit_requested.connect(lambda: quits.append(1))
    helper.main.tray_available = True
    helper.main.show()
    helper.main.close()
    assert not helper.main.isVisible() and not quits
    helper.main.tray_available = False  # 没有托盘时，关窗口就是退出
    helper.main.show()
    helper.main.close()
    assert quits == [1]


def test_main_window_shows_language_and_hints(helper):
    helper.on_snapshot(IN_GAME)
    helper.on_augments(AugmentSnapshot(note="游戏不在前台，暂停识别", ocr_lines=()))
    text = helper.main.diagnostics_text()
    assert "游戏语言：英文（en_US）" in text and "游戏不在前台" in text
