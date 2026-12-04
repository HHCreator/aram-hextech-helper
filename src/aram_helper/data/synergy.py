"""海克斯联动：一张海克斯卡和装备、和别的海克斯放在一起时，比各自单独时多赢多少。

数据都来自 ARAMKit（和网站上海克斯详情页的“装备搭配”“海克斯组合”是同一份）：

- stats/{all|high}/augment-details/{海克斯 id}.json
    items.all      拿了这个海克斯、又出了某件装备的对局：胜率 winRate、这件装备本身的胜率 itemWinRate（一百多件）
    combinations   和这个海克斯一起出现的前 10 个海克斯组合：两个都拿时的胜率 winRate
- stats/{all|high}/champion-details/{英雄 id}.json
    augmentCombinations  这个英雄的前 10 个海克斯组合
    items.filtered.all   这个英雄常出的装备（用来挑“可以去出”的装备，免得给 AD 英雄推荐法强装）
- stats/{all|high}/augment-rankings.json 每个海克斯本身的胜率，和能在第几次选择里出现（availableStages）

联动值 = 两样一起时的胜率 − 只有第一样时的胜率 − 只有第二样时的胜率 + 平均胜率，
意思是“一起拿比各自单独拿多出来的胜率”。
ARAMKit 网站上的“胜率提升”是“一起时的胜率 − 装备胜率”，里面混着海克斯本身的强弱：
本身就强的海克斯（比如胜率 54%）和几乎每件装备都“提升” 3~4%，看不出到底配不配，所以这里再减掉海克斯自己比平均高出的部分。
全英雄数据的平均胜率是 50%（每局一边赢一边输）；英雄自己的数据用这个英雄的平均胜率。

样本太少的组合波动很大，不算；只显示联动值够大的（门槛见下面的常量）。
"""

from __future__ import annotations

from typing import Any, Collection, Mapping

from aram_helper.data.models import AugmentInfo, CardSynergy, ItemInfo, Synergy

# 所有玩家的平均胜率
AVERAGE_WIN_RATE = 0.5
# 一起出现的对局少于这么多就不算（1000 局时胜率的误差大约 ±3%）
MIN_SYNERGY_SAMPLE = 1000
# 身上已有的装备、已选的海克斯：联动值至少这么高才显示为“已有联动”
ACTIVE_MIN = 0.01
# 联动值低于这个（互相拖后腿）也显示出来，用红色
CONFLICT_MAX = -0.02
# 推荐“可以去配”的装备和海克斯：联动值至少这么高
POTENTIAL_MIN = 0.02
# 每一类最多给几个
MAX_POTENTIAL = 3
# 这个英雄的出装里选取率至少这么高，才算“这个英雄会出的装备”
CHAMPION_ITEM_PICK_RATE = 0.01
# 一局里最后一次选海克斯是第几次（之后就没有“可以去配”的海克斯了）
LAST_STAGE = 4


def _num(row: Mapping[str, Any], key: str) -> float | None:
    value = row.get(key)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _rows(value: Any) -> list[Mapping[str, Any]]:
    return [r for r in value if isinstance(r, Mapping)] if isinstance(value, list) else []


def _by_value(synergies: list[Synergy]) -> tuple[Synergy, ...]:
    """配合得好的在前（联动值从高到低），拖后腿的在后（最严重的在前）。"""
    return tuple(sorted(synergies, key=lambda s: (s.value < 0, -abs(s.value))))


def champion_item_pool(champion_detail: Mapping[str, Any] | None) -> frozenset[int]:
    """这个英雄常出的装备 id（选取率够高的）。没有数据时返回空集合，表示不按英雄筛选。"""
    if not champion_detail:
        return frozenset()
    items = champion_detail.get("items") or {}
    rows = _rows(((items.get("filtered") or {}) if isinstance(items, Mapping) else {}).get("all"))
    return frozenset(
        int(r["id"]) for r in rows
        if isinstance(r.get("id"), int) and (_num(r, "pickRate") or 0) >= CHAMPION_ITEM_PICK_RATE
    )


def _active(synergy: Synergy) -> bool:
    return synergy.value >= ACTIVE_MIN or synergy.value <= CONFLICT_MAX


def item_synergies(
    detail: Mapping[str, Any] | None,
    augment_win_rate: float | None,
    items: Mapping[int, ItemInfo],
) -> dict[int, Synergy]:
    """一个海克斯和每件装备的联动（只算样本够多的）。"""
    if not detail or augment_win_rate is None:
        return {}
    shift = augment_win_rate - AVERAGE_WIN_RATE   # 海克斯本身比平均强多少
    result: dict[int, Synergy] = {}
    for row in _rows((detail.get("items") or {}).get("all")):
        item_id, win_rate, item_win_rate = row.get("id"), _num(row, "winRate"), _num(row, "itemWinRate")
        samples = row.get("sampleCount")
        if not isinstance(item_id, int) or win_rate is None or item_win_rate is None:
            continue
        if not isinstance(samples, int) or samples < MIN_SYNERGY_SAMPLE:
            continue
        info = items.get(item_id)
        name = info.name if info else str(item_id)
        result[item_id] = Synergy("item", item_id, name, win_rate - item_win_rate - shift, win_rate, samples)
    return result


