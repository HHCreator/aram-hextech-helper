"""用真实截图里测得的版面（标题在画面高度 39% 左右）构造 OCR 结果来测试。"""

from __future__ import annotations

import pytest

from aram_helper.data import AugmentIndex
from aram_helper.data.models import AugmentInfo
from aram_helper.vision.augment_detector import (
    TITLE_BAND,
    Slot,
    detect_cards,
    missing_slots,
    recover_card,
    slot_crop,
)
from aram_helper.vision.ocr import OcrLine

from conftest import load

W, H = 1920, 1080
BAND_LEFT = W * TITLE_BAND[0]
BAND_TOP = H * TITLE_BAND[1]
BAND_HEIGHT = H * (TITLE_BAND[3] - TITLE_BAND[1])
BAND_WIDTH = W * (TITLE_BAND[2] - TITLE_BAND[0])


def line(text, x, y, h=0.02, w=0.05):
    """x、y 是占整个画面的比例；返回相对截取区域的坐标。"""
    return OcrLine(text, W * x - BAND_LEFT, H * y - BAND_TOP, W * w, H * h)


@pytest.fixture(scope="module")
def index():
    raw = load("augments")
    return AugmentIndex(
        AugmentInfo(id=int(k), name=v["name"], rarity=v["rarity"], slug=v["slug"], icon=v["icon"])
        for k, v in raw.items()
    )


def names(cards):
    return [c.match.augment.name for c in cards]


def test_three_cards_with_tags_and_descriptions(index):
    lines = [
        line("超凡邪恶", 0.478, 0.391),
        line("伤害", 0.492, 0.418, h=0.015),
        line("弹跳蜜蜂", 0.298, 0.389),
        line("伤害", 0.307, 0.418, h=0.015),
        line("神射法师", 0.663, 0.391),
        line("物理伤害。", 0.669, 0.441, h=0.013),
    ]
    assert names(detect_cards(lines, index, BAND_WIDTH, BAND_HEIGHT)) == ["弹跳蜜蜂", "超凡邪恶", "神射法师"]


def test_four_cards_with_ocr_errors(index):
    lines = [
        line("坦克引擎", 0.176, 0.398),
        line("弹球", 0.387, 0.396),
        line("明使者的坚决", 0.561, 0.398),   # 漏了第一个字
        line("升级:贪欲九头蛇", 0.754, 0.398),  # 半角冒号
    ]
    assert names(detect_cards(lines, index, BAND_WIDTH, BAND_HEIGHT)) == ["坦克引擎", "弹球", "黎明使者的坚决", "升级：贪欲九头蛇"]


def test_two_readable_cards_are_enough(index):
    lines = [line("升级：收集者", 0.464, 0.396), line("升级：死亡之舞", 0.659, 0.396)]
    assert len(detect_cards(lines, index, BAND_WIDTH, BAND_HEIGHT)) == 2


def test_single_card_is_not_a_selection_screen(index):
    assert detect_cards([line("不祥契约", 0.3, 0.39)], index, BAND_WIDTH, BAND_HEIGHT) == []


def test_text_on_another_row_is_ignored(index):
    lines = [
        line("坦克引擎", 0.2, 0.39),
        line("弹球", 0.4, 0.39),
        line("大力", 0.6, 0.45),   # 不在标题那一排
    ]
    assert names(detect_cards(lines, index, BAND_WIDTH, BAND_HEIGHT)) == ["坦克引擎", "弹球"]


def test_same_augment_read_twice_kept_once(index):
    lines = [line("坦克引擎", 0.2, 0.39), line("坦克引警", 0.2, 0.392), line("弹球", 0.4, 0.39)]
    assert names(detect_cards(lines, index, BAND_WIDTH, BAND_HEIGHT)) == ["坦克引擎", "弹球"]


def test_nothing_on_screen(index):
    assert detect_cards([line("在离开基地", 0.85, 0.42)], index, BAND_WIDTH, BAND_HEIGHT) == []


@pytest.fixture(scope="module")
def english():
    raw = load("augments")
    catalog = {
        int(k): AugmentInfo(id=int(k), name=v["name"], rarity=v["rarity"], slug=v["slug"], icon=v["icon"])
        for k, v in raw.items()
    }
    extra = [(row["name"], catalog[int(k)]) for k, row in load("augments_en-US").items()]
    return AugmentIndex(catalog.values(), extra)


def ids(cards):
    return [c.match.augment.id for c in cards]


def test_english_titles(english):
    lines = [
        line("Bouncing Bees", 0.30, 0.391, w=0.08),
        line("Phenomenal Evil", 0.48, 0.391, w=0.09),
        line("Marksmage", 0.66, 0.391, w=0.06),
    ]
    assert ids(detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)) == [3048, 1390, 1129]


