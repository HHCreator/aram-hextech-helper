"""小窗里显示的英雄攻略：大乱斗平衡调整、召唤师技能、技能加点、出装。不依赖 Qt，方便测试。

数据全部来自 ARAMKit，和它网站上英雄页的“海克斯大乱斗调整”“最优召唤师技能”“最优技能加点”
“最优核心出装”是同一份。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from aram_helper.data import AramKitClient, AramKitError
from aram_helper.data.models import ChampionBalance, ChampionBuild
from aram_helper.i18n import tr

logger = logging.getLogger(__name__)

# 出装数据没加载出来时，隔这么久再试
RETRY_S = 30.0
# 最多记住几个英雄的攻略（每局只用到自己的英雄，长时间开着也不越攒越多）
CACHE_SIZE = 8


@dataclass(frozen=True)
class ChampionGuide:
    champion_id: int
    name: str                        # 英雄名，例如「亚索」
    tier: str = ""
    win_rate: float | None = None
    balance: ChampionBalance = ChampionBalance()
    build: ChampionBuild | None = None
    error: str = ""                  # 出装等数据没加载出来时的原因
    data_version: str = ""           # ARAMKit 数据版本，例如 16.23
    icon: str = ""                   # 英雄头像的地址


class GuideBook:
    """按英雄缓存攻略（数据版本变了才重新整理），只留最近用过的 CACHE_SIZE 个。"""

    def __init__(self, aramkit: AramKitClient, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._aramkit = aramkit
        self._clock = clock
        self._cache: dict[tuple[int, str], tuple[ChampionGuide, float]] = {}
        self._last_error = ""

    def guide(self, champion_id: int) -> ChampionGuide | None:
        if champion_id <= 0:
            return None
        try:
            version = self._aramkit.version().version
            key = (champion_id, version)
            cached = self._cache.pop(key, None)
            if cached is None or (cached[0].error and self._clock() - cached[1] >= RETRY_S):
                cached = (self._make(champion_id, version), self._clock())
            self._cache[key] = cached   # 放到最后：最近用过的
            while len(self._cache) > CACHE_SIZE:
                del self._cache[next(iter(self._cache))]
            self._last_error = ""
            return cached[0]
        except AramKitError as exc:
            if str(exc) != self._last_error:   # 对局中每秒都会问一次，同样的错误只记一次
                logger.info(tr("英雄攻略加载失败：%s"), exc)
                self._last_error = str(exc)
            return None

    def _make(self, champion_id: int, version: str) -> ChampionGuide:
        info = self._aramkit.champions().get(champion_id)
        name = info.display_name if info else tr("英雄 {id}", id=champion_id)
        tier = self._aramkit.champion_tier_map().get(champion_id)
        balance = self._aramkit.champion_balance(champion_id)
        build, error = None, ""
        try:
            build = self._aramkit.champion_build(champion_id)
        except AramKitError as exc:
            error = str(exc)
            logger.info(tr("%s 的出装数据加载失败：%s"), name, exc)
        return ChampionGuide(
            champion_id=champion_id,
            name=name,
            tier=tier.tier if tier else "",
            win_rate=tier.win_rate if tier else (build.champion_win_rate if build else None),
            balance=balance,
            build=build,
            error=error,
            data_version=version,
            icon=info.icon if info else "",
        )
