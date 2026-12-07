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


def test_shortcut_gives_the_same_answer_as_comparing_every_name():
    """先用便宜的上限筛掉不可能的名称，结果要和挨个算相似度完全一样（中文和英文名称都试）。"""
    import random
    from difflib import SequenceMatcher

    from aram_helper.data import augment_index as ai

    catalog = {int(k): AugmentInfo(id=int(k), name=v["name"], rarity=v["rarity"], slug=v["slug"], icon=v["icon"])
               for k, v in load("augments").items()}
    english = [(v["name"], catalog[int(k)]) for k, v in load("augments_en-US").items() if int(k) in catalog]
    index = AugmentIndex(catalog.values(), english)

    def brute_force(text, min_score):
        key = normalize_name(text)
        if not key:
            return None
        if key in index._by_norm:
            return index._resolve(key, text, 1.0)
        if ai.is_latin(key):
            if len(key) <= ai.LATIN_EXACT_ONLY_MAX_LEN:
                return None
            pool, min_score = index._latin, max(min_score, ai.LATIN_MIN_SCORE)
        else:
            if len(key) <= ai.EXACT_ONLY_MAX_LEN:
                return None
            pool = index._other
        best = None
        for norm in pool:
            score = SequenceMatcher(None, key, norm, autojunk=False).ratio()
            tie = -abs(len(norm) - len(key))
            if best is None or (score, tie) > (best[0], best[1]):
                best = (score, tie, norm)
        if best is None or best[0] < min_score:
            return None
        return index._resolve(best[2], text, round(best[0], 3))

    rng = random.Random(5)
    names = [name for name, _ in english] + [info.name for info in catalog.values()]
    alphabet = "".join(dict.fromkeys("".join(names))) + " !："
    queries = []
    for _ in range(600):
        text = list(rng.choice(names))
        for _ in range(rng.randint(0, 3)):   # OCR 常见的错：漏字、多字、错字
            i = rng.randrange(len(text) + 1)
            op = rng.random()
            if op < 0.3 and len(text) > 1:
                text.pop(min(i, len(text) - 1))
            elif op < 0.6:
                text.insert(i, rng.choice(alphabet))
            else:
                text[min(i, len(text) - 1)] = rng.choice(alphabet)
        queries.append("".join(text))
    queries += ["Killing Spree", "PlayerOne", "12345", "金币 +25", "第一滴血", "Reroll", "Bouncing Bee"]
    for text in queries:
        for min_score in (0.6, 0.75):
            expected, got = brute_force(text, min_score), index._match(text, min_score)
            assert (expected is None) == (got is None), text
            if expected is not None:
                assert (got.augment.id, got.score, got.candidates) == (
                    expected.augment.id, expected.score, expected.candidates), text
