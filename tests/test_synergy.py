"""海克斯联动：联动值的算法、“已有 / 可以去配”的划分，以及从 ARAMKit 取数据。"""

from __future__ import annotations

import threading
import time

import httpx
import pytest

from aram_helper.data import AramKitError
from aram_helper.data.models import AugmentInfo, ItemInfo
from aram_helper.data.synergy import (
    AVERAGE_WIN_RATE,
    MIN_SYNERGY_SAMPLE,
    available_later,
    card_synergy,
    champion_item_pool,
)

YASUO = 157
BEES, WIND, THRILL, ASTRAL = 3048, 1095, 1322, 1013   # 弹跳蜜蜂、风语者的祝福、罪恶快感、星界躯体（没有详情）
ARCANE_PUNCH = 1058                                     # 秘术冲拳
RITE, BOTRK, BERSERKER = 123430, 3153, 3006             # 毁坏仪式、破败王者之刃、狂战士胫甲


def names(synergies):
    return [s.name for s in synergies]


# ---- 用 ARAMKit 的真实数据片段 ---------------------------------------------------


def test_bees_with_yasuo_items_and_chosen_augment(fake):
    [bees] = fake.client().synergies(YASUO, [BEES], owned_items=[RITE, BOTRK, BERSERKER], chosen=[ARCANE_PUNCH], stage=2)
    # 已有：毁坏仪式和弹跳蜜蜂一起 70.5%，毁坏仪式本身 58.76%，弹跳蜜蜂本身比平均高 3.75%
    rite, punch = bees.active
    assert (rite.kind, rite.name) == ("item", "毁坏仪式")
    assert rite.value == pytest.approx(0.705 - 0.5876 - (0.5375 - AVERAGE_WIN_RATE))
    # 秘术冲拳：亚索自己的组合数据（77.0%），减掉亚索拿两张卡各自的胜率，加回亚索的平均胜率
    assert (punch.kind, punch.name, punch.scope) == ("augment", "秘术冲拳", "champion")
    assert punch.value == pytest.approx(0.77 - 0.7007 - 0.6462 + 0.5885)
    # 破败、狂战士胫甲和它联动不明显（-0.8%、+0.8%），不显示
    assert "破败王者之刃" not in names(bees.active) and "狂战士胫甲" not in names(bees.active)
    # 可以去出的装备：只推荐亚索常出的（贪欲九头蛇、三相之力联动高，但亚索很少出），已经有鞋子了不推荐鞋
    assert names(bees.items) == ["幻影之舞", "死亡之舞", "育恩塔尔荒野箭"]
    # 之后可以配的海克斯：按联动值从高到低，最多 3 个
    assert names(bees.augments) == ["强力护盾", "旋转至胜", "自适应防护"]
    assert bees.augments[0].value == pytest.approx(0.6472 - 0.5375 - 0.495 + AVERAGE_WIN_RATE)


def test_support_augment_conflicts_with_ad_items(fake):
    # 风语者的祝福是辅助海克斯：和亚索的 AD 装备一起反而输得更多，显示成冲突（负数），没有推荐的装备
    [wind] = fake.client().synergies(YASUO, [WIND], owned_items=[RITE, BOTRK])
    assert names(wind.active) == ["破败王者之刃", "毁坏仪式"]   # 拖后腿最严重的在前
    assert all(s.value < 0 for s in wind.active)
    assert wind.items == ()
    assert names(wind.augments)[0] == "活力焕发"


def test_order_kept_and_missing_detail_is_empty(fake):
    result = fake.client().synergies(YASUO, [THRILL, ASTRAL, BEES])
    assert [r.augment_id for r in result] == [THRILL, ASTRAL, BEES]
    assert result[1].empty          # 星界躯体：ARAMKit 没有它的详情
    assert not result[2].empty


def test_last_stage_has_no_augment_suggestions(fake):
    [bees] = fake.client().synergies(YASUO, [BEES], stage=4)
    assert bees.augments == ()
    assert bees.items   # 装备还是可以出


def test_details_downloaded_once_and_missing_remembered(fake):
    client = fake.client()
    for _ in range(3):
        client.synergies(YASUO, [BEES, ASTRAL], chosen=[ARCANE_PUNCH])
    details = [p for p in fake.requests if "augment-details" in p]
    # 弹跳蜜蜂、星界躯体（404）、秘术冲拳（404）各请求一次
    assert len(details) == 3 and len(set(details)) == 3


def test_missing_champion_detail_still_gives_item_synergy(fake):
    [bees] = fake.client().synergies(999, [BEES], owned_items=[RITE])
    assert names(bees.active) == ["毁坏仪式"]
    # 不知道这个英雄常出什么，就不按英雄筛选
    assert "贪欲九头蛇" in names(bees.items)


def test_network_error_is_reported(fake):
    client = fake.client()
    fake.offline = True
    with pytest.raises(AramKitError):
        client.synergies(YASUO, [BEES])


def test_cached_data_not_blocked_by_a_slow_download(fake):
    """后台下载联动数据很慢时，内存里已有的数据（悬浮层要用的）不用等它。"""
    client = fake.client()
    client.rate_augments(YASUO, [BEES])          # 英雄详情、海克斯名称都进了内存
    release = threading.Event()
    original = fake.handler

    def slow(request: httpx.Request) -> httpx.Response:
        if "augment-details" in request.url.path:
            release.wait(5)
        return original(request)

    client._http = httpx.Client(transport=httpx.MockTransport(slow))
    worker = threading.Thread(target=client.synergies, args=(YASUO, [BEES]))
    worker.start()
    time.sleep(0.2)
    started = time.monotonic()
    ratings = client.rate_augments(YASUO, [BEES])
    assert time.monotonic() - started < 1.0
    assert ratings[0].source == "champion"
    release.set()
    worker.join(5)


