"""对局中：截屏识别海克斯选择界面，并给每张卡打分。不依赖 Qt，方便测试。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from aram_helper.data import AramKitClient, AramKitError, AugmentIndex
from aram_helper.data.models import AugmentRating
from aram_helper.game.live_client import LiveClient, champion_id_from_key
from aram_helper.vision.augment_detector import TITLE_BAND, detect_cards
from aram_helper.vision.ocr import OcrEngine, OcrUnavailable, create_engine
from aram_helper.vision.screen import GameWindow, Rect, ScreenGrabber, find_game_window

logger = logging.getLogger(__name__)

# 卡片短暂认不出（比如重掷动画）时，继续显示上一次结果的时间
HOLD_S = 1.5


@dataclass(frozen=True)
class CardView:
    rating: AugmentRating
    title_rect: Rect                    # 卡片标题在屏幕上的位置（物理像素）
    alternatives: tuple[str, ...] = ()  # 只差标点、分不清时的其他候选名称


@dataclass(frozen=True)
class AugmentSnapshot:
    champion_id: int = 0
    game_rect: Rect | None = None
    cards: tuple[CardView, ...] = ()
    note: str = ""

    @property
    def visible(self) -> bool:
        return bool(self.cards) and self.game_rect is not None


class AugmentWatcher:
    def __init__(
        self,
        aramkit: AramKitClient,
        *,
        find_window: Callable[[], GameWindow | None] = find_game_window,
        make_grabber: Callable[[], ScreenGrabber] = ScreenGrabber,
        make_engine: Callable[[], OcrEngine] = create_engine,
        make_live_client: Callable[[], LiveClient] = LiveClient,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._aramkit = aramkit
        self._find_window = find_window
        self._make_grabber = make_grabber
        self._make_engine = make_engine
        self._make_live_client = make_live_client
        self._clock = clock
        self._grabber: ScreenGrabber | None = None
        self._engine: OcrEngine | None = None
        self._engine_error = ""
        self._live: LiveClient | None = None
        self._index: AugmentIndex | None = None
        self._index_version = ""
        self._live_champion = 0
        self._last: AugmentSnapshot | None = None
        self._last_at = float("-inf")

    # ---- 准备 -----------------------------------------------------------

    def _ensure_engine(self) -> OcrEngine | None:
        if self._engine is None and not self._engine_error:
            try:
                self._engine = self._make_engine()
            except OcrUnavailable as exc:
                self._engine_error = str(exc)
                logger.warning("OCR 不可用：%s", exc)
        return self._engine

    def _ensure_index(self) -> AugmentIndex:
        version = self._aramkit.version().version
        if self._index is None or version != self._index_version:
            self._index = AugmentIndex(self._aramkit.augments().values())
            self._index_version = version
        return self._index

    def _champion(self, hint: int) -> int:
        if hint:
            return hint
        if not self._live_champion:
            if self._live is None:
                self._live = self._make_live_client()
            key = self._live.active_champion_key()
            self._live_champion = champion_id_from_key(key, self._aramkit.champions())
        return self._live_champion

    # ---- 每次轮询 -------------------------------------------------------

    def poll(self, champion_hint: int = 0) -> AugmentSnapshot:
        window = self._find_window()
        if window is None:
            return AugmentSnapshot(note="找不到游戏窗口（请用无边框或窗口模式）")
        if not window.foreground:
            return AugmentSnapshot(game_rect=window.rect, note="游戏不在前台，暂停识别")
        engine = self._ensure_engine()
        if engine is None:
            return AugmentSnapshot(game_rect=window.rect, note=f"文字识别不可用：{self._engine_error}")
        try:
            champion = self._champion(champion_hint)
            index = self._ensure_index()
        except AramKitError as exc:
            return AugmentSnapshot(game_rect=window.rect, note=f"ARAMKit 数据加载失败：{exc}")
        if not champion:
            return AugmentSnapshot(game_rect=window.rect, note="还不知道你用的英雄")

        band = window.rect.sub(*TITLE_BAND)
        if self._grabber is None:
            self._grabber = self._make_grabber()
        image = self._grabber.grab(band)
        cards = detect_cards(engine.recognize(image), index, band.height)

        now = self._clock()
        if not cards:
            if self._last is not None and now - self._last_at < HOLD_S:
                return self._last
            self._last = None
            return AugmentSnapshot(champion_id=champion, game_rect=window.rect)

        try:
            ratings = self._aramkit.rate_augments(champion, [c.match.augment.id for c in cards])
        except AramKitError as exc:
            return AugmentSnapshot(champion_id=champion, game_rect=window.rect, note=f"ARAMKit 数据加载失败：{exc}")
        views = []
        for card, rating in zip(cards, ratings):
            line = card.line
            rect = Rect(band.left + round(line.x), band.top + round(line.y), round(line.w), round(line.h))
            others = tuple(a.name for a in card.match.candidates if a.id != card.match.augment.id)
            views.append(CardView(rating, rect, others))
        snap = AugmentSnapshot(champion_id=champion, game_rect=window.rect, cards=tuple(views))
        self._last, self._last_at = snap, now
        return snap

    def reset(self) -> None:
        """离开对局时调用：清掉这局的英雄和上次结果。"""
        self._live_champion = 0
        self._last = None
        self._last_at = float("-inf")

    def close(self) -> None:
        if self._grabber is not None:
            self._grabber.close()
        if self._live is not None:
            self._live.close()