def test_title_wrapped_onto_two_lines(english):
    lines = [
        line("Courage of the", 0.30, 0.385, w=0.08),
        line("Colossus", 0.305, 0.407, w=0.05),
        line("Stats on Stats on", 0.48, 0.385, w=0.09),
        line("Stats!", 0.495, 0.407, w=0.03),
        line("Goliath", 0.66, 0.385, w=0.05),
    ]
    cards = detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)
    assert ids(cards) == [1018, 1402, 1041]
    # 两行拼起来的卡，位置是两行合起来的范围
    assert cards[0].line.h > line("x", 0, 0).h


def test_description_below_title_is_not_joined_into_it(english):
    lines = [
        line("Goliath", 0.30, 0.385, w=0.05),
        line("Gain 35% size and", 0.30, 0.407, w=0.09, h=0.015),
        line("Firebrand", 0.48, 0.385, w=0.05),
    ]
    assert ids(detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)) == [1041, 1036]


def test_second_half_of_wrapped_title_is_not_its_own_card(english):
    # 「Stats!」本身也是一个海克斯，但这里它是「Stats on Stats on」折下来的后半截
    lines = [
        line("Stats on Stats on", 0.30, 0.385, w=0.09),
        line("Stats!", 0.315, 0.407, w=0.03),
        line("Goliath", 0.48, 0.385, w=0.05),
        line("Stats!", 0.66, 0.385, w=0.03),
    ]
    assert ids(detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)) == [1402, 1041, 1404]


def test_title_wrapped_onto_three_lines(english):
    # 四张卡时卡片窄，长名字可能折成三行；最后一行「Stats!」本身也是一个海克斯
    lines = [
        line("Goliath", 0.18, 0.385, w=0.05),
        line("Stats on", 0.38, 0.385, w=0.05),
        line("Stats on", 0.38, 0.407, w=0.05),
        line("Stats!", 0.385, 0.429, w=0.03),
        line("Firebrand", 0.58, 0.385, w=0.05),
    ]
    assert ids(detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)) == [1041, 1402, 1036]


def test_wrapped_title_aligned_at_the_bottom_stays_in_the_row(english):
    # 折行的标题如果是底端对齐，第一行会比别的卡的标题高出一整行
    lines = [
        line("Goliath", 0.18, 0.40, w=0.05),
        line("Courage of the", 0.37, 0.378, w=0.08),
        line("Colossus", 0.385, 0.40, w=0.05),
        line("Firebrand", 0.58, 0.40, w=0.05),
        line("Marksmage", 0.78, 0.40, w=0.05),
    ]
    assert ids(detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)) == [1041, 1018, 1036, 1129]


# ---- 推算漏掉的卡 ---------------------------------------------------------------

# 真实截图里四张卡的标题（同 test_four_cards_with_ocr_errors），宽度按每个汉字约 0.0115 个画面宽度
FOUR = [("坦克引擎", 0.176, 4), ("弹球", 0.387, 2), ("明使者的坚决", 0.561, 6), ("升级:贪欲九头蛇", 0.754, 8)]
THREE = [("弹跳蜜蜂", 0.298, 4), ("超凡邪恶", 0.478, 4), ("神射法师", 0.663, 4)]


def cards_of(index, titles):
    lines = [line(text, x, 0.397, w=chars * 0.0115) for text, x, chars in titles]
    return detect_cards(lines, index, BAND_WIDTH, BAND_HEIGHT)


def screen_x(slot):
    """推算的卡片中心换回占整个画面宽度的比例。"""
    return (slot.cx + W * TITLE_BAND[0]) / W


@pytest.mark.parametrize("dropped", range(4))
def test_one_of_four_cards_missing_is_located(index, dropped):
    titles = [t for i, t in enumerate(FOUR) if i != dropped]
    slots = missing_slots(cards_of(index, titles), BAND_WIDTH, H)
    assert len(slots) == 1
    assert screen_x(slots[0]) == pytest.approx(0.2 + 0.2 * dropped, abs=0.01)


def test_two_of_four_cards_missing(index):
    slots = missing_slots(cards_of(index, FOUR[1:3]), BAND_WIDTH, H)
    assert [round(screen_x(s), 2) for s in slots] == [0.2, 0.8]


def test_complete_rows_have_nothing_missing(index):
    assert missing_slots(cards_of(index, FOUR), BAND_WIDTH, H) == []
    assert missing_slots(cards_of(index, THREE), BAND_WIDTH, H) == []