def augment_synergies(
    augment_id: int,
    combination_lists: list[Any],
    augment_win_rate: float | None,
    global_rates: Mapping[int, Mapping[str, Any]],
    augments: Mapping[int, AugmentInfo],
    *,
    champion_combinations: Any = None,
    champion_rates: Mapping[int, float | None] | None = None,
    champion_win_rate: float | None = None,
) -> dict[int, Synergy]:
    """一个海克斯和别的海克斯的联动。同一对在英雄自己的数据里也有、而且样本够时，用英雄的。"""
    result: dict[int, Synergy] = {}

    def pairs(rows: Any):
        for row in _rows(rows):
            ids = row.get("augmentIds")
            if not isinstance(ids, list) or len(ids) != 2 or augment_id not in ids:
                continue
            partner = ids[1] if ids[0] == augment_id else ids[0]
            win_rate, samples = _num(row, "winRate"), row.get("sampleCount")
            if not isinstance(partner, int) or partner == augment_id or win_rate is None:
                continue
            if not isinstance(samples, int) or samples < MIN_SYNERGY_SAMPLE:
                continue
            yield partner, win_rate, samples

    def name(partner: int) -> str:
        info = augments.get(partner)
        return info.name if info else str(partner)

    if augment_win_rate is not None:
        for rows in combination_lists:
            for partner, win_rate, samples in pairs(rows):
                partner_rate = _num(global_rates.get(partner) or {}, "winRate")
                if partner_rate is None:
                    continue
                value = win_rate - augment_win_rate - partner_rate + AVERAGE_WIN_RATE
                result[partner] = Synergy("augment", partner, name(partner), value, win_rate, samples)

    rates = champion_rates or {}
    own_rate = rates.get(augment_id)
    if champion_combinations and champion_win_rate is not None and own_rate is not None:
        for partner, win_rate, samples in pairs(champion_combinations):
            partner_rate = rates.get(partner)
            if partner_rate is None:
                continue
            value = win_rate - own_rate - partner_rate + champion_win_rate
            result[partner] = Synergy("augment", partner, name(partner), value, win_rate, samples, "champion")
    return result


def available_later(partner: int, stage: int | None, global_rates: Mapping[int, Mapping[str, Any]]) -> bool:
    """这个海克斯在这次之后的选择里还能出现吗（不知道是第几次时当作能）。"""
    if stage is None or stage <= 0:
        return True
    if stage >= LAST_STAGE:
        return False
    stages = (global_rates.get(partner) or {}).get("availableStages")
    if not isinstance(stages, list) or not stages:
        return True
    return any(isinstance(s, int) and s > stage for s in stages)


def card_synergy(
    augment_id: int,
    *,
    detail: Mapping[str, Any] | None,
    chosen_details: Mapping[int, Mapping[str, Any] | None],
    global_rates: Mapping[int, Mapping[str, Any]],
    items: Mapping[int, ItemInfo],
    augments: Mapping[int, AugmentInfo],
    champion_detail: Mapping[str, Any] | None = None,
    champion_rates: Mapping[int, float | None] | None = None,
    champion_win_rate: float | None = None,
    owned_items: Collection[int] = (),
    chosen: Collection[int] = (),
    stage: int | None = None,
) -> CardSynergy:
    """海克斯选择界面上一张卡的联动。

    owned_items：身上现在的装备；chosen：这局已经选了的海克斯；stage：这是第几次选择（1~4）。
    chosen_details：已选海克斯的 augment-details（它们的“组合”列表里也可能有这张卡）。
    """
    owned = set(owned_items)
    picked = set(chosen) - {augment_id}
    augment = (detail or {}).get("augment") or {}
    win_rate = _num(augment, "winRate") if isinstance(augment, Mapping) else None
    if win_rate is None:
        win_rate = _num(global_rates.get(augment_id) or {}, "winRate")

    by_item = item_synergies(detail, win_rate, items)
    lists = [(detail or {}).get("combinations")]
    lists += [(chosen_details.get(a) or {}).get("combinations") for a in sorted(picked)]
    by_augment = augment_synergies(
        augment_id, lists, win_rate, global_rates, augments,
        champion_combinations=(champion_detail or {}).get("augmentCombinations"),
        champion_rates=champion_rates, champion_win_rate=champion_win_rate,
    )

    active = [s for i, s in by_item.items() if i in owned and _active(s)]
    active += [s for a, s in by_augment.items() if a in picked and _active(s)]

    pool = champion_item_pool(champion_detail)
    has_boots = any(items.get(i, ItemInfo(i, "")).boots for i in owned)
    more_items = [
        s for i, s in by_item.items()
        if i not in owned and s.value >= POTENTIAL_MIN
        and (not pool or i in pool)
        and not (has_boots and items.get(i, ItemInfo(i, "")).boots)
    ]
    more_augments = [
        s for a, s in by_augment.items()
        if a not in picked and s.value >= POTENTIAL_MIN and available_later(a, stage, global_rates)
    ]
    return CardSynergy(
        augment_id,
        active=_by_value(active),
        items=_by_value(more_items)[:MAX_POTENTIAL],
        augments=_by_value(more_augments)[:MAX_POTENTIAL],
    )
