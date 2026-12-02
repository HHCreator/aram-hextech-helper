"""对局中：截屏识别海克斯选择界面，并给每张卡打分。不依赖 Qt，方便测试。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from PIL import Image, ImageStat

from aram_helper.data import AramKitClient, AramKitError, AugmentIndex, name_locale_for
from aram_helper.data.models import AugmentRating
from aram_helper.game.live_client import LiveClient, champion_id_from_key
from aram_helper.vision.augment_detector import TITLE_BAND, detect_cards
from aram_helper.vision.ocr import OcrEngine, OcrUnavailable, create_engine
from aram_helper.vision.screen import GameWindow, Rect, ScreenGrabber, find_game_window

logger = logging.getLogger(__name__)

# 卡片短暂认不出（比如重掷动画）时，继续显示上一次结果的时间
HOLD_S = 1.5
# 不知道游戏语言时，同时认这几种语言的名称
FALLBACK_NAME_LOCALES = ("zh-TW", "en-US")
# 默认的文字识别模型只认得中文和英文
OCR_READABLE_LOCALES = ("zh-CN", "zh-TW", "en-US")
LOCALE_LABEL = {"zh-CN": "简体中文", "zh-TW": "繁体中文", "en-US": "英文", "ja-JP": "日文", "ko-KR": "韩文", "pt-BR": "葡萄牙文"}
# 截图里最亮的像素都不超过这个值，就认为截到的是黑屏（独占全屏时常见）
BLACK_FRAME_MAX = 16


def is_black_frame(image: Image.Image) -> bool:
    return ImageStat.Stat(image.convert("L")).extrema[0][1] <= BLACK_FRAME_MAX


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
    champion_name: str = ""
    ocr_lines: tuple[str, ...] = ()   # 这次截图里认出的所有文字，给主窗口显示、排查问题用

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
        self._index_key: tuple[str, tuple[str, ...]] = ("", ())
        self._live_champion = 0
        self._last: AugmentSnapshot | None = None
        self._last_at = float("-inf")
        self._last_note = ""
        self._last_logged_cards: tuple[int, ...] = ()

    # ---- 准备 -----------------------------------------------------------

    def _ensure_engine(self) -> OcrEngine | None:
        if self._engine is None and not self._engine_error:
            started = time.monotonic()
            try:
                self._engine = self._make_engine()
            except OcrUnavailable as exc:
                self._engine_error = str(exc)
                logger.warning("文字识别不可用：%s", exc)
            else:
                logger.info("文字识别引擎已加载：%s（%.1f 秒）", self._engine.name, time.monotonic() - started)
        return self._engine

    @staticmethod
    def _name_locales(game_locale: str) -> tuple[str, ...]:
        """除了中文名称以外，还要认哪些语言的名称。"""
        wanted = name_locale_for(game_locale)
        if wanted is None:
            return FALLBACK_NAME_LOCALES
        return () if wanted == "zh-CN" else (wanted,)

    def _ensure_index(self, game_locale: str) -> AugmentIndex:
        key = (self._aramkit.version().version, self._name_locales(game_locale))
        if self._index is None or key != self._index_key:
            catalog = self._aramkit.augments()
            extra = []
            for locale in key[1]:
                try:
                    names = self._aramkit.augment_names(locale)
                except AramKitError as exc:
                    logger.warning("读取 %s 海克斯名称失败：%s", locale, exc)
                    continue
                extra.extend((name, catalog[aid]) for aid, name in names.items() if aid in catalog)
            self._index = AugmentIndex(catalog.values(), extra)
            self._index_key = key
            langs = "、".join(LOCALE_LABEL.get(loc, loc) for loc in ("zh-CN", *key[1]))
            logger.info("海克斯名称已加载：%d 个（%s）", len(self._index), langs)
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

    def poll(self, champion_hint: int = 0, locale: str = "") -> AugmentSnapshot:
        snap = self._poll(champion_hint, locale)
        if snap.note != self._last_note:
            if snap.note:
                logger.info("海克斯识别：%s", snap.note)
            self._last_note = snap.note
        ids = tuple(c.rating.augment.id for c in snap.cards)
        if ids and ids != self._last_logged_cards:
            logger.info("认出海克斯：%s", "、".join(c.rating.augment.name for c in snap.cards))
        self._last_logged_cards = ids
        return snap

    def _champion_name(self, champion_id: int) -> str:
        try:
            info = self._aramkit.champions().get(champion_id)
        except AramKitError:
            return ""
        # ARAMKit 的 title 才是英雄名（亚索），name 是称号（疾风剑豪）
        return info.title or info.name if info else ""

    def _poll(self, champion_hint: int, locale: str) -> AugmentSnapshot:
        window = self._find_window()
        if window is None:
            return AugmentSnapshot(note="找不到游戏窗口（请把游戏设成无边框或窗口模式）")
        if not window.foreground:
            return AugmentSnapshot(game_rect=window.rect, note="游戏不在前台，暂停识别")
        name_locale = name_locale_for(locale)
        if name_locale is not None and name_locale not in OCR_READABLE_LOCALES:
            label = LOCALE_LABEL.get(name_locale, locale)
            return AugmentSnapshot(game_rect=window.rect, note=f"暂时认不了{label}的海克斯名称，请把游戏语言改成中文或英文")
        engine = self._ensure_engine()
        if engine is None:
            return AugmentSnapshot(game_rect=window.rect, note=f"文字识别不可用：{self._engine_error}")
        try:
            champion = self._champion(champion_hint)
            index = self._ensure_index(locale)
        except AramKitError as exc:
            return AugmentSnapshot(game_rect=window.rect, note=f"ARAMKit 数据加载失败：{exc}")
        if not champion:
            return AugmentSnapshot(game_rect=window.rect, note="还不知道你用的英雄")
        champion_name = self._champion_name(champion)

        band = window.rect.sub(*TITLE_BAND)
        if self._grabber is None:
            self._grabber = self._make_grabber()
        image = self._grabber.grab(band)
        if is_black_frame(image):
            return AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                                   note="截到的画面是黑的，请把游戏设成无边框模式")
        lines = engine.recognize(image)
        ocr_text = tuple(line.text for line in lines)
        cards = detect_cards(lines, index, band.height)

        now = self._clock()
        if not cards:
            if self._last is not None and now - self._last_at < HOLD_S:
                return self._last
            self._last = None
            return AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                                   ocr_lines=ocr_text)

        try:
            ratings = self._aramkit.rate_augments(champion, [c.match.augment.id for c in cards])
        except AramKitError as exc:
            return AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                                   note=f"ARAMKit 数据加载失败：{exc}")
        views = []
        for card, rating in zip(cards, ratings):
            line = card.line
            rect = Rect(band.left + round(line.x), band.top + round(line.y), round(line.w), round(line.h))
            others = tuple(a.name for a in card.match.candidates if a.id != card.match.augment.id)
            views.append(CardView(rating, rect, others))
        snap = AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                               cards=tuple(views), ocr_lines=ocr_text)
        self._last, self._last_at = snap, now
        return snap

    def reset(self) -> None:
        """离开对局时调用：清掉这局的英雄和上次结果。"""
        self._live_champion = 0
        self._last = None
        self._last_at = float("-inf")
        self._last_note = ""
        self._last_logged_cards = ()

    def close(self) -> None:
        if self._grabber is not None:
            self._grabber.close()
        if self._live is not None:
            self._live.close()
