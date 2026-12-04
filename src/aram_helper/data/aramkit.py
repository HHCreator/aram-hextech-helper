"""ARAMKit 公开数据的读取与缓存。

数据都是 data.aramkit.cn 上的静态 JSON：

    data/versions.json                                   -> 最新版本和数据目录
    {dataPath}/stats/{all|high}/champion-rankings.json  -> 英雄 tier
    {dataPath}/stats/{all|high}/champion-details/{id}.json -> 该英雄的海克斯、召唤师技能、加点、出装数据
    {dataPath}/stats/{all|high}/augment-rankings.json   -> 全英雄通用海克斯数据（全阶段和分阶段）
    {resourcePath}/{locale}/resources/champions.json    -> 英雄名称、大乱斗平衡调整
    {resourcePath}/{locale}/resources/augments.json     -> 海克斯名称和品质
    {resourcePath}/{locale}/resources/items.json        -> 装备名称
    {resourcePath}/{locale}/resources/summoner-spells.json -> 召唤师技能名称
                                                           （有 zh-CN / zh-TW / en-US / ja-JP / ko-KR / pt-BR，
                                                            各语言的海克斯 id 相同）

dataPath / resourcePath 里带内容哈希，同一路径的内容不会变，所以程序运行期间
下载过一次就留在内存里；只有 versions.json 每小时检查一次。
不往硬盘写任何文件：程序关掉，数据就没了，下次启动重新下载。
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Iterable

import httpx

from aram_helper import __version__

from aram_helper.data.models import (
    MIN_AUGMENT_SAMPLE,
    AbilityChange,
    AugmentInfo,
    AugmentRating,
    AugmentStat,
    BalanceModifier,
    ChampionAugments,
    ChampionBalance,
    ChampionBuild,
    ChampionInfo,
    ChampionTier,
    CoreBuild,
    DataVersion,
    OptionStat,
)

logger = logging.getLogger(__name__)

DATA_ORIGIN = "https://data.aramkit.cn"
DATASETS = ("all", "high")
STAGES = (1, 2, 3, 4)
VERSIONS_TTL_S = 60 * 60
# ARAMKit 提供名称的语言
NAME_LOCALES = ("zh-CN", "zh-TW", "en-US", "ja-JP", "ko-KR", "pt-BR")
USER_AGENT = f"AramHextechHelper/{__version__} (+read-only stats viewer)"


class AramKitError(RuntimeError):
    pass


def name_locale_for(riot_locale: str | None) -> str | None:
    """把客户端的语言（例如 en_US、zh_TW）换成 ARAMKit 有名称数据的语言，没有就返回 None。"""
    if not riot_locale:
        return None
    lang, _, region = riot_locale.replace("-", "_").partition("_")
    lang, region = lang.lower(), region.upper()
    if lang == "zh":
        return "zh-TW" if region in ("TW", "HK", "MO") else "zh-CN"
    if lang == "en":
        return "en-US"
    exact = f"{lang}-{region}"
    if exact in NAME_LOCALES:
        return exact
    return next((loc for loc in NAME_LOCALES if loc.startswith(lang + "-")), None)


def normalize_dataset(dataset: str | None) -> str:
    return dataset if dataset in DATASETS else "all"


class AramKitClient:
    def __init__(
        self,
        *,
        http: httpx.Client | None = None,
        locale: str = "zh-CN",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._http = http or httpx.Client(
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={
                "accept": "application/json",
                "user-agent": USER_AGENT,
                "referer": "https://aramkit.cn/",
            },
            follow_redirects=True,
        )
        self._locale = locale
        self._clock = clock
        self._lock = threading.RLock()
        self._memory: dict[str, Any] = {}
        self._version: DataVersion | None = None
        self._version_checked_at = 0.0

    # ---- 底层取数 -------------------------------------------------------

    def _get_json(self, path: str) -> Any:
        url = f"{DATA_ORIGIN}/{path.lstrip('/')}"
        try:
            response = self._http.get(url)
        except httpx.HTTPError as exc:
            raise AramKitError(f"连接 ARAMKit 失败：{exc}") from exc
        if response.status_code != 200:
            raise AramKitError(f"ARAMKit 返回 HTTP {response.status_code}：{path}")
        try:
            return response.json()
        except ValueError as exc:
            raise AramKitError(f"ARAMKit 返回的不是 JSON：{path}") from exc

    def _immutable(self, path: str) -> Any:
        """内容哈希路径下的文件：每个只下载一次，之后从内存取。"""
        with self._lock:
            if path not in self._memory:
                self._memory[path] = self._get_json(path)
            return self._memory[path]

    # ---- 版本 -----------------------------------------------------------

    def version(self, *, force: bool = False) -> DataVersion:
        with self._lock:
            now = self._clock()
            if not force and self._version and now - self._version_checked_at < VERSIONS_TTL_S:
                return self._version
            try:
                payload = self._get_json("data/versions.json")
            except AramKitError:
                # 已经在用的数据还在内存里，检查新版本失败就继续用它
                if self._version is None:
                    raise
                logger.warning("检查 ARAMKit 新版本失败，继续使用 %s", self._version.version)
                self._version_checked_at = now
                return self._version
            self._version = _parse_version(payload)
            self._version_checked_at = now
            return self._version

    # ---- 名称资源 -------------------------------------------------------

    def _resource(self, name: str) -> dict[str, Any]:
        v = self.version()
        return self._immutable(f"{v.resource_path}/{self._locale}/resources/{name}.json")

    def champions(self) -> dict[int, ChampionInfo]:
        raw = self._resource("champions")
        return {
            int(key): ChampionInfo(
                id=int(key),
                name=row.get("name", key),
                title=row.get("title", ""),
                slug=row.get("slug", ""),
                riot_id=row.get("riotId", ""),
                icon=_asset(row.get("icon")),
            )
            for key, row in raw.items()
        }

    def augments(self) -> dict[int, AugmentInfo]:
        raw = self._resource("augments")
        return {
            int(key): AugmentInfo(
                id=int(key),
                name=row.get("name", key),
                rarity=row.get("rarity", "silver"),
                slug=row.get("slug", ""),
                icon=_asset(row.get("icon")),
            )
            for key, row in raw.items()
        }

    def champion_balance(self, champion_id: int) -> ChampionBalance:
        """英雄在大乱斗里的平衡调整（整体数值和技能改动），没有调整时返回空的。"""
        row = self._resource("champions").get(str(int(champion_id))) or {}
        balance = row.get("balance") or {}
        modifiers = []
        for m in balance.get("modifiers") or []:
            try:
                modifiers.append(BalanceModifier(str(m["key"]), str(m.get("unit", "percent")), float(m["value"])))
            except (KeyError, TypeError, ValueError):
                continue
        changes = []
        for c in balance.get("abilityChanges") or []:
            if not isinstance(c, dict):
                continue
            lines = tuple(str(line) for line in c.get("lines") or [] if line)
            changes.append(AbilityChange(str(c.get("key") or ""), str(c.get("ability") or ""), lines))
        return ChampionBalance(tuple(modifiers), tuple(changes))

    def item_names(self) -> dict[int, str]:
        raw = self._resource("items")
        return {int(key): row.get("name", key) for key, row in raw.items() if isinstance(row, dict)}

    def summoner_spell_names(self) -> dict[int, str]:
        raw = self._resource("summoner-spells")
        return {int(key): row.get("name", key) for key, row in raw.items() if isinstance(row, dict)}

    def augment_names(self, locale: str) -> dict[int, str]:
        """某种语言的海克斯名称（id -> 名称），用来匹配非中文游戏里的卡片标题。"""
        if locale == self._locale:
            return {aid: info.name for aid, info in self.augments().items()}
        if locale not in NAME_LOCALES:
            raise AramKitError(f"ARAMKit 没有 {locale} 的名称数据")
        v = self.version()
        raw = self._immutable(f"{v.resource_path}/{locale}/resources/augments.json")
        return {int(key): row.get("name", key) for key, row in raw.items() if isinstance(row, dict)}

    # ---- 统计 -----------------------------------------------------------

    def _stats(self, dataset: str, name: str) -> Any:
        v = self.version()
        return self._immutable(f"{v.data_path}/stats/{normalize_dataset(dataset)}/{name}")

    def champion_tiers(self, dataset: str = "all") -> list[ChampionTier]:
        """全部英雄的 tier，按排名从高到低。"""
        champions = self.champions()
        rows = self._stats(dataset, "champion-rankings.json").get("rows", [])
        result = []
        for row in rows:
            info = champions.get(int(row["id"]))
            if info is None:
                continue
            result.append(
                ChampionTier(
                    champion=info,
                    tier=row.get("tier", ""),
                    rank=int(row.get("rank", 9999)),
                    win_rate=row.get("winRate"),
                    pick_rate=row.get("pickRate"),
                    sample_count=row.get("sampleCount"),
                )
            )
        result.sort(key=lambda t: t.rank)
        return result

    def champion_tier_map(self, dataset: str = "all") -> dict[int, ChampionTier]:
        return {t.champion.id: t for t in self.champion_tiers(dataset)}

    def champion_augments(
        self, champion_id: int, dataset: str = "all", stage: int | None = None
    ) -> ChampionAugments:
        """某英雄拿每个海克斯的数据。stage 为 1~4 时取对应那一轮选择的数据。"""
        detail = self._stats(dataset, f"champion-details/{int(champion_id)}.json")
        augments = detail.get("augments") or {}
        if stage in STAGES:
            rows = (augments.get("stages") or {}).get(str(stage)) or []
        else:
            stage = None
            rows = augments.get("all") or []
        champion = detail.get("champion") or {}
        stats = {}
        for row in rows:
            stat = AugmentStat(
                augment_id=int(row["id"]),
                tier=row.get("tier", ""),
                rank=int(row.get("rank", 9999)),
                win_rate=row.get("winRate"),
                pick_rate=row.get("pickRate"),
                sample_count=row.get("sampleCount"),
                global_tier=row.get("augmentTier", ""),
                global_win_rate=row.get("augmentWinRate"),
                available_stages=tuple(row.get("availableStages") or ()),
            )
            stats[stat.augment_id] = stat
        return ChampionAugments(
            champion_id=int(champion_id),
            dataset=normalize_dataset(dataset),
            stage=stage,
            champion_tier=champion.get("tier", ""),
            champion_win_rate=(champion.get("stats") or {}).get("winRate"),
            stats=stats,
        )

    def champion_build(self, champion_id: int, dataset: str = "all") -> ChampionBuild:
        """某英雄的召唤师技能、技能加点和最优核心出装（都按 ARAMKit 的排名，第一个最好）。"""
        detail = self._stats(dataset, f"champion-details/{int(champion_id)}.json")
        champion_win_rate = ((detail.get("champion") or {}).get("stats") or {}).get("winRate")
        spell_names = self.summoner_spell_names()
        item_names = self.item_names()

        def ids_of(rows: Any) -> tuple[int, ...]:
            return tuple(int(r["id"]) for r in rows or [] if isinstance(r, dict) and "id" in r)

        def option(row: dict[str, Any], ids: tuple[int, ...], names: dict[int, str]) -> OptionStat:
            return OptionStat(
                names=tuple(names.get(i, str(i)) for i in ids),
                win_rate=row.get("winRate"),
                pick_rate=row.get("pickRate"),
                sample_count=row.get("sampleCount"),
                ids=ids,
            )

        summoners = tuple(
            option(row, ids_of(row.get("spells")), spell_names)
            for row in _ranked(detail.get("summoners"))
        )
        skills = tuple(
            OptionStat(
                names=tuple(k.strip() for k in str(row.get("order") or "").split(">") if k.strip()),
                win_rate=row.get("winRate"),
                pick_rate=row.get("pickRate"),
                sample_count=row.get("sampleCount"),
            )
            for row in _ranked(detail.get("skills"))
            if row.get("order")
        )
        core = None
        archetypes = _ranked(((detail.get("builds") or {}).get("filtered") or {}).get("archetypes"))
        profiles = _ranked(archetypes[0].get("profiles")) if archetypes else []
        if profiles:
            profile = profiles[0]
            routes = _ranked(profile.get("routes"))
            route = routes[0] if routes else {}
            starters = _ranked(route.get("starters"))
            boots = _ranked(route.get("boots"))
            later = _ranked(route.get("laterItems"))
            core = CoreBuild(
                archetype=str(archetypes[0].get("key") or ""),
                items=option(profile, ids_of(profile.get("itemSet")), item_names),
                starters=option(starters[0], ids_of(starters[0].get("items")), item_names) if starters else None,
                boots=option(boots[0], ids_of([boots[0].get("item")]), item_names) if boots else None,
                later=tuple(option(row, ids_of([row.get("item")]), item_names) for row in later[:3]),
            )
        return ChampionBuild(int(champion_id), champion_win_rate, summoners, skills, core)

    def global_augment_stats(self, dataset: str = "all", stage: int | None = None) -> dict[int, dict[str, Any]]:
        """全英雄通用的海克斯数据；stage 为 1~4 时取那一阶段的。"""
        payload = self._stats(dataset, "augment-rankings.json")
        rows = (payload.get("stages") or {}).get(str(stage)) if stage in STAGES else payload.get("all")
        return {int(row["id"]): row for row in rows or []}

    def rate_augments(
        self,
        champion_id: int,
        augment_ids: Iterable[int],
        dataset: str = "all",
        stage: int | None = None,
    ) -> list[AugmentRating]:
        """给海克斯选择界面上的几张卡打分，顺序与传入顺序一致。"""
        catalog = self.augments()
        per_champion = self.champion_augments(champion_id, dataset, stage)
        global_stats: dict[int, dict[str, Any]] | None = None
        ratings = []
        for augment_id in augment_ids:
            info = catalog.get(int(augment_id)) or AugmentInfo(
                id=int(augment_id), name=str(augment_id), rarity="", slug="", icon=""
            )
            stat = per_champion.stats.get(info.id)
            if stat is not None:
                ratings.append(
                    AugmentRating(
                        augment=info,
                        source="champion",
                        tier=stat.tier,
                        rank=stat.rank,
                        win_rate=stat.win_rate,
                        pick_rate=stat.pick_rate,
                        sample_count=stat.sample_count,
                        champion_win_rate=per_champion.champion_win_rate,
                        low_sample=stat.low_sample,
                    )
                )
                continue
            if global_stats is None:
                global_stats = self.global_augment_stats(dataset, per_champion.stage)
            row = global_stats.get(info.id)
            if row is not None:
                ratings.append(
                    AugmentRating(
                        augment=info,
                        source="global",
                        tier=row.get("tier", ""),
                        rank=row.get("rank"),
                        win_rate=row.get("winRate"),
                        pick_rate=row.get("pickRate"),
                        sample_count=row.get("sampleCount"),
                        low_sample=(row.get("sampleCount") or 0) < MIN_AUGMENT_SAMPLE,
                    )
                )
            else:
                ratings.append(
                    AugmentRating(
                        augment=info, source="none", tier="", rank=None,
                        win_rate=None, pick_rate=None, sample_count=None,
                    )
                )
        return ratings

    def close(self) -> None:
        self._http.close()


def _ranked(rows: Any) -> list[dict[str, Any]]:
    """按 ARAMKit 给的 rank 从好到差排好（没有 rank 的放最后）。"""
    if not isinstance(rows, list):
        return []
    rows = [r for r in rows if isinstance(r, dict)]
    return sorted(rows, key=lambda r: r.get("rank") if isinstance(r.get("rank"), (int, float)) else 1e9)


def _parse_version(payload: Any) -> DataVersion:
    versions = payload.get("versions") if isinstance(payload, dict) else None
    if not versions:
        raise AramKitError("versions.json 格式不对")
    latest = next((v for v in versions if v.get("version") == payload.get("latest")), versions[0])
    if not latest.get("dataPath") or not latest.get("resourcePath"):
        raise AramKitError("versions.json 缺少数据路径")
    return DataVersion(
        version=str(latest["version"]),
        data_path=latest["dataPath"],
        resource_path=latest["resourcePath"],
        data_date=str(latest.get("dataDate", "")),
    )


def _asset(path: str | None) -> str:
    if not path:
        return ""
    if path.startswith(("http://", "https://")):
        return path
    return f"{DATA_ORIGIN}/{path.lstrip('/')}"