def test_one_of_three_cards_missing(index):
    slots = missing_slots(cards_of(index, THREE[:2]), BAND_WIDTH, H)
    assert len(slots) == 1 and screen_x(slots[0]) == pytest.approx(0.686, abs=0.01)
    slots = missing_slots(cards_of(index, [THREE[0], THREE[2]]), BAND_WIDTH, H)
    assert len(slots) == 1 and screen_x(slots[0]) == pytest.approx(0.5, abs=0.01)


def test_two_texts_that_are_not_on_card_positions_are_not_cards(index):
    # 两行挤在左边、间距又不像一排卡
    assert cards_of(index, [("坦克引擎", 0.10, 4), ("弹球", 0.17, 2)]) == []


def test_layout_that_does_not_fit_is_not_guessed(index):
    # 三张左右错开的标题，但不是左右对称的（没见过的版面）：照样算卡，只是不猜漏了哪张
    cards = cards_of(index, [("坦克引擎", 0.10, 4), ("弹球", 0.17, 2), ("超凡邪恶", 0.24, 4)])
    assert names(cards) == ["坦克引擎", "弹球", "超凡邪恶"]
    assert missing_slots(cards, BAND_WIDTH, H) == []


def test_missing_card_is_read_from_its_own_crop(index):
    cards = cards_of(index, FOUR[:3])
    slot = missing_slots(cards, BAND_WIDTH, H)[0]
    x0, y0, x1, y1 = slot_crop(slot, round(BAND_WIDTH), round(BAND_HEIGHT))
    assert x0 < slot.cx < x1 and y0 == 0 and y1 == round(BAND_HEIGHT)
    lines = [
        line("弹球", 0.62, 0.397, w=0.023),             # 隔壁那张卡露出来的一点，已经认出过
        line("升级：贪欲九头蛇", 0.754, 0.397, w=0.092),
        line("伤害", 0.79, 0.45, h=0.015),               # 不在标题那一排
    ]
    card = recover_card(lines, index, cards, slot, BAND_HEIGHT)
    assert card is not None and card.match.augment.name == "升级：贪欲九头蛇"


def test_text_away_from_the_missing_card_is_not_used(index):
    cards = cards_of(index, FOUR[:3])
    slot = Slot(cx=W * 0.8 - W * TITLE_BAND[0], spacing=W * 0.2)
    far = [line("不祥契约", 0.66, 0.397, w=0.046)]        # 离这张卡的中心太远
    assert recover_card(far, index, cards, slot, BAND_HEIGHT) is None


# ---- Hao 的真实截图（2026-12-04，英文客户端 1920×1080）里 RapidOCR 读到的文字和位置 ----------
# 卡片标题是底端对齐的：折成两行的标题第一行比只有一行的标题高 27 像素，超过了同排容差。
# 以前按第一行的高度判断同一排，三张里总有一张被丢掉（少数的那种）。


def test_real_screenshot_two_wrapped_titles_and_one_single(english):
    lines = [
        OcrLine("Upgrade Sword of", 353, 51, 173, 23),
        OcrLine("Empowered By The", 714, 52, 185, 20),
        OcrLine("Blossoming Dawn", 352, 77, 171, 24),
        OcrLine("Faithful", 768, 78, 76, 21),
        OcrLine("Infinite Recursion", 1090, 78, 167, 21),   # 以前被丢掉的那张
        OcrLine("Utility", 417, 105, 42, 21),
        OcrLine("General", 783, 107, 49, 18),
        OcrLine("Utility", 1153, 105, 43, 21),
    ]
    cards = detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)
    assert ids(cards) == [1379, 2004, 1388]
    assert missing_slots(cards, BAND_WIDTH, H) == []


def test_real_screenshot_one_wrapped_title_and_two_single(english):
    lines = [
        OcrLine("Empowered By The", 714, 52, 185, 20),     # 以前被丢掉的那张
        OcrLine("Protein Shake", 369, 75, 137, 26),
        OcrLine("Faithful", 769, 78, 75, 22),
        OcrLine("Riteof Ascension", 1091, 76, 165, 24),
        OcrLine("Utility", 384, 103, 45, 22),
        OcrLine("Resilience", 429, 104, 63, 21),
        OcrLine("General", 783, 107, 49, 18),
        OcrLine("Damage", 1125, 107, 53, 18),
        OcrLine("Utility", 1183, 107, 40, 18),
    ]
    cards = detect_cards(lines, english, BAND_WIDTH, BAND_HEIGHT)
    assert ids(cards) == [1324, 2004, 2099]
    assert missing_slots(cards, BAND_WIDTH, H) == []


