"""轮询客户端状态，生成界面要显示的快照。不依赖 Qt，方便测试。"""

from __future__ import annotations

import dataclasses
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from aram_helper.data import AramKitClient, AramKitError
from aram_helper.game.champ_select import QueueInfo, TierRow, build_rows, parse_queue, parse_session
from aram_helper.game.guide import ChampionGuide, GuideBook
from aram_helper.game.lcu import LcuClient, LcuCredentials, LcuError, find_credentials
from aram_helper.i18n import N_, tr

logger = logging.getLogger(__name__)

# 找不到客户端时，隔这么久再扫一次目录（扫盘比较慢，没必要每秒扫）
DISCOVERY_RETRY_S = 5.0
# 客户端刚启动时可能还拿不到语言，隔这么久再问一次
LOCALE_RETRY_S = 10.0

# 对局进行中的客户端阶段：这时小窗显示出装和加点，并识别海克斯
IN_GAME_PHASES = ("InProgress",)

PHASE_TEXT = {
    "None": N_("客户端已连接，等待进入选人"),
    "Lobby": N_("在房间里，等待进入选人"),
    "Matchmaking": N_("正在排队"),
    "ReadyCheck": N_("找到对局，等待接受"),
    "InProgress": N_("对局进行中"),
    "GameStart": N_("正在进入游戏"),
    "Reconnect": N_("等待重新连接"),
    "WaitingForStats": N_("对局结束"),
    "PreEndOfGame": N_("对局结束"),
    "EndOfGame": N_("对局结束"),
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
    locale: str = ""   # 客户端语言，例如 en_US；不知道时为空
    guide: ChampionGuide | None = None   # 自己英雄的攻略（选人时和对局中显示在小窗里）
    data_source: str = ""   # 正在用的 ARAMKit 数据地址，例如 data.aramkit.com
    data_error: str = ""    # ARAMKit 数据最近一次加载失败的原因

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
        self._guides = GuideBook(aramkit, clock=clock)
        self._find = find
        self._make_client = make_client
        self._clock = clock
        self._lcu: LcuClient | None = None
        self._last_discovery = float("-inf")
        self._locale_tried_at = float("-inf")
        self._last_phase = ""
        # 最近一次选人时自己的英雄，对局中识别海克斯要用
        self.last_my_champion_id = 0
        # 客户端语言（游戏里海克斯名称用的就是这种语言）
        self.locale = ""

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
        logger.info(tr("已连接客户端，端口 %s（来源 %s）"), creds.port, creds.source)
        self._lcu = self._make_client(creds)
        return self._lcu

    def _drop(self) -> None:
        if self._lcu is not None:
            self._lcu.close()
        self._lcu = None
        self._last_discovery = float("-inf")
        self._locale_tried_at = float("-inf")
        self._last_phase = ""

    def _check_locale(self, lcu: LcuClient) -> None:
        if self.locale:
            return
        now = self._clock()
        if now - self._locale_tried_at < LOCALE_RETRY_S:
            return
        self._locale_tried_at = now
        locale = lcu.region_locale()
        if locale:
            self.locale = locale
            logger.info(tr("客户端语言：%s"), locale)

    def guide_for(self, champion_id: int) -> ChampionGuide | None:
        """某个英雄的攻略（大乱斗调整、召唤师技能、加点、出装）。"""
        return self._guides.guide(champion_id)

    def _ensure_data(self) -> None:
        """还没有数据时先把版本信息取下来，主窗口一打开就能看到数据连没连上。

        连不上时 AramKitClient 会让出错的地址歇一会儿，这期间直接报错、不等网络，所以每秒调用也不卡。
        """
        if self._aramkit.status().version:
            return
        try:
            self._aramkit.version()
        except AramKitError:
            pass  # 原因记在 status() 里，主窗口会显示

    def poll(self) -> Snapshot:
        self._ensure_data()
        snap = self._poll()
        data = self._aramkit.status()
        return dataclasses.replace(snap, data_version=snap.data_version or data.version,
                                   data_source=data.source, data_error=data.error)

    def _poll(self) -> Snapshot:
        lcu = self._connect()
        if lcu is None:
            return Snapshot(False, "", tr("未检测到英雄联盟客户端，请先启动客户端并登录"))
        try:
            self._check_locale(lcu)
            phase = lcu.gameflow_phase()
            if phase != self._last_phase:
                logger.info(tr("客户端阶段：%s"), phase)
                self._last_phase = phase
            if phase != "ChampSelect":
                return Snapshot(True, phase, tr(PHASE_TEXT[phase]) if phase in PHASE_TEXT else phase, locale=self.locale)
            session = lcu.champ_select_session()
            queue = parse_queue(lcu.gameflow_session())
        except LcuError as exc:
            logger.info(tr("客户端连接断开：%s"), exc)
            self._drop()
            return Snapshot(False, "", tr("与客户端的连接断开了，正在重新查找"))

        if session is None:
            return Snapshot(True, phase, tr("正在进入选人"), queue=queue, locale=self.locale)
        state = parse_session(session)
        if state.my_champion_id:
            self.last_my_champion_id = state.my_champion_id
        try:
            tiers = self._aramkit.champion_tier_map()
            version = self._aramkit.version().version
        except AramKitError as exc:
            return Snapshot(True, phase, tr("ARAMKit 数据加载失败，会自动重试（原因见主窗口）"), queue=queue,
                            errors=(str(exc),), locale=self.locale)
        champion_ids = {state.my_champion_id, *state.bench_champion_ids, *state.teammate_champion_ids} - {0}
        balances = {}
        for cid in champion_ids:
            try:
                balances[cid] = self._aramkit.champion_balance(cid)
            except AramKitError:
                break
        rows = tuple(build_rows(state, tiers, balances))
        status = tr("选人中") if queue.is_mayhem else tr("选人中（不是海克斯大乱斗，数据仅供参考）")
        return Snapshot(True, phase, status, rows=rows, queue=queue, data_version=version, locale=self.locale,
                        guide=self.guide_for(state.my_champion_id))

    def close(self) -> None:
        self._drop()
