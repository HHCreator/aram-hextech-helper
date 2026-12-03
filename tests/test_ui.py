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


def test_overlay_only_covers_the_labels(helper, fake):
    ratings = fake.client().rate_augments(157, [3048, 1095])
    cards = (CardView(ratings[0], Rect(500, 420, 90, 22)), CardView(ratings[1], Rect(900, 420, 90, 22)))
    aug = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), cards=cards)
    helper.on_snapshot(IN_GAME)
    helper.on_augments(aug)
    g = helper.overlay.geometry()
    # 不是整个游戏画面，只是标题上方放标签的一条
    assert g.width() < 700 and g.height() < 60
    assert g.left() < 500 and g.right() > 990 and g.bottom() < 420
    # 标签在窗口里的位置：换算回屏幕后，仍然在各自卡片标题的正上方
    for card, rect in zip(cards, helper.overlay._labels):
        assert abs(g.left() + rect.center().x() - (card.title_rect.left + 45)) <= 1
        assert 0 <= rect.top() and rect.bottom() <= g.height()


# ---- 后台轮询的节奏 ---------------------------------------------------------


class FakeWatcher:
    last_my_champion_id = 157
    locale = "en_US"

    def __init__(self, snap):
        self.snap = snap
        self.calls = 0

    def poll(self):
        self.calls += 1
        return self.snap

    def close(self):
        pass


class FakeAugments:
    def __init__(self):
        self.calls = 0
        self.resets = 0
        self.result = AugmentSnapshot(note="还没看到海克斯")

    def poll(self, champion, locale):
        self.calls += 1
        return self.result

    def reset(self):
        self.resets += 1

    def close(self):
        pass


def test_worker_asks_client_once_a_second_and_only_reports_changes(qapp):
    from aram_helper.ui.app import PollWorker

    now = [0.0]
    watcher, augments = FakeWatcher(IN_GAME), FakeAugments()
    worker = PollWorker(watcher, augments, clock=lambda: now[0])
    snaps, augs = [], []
    worker.snapshot.connect(snaps.append)
    worker.augments.connect(augs.append)
    for _ in range(8):                    # 2 秒
        worker.tick()
        now[0] += 0.25
    assert watcher.calls == 2             # 客户端每秒问一次
    assert augments.calls == 8            # 海克斯卡片每次都看
    assert snaps == [IN_GAME] and augs == [augments.result]   # 结果没变，界面只收到一次
    augments.result = AugmentSnapshot(note="游戏不在前台，暂停识别")
    worker.tick()
    assert augs[-1] is augments.result


def test_worker_resets_augments_outside_game(qapp):
    from aram_helper.ui.app import PollWorker

    watcher, augments = FakeWatcher(LOBBY), FakeAugments()
    worker = PollWorker(watcher, augments, clock=lambda: 0.0)
    augs = []
    worker.augments.connect(augs.append)
    worker.tick()
    worker.tick()
    assert augments.calls == 0 and augments.resets == 2 and augs == []


def test_worker_survives_errors_and_logs_them_once(qapp, caplog):
    from aram_helper.ui.app import PollWorker

    class Broken(FakeAugments):
        def poll(self, champion, locale):
            raise RuntimeError("坏了")

    worker = PollWorker(FakeWatcher(IN_GAME), Broken(), clock=lambda: 0.0)
    augs = []
    worker.augments.connect(augs.append)
    with caplog.at_level("ERROR"):
        for _ in range(3):
            worker.tick()
    assert len([r for r in caplog.records if "海克斯识别出错" in r.getMessage()]) == 1
    assert "坏了" in augs[0].note
