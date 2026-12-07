"""查询工具的各个命令：把 ARAMKit 的 JSON 整理成紧凑的表格（见 table.py）。

每个命令是 cmd_xxx(kit, args, report)：从 kit 取数据，往 report 里加说明行和表格。
"""

from __future__ import annotations

import argparse
import json
from typing import Any, Callable, Sequence

from aram_helper.data.aramkit import host_of
from aram_helper.data.augment_index import normalize_name
from aram_helper.data.models import ARCHETYPE_LABEL, RARITY_LABEL, BalanceModifier
from aram_helper.kit import catalog
from aram_helper.kit.names import Kit, NotFound
from aram_helper.kit.query import pick, shape
from aram_helper.kit.table import (
    BLUE,
    GAIN,
    ID,
    NAME,
    PR,
    RANK,
    RED,
    TIER,
    WR,
    Col,
    N,
    Report,
    count,
    number,
    pct,
    signed,
)

RARITY_SHORT = {"prismatic": "棱", "gold": "金", "silver": "银"}
RARITY_ALIASES = {
    "prismatic": "prismatic", "棱彩": "prismatic", "棱": "prismatic", "彩": "prismatic",
    "gold": "gold", "黄金": "gold", "金": "gold",
    "silver": "silver", "白银": "silver", "银": "silver",
}
STAGES = ("1", "2", "3", "4")


def split_list(text: str | None) -> list[str]:
    """逗号隔开的列表（中文逗号也行）。"""
    if not text:
        return []
    return [part.strip() for part in text.replace("，", ",").split(",") if part.strip()]


