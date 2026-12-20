"""数据层用到的不可变数据结构。胜率、选取率都是 0~1 的小数。"""

from __future__ import annotations

from dataclasses import dataclass, field

from aram_helper.i18n import N_, tr

RARITY_LABEL = {"prismatic": N_("棱彩"), "gold": N_("黄金"), "silver": N_("白银")}

# 样本太少时胜率波动很大：少于这么多场的数据仍然显示，但标上“样本少”。
# 和 ARAMKit 网站的默认设置一样（显示设置 → 低样本过滤：少于 200 场；没有场次的不算）。
LOW_SAMPLE_GAMES = 200
MIN_AUGMENT_SAMPLE = LOW_SAMPLE_GAMES


@dataclass(frozen=True)
class DataVersion:
    version: str
    data_path: str
    resource_path: str
    data_date: str


@dataclass(frozen=True)
class DataStatus:
    """ARAMKit 数据现在的情况，给主窗口显示（不会触发网络请求）。"""

    version: str = ""   # 正在用的数据版本，例如 16.23；还没加载成功时为空
    source: str = ""    # 正在用的数据地址，例如 data.aramkit.com
    error: str = ""     # 最近一次加载失败的原因；之后加载成功了就清空


@dataclass(frozen=True)
class ChampionInfo:
    """ARAMKit 的英雄名称数据。注意 zh-CN 里 title 是英雄名（亚索）、name 是称号（疾风剑豪），
    其他语言反过来（name 是 Yasuo、title 是 the Unforgiven）；要显示英雄名用 display_name。"""

    id: int
    name: str
    title: str
    slug: str
    riot_id: str
    icon: str
    locale: str = "zh-CN"   # 这份名称是哪种语言的

    @property
    def display_name(self) -> str:
        """英雄名：亚索 / Yasuo。"""
        if self.locale == "zh-CN":
            return self.title or self.name
        return self.name or self.title

    @property
    def epithet(self) -> str:
        """称号：疾风剑豪 / the Unforgiven。"""
        return self.name if self.locale == "zh-CN" else self.title


@dataclass(frozen=True)
class AugmentInfo:
    id: int
    name: str
    rarity: str
    slug: str
    icon: str

    @property
    def rarity_label(self) -> str:
        return tr(RARITY_LABEL[self.rarity]) if self.rarity in RARITY_LABEL else self.rarity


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

    pick_rate 是 ARAMKit 的“选取率”：全阶段数据里是这个英雄的对局中有多少局拿了这张卡
    （一局能拿 4 张，所以各张加起来约 380%）；分阶段数据里是这一次选择中选它的比例（各张加起来 100%）。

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
    def gain(self) -> float | None:
        """收益率：这个英雄拿这张卡时的胜率，比这个英雄的平均胜率高多少（和 ARAMKit 网站上的“收益率”一样）。

        分阶段的数据也是和英雄的整体平均胜率比。只有英雄专属数据才有；通用数据是全英雄的胜率，
        和这个英雄的平均胜率比没有意义，返回 None。
        """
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


# ---- 大乱斗平衡调整 -------------------------------------------------------------

MODIFIER_LABEL = {
    "damageDealt": N_("造成伤害"),
    "damageTaken": N_("承受伤害"),
    "abilityHaste": N_("技能急速"),
    "attackSpeed": N_("攻击速度"),
    "energyRegen": N_("能量回复"),
    "healing": N_("治疗效果"),
    "shielding": N_("护盾效果"),
    "tenacity": N_("韧性"),
}
# 数值越小越好的调整（承受伤害 -10% 是加强）
LOWER_IS_BETTER = frozenset({"damageTaken"})


@dataclass(frozen=True)
class BalanceModifier:
    """英雄在大乱斗里的整体数值调整，例如造成伤害 -5%。"""

    key: str
    unit: str      # percent（value 是小数，0.05 = 5%）或 number
    value: float

    @property
    def label(self) -> str:
        return tr(MODIFIER_LABEL[self.key]) if self.key in MODIFIER_LABEL else self.key

    @property
    def value_text(self) -> str:
        if self.unit == "percent":
            return f"{round(self.value * 100, 1):+g}%"   # +10%、-5%、+2.5%
        return f"{self.value:+g}"

    @property
    def text(self) -> str:
        return f"{self.label} {self.value_text}"

    @property
    def is_buff(self) -> bool:
        return self.value < 0 if self.key in LOWER_IS_BETTER else self.value > 0


@dataclass(frozen=True)
class AbilityChange:
    """某个技能在大乱斗里的改动。"""

    key: str                  # P / Q / W / E / R
    ability: str              # 技能名，例如「风之障壁」
    lines: tuple[str, ...]    # 每一条改动，例如「冷却时间改为 27 / 25 / ...（原为 ...）。」


