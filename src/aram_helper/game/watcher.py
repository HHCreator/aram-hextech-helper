"""轮询客户端状态，生成界面要显示的快照。不依赖 Qt，方便测试。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from aram_helper.data import AramKitClient, AramKitError
from aram_helper.game.champ_select import QueueInfo, TierRow, build_rows, parse_queue, parse_session
from aram_helper.game.lcu import LcuClient, LcuCredentials, LcuError, find_credentials

logger = logging.getLogger(__name__)

# 找不到客户端时，隔这么久再扫一次目录（扫盘比较慢，没必要每秒扫）
DISCOVERY_RETRY_S = 5.0

PHASE_TEXT = {
    "None": "客户端已连接，等待进入选人",
    "Lobby": "在房间里，等待进入选人",
    "Matchmaking": "正在排队",
    "ReadyCheck": "找到对局，等待接受",
    "InProgress": "对局进行中",
    "GameStart": "正在进入游戏",
    "Reconnect": "等待重新连接",
    "WaitingForStats": "对局结束",
    "PreEndOfGame": "对局结束",
    "EndOfGame": "对局结束",
}


@dataclass(frozen=True)
class Snapshot:
    connected: bool
    phase: str
    status: str
    rows: tuple[TierRow, ...] = ()
    queue: QueueInfo | None = None
    data_version: str = ""
    errors: tuple[str, ...] = field(default=())

    @property
    def in_champ_select(self) -> bool:
        return self.phase == "ChampSelect"


class ChampSelectWatcher:
    def __init__(
        self,
        aramkit: AramKitClient,
        *,
        find: Callable[[], LcuCredentials | None] = find_credentials,
        make_client: Callable[[LcuCredentials], LcuClient] = LcuClient,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._aramkit = aramkit
        self._find = find
        self._make_client = make_client
        self._clock = clock
        self._lcu: LcuClient | None = None
        self._last_discovery = float("-inf")
        # 最近一次选人时自己的英雄，对局中识别海克斯要用
        self.last_my_champion_id = 0

    def _connect(self) -> LcuClient | None:
        if self._lcu is not None:
            return self._lcu
        now = self._clock()
        if now - self._last_discovery < DISCOVERY_RETRY_S:
            return None
        self._last_discovery = now
        creds = self._find()
        if creds is None:
            return None
        logger.info("已连接客户端，端口 %s（来源 %s）", creds.port, creds.source)
        self._lcu = self._make_client(creds)
        return self._lcu

    def _drop(self) -> None:
        if self._lcu is not None:
            self._lcu.close()
        self._lcu = None
        self._last_discovery = float("-inf")

    def poll(self) -> Snapshot:
        lcu = self._connect()
        if lcu is None:
            return Snapshot(False, "", "未检测到英雄联盟客户端，请先启动客户端并登录")
        try:
            phase = lcu.gameflow_phase()
            if phase != "ChampSelect":
                return Snapshot(True, phase, PHASE_TEXT.get(phase, phase))
            session = lcu.champ_select_session()
            queue = parse_queue(lcu.gameflow_session())
        except LcuError as exc:
            logger.info("客户端连接断开：%s", exc)
            self._drop()
            return Snapshot(False, "", "与客户端的连接断开了，正在重新查找")

        if session is None:
            return Snapshot(True, phase, "正在进入选人", queue=queue)
        state = parse_session(session)
        if state.my_champion_id:
            self.last_my_champion_id = state.my_champion_id
        try:
            tiers = self._aramkit.champion_tier_map()
            version = self._aramkit.version().version
        except AramKitError as exc:
            return Snapshot(True, phase, "ARAMKit 数据加载失败，稍后重试", queue=queue, errors=(str(exc),))
        rows = tuple(build_rows(state, tiers))
        status = "选人中" if queue.is_mayhem else "选人中（不是海克斯大乱斗，数据仅供参考）"
        return Snapshot(True, phase, status, rows=rows, queue=queue, data_version=version)

    def close(self) -> None:
        self._drop()
