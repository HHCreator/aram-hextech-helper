"""把选人会话整理成“这局能拿到哪些英雄、各自什么 tier”。

只读取英雄 id，不读召唤师名字等个人信息。

大乱斗里能拿到的英雄有三种来源：
  - mine:     自己当前的英雄
  - bench:    替补席上的英雄（点一下就能换）
  - teammate: 队友手里的英雄（可以发起交换）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from aram_helper.data.models import ChampionBalance, ChampionTier
from aram_helper.i18n import N_, tr

# 海克斯大乱斗的队列 id / 模式名（参考 hex-helper、aramgg_client）
MAYHEM_QUEUE_IDS = frozenset({2400, 2401, 2402})
MAYHEM_GAME_MODES = ("KIWI", "MAYHEM")

SOURCE_LABEL = {"mine": N_("我的"), "bench": N_("替补"), "teammate": N_("队友")}
_SOURCE_ORDER = {"mine": 0, "bench": 1, "teammate": 2}


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class QueueInfo:
    queue_id: int
    game_mode: str
    is_mayhem: bool


def parse_queue(gameflow_session: Mapping[str, Any]) -> QueueInfo:
    game_data = gameflow_session.get("gameData") or {}
    queue = game_data.get("queue") or {}
    queue_id = _int(queue.get("id"))
    game_mode = str((gameflow_session.get("map") or {}).get("gameMode") or queue.get("gameMode") or "").upper()
    is_mayhem = queue_id in MAYHEM_QUEUE_IDS or any(m in game_mode for m in MAYHEM_GAME_MODES)
    return QueueInfo(queue_id, game_mode, is_mayhem)


@dataclass(frozen=True)
class ChampSelectState:
    my_champion_id: int
    teammate_champion_ids: tuple[int, ...]
    bench_champion_ids: tuple[int, ...]


def parse_session(session: Mapping[str, Any]) -> ChampSelectState:
    local_cell = session.get("localPlayerCellId")
    mine = 0
    teammates: list[int] = []
    for member in session.get("myTeam") or []:
        if not isinstance(member, Mapping):
            continue
        cid = _int(member.get("championId")) or _int(member.get("championPickIntent"))
        if cid <= 0:
            continue
        if local_cell is not None and member.get("cellId") == local_cell:
            mine = cid
        else:
            teammates.append(cid)
    bench = [
        _int(row.get("championId"))
        for row in session.get("benchChampions") or []
        if isinstance(row, Mapping) and _int(row.get("championId")) > 0
    ]
    return ChampSelectState(mine, tuple(teammates), tuple(bench))


@dataclass(frozen=True)
class TierRow:
    champion_id: int
    name: str          # 例如「亚索」（英文界面是 Yasuo）
    title: str         # 例如「疾风剑豪」（英文界面是 the Unforgiven）
    tier: str          # S/A/B/C/D，没有数据时为空
    rank: int | None
    win_rate: float | None
    source: str        # mine / bench / teammate
    balance: ChampionBalance = ChampionBalance()   # 大乱斗平衡调整
    icon: str = ""     # 英雄头像的地址（ARAMKit 数据服务器上的 128×128 小图）；不知道时为空

    @property
    def source_label(self) -> str:
        return tr(SOURCE_LABEL[self.source]) if self.source in SOURCE_LABEL else self.source


def build_rows(
    state: ChampSelectState,
    tiers: Mapping[int, ChampionTier],
    balances: Mapping[int, ChampionBalance] | None = None,
) -> list[TierRow]:
    """生成要显示的行：自己的英雄放第一行，其余按胜率从高到低。"""
    balances = balances or {}
    sources: dict[int, str] = {}
    if state.my_champion_id:
        sources[state.my_champion_id] = "mine"
    for cid in state.bench_champion_ids:
        sources.setdefault(cid, "bench")
    for cid in state.teammate_champion_ids:
        sources.setdefault(cid, "teammate")

    rows = []
    for cid, source in sources.items():
        tier = tiers.get(cid)
        if tier is not None:
            rows.append(TierRow(cid, tier.champion.display_name, tier.champion.epithet, tier.tier,
                                tier.rank, tier.win_rate, source, balances.get(cid, ChampionBalance()),
                                tier.champion.icon))
        else:
            rows.append(TierRow(cid, tr("英雄 {id}", id=cid), "", "", None, None, source,
                                balances.get(cid, ChampionBalance())))

    def key(row: TierRow) -> tuple:
        return (row.source != "mine", -(row.win_rate if row.win_rate is not None else -1), _SOURCE_ORDER[row.source])

    rows.sort(key=key)
    return rows