@dataclass(frozen=True)
class ChampionBalance:
    modifiers: tuple[BalanceModifier, ...] = ()
    ability_changes: tuple[AbilityChange, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.modifiers and not self.ability_changes


# ---- 召唤师技能、技能加点、出装 ------------------------------------------------

ARCHETYPE_LABEL = {
    "crit": N_("暴击"),
    "bruiser": N_("战士"),
    "ad": "AD",
    "on_hit": N_("特效"),
    "ap": "AP",
    "tank": N_("坦克"),
    "lethality": N_("穿甲"),
    "hybrid": N_("混伤"),
    "utility": N_("功能"),
}


@dataclass(frozen=True)
class OptionStat:
    """一种选择（一组召唤师技能、一种加点顺序、一套装备）的数据。"""

    names: tuple[str, ...]          # 召唤师技能名 / 技能键位（E、Q、W）/ 装备名
    win_rate: float | None
    pick_rate: float | None
    sample_count: int | None = None
    ids: tuple[int, ...] = ()       # 召唤师技能或装备的 id（技能加点没有）
    icons: tuple[str, ...] = ()     # 和 ids 一一对应的图标地址（ARAMKit 数据服务器上的小图；没有的是空字符串）

    @property
    def low_sample(self) -> bool:
        """样本太少（少于 LOW_SAMPLE_GAMES 场），和 ARAMKit 网站上打“!”低样本警告的是同一批。"""
        return self.sample_count is not None and self.sample_count < LOW_SAMPLE_GAMES

    def gain(self, champion_win_rate: float | None) -> float | None:
        """比这个英雄的平均胜率高多少（ARAMKit 叫“收益率”）。"""
        if self.win_rate is None or champion_win_rate is None:
            return None
        return self.win_rate - champion_win_rate


@dataclass(frozen=True)
class CoreBuild:
    """ARAMKit 的一套核心出装：某一类出装（暴击、坦克……）里的一套核心三件。

    items.pick_rate 是这一类出装里有多少局出的是这一套（和 ARAMKit 网站一样）；
    这一类出装本身占这个英雄多少局在 archetype_pick_rate。
    """

    archetype: str                  # crit
    items: OptionStat               # 核心三件
    starters: OptionStat | None = None   # 出门装
    boots: OptionStat | None = None      # 鞋子（id 0 表示不买鞋）
    later: tuple[OptionStat, ...] = ()   # 核心之后常补的装备
    rank: int = 1                        # 在这一类出装里排第几
    archetype_win_rate: float | None = None
    archetype_pick_rate: float | None = None

    @property
    def archetype_label(self) -> str:
        return tr(ARCHETYPE_LABEL[self.archetype]) if self.archetype in ARCHETYPE_LABEL else self.archetype

    @property
    def key(self) -> tuple[str, tuple[int, ...]]:
        """认出“同一套出装”用（数据更新后排名可能变，流派和三件装备不变）。"""
        return self.archetype, self.items.ids


@dataclass(frozen=True)
class ChampionBuild:
    champion_id: int
    champion_win_rate: float | None
    summoners: tuple[OptionStat, ...] = ()
    skills: tuple[OptionStat, ...] = ()
    # 全部核心出装：按 ARAMKit 的流派排名，同一流派里再按这一套的排名；第一套就是“最优核心出装”
    cores: tuple[CoreBuild, ...] = ()

    @property
    def core(self) -> CoreBuild | None:
        """最优核心出装（ARAMKit 排第一的流派里排第一的一套）。"""
        return self.cores[0] if self.cores else None

    @property
    def archetypes(self) -> tuple[str, ...]:
        """有哪些流派，按 ARAMKit 的排名。"""
        return tuple(dict.fromkeys(c.archetype for c in self.cores))



# ---- 装备和海克斯联动 ------------------------------------------------------------


@dataclass(frozen=True)
class ItemInfo:
    id: int
    name: str
    boots: bool = False   # 鞋子：一个人只出一双，已经有鞋时不再推荐别的鞋


@dataclass(frozen=True)
class Synergy:
    """一张海克斯卡和一件装备 / 另一个海克斯的联动。

    value 是“联动值”：两样一起时的胜率，比各自单独时的胜率加起来多出多少（小数，0.03 = 3%）。
    正数是配合得好，负数是互相拖后腿。算法见 data/synergy.py。
    """

    kind: str                       # "item" 装备 / "augment" 海克斯
    id: int
    name: str
    value: float
    win_rate: float | None = None   # 两样一起时的胜率
    sample_count: int | None = None
    scope: str = "global"           # "global" 全英雄数据 / "champion" 这个英雄自己的数据


@dataclass(frozen=True)
class CardSynergy:
    """海克斯选择界面上一张卡的联动，分成“已有”和“可以去配”两部分。"""

    augment_id: int
    active: tuple[Synergy, ...] = ()     # 和身上已有的装备、这局已选的海克斯（好的在前，拖后腿的在后）
    items: tuple[Synergy, ...] = ()      # 还没有、可以去出的装备
    augments: tuple[Synergy, ...] = ()   # 之后几次选择可以去配的海克斯

    @property
    def empty(self) -> bool:
        return not self.active and not self.items and not self.augments