# ---- 只看算法 ---------------------------------------------------------------------

ITEMS = {1: ItemInfo(1, "甲"), 2: ItemInfo(2, "乙"), 3: ItemInfo(3, "鞋", boots=True), 4: ItemInfo(4, "丁")}
AUGS = {10: AugmentInfo(10, "十", "gold", "", ""), 20: AugmentInfo(20, "二十", "gold", "", ""),
        30: AugmentInfo(30, "三十", "gold", "", "")}


def item_row(item_id, win_rate, item_win_rate, samples=50_000):
    return {"id": item_id, "winRate": win_rate, "itemWinRate": item_win_rate, "sampleCount": samples}


def detail(win_rate=0.52, items=(), combos=()):
    return {"augment": {"id": 10, "winRate": win_rate}, "items": {"all": list(items)}, "combinations": list(combos)}


def test_strong_augment_alone_is_not_synergy():
    # 这个海克斯本身就比平均高 2%：和装备一起也只是高 2%，不算联动
    d = detail(0.52, [item_row(1, 0.57, 0.55)])
    card = card_synergy(10, detail=d, chosen_details={}, global_rates={}, items=ITEMS, augments=AUGS, owned_items=[1])
    assert card.active == ()


def test_small_samples_are_ignored():
    d = detail(0.50, [item_row(1, 0.60, 0.50, samples=MIN_SYNERGY_SAMPLE - 1), item_row(2, 0.60, 0.50)])
    card = card_synergy(10, detail=d, chosen_details={}, global_rates={}, items=ITEMS, augments=AUGS)
    assert names(card.items) == ["乙"]


def test_no_second_pair_of_boots():
    d = detail(0.50, [item_row(3, 0.60, 0.50), item_row(4, 0.58, 0.50)])
    card = card_synergy(10, detail=d, chosen_details={}, global_rates={}, items=ITEMS, augments=AUGS)
    assert names(card.items) == ["鞋", "丁"]
    owned_boots = {**ITEMS, 5: ItemInfo(5, "另一双鞋", boots=True)}
    card = card_synergy(10, detail=d, chosen_details={}, global_rates={}, items=owned_boots, augments=AUGS,
                        owned_items=[5])
    assert names(card.items) == ["丁"]


def test_combination_found_in_chosen_augments_list():
    # 这张卡自己的组合列表里没有，已选海克斯（20）的列表里有
    rates = {10: {"winRate": 0.50}, 20: {"winRate": 0.50}}
    chosen_details = {20: {"combinations": [{"augmentIds": [20, 10], "winRate": 0.55, "sampleCount": 9000}]}}
    card = card_synergy(10, detail=detail(0.50), chosen_details=chosen_details, global_rates=rates,
                        items=ITEMS, augments=AUGS, chosen=[20])
    assert [(s.name, round(s.value, 4)) for s in card.active] == [("二十", 0.05)]
    assert card.augments == ()   # 已经选了的不再推荐


def test_partner_not_available_later_is_not_suggested():
    rates = {10: {"winRate": 0.50}, 20: {"winRate": 0.50, "availableStages": [1, 2]},
             30: {"winRate": 0.50, "availableStages": [1, 2, 3]}}
    combos = [{"augmentIds": [10, 20], "winRate": 0.56, "sampleCount": 9000},
              {"augmentIds": [30, 10], "winRate": 0.55, "sampleCount": 9000}]
    card = card_synergy(10, detail=detail(0.50, combos=combos), chosen_details={}, global_rates=rates,
                        items=ITEMS, augments=AUGS, stage=2)
    assert names(card.augments) == ["三十"]


def test_available_later():
    rates = {1: {"availableStages": [1, 2]}, 2: {}}
    assert available_later(1, None, rates) and available_later(1, 1, rates)
    assert not available_later(1, 2, rates)
    assert available_later(2, 3, rates)
    assert not available_later(2, 4, rates)


def test_champion_item_pool_uses_pick_rate():
    d = {"items": {"filtered": {"all": [{"id": 1, "pickRate": 0.2}, {"id": 2, "pickRate": 0.001}]}}}
    assert champion_item_pool(d) == {1}
    assert champion_item_pool(None) == frozenset()


def test_bad_rows_are_skipped():
    d = {"augment": {"winRate": "?"}, "items": {"all": [None, {"id": "x"}, item_row(1, None, 0.5)]},
         "combinations": [{"augmentIds": [10]}, {"augmentIds": "10,20"}]}
    card = card_synergy(10, detail=d, chosen_details={20: None}, global_rates={10: {"winRate": 0.5}},
                        items=ITEMS, augments=AUGS, chosen=[20], owned_items=[1])
    assert card.empty



def test_cli_rate_lists_synergy(fake, monkeypatch, capsys):
    import aram_helper.__main__ as cli

    monkeypatch.setattr(cli, "AramKitClient", lambda **kwargs: fake.client())
    code = cli.main(["rate", "亚索", "弹跳蜜蜂", "风语者的祝福", "--items", "毁坏仪式，3006", "--chosen", "秘术冲拳",
                     "--stage", "2"])
    out = capsys.readouterr().out
    assert code == 0
    assert "已有：毁坏仪式 +8.0%、秘术冲拳 +1.2%（英雄数据）" in out
    assert "可配海克斯：强力护盾 +11.5%" in out
    assert "已有：毁坏仪式 -3.9%" in out
