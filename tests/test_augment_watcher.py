from __future__ import annotations

from concurrent.futures import Future

import pytest
from PIL import Image

from aram_helper.game.augment_watcher import (
    HOLD_S,
    IDLE_OCR_S,
    ITEMS_REFRESH_S,
    LEVEL_POLL_S,
    LIVE_RETRY_S,
    MISSING_RESCAN_S,
    OFF_NOTE,
    QUIET_OCR_S,
    REFRESH_S,
    RESUME_S,
    AugmentSnapshot,
    AugmentWatcher,
    card_at,
    earned_stages,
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
        self.lines = []        # 整条横带识别出的文字
        self.slot_texts = []   # 单独截出一张卡识别时读到的标题
        self.calls = 0
        self.slot_calls = 0
        self.sizes = []

    def recognize(self, image):
        self.calls += 1
        self.sizes.append(image.size)
        if image.width < image.height * 5:
            # 单独截出来的一张卡（又窄又放大过）：标题在这张图的正中、横带里标题那一排的高度
            self.slot_calls += 1
            scale = image.height / BAND.height
            y = (GAME.height * 0.39 - (BAND.top - GAME.top)) * scale
            return [OcrLine(t, image.width / 2 - 45 * scale, y, 90 * scale, 22 * scale) for t in self.slot_texts]
        return self.lines


class FakeLive:
    def __init__(self, key="Yasuo"):
        self.key = key
        self.calls = 0
        self.level = None      # 自己的等级；None 表示查不到
        self.level_calls = 0
        self.items = None      # 身上的装备；None 表示查不到
        self.item_calls = 0

    def active_champion_key(self):
        self.calls += 1
        return self.key

    def active_level(self):
        self.level_calls += 1
        return self.level

    def active_items(self):
        self.item_calls += 1
        return self.items

    def close(self):
        pass


def title(text, x):
    # 标题高度约在画面 39%，换算成截取区域内的像素
    return OcrLine(text, GAME.width * x - (BAND.left - GAME.left), GAME.height * 0.39 - (BAND.top - GAME.top), 90, 22)


class ImmediateExecutor:
    """当场算完的“后台线程”，测试结果是确定的。"""

    def submit(self, fn, *args, **kwargs):
        future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as exc:
            future.set_exception(exc)
        return future


class ManualExecutor:
    """调用 run() 之前一直算不完。"""

    def __init__(self):
        self.jobs = []

    def submit(self, fn, *args, **kwargs):
        future = Future()
        self.jobs.append((future, fn, args, kwargs))
        return future

    def run(self):
        for future, fn, args, kwargs in self.jobs:
            future.set_result(fn(*args, **kwargs))
        self.jobs = []


@pytest.fixture
def env(fake):
    live = FakeLive()
    state = {"window": GameWindow(GAME, True), "now": 0.0, "live": live, "cursor": None, "own": ()}
    engine, grabber = FakeEngine(), FakeGrabber()

    def build(make_engine=lambda: engine, live_key="Yasuo", executor=None, locale="zh-CN"):
        live.key = live_key
        return AugmentWatcher(
            fake.client(locale=locale),
            find_window=lambda: state["window"],
            make_grabber=lambda: grabber,
            make_engine=make_engine,
            make_live_client=lambda: live,
            clock=lambda: state["now"],
            cursor=lambda: state["cursor"],
            own_areas=lambda: state["own"],
            synergy_executor=executor or ImmediateExecutor(),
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


def test_english_interface_shows_english_names_for_a_chinese_game(env, fake):
    """英文界面：卡上显示英文名称；游戏是中文的，也照样认得出中文标题。"""
    state, engine, grabber, build = env
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    snap = build(locale="en-US").poll(champion_hint=157, locale="zh_CN")
    assert [c.rating.augment.name for c in snap.cards] == ["Bouncing Bees", "Windspeaker's Blessing"]
    assert snap.champion_name == "Yasuo"
    assert not any("/zh-TW/" in p for p in fake.requests)


def test_english_interface_and_english_game_need_no_other_names(env, fake):
    state, engine, grabber, build = env
    engine.lines = [title("Bouncing Bees", 0.3), title("Windspeaker's Blessing", 0.5)]
    assert build(locale="en-US").poll(champion_hint=157, locale="en_US").visible
    assert not any("/zh-CN/resources/augments" in p or "/zh-TW/" in p for p in fake.requests)


def test_english_interface_with_unknown_game_language_tries_chinese_too(env):
    state, engine, grabber, build = env
    engine.lines = [title("弹跳蜜蜂", 0.3), title("風語者的祝福", 0.5)]
    snap = build(locale="en-US").poll(champion_hint=157, locale="")
    assert [c.rating.augment.id for c in snap.cards] == [3048, 1095]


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
    # 少了一张：隔一会儿再试一次；这时画面已经稳定，那张卡也单独放大认一次
    assert engine.calls == 4 and engine.slot_calls == 1
    state["now"] += MISSING_RESCAN_S
    watcher.poll(157)
    assert engine.calls == 5 and engine.slot_calls == 1   # 同一个画面只单独认一次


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


# ---- 第几次选择海克斯（阶段 1~4） ----------------------------------------------


def other_cards():
    """和 three_cards() 完全不同的一组卡：下一次选择。"""
    return [title("亮出你的剑", 0.3), title("虹吸", 0.5), title("鼓声暴起 低音轰鸣", 0.7)]


def show(watcher, state, engine, grabber, lines, color):
    """画面上出现一组卡（颜色不同，表示标题区域的画面变了）。"""
    engine.lines = lines
    grabber.color = color
    state["now"] += REFRESH_S
    return watcher.poll(157)


def close_screen(watcher, state, engine, grabber):
    """选完了，卡片消失。"""
    engine.lines = []
    grabber.color = (20, 30, 40)
    state["now"] += REFRESH_S
    watcher.poll(157)
    state["now"] += HOLD_S
    assert not watcher.poll(157).visible


def test_earned_stages():
    assert [earned_stages(level) for level in (1, 6, 7, 10, 11, 14, 15, 18)] == [1, 1, 2, 2, 3, 3, 4, 4]


def test_each_pick_screen_is_the_next_stage(env):
    state, engine, grabber, build = env
    watcher = build()
    first = show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    assert first.stage == 1
    bee = first.cards[0]
    assert bee.rating.win_rate == pytest.approx(0.7007)          # 全阶段
    assert bee.stage_rating.win_rate == pytest.approx(0.7236)    # 阶段 1
    # 刷新了中间那张：还是同一次选择
    rerolled = show(watcher, state, engine, grabber,
                    [title("弹跳蜜蜂", 0.3), title("尤里卡", 0.5), title("罪恶快感", 0.7)], (200, 180, 90))
    assert rerolled.stage == 1 and rerolled.cards[1].rating.augment.id == 1030
    close_screen(watcher, state, engine, grabber)
    second = show(watcher, state, engine, grabber, other_cards(), (90, 80, 120))
    assert second.stage == 2
    drums = second.cards[2]
    assert drums.rating.augment.id == 3078
    assert drums.stage_rating.win_rate == pytest.approx(0.657)   # 阶段 2


def test_next_screen_right_after_the_last_one_is_a_new_stage(env):
    state, engine, grabber, build = env
    watcher = build()
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 1
    # 中间没看到卡片消失（比如两次选择挨得很近），但整组卡都换了
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).stage == 2


def test_screen_hidden_for_a_moment_is_the_same_pick(env):
    state, engine, grabber, build = env
    watcher = build()
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 1
    close_screen(watcher, state, engine, grabber)                  # 比如按 Tab 看了一下比分
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 1
    close_screen(watcher, state, engine, grabber)
    state["now"] += RESUME_S
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).stage == 2


