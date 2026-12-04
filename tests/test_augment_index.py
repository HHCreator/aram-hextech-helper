from __future__ import annotations

import pytest

from aram_helper.data import AugmentIndex, normalize_name
from aram_helper.data.models import AugmentInfo

from conftest import load


@pytest.fixture(scope="module")
def index() -> AugmentIndex:
    raw = load("augments")
    return AugmentIndex(
        AugmentInfo(id=int(k), name=v["name"], rarity=v["rarity"], slug=v["slug"], icon=v["icon"])
        for k, v in raw.items()
    )


def test_normalize_drops_punctuation_and_width():
    assert normalize_name(" 升级：献祭 ") == "升级献祭"
    assert normalize_name("回力ＯＫ镖") == "回力ok镖"
    assert normalize_name("鼓声暴起 低音轰鸣") == "鼓声暴起低音轰鸣"


def test_index_keeps_every_augment(index):
    assert len(index) == 240


def test_names_differing_only_by_punctuation(index):
    # 16.23 里「罪恶快感」(1322) 和「罪恶快感！」(3004) 是两张不同的卡
    plain = index.match("罪恶快感")
    bang = index.match("罪恶快感！")
    assert plain.augment.id == 1322 and bang.augment.id == 3004
    assert plain.ambiguous and bang.ambiguous
    assert {c.id for c in plain.candidates} == {1322, 3004}
    assert not index.match("泰坦的坚决").ambiguous


@pytest.mark.parametrize(
    "text, expected",
    [
        ("泰坦的坚决", "泰坦的坚决"),
        ("升级献祭", "升级：献祭"),          # OCR 漏掉冒号
        ("升级:献祭", "升级：献祭"),         # 半角冒号
        ("鼓声暴起低音轰鸣", "鼓声暴起 低音轰鸣"),
        ("泰坦的坚夬", "泰坦的坚决"),        # 一个错字
        ("属性叠属性！", "属性叠属性！"),     # 互相包含的名称要精确区分
        ("属性叠属性叠属性", "属性叠属性叠属性！"),
        ("属性", "属性！"),
        ("大力", "大力"),
    ],
)
def test_match(index, text, expected):
    m = index.match(text)
    assert m is not None
    assert m.augment.name == expected


def test_exact_match_scores_one(index):
    assert index.match("升级：献祭").score == 1.0


@pytest.mark.parametrize("text", ["伤害", "防御", "升级", "治疗", "物理伤害。", "法术强度。", "在离开基地", "0250-250%"])
def test_card_ui_words_do_not_match(index, text):
    # 海克斯卡片上的标签和描述文字（来自真实截图的 OCR 结果）
    assert index.match(text) is None


def test_ocr_dropped_first_char(index):
    assert index.match("明使者的坚决").augment.name == "黎明使者的坚决"


def test_garbage_does_not_match(index):
    assert index.match("确定") is None
    assert index.match("") is None
    assert index.match("！！！") is None


# ---- 英文 / 繁体游戏 -------------------------------------------------------


@pytest.fixture(scope="module")
def multi() -> AugmentIndex:
    raw = load("augments")
    catalog = {
        int(k): AugmentInfo(id=int(k), name=v["name"], rarity=v["rarity"], slug=v["slug"], icon=v["icon"])
        for k, v in raw.items()
    }
    extra = [
        (row["name"], catalog[int(k)])
        for name in ("augments_en-US", "augments_zh-TW")
        for k, row in load(name).items()
    ]
    return AugmentIndex(catalog.values(), extra)


def test_other_languages_map_to_the_same_augment(multi):
    assert len(multi) == 240  # 还是 240 个海克斯，只是名字多了
    assert multi.match("Titan's Resolve").augment.name == "泰坦的坚决"
    assert multi.match("泰坦的決意").augment.name == "泰坦的坚决"
    assert multi.match("泰坦的坚决").augment.name == "泰坦的坚决"


def test_english_ocr_noise(multi):
    m = multi.match("Courage of the Colosus")  # 漏了一个 s
    assert m.augment.id == 1018 and m.score < 1
    assert multi.match("CANT TOUCH THIS").augment.id == 1011  # 大小写、撇号不影响
    assert multi.match("Upgrade: Zhonyas").augment.id == 1318


def test_english_ui_words_are_not_augments(multi):
    for text in ("Reroll", "Prismatic", "Choose an Augment", "Gold", "Damage", "Doon", "Level 7"):
        assert multi.match(text) is None, text
    assert multi.match("DOOM").augment.id == 3173  # 短名字完全一致可以


def test_english_and_chinese_do_not_fuzzy_match_each_other(multi):
    # 中文 OCR 结果只和中文名比；英文只和英文名比
    assert multi.match("Get Excitd").augment.id == 1322
    assert multi.match("罪恶快感").augment.id in (1322, 3004)