def _ranked(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    rows = [r for r in rows if isinstance(r, dict)]
    return sorted(rows, key=lambda r: r.get("rank") if isinstance(r.get("rank"), (int, float)) else 1e9)


def _sub(a: Any, b: Any) -> float | None:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return round(a - b, 4)
    return None


def _synergy(pair_wr: Any, *alone: Any) -> float | None:
    """联动值：两样一起时的胜率 − 各自单独的胜率 + 50%（和悬浮窗里的联动一样，data/synergy.py）。"""
    if not isinstance(pair_wr, (int, float)) or not all(isinstance(a, (int, float)) for a in alone):
        return None
    return round(pair_wr - sum(alone) + 0.5 * (len(alone) - 1), 4)


def tooltip_lines(tooltip: Any) -> list[str]:
    """把 ARAMKit 的 tooltip（blocks/spans）拼成几行文字。图标写成（图标名），比如 25–75(等级)适应之力。"""
    lines = []
    for block in (tooltip or {}).get("blocks") or []:
        spans = block.get("spans") or []
        plain = "".join(s.get("text", "") for s in spans if s.get("type") == "text")
        parts = []
        for span in spans:
            if span.get("type") == "text":
                parts.append(span.get("text", ""))
            elif span.get("type") == "icon":
                label = span.get("label") or ""
                if label and label not in plain:   # 装备属性前面的图标和后面的文字重复，不写
                    parts.append(f"({label})")
        line = "".join(parts).strip()
        if line:
            lines.append(("· " if block.get("role") == "listItem" else "") + line)
    return lines


def _short(lines: Sequence[str], limit: int = 160) -> str:
    joined = " / ".join(lines)
    return joined if len(joined) <= limit else joined[:limit] + "…"


def _sections(requested: str | None, known: dict[str, str], default: Sequence[str]) -> tuple[list[str], bool]:
    """-s 选的部分；没写就用默认的。返回（部分, 是不是自己选的）。"""
    if not requested:
        return list(default), False
    chosen = [s.strip() for s in requested.replace("，", ",").split(",") if s.strip()]
    unknown = [s for s in chosen if s not in known]
    if unknown:
        listing = "；".join(f"{k}={v}" for k, v in known.items())
        raise NotFound(f"没有这个部分：{', '.join(unknown)}。可以选：{listing}")
    return chosen, True


def _stages_text(stages: Any) -> str:
    return ",".join(str(s) for s in stages) if isinstance(stages, list) and stages else "-"


def _version_line(kit: Kit, report: Report) -> None:
    v = kit.client.version()
    scope = "高分段" if kit.dataset == "high" else "全分段"
    report.line(f"ARAMKit {v.version}（数据日期 {v.data_date}，{scope}）",
                version=v.version, data_date=v.data_date, dataset=kit.dataset)


# ---- 英雄 -----------------------------------------------------------------------

CHAMP_SECTIONS = {
    "info": "名称、tier、胜率、大乱斗调整",
    "aug": "这个英雄拿各海克斯的数据（--stage 选轮次，--only 只看几张）",
    "spells": "召唤师技能",
    "skills": "技能加点",
    "build": "出装：各流派的核心三件，以及最常见路线的出门装、鞋、后续装备",
    "items": "单件装备（--slot 只看第几件）",
    "combos": "海克斯两两组合",
    "stats": "场均数据和全英雄平均对比",
    "abilities": "技能说明、冷却、消耗（要下载 1.3 MB 的 champion-skills）",
}
CHAMP_DEFAULT = ("info", "aug", "spells", "skills", "build", "combos")

STAT_LABEL = {
    "kda": "KDA", "kills": "击杀", "deaths": "死亡", "assists": "助攻",
    "damageToChampions": "对英雄伤害", "physicalDamageToChampions": "物理伤害", "magicDamageToChampions": "魔法伤害",
    "trueDamageToChampions": "真实伤害", "damageDealtToTurrets": "对塔伤害", "damageTaken": "承受伤害",
    "damageSelfMitigated": "自身减免伤害", "healsOnTeammates": "治疗队友", "damageShieldedOnTeammates": "给队友护盾",
    "timeCcingOthers": "控制时长(秒)", "goldEarned": "金币", "cs": "补刀", "killParticipation": "参团率%",
    "damageShare": "伤害占比%", "gameDuration": "对局时长(秒)", "multikills": "多杀", "damageGoldEfficiency": "每金币伤害",
}
PERCENT_STATS = {"killParticipation", "damageShare"}

AUG_COLS = [RANK, TIER, WR, GAIN, PR, N, Col("stages", "轮次", numeric=False),
            Col("rarity", "品质", numeric=False), NAME, ID, BLUE, RED,
            Col("gtier", "全T", numeric=False), Col("grank", "全#"), Col("gwr", "全wr", pct)]
OPTION_COLS = [RANK, WR, GAIN, PR, N, NAME, ID]


def _balance_lines(champion_row: dict[str, Any]) -> list[str]:
    balance = champion_row.get("balance") or {}
    lines = []
    mods = []
    for m in balance.get("modifiers") or []:
        try:
            mods.append(BalanceModifier(str(m["key"]), str(m.get("unit", "percent")), float(m["value"])).text)
        except (KeyError, TypeError, ValueError):
            continue
    if mods:
        lines.append("大乱斗调整：" + "，".join(mods))
    for c in balance.get("abilityChanges") or []:
        if isinstance(c, dict):
            change = "；".join(str(x) for x in c.get("lines") or [] if x)
            lines.append(f"技能调整 {c.get('key', '')} {c.get('ability', '')}：{change}")
    return lines


def _build_tables(kit: Kit, report: Report, archetypes: Any, champion_wr: Any, profiles: int,
                  key_prefix: str, title_prefix: str, *, brief: bool = False) -> None:
    """出装：每个流派一张表（核心三件若干套 + 第一套最常见路线的出门装、鞋、后续装备）。

    brief（概览里）：只看排第一的流派，路线只列最常见的出门装、鞋和两件后续装备。
    """
    cols = [Col("kind", "类别", numeric=False), WR, GAIN, PR, N, NAME, Col("cover", "路线覆盖", pct)]
    limits = (("出门", "starters", 1 if brief else 2), ("鞋", "boots", 1 if brief else 2),
              ("后续", "laterItems", 2 if brief else 3))
    ranked = _ranked(archetypes)
    for arch in ranked[:1] if brief else ranked:
        rows = []
        ranked_profiles = _ranked(arch.get("profiles"))
        for p in ranked_profiles[:profiles]:
            rows.append({"kind": f"核心{p.get('rank', '')}", "wr": p.get("winRate"),
                         "gain": _sub(p.get("winRate"), champion_wr), "pr": p.get("pickRate"), "n": p.get("sampleCount"),
                         "name": kit.items_text(x.get("id") for x in p.get("itemSet") or []),
                         "cover": p.get("routeCoverageRate")})
        routes = _ranked(ranked_profiles[0].get("routes")) if ranked_profiles else []
        if routes:
            route = routes[0]
            for kind, rows_key, limit in limits:
                for r in _ranked(route.get(rows_key))[:limit]:
                    ids = [x.get("id") for x in r.get("items") or []] if rows_key == "starters" else [(r.get("item") or {}).get("id")]
                    rows.append({"kind": kind, "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), champion_wr),
                                 "pr": r.get("pickRate"), "n": r.get("sampleCount"), "name": kit.items_text(ids)})
        label = ARCHETYPE_LABEL.get(str(arch.get("key")), str(arch.get("key")))
        note = f"流派 wr {pct(arch.get('winRate'))} gain {signed(_sub(arch.get('winRate'), champion_wr))} " \
               f"pr {pct(arch.get('pickRate'))} n {count(arch.get('sampleCount'))}"
        if brief and len(ranked) > 1:
            note += f"；另有 {len(ranked) - 1} 个流派，-s build 看全部"
        report.table(f"{key_prefix}{arch.get('key')}", f"{title_prefix}{label}", cols, rows,
                     default=["kind", "wr", "gain", "pr", "n", "name"], top=None, note=note, truncate=False)


def cmd_champ(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    cid = kit.find_champion(args.name)
    detail = kit.stats(f"champion-details/{cid}.json")
    sections, explicit = _sections(args.section, CHAMP_SECTIONS, CHAMP_DEFAULT)
    champ = detail.get("champion") or {}
    st = champ.get("stats") or {}
    cwr = st.get("winRate")
    _version_line(kit, report)
    row = kit.resource("champions").get(str(cid)) or {}
    if "info" in sections:
        roles = kit.resource("roles")
        role_text = "/".join(str((roles.get(r) or {}).get("name") or r) for r in row.get("roles") or [])
        total = len(kit.resource("champions"))
        name, other = kit.champion_name(cid), kit.champion_name(cid, kit.other_locale, "")
        report.line(
            f"{name}{' ' + other if other else ''}（{kit.champion_epithet(cid)}）id {cid} {role_text}  T {champ.get('tier', '-')} "
            f"#{champ.get('rank', '-')}/{total}  wr {pct(cwr)} pr {pct(st.get('pickRate'))} n {count(st.get('sampleCount'))}"
            + (f"  蓝/红 wr {pct(st.get('blueWinRate'))}/{pct(st.get('redWinRate'))}" if st.get("blueWinRate") else ""),
            champion={"id": cid, "name": name, "other_name": other, "tier": champ.get("tier"), "rank": champ.get("rank"),
                      "wr": cwr, "pr": st.get("pickRate"), "n": st.get("sampleCount"), "roles": row.get("roles") or []},
        )
        balance = _balance_lines(row)
        for line in balance or ["大乱斗调整：无"]:
            report.line(line)
        report.data["balance"] = balance
    if "aug" in sections:
        augments = detail.get("augments") or {}
        all_rows = {r.get("id"): r for r in augments.get("all") or []}
        stage = str(args.stage) if args.stage else None
        source = (augments.get("stages") or {}).get(stage) if stage else augments.get("all")
        rows = []
        for r in _ranked(source):
            aid = r.get("id")
            rows.append({"rank": r.get("rank"), "tier": r.get("tier"), "wr": r.get("winRate"),
                         "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"), "n": r.get("sampleCount"),
                         "stages": _stages_text((all_rows.get(aid) or {}).get("availableStages")),
                         "rarity": RARITY_SHORT.get(kit.rarity(aid), ""), "name": kit.augment_name(aid), "id": aid,
                         "blue": r.get("blueWinRate"), "red": r.get("redWinRate"), "gtier": r.get("augmentTier"),
                         "grank": r.get("augmentRank"), "gwr": r.get("augmentWinRate")})
        note = ""
        if args.only:
            wanted = [kit.find_augment(q) for q in split_list(args.only)]
            have = {r["id"]: r for r in rows}
            rows, missing = [have[a] for a in wanted if a in have], [a for a in wanted if a not in have]
            if missing:
                ranking = kit.stats("augment-rankings.json")
                pool = (ranking.get("stages") or {}).get(stage) if stage else ranking.get("all")
                general = {r.get("id"): r for r in pool or []}
                for a in missing:
                    g = general.get(a) or {}
                    rows.append({"rank": None, "tier": g.get("tier"), "wr": g.get("winRate"), "gain": None,
                                 "pr": g.get("pickRate"), "n": g.get("sampleCount"), "rarity": RARITY_SHORT.get(kit.rarity(a), ""),
                                 "name": kit.augment_name(a) + ("（该英雄没数据，这是全英雄数据）" if g else "（没有数据）"),
                                 "id": a, "stages": _stages_text(g.get("availableStages"))})
            note = "只看 --only 里的海克斯"
        title = f"海克斯·第{stage}轮" if stage else "海克斯·全部轮次"
        default = ["rank", "tier", "wr", "gain", "pr", "n"] + ([] if stage else ["stages"]) + ["rarity", "name"]
        report.table("augments", title, AUG_COLS, rows, default=default,
                     top=None if args.only else (30 if explicit else 10), note=note)
    if "spells" in sections:
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"),
                 "n": r.get("sampleCount"), "name": "+".join(kit.spell_name(s.get("id")) for s in r.get("spells") or []),
                 "id": [s.get("id") for s in r.get("spells") or []]} for r in _ranked(detail.get("summoners"))]
        report.table("spells", "召唤师技能", OPTION_COLS, rows, default=["rank", "wr", "gain", "pr", "n", "name"],
                     top=5 if explicit else 2)
    if "skills" in sections:
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"),
                 "n": r.get("sampleCount"), "name": r.get("order")} for r in _ranked(detail.get("skills"))]
        report.table("skills", "技能加点（主升顺序）", OPTION_COLS, rows, default=["rank", "wr", "gain", "pr", "n", "name"],
                     top=5 if explicit else 2)
    variant = "unfiltered" if args.unfiltered else "filtered"
    if "build" in sections:
        archetypes = ((detail.get("builds") or {}).get(variant) or {}).get("archetypes")
        profiles = args.top if args.top is not None else (3 if explicit else 1)
        _build_tables(kit, report, archetypes, cwr, profiles, "build_", "出装·", brief=not explicit)
    if "items" in sections:
        items = (detail.get("items") or {}).get(variant) or {}
        source = (items.get("slots") or {}).get(str(args.slot)) if args.slot else items.get("all")
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"),
                 "n": r.get("sampleCount"), "name": kit.item_name(r.get("id")), "id": r.get("id")} for r in _ranked(source)]
        title = f"装备·第{args.slot}件" if args.slot else "装备·所有栏位"
        report.table("items", title, OPTION_COLS, rows, default=["rank", "wr", "gain", "pr", "n", "name"],
                     top=20 if explicit else 10)
    if "combos" in sections:
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"),
                 "n": r.get("sampleCount"), "name": " + ".join(kit.augment_name(a) for a in r.get("augmentIds") or []),
                 "id": r.get("augmentIds")} for r in _ranked(detail.get("augmentCombinations"))]
        report.table("combos", "海克斯组合（这个英雄同时拿这两个）", OPTION_COLS, rows,
                     default=["rank", "wr", "gain", "pr", "n", "name"], top=10 if explicit else 3)
    if "stats" in sections:
        averages = (kit.stats_or_none("champion-performance-averages.json") or {}).get("averages") or {}
        rows = []
        for key, label in STAT_LABEL.items():
            value, avg = st.get(key), averages.get(key)
            if not isinstance(value, (int, float)):
                continue
            scale = 100 if key in PERCENT_STATS else 1
            rel = (value - avg) / avg if isinstance(avg, (int, float)) and avg else None
            rows.append({"key": key, "label": label, "value": value * scale,
                         "avg": avg * scale if isinstance(avg, (int, float)) else None, "diff": rel})
        cols = [Col("label", "指标", numeric=False), Col("value", "英雄", number), Col("avg", "全英雄平均", number),
                Col("diff", "比平均", lambda v: "-" if v is None else f"{v * 100:+.0f}%"), Col("key", "字段", numeric=False)]
        report.table("stats", "场均数据", cols, rows, default=["label", "value", "avg", "diff"], top=None, truncate=False)
    if "abilities" in sections:
        skills = kit.resource("champion-skills").get(str(cid)) or {}
        changes = {c.get("key"): c for c in (row.get("balance") or {}).get("abilityChanges") or [] if isinstance(c, dict)}
        abilities = []
        for key in ("P", "Q", "W", "E", "R"):
            s = skills.get(key)
            if not isinstance(s, dict):
                continue
            facts = [f"{key} {s.get('name', '')}"]
            for label, field in (("冷却", "cooldown"), ("消耗", "cost"), ("范围", "range")):
                values = s.get(field)
                if isinstance(values, list) and values and any(values):
                    facts.append(f"{label} {values[0] if len(set(values)) == 1 else '/'.join(str(v) for v in values)}")
            text_lines = tooltip_lines(s.get("tooltip"))
            report.line("  ".join(facts) + "：" + " ".join(text_lines))
            if key in changes:
                report.line(f"  大乱斗改动：{'；'.join(changes[key].get('lines') or [])}")
            abilities.append({"key": key, "name": s.get("name"), "cooldown": s.get("cooldown"), "cost": s.get("cost"),
                              "range": s.get("range"), "text": text_lines})
        report.data["abilities"] = abilities