def test_stage_never_goes_past_what_the_level_allows(env):
    state, engine, grabber, build = env
    watcher = build()
    state["live"].level = 3
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 1
    close_screen(watcher, state, engine, grabber)
    state["now"] += RESUME_S
    # 6 级还不能选第二次：多半是同一次选择被挡住太久，不算新的一次
    state["live"].level = 6
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).stage == 1
    close_screen(watcher, state, engine, grabber)
    state["live"].level = 7
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 2
    assert state["live"].level_calls == 3                           # 每次出现选择界面才问一次等级


def test_opened_in_the_middle_of_a_game(env):
    state, engine, grabber, build = env
    watcher = build()
    state["live"].level = 12                                        # 已经过了 7、11 级
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 3


def test_new_game_starts_from_the_first_stage(env):
    state, engine, grabber, build = env
    watcher = build()
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    close_screen(watcher, state, engine, grabber)
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).stage == 2
    watcher.reset()                                                 # 这局结束了
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 1


def test_snapshot_keeps_capture_for_diagnostics(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = [title("Some random text", 0.3)]
    snap = watcher.poll(champion_hint=157, locale="en_US")
    assert snap.capture is not None and snap.capture.size == (BAND.width, BAND.height)
    engine.lines = [title("弹跳蜜蜂", 0.3), title("风语者的祝福", 0.5)]
    snap = build().poll(champion_hint=157)
    assert snap.visible and snap.capture is not None


# ---- 四张卡（“音乐大师”场地）：漏掉的那张单独再认 ----------------------------------


def four_cards():
    return [title("弹跳蜜蜂", 0.2), title("风语者的祝福", 0.4), title("罪恶快感", 0.6), title("虹吸", 0.8)]


# 第四张卡的标题在截取区域里的大概位置（画面宽度 80% 处、高度 39% 处）
FOURTH_TITLE = (1370, 55, 1490, 95)


def test_four_cards(env):
    state, engine, grabber, build = env
    engine.lines = four_cards()
    snap = build().poll(157)
    assert [c.rating.augment.name for c in snap.cards] == ["弹跳蜜蜂", "风语者的祝福", "罪恶快感", "虹吸"]
    assert snap.missing == () and engine.slot_calls == 0


def test_card_missed_in_the_band_is_read_on_its_own(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = four_cards()[:3]          # 整条横带里第四张没认出来
    engine.slot_texts = ["虹吸"]             # 单独截出来放大后认得出
    snap = watcher.poll(157)
    assert len(snap.cards) == 3 and engine.slot_calls == 0   # 刚出现，先等画面稳定
    (gap,) = snap.missing                                     # 但已经知道那里有一张卡
    assert abs(gap.left + gap.width / 2 - (GAME.left + GAME.width * 0.8)) < 5   # 按左右对称推算的位置
    state["now"] += MISSING_RESCAN_S
    snap = watcher.poll(157)
    assert [c.rating.augment.name for c in snap.cards] == ["弹跳蜜蜂", "风语者的祝福", "罪恶快感", "虹吸"]
    assert snap.missing == () and engine.slot_calls == 1
    found = snap.cards[3].title_rect
    assert abs(found.left + found.width / 2 - (GAME.left + GAME.width * 0.8)) <= 2   # 坐标换回了整个屏幕
    for _ in range(3):                       # 画面没变：定时重新识别时沿用单独认出的结果
        state["now"] += REFRESH_S
        assert len(watcher.poll(157).cards) == 4
    assert engine.slot_calls == 1


def test_rerolled_fourth_card_is_read_again(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = four_cards()[:3]
    engine.slot_texts = ["虹吸"]
    watcher.poll(157)
    state["now"] += MISSING_RESCAN_S
    assert watcher.poll(157).cards[3].rating.augment.name == "虹吸"
    engine.slot_texts = ["尤里卡"]           # 刷新了第四张
    grabber.patches = [(FOURTH_TITLE, (230, 230, 230))]
    state["now"] += 0.25
    snap = watcher.poll(157)
    # 画面刚变，先等它稳定再认；这期间接着显示上次的（鼠标移上去卡片发亮时标签不闪）
    assert snap.cards[3].rating.augment.name == "虹吸" and engine.slot_calls == 1
    state["now"] += MISSING_RESCAN_S
    snap = watcher.poll(157)
    assert snap.cards[3].rating.augment.name == "尤里卡" and engine.slot_calls == 2


def test_unreadable_card_is_marked_and_not_read_over_and_over(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = four_cards()[1:]          # 第一张怎么都认不出来
    watcher.poll(157)
    for _ in range(4):
        state["now"] += MISSING_RESCAN_S
        snap = watcher.poll(157)
    assert len(snap.cards) == 3 and len(snap.missing) == 1
    assert engine.slot_calls == 1            # 同一个画面只单独认一次
    assert any(text.startswith("[单独识别第 1 张]") for text in snap.ocr_lines)
    calls = engine.calls
    state["now"] += 0.25
    watcher.poll(157)
    assert engine.calls == calls             # 也不会因为少一张就一直重新识别


def test_cards_still_flying_in_are_watched(env):
    state, engine, grabber, build = env
    watcher = build()
    engine.lines = four_cards()[:2]          # 动画还没放完，只认出左边两张
    snap = watcher.poll(157)
    assert len(snap.cards) == 2 and len(snap.missing) == 2
    engine.lines = four_cards()              # 另外两张飞进来了
    grabber.patches = [(FOURTH_TITLE, (230, 230, 230))]
    state["now"] += 0.25
    snap = watcher.poll(157)                 # 标题区域一变就马上重新识别
    assert len(snap.cards) == 4 and snap.missing == () and engine.slot_calls == 0


# ---- 装备和海克斯联动 --------------------------------------------------------------


def over(x):
    """鼠标停在标题横坐标为 x（比例）的那张卡中间。"""
    return round(GAME.left + GAME.width * x + 45), round(GAME.top + GAME.height * 0.5)


def test_cards_carry_synergy_with_owned_items(env):
    state, engine, grabber, build = env
    state["live"].items = [123430, 3006, 3340]             # 毁坏仪式、狂战士胫甲、饰品
    snap = show(build(), state, engine, grabber, three_cards(), (90, 80, 120))
    assert not snap.synergy_pending
    bee, wind, _ = snap.cards
    assert [s.name for s in bee.synergy.active] == ["毁坏仪式"]
    assert bee.synergy.items and all(not s.name.endswith(("胫甲", "之靴")) for s in bee.synergy.items)
    assert wind.synergy.active[0].value < 0                  # 辅助海克斯和 AD 装备：冲突


def test_items_asked_at_most_every_few_seconds(env):
    state, engine, grabber, build = env
    state["live"].items = [123430]
    watcher = build()
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    calls = state["live"].item_calls
    for _ in range(5):                                       # 卡片没变：只对比标题，不问游戏
        state["now"] += 0.25
        watcher.poll(157)
    assert state["live"].item_calls <= calls + 1
    state["now"] += ITEMS_REFRESH_S + REFRESH_S
    state["live"].items = [123430, 3046]
    snap = watcher.poll(157)
    assert snap.cards[0].synergy is not None
    assert "幻影之舞" not in [s.name for s in snap.cards[0].synergy.items]   # 已经买了，不再推荐


def test_synergy_filled_in_when_background_work_finishes(env):
    state, engine, grabber, build = env
    executor = ManualExecutor()
    watcher = build(executor=executor)
    first = show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    assert first.visible and first.synergy_pending
    assert all(card.synergy is None for card in first.cards)   # 评级先出来
    executor.run()
    state["now"] += 0.25
    filled = watcher.poll(157)                                 # 卡片没变，不用重新识别
    assert engine.calls == 1
    assert not filled.synergy_pending and filled.cards[0].synergy is not None
    assert filled.cards[0].rating == first.cards[0].rating


def test_synergy_failure_does_not_break_ratings(env, fake):
    state, engine, grabber, build = env
    watcher = build()
    first = show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    assert first.cards[0].synergy is not None
    fake.offline = True                                        # 之后的数据都下载不了
    watcher.reset()
    snap = show(watcher, state, engine, grabber, other_cards(), (200, 180, 90))
    assert snap.visible and not snap.synergy_pending
    assert all(card.synergy is None for card in snap.cards)


def test_card_under_the_cursor_when_the_screen_closes_is_the_pick(env):
    state, engine, grabber, build = env
    watcher = build()
    state["cursor"] = over(0.5)                                # 鼠标在风语者的祝福上
    first = show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    assert first.chosen == ()
    close_screen(watcher, state, engine, grabber)
    state["cursor"] = (0, 0)                                   # 选完以后鼠标去哪都不影响
    second = show(watcher, state, engine, grabber, other_cards(), (200, 180, 90))
    assert second.stage == 2
    assert second.chosen == ("风语者的祝福",) and watcher.chosen_augments == (1095,)
    # 联动按已选的海克斯算：鼓声暴起和风语者的祝福不在彼此的前 10 组合里，没有“已有”的海克斯联动
    assert all(s.kind == "item" for c in second.cards for s in c.synergy.active)


def test_pick_follows_the_last_card_the_cursor_was_on(env):
    state, engine, grabber, build = env
    watcher = build()
    state["cursor"] = over(0.3)
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    state["cursor"] = over(0.7)                                # 看了一圈，最后点了罪恶快感
    state["now"] += 0.25
    watcher.poll(157)
    close_screen(watcher, state, engine, grabber)
    snap = show(watcher, state, engine, grabber, other_cards(), (200, 180, 90))
    assert snap.chosen == ("罪恶快感",)


def test_hidden_screen_is_not_a_pick(env):
    state, engine, grabber, build = env
    watcher = build()
    state["cursor"] = over(0.3)
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    close_screen(watcher, state, engine, grabber)              # 按 Tab 挡住了一下
    state["cursor"] = over(0.5)
    again = show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    assert again.stage == 1 and again.chosen == ()
    close_screen(watcher, state, engine, grabber)
    state["now"] += RESUME_S
    snap = show(watcher, state, engine, grabber, other_cards(), (200, 180, 90))
    assert snap.chosen == ("风语者的祝福",)                    # 只算最后真正关掉前停的那张


def test_cursor_outside_cards_records_nothing(env):
    state, engine, grabber, build = env
    watcher = build()
    state["cursor"] = (GAME.left + 10, GAME.top + 10)          # 左上角，不在任何一张卡上
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    close_screen(watcher, state, engine, grabber)
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).chosen == ()


def test_chosen_cleared_for_a_new_game(env):
    state, engine, grabber, build = env
    watcher = build()
    state["cursor"] = over(0.3)
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    close_screen(watcher, state, engine, grabber)
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).chosen == ("弹跳蜜蜂",)
    watcher.reset()
    assert watcher.chosen_augments == ()
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).chosen == ()


def test_card_at():
    snap = AugmentSnapshot(game_rect=GAME)
    cards = [type("C", (), {"title_rect": Rect(GAME.left + 500 + 400 * i, 400, 90, 22),
                            "rating": type("R", (), {"augment": type("A", (), {"id": 10 + i})})})() for i in range(3)]
    mid_y = GAME.top + GAME.height // 2
    assert card_at((GAME.left + 545, mid_y), snap.game_rect, cards) == 10
    assert card_at((GAME.left + 545 + 190, mid_y), snap.game_rect, cards) == 10     # 离第一张近
    assert card_at((GAME.left + 545 + 210, mid_y), snap.game_rect, cards) == 11
    assert card_at((GAME.left + 545 + 800 + 250, mid_y), snap.game_rect, cards) is None   # 最右边一张的外面
    assert card_at((GAME.left + 545, GAME.top + 20), snap.game_rect, cards) is None       # 太靠上
    assert card_at(None, snap.game_rect, cards) is None
    assert card_at((GAME.left + 545, mid_y), snap.game_rect, []) is None
    # 中间那张没认出来：它的位置不算给左右两张
    sides = [cards[0], cards[2]]
    assert card_at((GAME.left + 945, mid_y), snap.game_rect, sides) is None
    assert card_at((GAME.left + 545 + 150, mid_y), snap.game_rect, sides) == 10


def test_background_synergy_runs_on_a_daemon_thread():
    from aram_helper.game.augment_watcher import DaemonExecutor

    future = DaemonExecutor().submit(lambda a, b=0: a + b, 1, b=2)
    assert future.result(timeout=2) == 3
    failing = DaemonExecutor().submit(lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        failing.result(timeout=2)
    assert isinstance(AugmentWatcher(None)._executor, DaemonExecutor)   # 默认就用它


# ---- 没有可选的海克斯时少识别；不用时放掉引擎 -------------------------------------


def run_for(watcher, state, seconds, step=0.25):
    """按 0.25 秒一次的节奏轮询一段时间。"""
    for _ in range(round(seconds / step)):
        watcher.poll(157)
        state["now"] += step


def picked_first_augment(env):
    """开局那次选完了，过了一会儿（3 级，下一次要到 7 级）。"""
    state, engine, grabber, build = env
    watcher = build()
    state["live"].level = 3
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    close_screen(watcher, state, engine, grabber)
    state["now"] += RESUME_S
    return watcher


def test_recognition_slows_down_until_the_next_pick_is_earned(env):
    state, engine, grabber, build = env
    watcher = picked_first_augment(env)
    calls, level_calls = engine.calls, state["live"].level_calls
    run_for(watcher, state, 2 * QUIET_OCR_S)
    assert engine.calls - calls == 2                     # 每 5 秒才识别一次（以防万一）
    asked = state["live"].level_calls - level_calls
    assert 1 <= asked <= 2 * QUIET_OCR_S / LEVEL_POLL_S  # 隔几秒问一次等级，不是每次都问
    state["live"].level = 7                              # 升到 7 级：又能选了
    calls = engine.calls
    run_for(watcher, state, LEVEL_POLL_S + 3 * IDLE_OCR_S)
    assert engine.calls - calls >= 3                     # 恢复每秒识别


def test_screen_reopened_during_the_quiet_time_is_still_found(env):
    state, engine, grabber, build = env
    watcher = picked_first_augment(env)
    run_for(watcher, state, QUIET_OCR_S)
    engine.lines = three_cards()                         # 比如点了隐藏，过了很久又打开
    grabber.color = (90, 80, 120)
    waited = 0.0
    while not watcher.poll(157).visible:
        state["now"] += 0.25
        waited += 0.25
        assert waited <= QUIET_OCR_S
    assert watcher.poll(157).stage == 1                  # 还是第一次选择（等级不够第二次）


def test_full_speed_right_after_the_screen_closes(env):
    state, engine, grabber, build = env
    watcher = build()
    state["live"].level = 3
    show(watcher, state, engine, grabber, three_cards(), (90, 80, 120))
    close_screen(watcher, state, engine, grabber)        # 可能只是按了 Tab，马上还会出现
    calls = engine.calls
    run_for(watcher, state, 4 * IDLE_OCR_S)
    assert engine.calls - calls >= 3


def test_full_speed_when_the_level_is_unknown(env):
    state, engine, grabber, build = env
    watcher = picked_first_augment(env)
    state["live"].level = None                            # 问不到等级：拿不准，照常每秒识别
    state["now"] += LEVEL_POLL_S
    calls = engine.calls
    run_for(watcher, state, 4 * IDLE_OCR_S)
    assert engine.calls - calls >= 3


def test_full_speed_before_the_first_pick_screen(env):
    state, engine, grabber, build = env
    watcher = build()
    state["live"].level = 3
    run_for(watcher, state, 4 * IDLE_OCR_S)               # 开局（或者程序是对局中途打开的）
    assert engine.calls >= 4 and state["live"].level_calls == 0


class ClosableEngine(FakeEngine):
    def __init__(self):
        super().__init__()
        self.closed = 0

    def close(self):
        self.closed += 1


def test_engine_is_released_after_the_game_and_loaded_again_next_game(env):
    state, engine, grabber, build = env
    made = []

    def make():
        made.append(ClosableEngine())
        made[-1].lines = three_cards()
        return made[-1]

    watcher = build(make_engine=make)
    assert watcher.poll(157).visible and len(made) == 1
    watcher.reset()                                       # 离开对局：放掉引擎（几十 MB）
    watcher.reset()
    assert made[0].closed == 1 and len(made) == 1         # 不在对局时不加载
    assert watcher.poll(157).visible and len(made) == 2   # 下一局再加载


def test_ratings_turned_off_do_not_capture_or_load_the_engine(env):
    state, engine, grabber, build = env
    made = []
    watcher = build(make_engine=lambda: made.append(1) or engine)
    snap = watcher.standby(157)
    assert snap.note == OFF_NOTE and not snap.visible and snap.champion_id == 157 and snap.champion_name == "亚索"
    assert grabber.grabbed == [] and made == [] and engine.calls == 0
    # 程序是对局中途打开的：还是要知道自己的英雄（出装小窗要用）
    assert watcher.standby(0).champion_id == 157 and state["live"].calls == 1


def test_turning_ratings_back_on_mid_game_counts_picks_by_level(env):
    state, engine, grabber, build = env
    watcher = build()
    state["live"].level = 3
    assert show(watcher, state, engine, grabber, three_cards(), (90, 80, 120)).stage == 1
    watcher.standby(157)                                  # 关掉了一阵子，中间错过了第二次选择
    state["live"].level = 12
    assert show(watcher, state, engine, grabber, other_cards(), (200, 180, 90)).stage == 3


def test_synergy_turned_off_skips_the_work(env, fake):
    state, engine, grabber, build = env
    state["live"].items = [123430]
    watcher = build()
    engine.lines = three_cards()
    snap = watcher.poll(157, synergy=False)
    assert snap.visible and not snap.synergy_pending and all(card.synergy is None for card in snap.cards)
    assert state["live"].item_calls == 0                  # 不问身上的装备
    assert not any("/augment-details/" in path for path in fake.requests)   # 不下载联动数据
    state["now"] += REFRESH_S
    snap = watcher.poll(157, synergy=True)                # 重新打开：下次重新识别时补上
    assert snap.cards[0].synergy is not None


# ---- 截图里有本程序自己的小窗和评级标签 -------------------------------------------


def test_own_windows_are_blacked_out_before_recognition(env):
    state, engine, grabber, build = env
    # 小窗贴着屏幕右边，上下都比横带长；标签只有下半截在横带里
    state["own"] = (Rect(BAND.left + BAND.width - 180, GAME.top, 400, 700), Rect(BAND.left + 300, BAND.top - 60, 264, 100))
    engine.lines = three_cards()
    snap = build().poll(157)
    assert len(snap.cards) == 3
    image, color = snap.capture, grabber.color
    right = BAND.width - 180
    assert image.getpixel((right, 0)) == image.getpixel((BAND.width - 1, BAND.height - 1)) == (0, 0, 0)
    assert image.getpixel((right - 1, 60)) == color
    assert image.getpixel((300, 0)) == image.getpixel((563, 39)) == (0, 0, 0)
    assert image.getpixel((300, 40)) == image.getpixel((564, 0)) == image.getpixel((299, 0)) == color


def test_changes_inside_the_small_window_do_not_trigger_recognition(env):
    state, engine, grabber, build = env
    third = title("罪恶快感", 0.7)
    x = round(third.x)
    state["own"] = (Rect(BAND.left + x, BAND.top, 400, BAND.height),)   # 小窗拖到了第三张卡上
    engine.lines = three_cards()
    watcher = build()
    first = watcher.poll(157)
    grabber.patches = [((x, 0, x + 200, BAND.height), (250, 250, 250))]   # 小窗里的内容变了
    state["now"] += 0.25
    assert watcher.poll(157) is first and engine.calls == 1


def test_recognition_goes_on_when_own_windows_cannot_be_located(env, caplog):
    state, engine, grabber, build = env
    engine.lines = three_cards()
    watcher = build()

    def broken():
        raise OSError("查不到")

    watcher._own_areas = broken
    with caplog.at_level("WARNING"):
        assert len(watcher.poll(157).cards) == 3
        state["now"] += REFRESH_S
        watcher.poll(157)
    assert [r.getMessage() for r in caplog.records].count("查询自己的窗口位置失败：查不到") == 1
