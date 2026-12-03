from __future__ import annotations

import pytest
from PIL import Image

from aram_helper.game.augment_watcher import (
    HOLD_S,
    IDLE_OCR_S,
    LIVE_RETRY_S,
    MISSING_RESCAN_S,
    REFRESH_S,
    AugmentWatcher,
)
from aram_helper.vision.augment_detector import TITLE_BAND
from aram_helper.vision.ocr import OcrLine, OcrUnavailable
from aram_helper.vision.screen import GameWindow, Rect

GAME = Rect(100, 50, 1920, 1080)
BAND = GAME.sub(*TITLE_BAND)


class FakeGrabber:
    def __init__(self):
        self.grabbed = []
        self.color = (90, 80, 120)
        self.patches = []   # [(截取区域里的方框, 颜色)]：只改画面的一小块
        self.error = None

    def grab(self, rect):
        if self.error is not None:
            raise self.error
        self.grabbed.append(rect)
        image = Image.new("RGB", (rect.width, rect.height), self.color)
        for box, color in self.patches:
            image.paste(color, box)
        return image

    def close(self):
        pass


class FakeEngine:
    name = "fake"

    def __init__(self):
        self.lines = []
        self.calls = 0
        self.sizes = []

    def recognize(self, image):
        self.calls += 1
        self.sizes.append(image.size)
        return self.lines


class FakeLive:
    def __init__(self, key="Yasuo"):
        self.key = key
        self.calls = 0

    def active_champion_key(self):
        self.calls += 1
        return self.key

    def close(self):
        pass


def title(text, x):
    # 标题高度约在画面 39%，换算成截取区域内的像素
    return OcrLine(text, GAME.width * x - (BAND.left - GAME.left), GAME.height * 0.39 - (BAND.top - GAME.top), 90, 22)


@pytest.fixture
def env(fake):
    live = FakeLive()
    state = {"window": GameWindow(GAME, True), "now": 0.0, "live": live}
    engine, grabber = FakeEngine(), FakeGrabber()

    def build(make_engine=lambda: engine, live_key="Yasuo"):
        live.key = live_key
        return AugmentWatcher(
            fake.client(),
            find_window=lambda: state["window"],
            make_grabber=lambda: grabber,
            make_engine=make_engine,
            make_live_client=lambda: live,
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


def test_game_is_not_asked_for_the_champion_every_tick(env):
    state, engine, grabber, build = env
    watcher = build(live_key=None)
    for _ in range(8):
        watcher.poll(champion_hint=0)
        state["now"] += 0.25
    assert state["live"].calls == 1          # 这个接口由游戏进程提供，问不到就隔一会儿再问
    state["now"] += LIVE_RETRY_S
    watcher.poll(champion_hint=0)
    assert state["live"].calls == 2


def test_capture_failure_is_explained_and_retried(env):
    state, engine, grabber, build = env
    watcher = build()
    grabber.error = OSError("BitBlt 失败")
    assert "截图失败" in watcher.poll(157).note
    grabber.error = None
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    assert watcher.poll(157).visible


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
    grabber.color = (230, 230, 230)          # 画面变了（选完了，卡片消失）
    state["now"] += HOLD_S / 2
    assert watcher.poll(157).visible          # 刷新动画时不闪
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


# ---- 识别节奏：省 CPU，刷新时又要快 -------------------------------------------


def three_cards():
    return [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5), title("罪恶快感", 0.7)]


def test_static_cards_are_not_recognized_again(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = three_cards()
    first = watcher.poll(157)
    for _ in range(5):
        state["now"] += 0.25
        assert watcher.poll(157) is first   # 标题没变：直接沿用，不重新识别
    assert engine.calls == 1


def test_title_change_is_recognized_right_away(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = three_cards()
    watcher.poll(157)
    engine.lines = [title("弹跳蜜蜂", 0.3), title("Siphon", 0.5), title("罪恶快感", 0.7)]
    grabber.color = (200, 180, 90)          # 中间那张刷新了
    state["now"] += 0.25
    snap = watcher.poll(157)
    assert engine.calls == 2
    assert [c.rating.augment.id for c in snap.cards] == [3048, 2073, 1322]


def test_forced_refresh_even_if_titles_look_the_same(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = three_cards()
    watcher.poll(157)
    state["now"] += REFRESH_S
    watcher.poll(157)
    assert engine.calls == 2


# 中间那张卡的标题在截取区域里的大概位置（见 title()：画面宽度 50% 处、高度 39% 处）
MIDDLE_TITLE = (780, 55, 920, 95)


def test_rerolled_card_is_recognized_as_soon_as_its_title_appears(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = three_cards()
    watcher.poll(157)
    engine.lines = [title("弹跳蜜蜂", 0.3), title("罪恶快感", 0.7)]   # 中间那张在播刷新动画
    grabber.patches = [(MIDDLE_TITLE, (60, 60, 60))]
    state["now"] += 0.25
    assert len(watcher.poll(157).cards) == 2
    assert engine.calls == 2
    engine.lines = [title("弹跳蜜蜂", 0.3), title("Siphon", 0.5), title("罪恶快感", 0.7)]
    grabber.patches = [(MIDDLE_TITLE, (230, 230, 230))]             # 新标题出来了
    state["now"] += 0.25
    snap = watcher.poll(157)
    assert engine.calls == 3 and len(snap.cards) == 3                # 不用等，马上识别
    state["now"] += 0.25
    watcher.poll(157)
    assert engine.calls == 3                # 三张都在、画面没变：不再识别


def test_missing_card_is_retried_slowly_when_nothing_changes(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = three_cards()
    watcher.poll(157)
    engine.lines = [title("弹跳蜜蜂", 0.3), title("罪恶快感", 0.7)]   # 中间那张一直认不出
    grabber.color = (60, 60, 60)
    state["now"] += 0.25
    watcher.poll(157)
    assert engine.calls == 2
    state["now"] += 0.25
    watcher.poll(157)
    assert engine.calls == 2                # 画面没变，同一张图再认一次也是一样的结果
    state["now"] += MISSING_RESCAN_S - 0.25
    watcher.poll(157)
    assert engine.calls == 3                # 少了一张：隔一会儿再试一次


def test_idle_recognition_is_throttled(env):
    state, engine, grabber, build = env
    watcher = build()
    for _ in range(4):
        watcher.poll(157)
        state["now"] += IDLE_OCR_S / 4
    assert engine.calls == 1
    watcher.poll(157)
    assert engine.calls == 2


def test_low_resolution_is_upscaled_for_recognition(env):
    state, engine, grabber, build = env
    small = Rect(0, 0, 1280, 720)
    band = small.sub(*TITLE_BAND)
    state["window"] = GameWindow(small, True)
    scale = 1080 / 720
    # 假引擎看到的是放大后的图，给的坐标也是放大后的
    engine.lines = [
        OcrLine("弹跳蜜蜂", 1280 * 0.3 * scale - band.left * scale, (720 * 0.39 - band.top) * scale, 90, 22),
        OcrLine("风语者的祝福", 1280 * 0.5 * scale - band.left * scale, (720 * 0.39 - band.top) * scale, 90, 22),
    ]
    snap = build().poll(157)
    assert engine.sizes == [(round(band.width * scale), round(band.height * scale))]
    assert snap.visible and abs(snap.cards[0].title_rect.left - 1280 * 0.3) <= 1