# ---- 海克斯 ---------------------------------------------------------------------

AUG_SECTIONS = {
    "info": "名称、品质、全英雄排名、说明（前两句）",
    "desc": "说明全文",
    "stages": "各轮（第 1~4 次选择）的全英雄数据",
    "champs": "拿这个海克斯胜率最高的英雄（--stage 选轮次）",
    "combos": "和哪些海克斯一起最好",
    "items": "和哪些装备一起最好（--slot 只看第几件）",
    "champ": "--champ 指定的英雄拿它的数据（全部和各轮）",
    "build": "--champ 指定的英雄拿它时的装备和出装（要下载 7.6 MB）",
}


def cmd_aug(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    aid = kit.find_augment(args.name)
    default = ["info", "stages", "champs", "combos", "items"] + (["champ"] if args.champ else [])
    sections, explicit = _sections(args.section, AUG_SECTIONS, default)
    if any(s in sections for s in ("champ", "build")) and not args.champ:
        raise NotFound("champ / build 部分要用 --champ 指定英雄")
    _version_line(kit, report)
    meta = kit.resource("augments").get(str(aid)) or {}
    detail = kit.stats_or_none(f"augment-details/{aid}.json")
    ranking = kit.stats("augment-rankings.json")
    overall = next((r for r in ranking.get("all") or [] if r.get("id") == aid), None) or (detail or {}).get("augment") or {}
    awr = overall.get("winRate")
    if "info" in sections or "desc" in sections:
        name, other = kit.augment_name(aid), kit.augment_name(aid, kit.other_locale, "")
        rarity = str(meta.get("rarity") or "")
        if "info" in sections:
            stats = (f"全英雄 T {overall.get('tier', '-')} #{overall.get('rank', '-')}/{len(ranking.get('all') or [])}  "
                     f"wr {pct(awr)} pr {pct(overall.get('pickRate'))} n {count(overall.get('sampleCount'))}  "
                     f"可选轮次 {_stages_text(overall.get('availableStages'))}" if overall
                     else "全英雄排行里没有它（这个版本可能选不到）")
            report.line(
                f"{name}{' / ' + other if other else ''}  id {aid} [{RARITY_LABEL.get(rarity, rarity)}]  {stats}",
                augment={"id": aid, "name": name, "other_name": other, "rarity": rarity, "tier": overall.get("tier"),
                         "rank": overall.get("rank"), "wr": awr, "pr": overall.get("pickRate"),
                         "n": overall.get("sampleCount"), "stages": overall.get("availableStages")},
            )
        lines = tooltip_lines(meta.get("tooltip"))
        if lines:
            report.line("说明：" + (" / ".join(lines) if "desc" in sections else _short(lines[:3])), description=lines)
        if detail is None:
            report.line("（ARAMKit 没有这个海克斯的详情文件，下面只有全英雄排行里的数据）")
    if "stages" in sections:
        rows = []
        for s in STAGES:
            r = ((detail or {}).get("stages") or {}).get(s)
            r = r[0] if isinstance(r, list) and r else None
            r = r or next((x for x in (ranking.get("stages") or {}).get(s) or [] if x.get("id") == aid), None)
            if r:
                rows.append({"stage": s, "tier": r.get("tier"), "rank": r.get("rank"), "wr": r.get("winRate"),
                             "pr": r.get("pickRate"), "n": r.get("sampleCount")})
        cols = [Col("stage", "轮"), TIER, RANK, WR, PR, N]
        report.table("stages", "各轮全英雄数据", cols, rows, default=["stage", "tier", "rank", "wr", "pr", "n"], top=None)
    if detail and "champs" in sections:
        champs = detail.get("champions") or {}
        source = (champs.get("stages") or {}).get(str(args.stage)) if args.stage else champs.get("all")
        rows = [{"rank": r.get("rank"), "tier": r.get("tier"), "wr": r.get("winRate"),
                 "gain": _sub(r.get("winRate"), r.get("championWinRate")), "pr": r.get("pickRate"), "n": r.get("sampleCount"),
                 "name": kit.champion_name(r.get("championId")), "id": r.get("championId"), "ctier": r.get("championTier"),
                 "cwr": r.get("championWinRate")} for r in _ranked(source)]
        cols = [RANK, TIER, WR, GAIN, PR, N, NAME, ID, Col("ctier", "英雄T", numeric=False), Col("cwr", "英雄wr", pct)]
        title = f"最适合的英雄·第{args.stage}轮" if args.stage else "最适合的英雄"
        report.table("champions", title, cols, rows, default=["rank", "tier", "wr", "gain", "pr", "n", "name"],
                     top=30 if explicit else 10, note="gain=这个英雄拿它的胜率−这个英雄的平均胜率")
    if detail and "combos" in sections:
        general = {r.get("id"): r.get("winRate") for r in ranking.get("all") or []}
        rows = []
        for r in _ranked(detail.get("combinations")):
            others = [a for a in r.get("augmentIds") or [] if a != aid] or [aid]
            rows.append({"rank": r.get("rank"), "wr": r.get("winRate"),
                         "syn": _synergy(r.get("winRate"), awr, *(general.get(a) for a in others)),
                         "pr": r.get("pickRate"), "n": r.get("sampleCount"),
                         "name": " + ".join(kit.augment_name(a) for a in others), "id": others})
        cols = [RANK, WR, Col("syn", "syn", signed), PR, N, NAME, ID]
        report.table("combos", "最搭的海克斯", cols, rows, default=["rank", "wr", "syn", "pr", "n", "name"],
                     top=10 if explicit else 5, note="syn=一起时胜率−各自胜率之和+50%")
    if detail and "items" in sections:
        items = detail.get("items") or {}
        source = (items.get("slots") or {}).get(str(args.slot)) if args.slot else items.get("all")
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "syn": _synergy(r.get("winRate"), awr, r.get("itemWinRate")),
                 "lift": _sub(r.get("winRate"), r.get("itemWinRate")), "pr": r.get("pickRate"), "n": r.get("sampleCount"),
                 "name": kit.item_name(r.get("id")), "id": r.get("id"), "itier": r.get("itemTier"),
                 "iwr": r.get("itemWinRate")} for r in _ranked(source)]
        cols = [RANK, WR, Col("syn", "syn", signed), Col("lift", "lift", signed), PR, N, NAME, ID,
                Col("itier", "装备T", numeric=False), Col("iwr", "装备wr", pct)]
        title = f"最搭的装备·第{args.slot}件" if args.slot else "最搭的装备"
        report.table("items", title, cols, rows, default=["rank", "wr", "syn", "pr", "n", "name"],
                     top=20 if explicit else 8, note="syn=一起时胜率−装备胜率−海克斯胜率+50%；lift=一起时胜率−装备胜率")
    if args.champ and ("champ" in sections or "build" in sections):
        cid = kit.find_champion(args.champ)
        cdetail = kit.stats(f"champion-details/{cid}.json")
        cwr = ((cdetail.get("champion") or {}).get("stats") or {}).get("winRate")
        cname = kit.champion_name(cid)
        if "champ" in sections:
            augments = cdetail.get("augments") or {}
            rows = []
            for label, pool in [("全部", augments.get("all"))] + [(s, (augments.get("stages") or {}).get(s)) for s in STAGES]:
                r = next((x for x in pool or [] if x.get("id") == aid), None)
                if r:
                    rows.append({"stage": label, "tier": r.get("tier"), "rank": r.get("rank"), "wr": r.get("winRate"),
                                 "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"), "n": r.get("sampleCount")})
            cols = [Col("stage", "轮", numeric=False), TIER, RANK, WR, GAIN, PR, N]
            report.table("champion", f"{cname}拿它", cols, rows, default=["stage", "tier", "rank", "wr", "gain", "pr", "n"],
                         top=None, note=f"{cname} 平均 wr {pct(cwr)}" + ("" if rows else "；没有数据"))
        if "build" in sections:
            single = kit.stats(f"champion-details/{cid}-single-augments.json")
            entry = next((x for x in single.get("items") or [] if x.get("augmentId") == aid), None) or {}
            rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), cwr), "pr": r.get("pickRate"),
                     "n": r.get("sampleCount"), "name": kit.item_name(r.get("id")), "id": r.get("id")}
                    for r in _ranked(entry.get("all"))]
            report.table("champion_items", f"{cname}拿它时的装备", OPTION_COLS, rows,
                         default=["rank", "wr", "gain", "pr", "n", "name"], top=20 if explicit else 10,
                         note=f"这个海克斯在{cname}的对局里 n {count(entry.get('sampleCount'))}")
            builds = next((x for x in single.get("builds") or [] if x.get("augmentId") == aid), None) or {}
            _build_tables(kit, report, builds.get("archetypes"), cwr, args.top if args.top is not None else 2,
                          "champion_build_", f"{cname}拿它时的出装·")


