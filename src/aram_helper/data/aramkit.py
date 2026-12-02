"""ARAMKit 公开数据的读取与缓存。

数据都是 data.aramkit.cn 上的静态 JSON：

    data/versions.json                                   -> 最新版本和数据目录
    {dataPath}/stats/{all|high}/champion-rankings.json  -> 英雄 tier
    {dataPath}/stats/{all|high}/champion-details/{id}.json -> 该英雄的海克斯数据
    {dataPath}/stats/{all|high}/augment-rankings.json   -> 全英雄通用海克斯数据
    {resourcePath}/{locale}/resources/champions.json    -> 英雄名称
    {resourcePath}/{locale}/resources/augments.json     -> 海克斯名称和品质

dataPath / resourcePath 里带内容哈希，同一路径的内容不会变，所以下载过一次就
永久缓存在本地；只有 versions.json 每小时检查一次。网络不通时退回本地缓存。
缓存放在用户目录（%LOCALAPPDATA%），不需要管理员权限，也不碰游戏目录。
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable

import httpx

from aram_helper.data.models import (
    MIN_AUGMENT_SAMPLE,
    AugmentInfo,
    AugmentRating,
    AugmentStat,
    ChampionAugments,
    ChampionInfo,
    ChampionTier,
    DataVersion,
)

logger = logging.getLogger(__name__)

DATA_ORIGIN = "https://data.aramkit.cn"
DATASETS = ("all", "high")
STAGES = (1, 2, 3, 4)
VERSIONS_TTL_S = 60 * 60
USER_AGENT = "AramHextechHelper/0.1 (+read-only stats viewer)"


class AramKitError(RuntimeError):
    pass


def normalize_dataset(dataset: str | None) -> str:
    return dataset if dataset in DATASETS else "all"


class DiskCache:
    """把 JSON 按相对路径存到磁盘。root 为 None 时只用内存。"""

    _SAFE = re.compile(r"[^A-Za-z0-9._\-/]")

    def __init__(self, root: Path | None) -> None:
        self.root = root

    def _file(self, key: str) -> Path | None:
        if self.root is None:
            return None
        safe = self._SAFE.sub("_", key).strip("/")
        if ".." in safe.split("/"):
            raise ValueError(f"非法缓存键：{key}")
        return self.root / safe

    def read(self, key: str) -> Any | None:
        path = self._file(key)
        if path is None or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("缓存文件损坏，忽略：%s", path)
            return None

    def write(self, key: str, value: Any) -> None:
        path = self._file(key)
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            logger.warning("写缓存失败：%s", path, exc_info=True)


class AramKitClient:
    def __init__(
        self,
        *,
        http: httpx.Client | None = None,
        cache_dir: Path | None = None,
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
        self._disk = DiskCache(cache_dir)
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
        """内容哈希路径下的文件：内存 → 磁盘 → 网络，取到后永久缓存。"""
        with self._lock:
            if path in self._memory:
                return self._memory[path]
            value = self._disk.read(path)
            if value is None:
                value = self._get_json(path)
                self._disk.write(path, value)
            self._memory[path] = value
            return value

    # ---- 版本 -----------------------------------------------------------

    def version(self, *, force: bool = False) -> DataVersion:
        with self._lock:
            now = self._clock()
            if not force and self._version and now - self._version_checked_at < VERSIONS_TTL_S:
                return self._version
            try:
                payload = self._get_json("data/versions.json")
                self._disk.write("data/versions.json", payload)
            except AramKitError:
                payload = self._disk.read("data/versions.json")
                if payload is None:
                    if self._version:
                        return self._version
                    raise
                logger.warning("ARAMKit 暂时连不上，使用本地缓存的数据版本")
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

    def global_augment_stats(self, dataset: str = "all") -> dict[int, dict[str, Any]]:
        payload = self._stats(dataset, "augment-rankings.json")
        return {int(row["id"]): row for row in payload.get("all") or []}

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
                global_stats = self.global_augment_stats(dataset)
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
