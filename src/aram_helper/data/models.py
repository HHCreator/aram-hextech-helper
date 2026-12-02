"""数据层用到的不可变数据结构。胜率、选取率都是 0~1 的小数。"""

from __future__ import annotations

from dataclasses import dataclass, field

RARITY_LABEL = {"prismatic": "棱彩", "gold": "黄金", "silver": "白银"}

# ARAMKit 对海克斯的统计在样本太少时波动很大；低于这个样本量的数据仍然返回，但打上标记。
MIN_AUGMENT_SAMPLE = 200


@dataclass(frozen=True)
class DataVersion:
    version: str
    data_path: str
    resource_path: str
    data_date: str


@dataclass(frozen=True)
class ChampionInfo:
    id: int
    name: str
    title: str
    slug: str
    riot_id: str
    icon: str


@dataclass(frozen=True)
class AugmentInfo:
    id: int
    name: str
    rarity: str
    slug: str
    icon: str

    @property
    def rarity_label(self) -> str:
        return RARITY_LABEL.get(self.rarity, self.rarity)


@dataclass(frozen=True)
class ChampionTier:
    """一个英雄在海克斯大乱斗里的整体强度。"""

    champion: ChampionInfo
    tier: str
    rank: int
    win_rate: float | None
    pick_rate: float | None
    sample_count: int | None


@dataclass(frozen=True)
class AugmentStat:
    """某个英雄拿某个海克斯时的数据（来自英雄详情）。"""

    augment_id: int
    tier: str
    rank: int
    win_rate: float | None
    pick_rate: float | None
    sample_count: int | None
    global_tier: str = ""
    global_win_rate: float | None = None
    available_stages: tuple[int, ...] = ()

    @property
    def low_sample(self) -> bool:
        return (self.sample_count or 0) < MIN_AUGMENT_SAMPLE


@dataclass(frozen=True)
class AugmentRating:
    """海克斯选择界面上一张卡的评级结果。

    source:
      - "champion": 有这个英雄的专属数据
      - "global":   英雄没有这张卡的数据，退回全英雄通用数据
      - "none":     两边都没有数据
    """

    augment: AugmentInfo
    source: str
    tier: str
    rank: int | None
    win_rate: float | None
    pick_rate: float | None
    sample_count: int | None
    champion_win_rate: float | None = None
    low_sample: bool = False

    @property
    def win_rate_delta(self) -> float | None:
        """相对该英雄平均胜率的提升，只有英雄专属数据才有意义。"""
        if self.source != "champion" or self.win_rate is None or self.champion_win_rate is None:
            return None
        return self.win_rate - self.champion_win_rate


@dataclass(frozen=True)
class ChampionAugments:
    champion_id: int
    dataset: str
    stage: int | None
    champion_tier: str
    champion_win_rate: float | None
    stats: dict[int, AugmentStat] = field(default_factory=dict)