# ---- 装备 -----------------------------------------------------------------------

ITEM_SECTIONS = {
    "info": "名称、价格、属性说明、合成、全局排名",
    "slots": "作为第几件装备时的数据",
    "champs": "出这件装备胜率最高的英雄（--slot 只看第几件）",
    "augs": "和哪些海克斯一起最好",
}


def cmd_item(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    iid = kit.find_item(args.name)
    sections, explicit = _sections(args.section, ITEM_SECTIONS, tuple(ITEM_SECTIONS))
    _version_line(kit, report)
    meta = kit.resource("items").get(str(iid)) or {}
    detail = kit.stats_or_none(f"item-details/{iid}.json") or {}
    overall = detail.get("item") or {}
    iwr = overall.get("winRate")
    if "info" in sections:
        name, other = kit.item_name(iid), kit.item_name(iid, kit.other_locale, "")
        price = meta.get("priceTotal")
        report.line(
            f"{name}{' / ' + other if other else ''}  id {iid}  {price if price is not None else '-'} 金  {','.join(meta.get('categories') or [])}"
            f"  全局 T {overall.get('tier', '-')} #{overall.get('rank', '-')}  wr {pct(iwr)} pr {pct(overall.get('pickRate'))}"
            f" n {count(overall.get('sampleCount'))}",
            item={"id": iid, "name": name, "other_name": other, "price": price, "categories": meta.get("categories"),
                  "tier": overall.get("tier"), "rank": overall.get("rank"), "wr": iwr, "pr": overall.get("pickRate"),
                  "n": overall.get("sampleCount")},
        )
        lines = tooltip_lines(meta.get("tooltip"))
        if lines:
            report.line("说明：" + " / ".join(lines), description=lines)
        parts = []
        if meta.get("from"):
            parts.append("由 " + kit.items_text(meta["from"]) + " 合成")
        if meta.get("to"):
            parts.append("可以合成 " + kit.items_text(meta["to"], "、"))
        if parts:
            report.line("；".join(parts))
        if not detail:
            report.line("（ARAMKit 没有这件装备的详情文件）")
    if detail and "slots" in sections:
        rows = [{"slot": s, "tier": r.get("tier"), "rank": r.get("rank"), "wr": r.get("winRate"), "pr": r.get("pickRate"),
                 "n": r.get("sampleCount")} for s, r in sorted((detail.get("slots") or {}).items()) if isinstance(r, dict)]
        cols = [Col("slot", "第几件"), TIER, RANK, WR, PR, N]
        report.table("slots", "作为第几件装备", cols, rows, default=["slot", "tier", "rank", "wr", "pr", "n"], top=None)
    if detail and "champs" in sections:
        champs = detail.get("champions") or {}
        source = (champs.get("slots") or {}).get(str(args.slot)) if args.slot else champs.get("all")
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "gain": _sub(r.get("winRate"), r.get("championWinRate")),
                 "pr": r.get("pickRate"), "n": r.get("sampleCount"), "name": kit.champion_name(r.get("championId")),
                 "id": r.get("championId"), "ctier": r.get("championTier")} for r in _ranked(source)]
        cols = [RANK, WR, GAIN, PR, N, NAME, ID, Col("ctier", "英雄T", numeric=False)]
        title = f"最适合的英雄·第{args.slot}件" if args.slot else "最适合的英雄"
        report.table("champions", title, cols, rows, default=["rank", "wr", "gain", "pr", "n", "name"],
                     top=30 if explicit else 10, note="gain=这个英雄出它时的胜率−这个英雄的平均胜率")
    if detail and "augs" in sections:
        rows = [{"rank": r.get("rank"), "wr": r.get("winRate"), "syn": _synergy(r.get("winRate"), iwr, r.get("augmentWinRate")),
                 "pr": r.get("pickRate"), "n": r.get("sampleCount"), "rarity": RARITY_SHORT.get(kit.rarity(r.get("augmentId")), ""),
                 "name": kit.augment_name(r.get("augmentId")), "id": r.get("augmentId"), "atier": r.get("augmentTier"),
                 "awr": r.get("augmentWinRate")} for r in _ranked(detail.get("augments"))]
        cols = [RANK, WR, Col("syn", "syn", signed), PR, N, Col("rarity", "品质", numeric=False), NAME, ID,
                Col("atier", "海克斯T", numeric=False), Col("awr", "海克斯wr", pct)]
        report.table("augments", "最搭的海克斯", cols, rows, default=["rank", "wr", "syn", "pr", "n", "rarity", "name"],
                     top=30 if explicit else 10, note="syn=一起时胜率−海克斯胜率−装备胜率+50%")


