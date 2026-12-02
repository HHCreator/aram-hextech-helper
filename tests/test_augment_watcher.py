from __future__ import annotations

import pytest
from PIL import Image

from aram_helper.game.augment_watcher import HOLD_S, AugmentWatcher
from aram_helper.vision.augment_detector import TITLE_BAND
from aram_helper.vision.ocr import OcrLine, OcrUnavailable
from aram_helper.vision.screen import GameWindow, Rect

GAME = Rect(100, 50, 1920, 1080)
BAND = GAME.sub(*TITLE_BAND)


class FakeGrabber:
    def __init__(self):
        self.grabbed = []
        self.color = (90, 80, 120)

    def grab(self, rect):
        self.grabbed.append(rect)
        return Image.new("RGB", (32, 8), self.color)

    def close(self):
        pass


class FakeEngine:
    name = "fake"

    def __init__(self):
        self.lines = []

    def recognize(self, image):
        return self.lines


class FakeLive:
    def __init__(self, key="Yasuo"):
        self.key = key

    def active_champion_key(self):
        return self.key

    def close(self):
        pass


def title(text, x):
    # 标题高度约在画面 39%，换算成截取区域内的像素
    return OcrLine(text, GAME.width * x - (BAND.left - GAME.left), GAME.height * 0.39 - (BAND.top - GAME.top), 90, 22)


@pytest.fixture
def env(fake):
    state = {"window": GameWindow(GAME, True), "now": 0.0}
    engine, grabber = FakeEngine(), FakeGrabber()

    def build(make_engine=lambda: engine, live_key="Yasuo"):
        return AugmentWatcher(
            fake.client(),
            find_window=lambda: state["window"],
            make_grabber=lambda: grabber,
            make_engine=make_engine,
            make_live_client=lambda: FakeLive(live_key),
            clock=lambda: state["now"],
        )

    return state, engine, grabber, build


def test_rates_cards_left_to_right_with_screen_positions(env):
    state, engine, grabber, build = env
    engine.lines = [title("风语者的祝福", 0.5), title("弹跳蜜蜂", 0.3), title("罪恶快感", 0.7)]
    snap = build().poll(champion_hint=157)
    assert snap.visible and snap.champion_id == 157
    assert grabber.grabbed == [BAND]
    bee, wind, guilty = snap.cards
    assert bee.rating.augment.name == "弹跳蜜蜂" and bee.rating.source == "champion" and bee.rating.tier == "S"
    assert wind.rating.source == "global"
    # 标题位置换算回屏幕坐标
    assert bee.title_rect.left == round(GAME.left + GAME.width * 0.3)
    assert abs(bee.title_rect.top - (GAME.top + GAME.height * 0.39)) <= 1
    # 只差感叹号的两张卡，把另一个候选也带上
    assert guilty.alternatives == ("罪恶快感！",)


def test_uses_live_client_when_champ_select_was_missed(env):
    state, engine, grabber, build = env
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    snap = build(live_key="Yasuo").poll(champion_hint=0)
    assert snap.champion_id == 157 and snap.visible


def test_unknown_champion(env):
    state, engine, grabber, build = env
    snap = build(live_key=None).poll(champion_hint=0)
    assert not snap.visible and "英雄" in snap.note


def test_no_window_or_background(env):
    state, engine, grabber, build = env
    watcher = build()
    state["window"] = None
    assert "找不到游戏窗口" in watcher.poll(157).note
    state["window"] = GameWindow(GAME, False)
    assert "前台" in watcher.poll(157).note
    assert grabber.grabbed == []  # 切出去时不截图


def test_holds_last_result_briefly(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    assert watcher.poll(157).visible
    engine.lines = []
    state["now"] += HOLD_S / 2
    assert watcher.poll(157).visible          # 重掷动画时不闪
    state["now"] += HOLD_S
    assert not watcher.poll(157).visible      # 真的关掉了


def test_ocr_unavailable_reported_once(env):
    state, engine, grabber, build = env
    calls = []

    def broken():
        calls.append(1)
        raise OcrUnavailable("没有中文 OCR")

    watcher = build(make_engine=broken)
    assert "没有中文 OCR" in watcher.poll(157).note
    watcher.poll(157)
    assert len(calls) == 1


# ---- 游戏语言、诊断信息 -----------------------------------------------------


def test_english_game_matches_english_titles(env):
    state, engine, grabber, build = env
    engine.lines = [title("Bouncing Bees", 0.3), title("Windspeaker's Blessing", 0.5), title("Get Excited!", 0.7)]
    snap = build().poll(champion_hint=157, locale="en_US")
    assert [c.rating.augment.id for c in snap.cards] == [3048, 1095, 1322]
    assert snap.champion_name == "亚索"
    assert snap.ocr_lines == ("Bouncing Bees", "Windspeaker's Blessing", "Get Excited!")


def test_unknown_language_tries_english_and_traditional(env, fake):
    state, engine, grabber, build = env
    engine.lines = [title("Bouncing Bees", 0.3), title("風語者的祝福", 0.5)]
    snap = build().poll(champion_hint=157, locale="")
    assert [c.rating.augment.id for c in snap.cards] == [3048, 1095]


def test_simplified_chinese_game_does_not_download_other_names(env, fake):
    state, engine, grabber, build = env
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    assert build().poll(champion_hint=157, locale="zh_CN").visible
    assert not any("/en-US/" in p or "/zh-TW/" in p for p in fake.requests)


def test_unreadable_language_is_explained(env):
    state, engine, grabber, build = env
    snap = build().poll(champion_hint=157, locale="ko_KR")
    assert "韩文" in snap.note and grabber.grabbed == []


def test_black_capture_is_explained(env):
    state, engine, grabber, build = env
    grabber.color = (0, 0, 0)
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    snap = build().poll(champion_hint=157)
    assert not snap.visible and "黑" in snap.note


def test_ocr_text_reported_even_without_cards(env):
    state, engine, grabber, build = env
    engine.lines = [title("Some random text", 0.3)]
    snap = build().poll(champion_hint=157, locale="en_US")
    assert not snap.visible and snap.ocr_lines == ("Some random text",) and snap.note == ""
