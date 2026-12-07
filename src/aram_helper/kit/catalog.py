"""ARAMKit 数据服务器上有哪些文件。

2026-12-07 从 aramkit.com 网页代码里引用的路径整理出来，并逐个下载核对过（16.23 版本）。
路径分三种：
- root：固定路径，只有 data/versions.json（最新版本和下面两个目录）；
- resource：{resourcePath}/{语言}/resources/{名字}.json，名称、说明这类，各语言 id 相同；
- stats：{dataPath}/stats/{all|high}/{名字}，统计数据，all 是全分段，high 是高分段。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FileKind:
    key: str          # 简称：命令行里写 champion-details/157、augments 这样
    scope: str        # root / resource / stats
    template: str     # 文件名；{id} 换成英雄、海克斯、装备或地图的 id
    size: str         # 16.23 时的大小
    about: str        # 里面有什么
    id_kind: str = ""  # {id} 是哪种东西：champion / augment / item / map


FILES: tuple[FileKind, ...] = (
    FileKind("versions", "root", "data/versions.json", "1 KB",
             "latest；versions[]: version, dataPath, resourcePath, dataDate, allMatches, highMatches（前几个版本也在）"),
    # ---- 名称资源（按语言） ----
    FileKind("champions", "resource", "champions.json", "70 KB",
             "{id: slug, riotId, icon, name, title, roles[], balance{modifiers[{key,unit,value}], abilityChanges[{key,ability,"
             "description,lines[]}]}}。zh-CN 里 title=亚索、name=疾风剑豪，其他语言反过来"),
    FileKind("augments", "resource", "augments.json", "190 KB",
             "{id: slug, icon, name, rarity(prismatic/gold/silver), tooltip{blocks[{role,spans[{type,text,semantic}]}]}}"),
    FileKind("items", "resource", "items.json", "300 KB",
             "{id: name, priceTotal, sellPrice, purchasable, acquisition, categories[], tooltip, from[], to[], isFinal}；id 0=无鞋子"),
    FileKind("summoner-spells", "resource", "summoner-spells.json", "5 KB", "{id: name, tooltip, cooldown, range[]}"),
    FileKind("champion-skills", "resource", "champion-skills.json", "1.3 MB",
             "{英雄id: {P/Q/W/E/R: name, maxRank, tooltip, cost[], cooldown[], range[]}}"),
    FileKind("roles", "resource", "roles.json", "0.4 KB", "{Assassin/Fighter/Mage/Marksman/Support/Tank: name}"),
    FileKind("maps", "resource", "maps.json", "0.3 KB", "{id: key, name}：1 嚎哭深渊、2 莲华栈桥、3 屠夫之桥"),
    FileKind("archetypes", "resource", "archetypes.json", "0.2 KB", "出装流派 {crit/bruiser/ap/...: name}"),
    # ---- 统计（all 全分段 / high 高分段） ----
    FileKind("champion-rankings", "stats", "champion-rankings.json", "22 KB",
             "rows[]: id, rank, tier, sampleCount, winRate, pickRate, blueWinRate, redWinRate"),
    FileKind("augment-rankings", "stats", "augment-rankings.json", "160 KB",
             "全英雄海克斯：all[] / stages{1..4}[]: id, rank, tier, sampleCount, winRate, pickRate, availableStages"),
    FileKind("item-rankings", "stats", "item-rankings.json", "510 KB",
             "装备：all[] / slots{1..6}[] / roles{Role}{all, slots}: id, rank, tier, sampleCount, winRate, pickRate"),
    FileKind("champion-details", "stats", "champion-details/{id}.json", "400 KB",
             "champion{rank,tier,stats{winRate,kda,...26 项}}, augments{all,stages{1..4}}, summoners[], skills[], "
             "items{filtered,unfiltered}{all,slots{1..6}}, builds{filtered,unfiltered}.archetypes[].profiles[].routes[], "
             "augmentCombinations[]", "champion"),
    FileKind("champion-single-augments", "stats", "champion-details/{id}-single-augments.json", "7.6 MB",
             "这个英雄拿某个海克斯时的装备和出装：items[{augmentId, all[], slots{}}], builds[{augmentId, archetypes[]}]",
             "champion"),
    FileKind("augment-details", "stats", "augment-details/{id}.json", "150 KB",
             "augment{...}, stages{1..4}, champions{all,stages}[championId, winRate, championWinRate...], "
             "combinations[augmentIds], items{all,slots}[id, winRate, itemWinRate]；有的海克斯没有（404）", "augment"),
    FileKind("item-details", "stats", "item-details/{id}.json", "200 KB",
             "item{...}, slots{1..6}, champions{all,slots}[championId, winRate, championWinRate], "
             "augments[augmentId, winRate, augmentWinRate]", "item"),
    FileKind("map-rankings", "stats", "map-rankings.json", "0.4 KB",
             "rows[]: id, sampleCount, occurrenceRate, blueWinRate, redWinRate, averageGameDuration"),
    FileKind("map-details", "stats", "map-details/{id}.json", "275 KB",
             "这张地图上的 map{...}, champions[], augments{all,stages}", "map"),
    FileKind("fun-stats", "stats", "fun-stats.json", "17 KB",
             "趣味榜单：hiddenGems, popularTraps, damageKings, bestDuos, strongestCounters ... 各 rows[10]"),
    FileKind("augment-rarity", "stats", "augment-rarity.json", "11 KB",
             "每轮出棱彩/黄金/白银的概率 stages{1..4}、相邻两轮的转移 transitions、四轮组合 sequences"),
    FileKind("champion-performance-averages", "stats", "champion-performance-averages.json", "0.6 KB",
             "averages{}：全部英雄场均数据（和 champion-details 的 champion.stats 同样的字段）"),
)

BY_KEY = {f.key: f for f in FILES}


def kind_of(spec: str) -> FileKind | None:
    """简称对应哪种文件（champion-details/157-single-augments 算 champion-single-augments）。"""
    name = spec.strip().strip("/").removesuffix(".json")
    first, _, rest = name.partition("/")
    if first == "champion-details" and rest.endswith("-single-augments"):
        return BY_KEY["champion-single-augments"]
    return BY_KEY.get(first)


def template_path(kind: FileKind, *, data_path: str, resource_path: str, dataset: str, locale: str) -> str:
    if kind.scope == "root":
        return kind.template
    if kind.scope == "resource":
        return f"{resource_path}/{locale}/resources/{kind.template}"
    return f"{data_path}/stats/{dataset}/{kind.template}"


def resolve(spec: str, *, data_path: str, resource_path: str, dataset: str, locale: str) -> str:
    """把命令行里写的文件换成服务器上的完整路径：

    - data/... 或 resources/... 开头：已经是完整路径，原样用
    - versions → data/versions.json
    - augments、items、champion-skills … → {resourcePath}/{locale}/resources/augments.json
    - champion-details/157、augment-rankings … → {dataPath}/stats/{dataset}/champion-details/157.json
    - 不认识的简称当成统计文件
    """
    spec = spec.strip().lstrip("/")
    if spec.startswith(("data/", "resources/")):
        return spec
    name = spec.removesuffix(".json")
    kind = kind_of(name)
    if kind is not None and kind.scope == "root":
        return kind.template
    if kind is not None and kind.scope == "resource":
        return f"{resource_path}/{locale}/resources/{name}.json"
    return f"{data_path}/stats/{dataset}/{name}.json"