# ---- 排行 -----------------------------------------------------------------------


def _role_key(kit: Kit, text: str) -> str:
    roles = kit.resource("roles")
    for key, row in roles.items():
        if text.strip().lower() in (key.lower(), str((row or {}).get("name", "")).lower()):
            return key
    raise NotFound(f"没有这个职业：{text}。可以写：" + "、".join(f"{k}/{(v or {}).get('name', '')}" for k, v in roles.items()))


def cmd_tiers(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    _version_line(kit, report)
    rows_raw = kit.stats("champion-rankings.json").get("rows") or []
    champions = kit.resource("champions")
    role = _role_key(kit, args.role) if args.role else None
    # 职业的中文名只在要用时才取（离线缓存里可能没有这个文件）
    wants_roles = role or report.as_json or "roles" in (report.opts.fields or ())
    roles = kit.resource("roles") if wants_roles else {}
    rows = []
    for r in _ranked(rows_raw):
        cid = r.get("id")
        champ_roles = (champions.get(str(cid)) or {}).get("roles") or []
        if role and role not in champ_roles:
            continue
        rows.append({"rank": r.get("rank"), "tier": r.get("tier"), "wr": r.get("winRate"), "pr": r.get("pickRate"),
                     "n": r.get("sampleCount"), "blue": r.get("blueWinRate"), "red": r.get("redWinRate"),
                     "name": kit.champion_name(cid), "id": cid,
                     "roles": "/".join(str((roles.get(x) or {}).get("name") or x) for x in champ_roles)})
    cols = [RANK, TIER, WR, PR, N, BLUE, RED, NAME, ID, Col("roles", "职业", numeric=False)]
    report.table("champions", "英雄排行" + (f"·{args.role}" if role else ""), cols, rows,
                 default=["rank", "tier", "wr", "pr", "n", "name"], top=30)


def cmd_augs(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    _version_line(kit, report)
    ranking = kit.stats("augment-rankings.json")
    all_rows = {r.get("id"): r for r in ranking.get("all") or []}
    stage = str(args.stage) if args.stage else None
    source = (ranking.get("stages") or {}).get(stage) if stage else ranking.get("all")
    rarity = None
    if args.rarity:
        rarity = RARITY_ALIASES.get(args.rarity.strip().lower())
        if rarity is None:
            raise NotFound(f"没有这个品质：{args.rarity}（棱彩/黄金/白银 或 prismatic/gold/silver）")
    rows = []
    for r in _ranked(source):
        aid = r.get("id")
        if rarity and kit.rarity(aid) != rarity:
            continue
        rows.append({"rank": r.get("rank"), "tier": r.get("tier"), "wr": r.get("winRate"), "pr": r.get("pickRate"),
                     "n": r.get("sampleCount"), "stages": _stages_text((all_rows.get(aid) or {}).get("availableStages")),
                     "rarity": RARITY_SHORT.get(kit.rarity(aid), ""), "name": kit.augment_name(aid), "id": aid,
                     "blue": r.get("blueWinRate"), "red": r.get("redWinRate")})
    cols = [RANK, TIER, WR, PR, N, Col("stages", "轮次", numeric=False), Col("rarity", "品质", numeric=False), NAME, ID,
            BLUE, RED]
    default = ["rank", "tier", "wr", "pr", "n"] + ([] if stage else ["stages"]) + ["rarity", "name"]
    title = "海克斯排行（全英雄）" + (f"·第{stage}轮" if stage else "")
    report.table("augments", title, cols, rows, default=default, top=30)


def cmd_items(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    _version_line(kit, report)
    ranking = kit.stats("item-rankings.json")
    base = ranking
    title = "装备排行"
    if args.role:
        role = _role_key(kit, args.role)
        base = (ranking.get("roles") or {}).get(role) or {}
        title += f"·{args.role}"
    source = (base.get("slots") or {}).get(str(args.slot)) if args.slot else base.get("all")
    if args.slot:
        title += f"·第{args.slot}件"
    rows = [{"rank": r.get("rank"), "tier": r.get("tier"), "wr": r.get("winRate"), "pr": r.get("pickRate"),
             "n": r.get("sampleCount"), "name": kit.item_name(r.get("id")), "id": r.get("id")} for r in _ranked(source)]
    report.table("items", title, [RANK, TIER, WR, PR, N, NAME, ID], rows,
                 default=["rank", "tier", "wr", "pr", "n", "name"], top=30)


FUN_LABEL = {
    "hiddenGems": "冷门但强的英雄", "popularTraps": "热门但弱的英雄", "damageKings": "伤害最高", "tankKings": "最肉",
    "battleMedics": "奶量最高", "towerBreakers": "拆塔最多", "multikillMagnets": "多杀最多", "sideSensitive": "红蓝方差距最大",
    "mapSpecialists": "某张地图特别强", "augmentSoulmates": "最搭的海克斯组合", "shortGameSpecialists": "短局强势",
    "longGameSpecialists": "长局强势", "bestDuos": "最佳队友组合", "worstDuos": "最差队友组合", "strongestCounters": "最强克制",
}


def _fun_row(kit: Kit, r: dict[str, Any]) -> dict[str, Any]:
    if "winnerChampionId" in r:
        name = f"{kit.champion_name(r['winnerChampionId'])} 克 {kit.champion_name(r.get('loserChampionId'))}"
    elif "championIds" in r:
        name = " + ".join(kit.champion_name(c) for c in r["championIds"])
    elif "augmentIds" in r:
        name = " + ".join(kit.augment_name(a) for a in r["augmentIds"])
    else:
        name = kit.champion_name(r.get("championId"))
    if "mapVariantId" in r:
        name += f"（{kit.map_name(r['mapVariantId'])}）"
    row = {"rank": r.get("rank"), "wr": r.get("winRate"), "base": r.get("baselineWinRate"), "delta": r.get("delta"),
           "pr": r.get("pickRate"), "n": r.get("sampleCount"), "blue": r.get("blueWinRate"), "red": r.get("redWinRate"),
           "name": name}
    for key in ("damageToChampions", "durability", "allySustain", "turretDamage", "multikills"):
        if key in r:
            row["value"] = r[key]
    return row


def cmd_fun(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    _version_line(kit, report)
    fun = kit.stats("fun-stats.json")
    if not args.list:
        for key, block in fun.items():
            rows = (block or {}).get("rows") or []
            first = _fun_row(kit, rows[0])["name"] if rows else "-"
            report.line(f"{key}：{FUN_LABEL.get(key, key)}（第一名 {first}）")
        report.data["lists"] = list(fun)
        return
    key = next((k for k in fun if k.lower() == args.list.lower() or FUN_LABEL.get(k) == args.list), None)
    if key is None:
        raise NotFound(f"没有这个榜单：{args.list}。可以选：{', '.join(fun)}")
    rows = [_fun_row(kit, r) for r in _ranked((fun[key] or {}).get("rows"))]
    present = {k for r in rows for k, v in r.items() if v is not None}
    cols = [RANK, WR, Col("base", "基准wr", pct), Col("delta", "差", signed), Col("value", "数值", number), PR, N, BLUE, RED, NAME]
    default = [c.key for c in cols if c.key in present and c.key not in ("blue", "red") or
               (c.key in ("blue", "red") and key == "sideSensitive")]
    report.table(key, FUN_LABEL.get(key, key), cols, rows, default=default, top=None)


def cmd_maps(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    _version_line(kit, report)
    rows = []
    for r in kit.stats("map-rankings.json").get("rows") or []:
        seconds = r.get("averageGameDuration")
        rows.append({"id": r.get("id"), "name": kit.map_name(r.get("id")), "share": r.get("occurrenceRate"),
                     "n": r.get("sampleCount"), "blue": r.get("blueWinRate"), "red": r.get("redWinRate"),
                     "duration": f"{int(seconds) // 60}:{int(seconds) % 60:02d}" if isinstance(seconds, (int, float)) else None})
    cols = [ID, Col("share", "出现率", pct), N, BLUE, RED, Col("duration", "平均时长"), NAME]
    report.table("maps", "地图", cols, rows, default=["id", "share", "n", "blue", "red", "duration", "name"], top=None)


def cmd_rarity(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    _version_line(kit, report)
    data = kit.stats("augment-rarity.json")
    cols = [Col("stage", "轮", numeric=False), Col("silver", "白银", pct), Col("gold", "黄金", pct),
            Col("prismatic", "棱彩", pct), N]
    rows = []
    for s, block in sorted((data.get("stages") or {}).items()):
        row = {"stage": s, "n": (block or {}).get("sampleCount")}
        row.update({r.get("rarity"): r.get("probability") for r in (block or {}).get("rows") or []})
        rows.append(row)
    report.table("stages", "每轮出哪种品质", cols, rows, default=["stage", "silver", "gold", "prismatic", "n"], top=None)
    rows = []
    for step, block in (data.get("transitions") or {}).items():
        for r in (block or {}).get("rows") or []:
            row = {"stage": f"{step} 上轮{RARITY_LABEL.get(r.get('rarity'), r.get('rarity'))}", "n": r.get("sampleCount")}
            row.update({x.get("rarity"): x.get("probability") for x in r.get("next") or []})
            rows.append(row)
    report.table("transitions", "上一轮是某品质时，下一轮出哪种", cols, rows,
                 default=["stage", "silver", "gold", "prismatic", "n"], top=None)
    seq = data.get("sequences") or {}
    rows = [{"seq": "".join(RARITY_SHORT.get(x, x) for x in r.get("rarities") or []), "p": r.get("probability"),
             "n": r.get("sampleCount")} for r in seq.get("rows") or []]
    rows.sort(key=lambda r: r["p"] or 0, reverse=True)
    report.table("sequences", "四轮品质组合", [Col("seq", "组合", numeric=False), Col("p", "概率", pct), N], rows,
                 default=["seq", "p", "n"], top=10)


# ---- 搜索 -----------------------------------------------------------------------

FIND_TYPES = ("champ", "aug", "item", "spell")


def cmd_find(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    types = FIND_TYPES if args.type in (None, "all") else (args.type,)
    key = normalize_name(args.text)
    if not key:
        raise NotFound("要找的文字是空的")
    cols = [ID, Col("name", "名称", numeric=False), Col("other", "另一种语言", numeric=False),
            Col("extra", "备注", numeric=False)]
    found_any = False

    def hit(*names: str) -> bool:
        return args.text.strip() in {n for n in names if n} or any(key in normalize_name(n) for n in names if n)

    if "champ" in types:
        rows = []
        other = kit.resource("champions", kit.other_locale)
        for cid_text, row in kit.resource("champions").items():
            alt = other.get(cid_text) or {}
            names = [row.get("title", ""), row.get("name", ""), row.get("slug", ""), row.get("riotId", ""),
                     alt.get("title", ""), alt.get("name", ""), cid_text]
            if hit(*names):
                cid = int(cid_text)
                rows.append({"id": cid, "name": kit.champion_name(cid), "other": kit.champion_name(cid, kit.other_locale, ""),
                             "extra": kit.champion_epithet(cid)})
        if rows:
            found_any = True
            report.table("champions", "英雄", cols, rows, default=["id", "name", "other", "extra"], top=10)
    for kind, resource, title, extra in (("aug", "augments", "海克斯", lambda i: RARITY_LABEL.get(kit.rarity(i), "")),
                                         ("item", "items", "装备", lambda i: ""),
                                         ("spell", "summoner-spells", "召唤师技能", lambda i: "")):
        if kind not in types:
            continue
        primary, other = kit.names(resource), kit.names(resource, kit.other_locale)
        rows = [{"id": i, "name": n, "other": other.get(i, ""), "extra": extra(i)}
                for i, n in primary.items() if hit(n, other.get(i, ""), str(i))]
        if rows:
            found_any = True
            report.table(resource.replace("-", "_"), title, cols, rows, default=["id", "name", "other", "extra"], top=10)
    if not found_any:
        report.line(f"没找到包含「{args.text}」的名称")


# ---- 文件 -----------------------------------------------------------------------


def cmd_version(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    payload = kit.client.file("data/versions.json")
    versions = payload.get("versions") or []
    rows = [{"version": v.get("version"), "date": v.get("dataDate"), "all": v.get("allMatches"), "high": v.get("highMatches"),
             "data_path": v.get("dataPath"), "resource_path": v.get("resourcePath")} for v in versions]
    report.line(f"最新 {payload.get('latest')}；数据地址 {kit.client.status().source or host_of(kit.client.data_origin)}",
                latest=payload.get("latest"), host=kit.client.status().source)
    cols = [Col("version", "版本", numeric=False), Col("date", "数据日期", numeric=False), Col("all", "全分段场次", count),
            Col("high", "高分段场次", count), Col("data_path", "dataPath", numeric=False),
            Col("resource_path", "resourcePath", numeric=False)]
    report.table("versions", "版本", cols, rows, default=[c.key for c in cols], top=None)


def cmd_files(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    v = kit.client.version()
    report.line(f"ARAMKit {v.version}：dataPath={v.data_path} resourcePath={v.resource_path}",
                data_path=v.data_path, resource_path=v.resource_path)
    report.line("简称用在 schema / raw 后面，例如 raw champion-details/157 --pick augments.all.id=3048；"
                "{id} 也可以写名字，例如 champion-details/亚索")
    rows = [{"key": f.key if "{id}" not in f.template else f.template.removesuffix(".json"),
             "scope": {"root": "固定", "resource": "名称(按语言)", "stats": "统计(all/high)"}[f.scope],
             "size": f.size, "about": f.about} for f in catalog.FILES]
    cols = [Col("key", "简称", numeric=False), Col("scope", "种类", numeric=False), Col("size", "大小", numeric=False),
            Col("about", "内容", numeric=False)]
    report.table("files", "文件", cols, rows, default=["key", "scope", "size", "about"], top=None)


def _spec_with_ids(kit: Kit, spec: str) -> str:
    """champion-details/亚索 → champion-details/157：{id} 位置写名字时换成 id。"""
    kind = catalog.kind_of(spec)
    if kind is None or not kind.id_kind:
        return spec
    name = spec.strip().strip("/").removesuffix(".json")
    first, _, rest = name.partition("/")
    suffix = "-single-augments" if rest.endswith("-single-augments") else ""
    ident = rest.removesuffix(suffix)
    if not ident or ident.isdigit():
        return spec
    finder = {"champion": kit.find_champion, "augment": kit.find_augment, "item": kit.find_item}.get(kind.id_kind)
    if finder is None:
        return spec
    return f"{first}/{finder(ident)}{suffix}"


def cmd_schema(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    path = kit.path(_spec_with_ids(kit, args.file))
    data = kit.client.file(path)
    if args.pick:
        data = pick(data, args.pick)
    summary = shape(data, max_depth=args.depth)
    report.line(path + (f"  （--pick {args.pick}）" if args.pick else ""), path=path)
    report.line(json.dumps(summary, ensure_ascii=False, separators=(",", ":")), shape=summary)


def cmd_raw(kit: Kit, args: argparse.Namespace, report: Report) -> None:
    path = kit.path(_spec_with_ids(kit, args.file))
    data = kit.client.file(path)
    if args.pick:
        data = pick(data, args.pick)
    if isinstance(data, list):
        total = len(data)
        if report.opts.fields:
            data = [{k: x.get(k) for k in report.opts.fields} if isinstance(x, dict) else x for x in data]
        if report.opts.top is not None:
            data = data[:report.opts.top]
        if len(data) < total:
            report.line(f"（列表共 {total} 项，只显示前 {len(data)} 项）")
    elif isinstance(data, dict) and report.opts.fields:
        data = {k: data.get(k) for k in report.opts.fields}
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if not report.as_json and len(body) > args.max_chars:
        report.line(body[:args.max_chars] + f"…（共 {len(body)} 字，只显示前 {args.max_chars} 字；"
                    "用 --pick 缩小范围，或 --max-chars 放宽）")
    else:
        report.line(body)
    report.data.update(path=path, value=data)


COMMANDS: dict[str, Callable[[Kit, argparse.Namespace, Report], None]] = {
    "champ": cmd_champ, "aug": cmd_aug, "item": cmd_item, "tiers": cmd_tiers, "augs": cmd_augs, "items": cmd_items,
    "find": cmd_find, "fun": cmd_fun, "maps": cmd_maps, "rarity": cmd_rarity, "version": cmd_version,
    "files": cmd_files, "schema": cmd_schema, "raw": cmd_raw,
}