# ---- Hao 的诊断截图（2026-12-28）：右边是本程序自己的小窗，里面一列装备名像海克斯名 -------------
# 文字和位置是 RapidOCR 从那张截图里读到的。装备“风暴狂涌”像海克斯“升级：风暴狂涌”，
# “海克斯科技枪刃”像“海克斯科技龙魂”。平时识别前会把小窗涂黑，这里测没涂到时也不会认错。

REAL_TITLES = [
    OcrLine("Prom Queen", 378, 77, 119, 23),
    OcrLine("Titan's Resolve", 734, 78, 145, 21),
    OcrLine("Totentanz", 1125, 79, 99, 20),
]
SMALL_WINDOW = [
    OcrLine("风暴狂涌", 1528, 42, 49, 14),
    OcrLine("海克斯科技枪刃", 1527, 58, 85, 14),
    OcrLine("中娅沙漏", 1527, 74, 50, 14),
    OcrLine("纳什之牙", 1523, 90, 53, 15),
    OcrLine("虚空之杖", 1526, 103, 51, 17),
]


@pytest.fixture(scope="module")
def look_alikes():
    """诊断截图里牵涉到的几个海克斯（测试数据里只有一部分海克斯）。"""
    names = [("舞会女王", "Prom Queen"), ("泰坦的坚决", "Titan's Resolve"), ("死之舞", "Totentanz"),
             ("升级：风暴狂涌", "Upgrade Stormsurge"), ("海克斯科技龙魂", "Hextech Soul"),
             ("坦克引擎", "Tank Engine")]
    catalog = [AugmentInfo(id=i, name=zh, rarity="gold", slug=str(i), icon="") for i, (zh, _) in enumerate(names, 1)]
    return AugmentIndex(catalog, [(en, info) for (_, en), info in zip(names, catalog)])


def test_items_in_our_small_window_look_like_augments(look_alikes):
    # 先确认前提：这两件装备的名字确实会对上海克斯
    assert [m.augment.name if (m := look_alikes.match(l.text)) else None for l in SMALL_WINDOW] == [
        "升级：风暴狂涌", "海克斯科技龙魂", None, None, None]


def test_small_window_alone_is_not_a_selection_screen(look_alikes):
    # 选择界面没开：以前这两行会被当成两张卡，评级一直挂在右边
    assert detect_cards(SMALL_WINDOW, look_alikes, BAND_WIDTH, BAND_HEIGHT) == []


def test_small_window_does_not_add_a_fourth_card(look_alikes):
    cards = detect_cards(SMALL_WINDOW + REAL_TITLES, look_alikes, BAND_WIDTH, BAND_HEIGHT)
    assert names(cards) == ["舞会女王", "泰坦的坚决", "死之舞"]
    assert missing_slots(cards, BAND_WIDTH, H) == []


@pytest.mark.parametrize("dropped", range(3))
def test_small_window_does_not_replace_a_card_being_rerolled(look_alikes, dropped):
    # 正在刷新的那张暂时没有标题：剩两张真的卡，加小窗里的两行（以前会认成三张，第三张在小窗上）
    titles = [t for i, t in enumerate(REAL_TITLES) if i != dropped]
    cards = detect_cards(SMALL_WINDOW + titles, look_alikes, BAND_WIDTH, BAND_HEIGHT)
    assert [c.line for c in cards] == titles
    assert [round(s.cx / 100) for s in missing_slots(cards, BAND_WIDTH, H)] == [[4, 8, 12][dropped]]


@pytest.mark.parametrize("dropped", [None, 0, 1, 2, 3])
def test_fourth_card_is_kept_next_to_the_small_window(index, dropped):
    # “音乐大师”场地真的有第四张卡；少认出一张时照样能推算出来
    names_4 = ["坦克引擎", "弹球", "黎明使者的坚决", "升级：贪欲九头蛇"]
    titles = [line(text, x, 0.397, w=chars * 0.0115) for text, x, chars in FOUR]
    titles = [t for i, t in enumerate(titles) if i != dropped]
    noise = [line("超凡邪惡", 0.9, 0.38, w=0.03, h=0.013), line("大力", 0.9, 0.395, w=0.03, h=0.013),
             line("弹跳蜜蜂", 0.9, 0.41, w=0.03, h=0.013)]
    cards = detect_cards(noise + titles, index, BAND_WIDTH, BAND_HEIGHT)
    assert names(cards) == [n for i, n in enumerate(names_4) if i != dropped]
    assert [round(screen_x(s), 1) for s in missing_slots(cards, BAND_WIDTH, H)] == (
        [] if dropped is None else [round(0.2 + 0.2 * dropped, 1)])
