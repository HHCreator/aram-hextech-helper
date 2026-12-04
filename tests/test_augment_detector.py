"""用真实截图里测得的版面（标题在画面高度 39% 左右）构造 OCR 结果来测试。"""

from __future__ import annotations

import pytest

from aram_helper.data import AugmentIndex
from aram_helper.data.models import AugmentInfo
from aram_helper.vision.augment_detector import TITLE_BAND, detect_cards
from aram_helper.vision.ocr import OcrLine

from conftest import load

W, H = 1920, 1080
BAND_LEFT = W * TITLE_BAND[0]
BAND_TOP = H * TITLE_BAND[1]
BAND_HEIGHT = H * (TITLE_BAND[3] - TITLE_BAND[1])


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
    assert names(detect_cards(lines, index, BAND_HEIGHT)) == ["弹跳蜜蜂", "超凡邪恶", "神射法师"]


def test_four_cards_with_ocr_errors(index):
    lines = [
        line("坦克引擎", 0.176, 0.398),
        line("弹球", 0.387, 0.396),
        line("明使者的坚决", 0.561, 0.398),   # 漏了第一个字
        line("升级:贪欲九头蛇", 0.754, 0.398),  # 半角冒号
    ]
    assert names(detect_cards(lines, index, BAND_HEIGHT)) == ["坦克引擎", "弹球", "黎明使者的坚决", "升级：贪欲九头蛇"]


def test_two_readable_cards_are_enough(index):
    lines = [line("升级：收集者", 0.464, 0.396), line("升级：死亡之舞", 0.659, 0.396)]
    assert len(detect_cards(lines, index, BAND_HEIGHT)) == 2


def test_single_card_is_not_a_selection_screen(index):
    assert detect_cards([line("不祥契约", 0.3, 0.39)], index, BAND_HEIGHT) == []


def test_text_on_another_row_is_ignored(index):
    lines = [
        line("坦克引擎", 0.2, 0.39),
        line("弹球", 0.4, 0.39),
        line("大力", 0.6, 0.45),   # 不在标题那一排
    ]
    assert names(detect_cards(lines, index, BAND_HEIGHT)) == ["坦克引擎", "弹球"]


def test_same_augment_read_twice_kept_once(index):
    lines = [line("坦克引擎", 0.2, 0.39), line("坦克引警", 0.2, 0.392), line("弹球", 0.4, 0.39)]
    assert names(detect_cards(lines, index, BAND_HEIGHT)) == ["坦克引擎", "弹球"]


def test_nothing_on_screen(index):
    assert detect_cards([line("在离开基地", 0.85, 0.42)], index, BAND_HEIGHT) == []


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
    assert ids(detect_cards(lines, english, BAND_HEIGHT)) == [3048, 1390, 1129]


def test_title_wrapped_onto_two_lines(english):
    lines = [
        line("Courage of the", 0.30, 0.385, w=0.08),
        line("Colossus", 0.305, 0.407, w=0.05),
        line("Stats on Stats on", 0.48, 0.385, w=0.09),
        line("Stats!", 0.495, 0.407, w=0.03),
        line("Goliath", 0.66, 0.385, w=0.05),
    ]
    cards = detect_cards(lines, english, BAND_HEIGHT)
    assert ids(cards) == [1018, 1402, 1041]
    # 两行拼起来的卡，位置是两行合起来的范围
    assert cards[0].line.h > line("x", 0, 0).h


def test_description_below_title_is_not_joined_into_it(english):
    lines = [
        line("Goliath", 0.30, 0.385, w=0.05),
        line("Gain 35% size and", 0.30, 0.407, w=0.09, h=0.015),
        line("Firebrand", 0.48, 0.385, w=0.05),
    ]
    assert ids(detect_cards(lines, english, BAND_HEIGHT)) == [1041, 1036]


def test_second_half_of_wrapped_title_is_not_its_own_card(english):
    # 「Stats!」本身也是一个海克斯，但这里它是「Stats on Stats on」折下来的后半截
    lines = [
        line("Stats on Stats on", 0.30, 0.385, w=0.09),
        line("Stats!", 0.315, 0.407, w=0.03),
        line("Goliath", 0.48, 0.385, w=0.05),
        line("Stats!", 0.66, 0.385, w=0.03),
    ]
    assert ids(detect_cards(lines, english, BAND_HEIGHT)) == [1402, 1041, 1404]
