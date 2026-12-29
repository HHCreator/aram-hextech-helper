"""对局中：截屏识别海克斯选择界面，并给每张卡打分。不依赖 Qt，方便测试。

文字识别比较耗 CPU（一次零点一到零点几秒），所以控制节奏：
- 没看到海克斯卡片、这时又可能有选择界面（开局、刚升到 7/11/15 级还没选）时，最多每 IDLE_OCR_S 秒识别一次；
- 这局见过的选择次数已经追上等级能拿到的次数时，要等升到下一个等级才会有新的选择界面：每隔几秒问一下等级，
  识别只是每 QUIET_OCR_S 秒做一次（以防推算错了）。一局里大部分时间都是这种情况；
- 卡片在屏幕上时，每次只截图对比几张卡的标题区域（很便宜），标题变了（刷新、选完关掉）
  才马上重新识别；没变就沿用上次的结果，最多 REFRESH_S 秒强制重新识别一次。
  某张卡正在刷新、暂时认不出时，继续盯着它的位置，等它的标题出来再马上识别。
- 截图里有本程序自己的小窗和评级标签，识别之前先涂黑，免得把小窗里的装备名、标签里的联动当成海克斯。
- 卡片左右对称地排在画面正中（“音乐大师”场地是四张）。认出的几张不对称，说明漏了一张：
  等那张卡的画面稳定下来，把它单独截出来放大再认一次（整条横带里认不出的，单独放大后常常能认出）。
  同一个画面只单独认一次，认出的结果在画面不变时一直沿用；实在认不出就在那张卡上标“没认出”。

一局里有四次海克斯选择：开局一次，之后到 7、11、15 级各一次（到了等级要等下次阵亡时才选）。
ARAMKit 把它们叫“阶段 1~4”，同一个海克斯在不同阶段拿，胜率可能不一样，所以每张卡同时给出
全阶段和当前阶段的数据。当前是第几次选择：数这局出现过几次选择界面（同一次里刷新卡片不算），
再用选择界面出现时的等级封顶（程序在对局中途才打开时，按等级推算）。

每张卡还附上和装备、海克斯的联动（算法见 data/synergy.py），分成“已有”和“可以去配”：
- 身上的装备：从游戏的只读接口（Live Client API）取，选择界面开着时最多每 ITEMS_REFRESH_S 秒问一次；
- 这局已选的海克斯：游戏不告诉我们选了哪张，所以按选择界面关掉前鼠标停在哪张卡上推测
  （点了卡界面就关了，鼠标多半还在那张卡上）。界面关掉后又出现同样的卡（比如按 Tab 挡住了一下）就不算选了；
  下一次选择界面出现时才记下来。程序在对局中途才打开时，前面几次选了什么不知道。
- 联动数据要下载每张卡的海克斯详情（一个一两百 KB），放在后台线程里做，先显示评级，联动随后补上。
  主窗口里关掉联动时不算、也不下载。

离开对局（reset）或者主窗口里关掉海克斯评级（standby）时，放掉文字识别引擎和截图用的内存，
要识别时再加载（下一局的载入画面期间就加载好了）。
"""

from __future__ import annotations

import dataclasses
import logging
import threading
import time
from concurrent.futures import Executor, Future
from dataclasses import dataclass, field
from typing import Callable, Iterable

import numpy as np
from PIL import Image, ImageStat

from aram_helper.data import AramKitClient, AramKitError, AugmentIndex, name_locale_for
from aram_helper.data.models import AugmentRating, CardSynergy
from aram_helper.game.live_client import LiveClient, champion_id_from_key
from aram_helper.i18n import N_, sep, tr
from aram_helper.vision.augment_detector import (
    TITLE_BAND,
    DetectedCard,
    Slot,
    detect_cards,
    missing_slots,
    ocr_scale,
    recover_card,
    slot_crop,
    slot_title_box,
    unscale_lines,
)
from aram_helper.vision.ocr import OcrEngine, OcrLine, OcrUnavailable, create_engine, release_engine
from aram_helper.vision.screen import (
    GameWindow,
    Rect,
    ScreenGrabber,
    cover_areas,
    cursor_position,
    find_game_window,
    make_grabber,
    own_window_rects,
)

logger = logging.getLogger(__name__)

# 一张卡都认不出时，继续显示上一次结果的时间（偶尔一帧没认出来时悬浮层不闪；
# 选完海克斯、卡片消失后，悬浮层最多多停这么久）
HOLD_S = 0.5
# 没看到卡片、这时又可能有选择界面时，两次识别至少隔这么久
IDLE_OCR_S = 1.0
# 这局见过的选择次数已经追上等级能拿到的次数（要等升级才有下一次）时，两次识别至少隔这么久。
# 只是以防推算错了（比如选择界面点了隐藏，过了很久才重新打开）
QUIET_OCR_S = 5.0
# 这种时候隔这么久问一次游戏自己的等级，升到 7、11、15 级就马上恢复每秒识别
LEVEL_POLL_S = 3.0
# 认出的卡比这次选择界面见过的少（比如刷新动画还没放完）时，至少隔这么久再识别一次
MISSING_RESCAN_S = 0.5
# 卡片在屏幕上、标题也没变时，最多隔这么久强制重新识别一次
REFRESH_S = 2.0
# 向游戏查询自己用的英雄失败后，隔这么久再问（这个接口由游戏进程提供，不要频繁问）
LIVE_RETRY_S = 5.0
# 开局选一次海克斯，之后到这几个等级各选一次
STAGE_LEVELS = (7, 11, 15)
MAX_STAGE = 1 + len(STAGE_LEVELS)
# 选择界面被挡住（比如按了 Tab 看比分）后这么久之内又出现同样的卡，算同一次选择
RESUME_S = 20.0
# 标题区域缩略图（灰度 0~255）平均差超过这个值，就认为标题变了
TITLE_CHANGE = 8.0
_THUMB = (32, 8)
# 单独识别一张卡时再放大几倍（在低分辨率放大的基础上），总共最多放大这么多
SLOT_UPSCALE = 2.0
MAX_SLOT_SCALE = 3.0
# 不知道游戏语言时，同时认这几种语言的名称
FALLBACK_NAME_LOCALES = ("zh-CN", "zh-TW", "en-US")
# 默认的文字识别模型只认得中文和英文
OCR_READABLE_LOCALES = ("zh-CN", "zh-TW", "en-US")
LOCALE_LABEL = {"zh-CN": N_("简体中文"), "zh-TW": N_("繁体中文"), "en-US": N_("英文"), "ja-JP": N_("日文"),
                "ko-KR": N_("韩文"), "pt-BR": N_("葡萄牙文")}
# 截图里最亮的像素都不超过这个值，就认为截到的是黑屏（独占全屏时常见）
BLACK_FRAME_MAX = 16
# 选择界面开着时，身上的装备最多隔这么久问一次游戏（死了可以买东西）
ITEMS_REFRESH_S = 2.0
# 海克斯卡片在游戏画面里上下大概占多少（比例）：鼠标在这个范围里、左右在某张卡上，就算停在那张卡上
CARD_TOP, CARD_BOTTOM = 0.12, 0.88
# 一张卡左右最多占游戏画面宽度的多少（从卡片中间算起，三张卡时大约是 0.1）
CARD_HALF_WIDTH = 0.1
# 主窗口里关掉了海克斯评级时显示的说明
OFF_NOTE = N_("已关闭（主窗口里勾选“对局中在海克斯卡片上显示评级”后开始识别）")


class DaemonExecutor:
    """每个任务开一个后台线程。用 daemon 线程：程序退出时不用等正在下载的联动数据。"""

    def submit(self, fn, *args, **kwargs) -> Future:
        future: Future = Future()

        def run() -> None:
            if not future.set_running_or_notify_cancel():
                return
            try:
                future.set_result(fn(*args, **kwargs))
            except BaseException as exc:
                future.set_exception(exc)

        threading.Thread(target=run, name="synergy", daemon=True).start()
        return future


def earned_stages(level: int) -> int:
    """到这个等级为止，一共能选几次海克斯。"""
    return 1 + sum(level >= threshold for threshold in STAGE_LEVELS)


def is_black_frame(image: Image.Image) -> bool:
    return ImageStat.Stat(image.convert("L")).extrema[0][1] <= BLACK_FRAME_MAX


def title_box(line: OcrLine, width: int, height: int) -> tuple[int, int, int, int]:
    """标题周围的一块区域（截图里的像素坐标），左右放宽一些，刷新后名字变长也在里面。"""
    half = max(line.w * 0.6, width * 0.03)
    x0, x1 = max(0, round(line.cx - half)), min(width, round(line.cx + half))
    y0, y1 = max(0, round(line.y - line.h * 0.2)), min(height, round(line.y + line.h * 1.2))
    return x0, y0, x1, y1


def _same_column(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    """两块标题区域左右有重叠，就是同一张卡的位置。"""
    return a[0] < b[2] and b[0] < a[2]


def card_at(point: tuple[int, int] | None, game: Rect | None, cards: tuple["CardView", ...] | list["CardView"]) -> int | None:
    """鼠标停在哪张卡上（返回海克斯 id），不在任何一张卡上返回 None。坐标都是屏幕物理像素。"""
    if point is None or game is None or not cards:
        return None
    x, y = point
    if not (game.left <= x < game.left + game.width):
        return None
    if not (game.top + game.height * CARD_TOP <= y <= game.top + game.height * CARD_BOTTOM):
        return None
    centers = sorted((c.title_rect.left + c.title_rect.width / 2, c.rating.augment.id) for c in cards)
    # 一张卡左右最多算多宽：相邻两张卡中间为界；有一张没认出来时，也不把它的位置算给旁边那张
    half = game.width * CARD_HALF_WIDTH
    if len(centers) > 1:
        half = min(half, min(b[0] - a[0] for a, b in zip(centers, centers[1:])) / 2)
    cx, augment_id = min(centers, key=lambda c: abs(c[0] - x))
    return augment_id if abs(cx - x) <= half else None


def thumbnail(image: Image.Image, box: tuple[int, int, int, int]) -> np.ndarray:
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return np.zeros((_THUMB[1], _THUMB[0]), dtype=np.float32)
    small = image.crop(box).convert("L").resize(_THUMB, Image.BILINEAR)
    return np.asarray(small, dtype=np.float32)


def _changed(before: np.ndarray, after: np.ndarray) -> bool:
    return float(np.abs(after - before).mean()) > TITLE_CHANGE


@dataclass
class _SlotState:
    """一张推算出来、整条横带里没认出的卡。"""

    box: tuple[int, int, int, int]     # 标题大概的位置（截图里的像素）
    thumb: np.ndarray                  # 上次看到时那块区域的缩略图
    tried: bool = False                # 这个画面是不是已经单独识别过
    card: DetectedCard | None = None   # 单独识别认出的卡


@dataclass(frozen=True)
class CardView:
    rating: AugmentRating                       # 全阶段数据
    title_rect: Rect                            # 卡片标题在屏幕上的位置（物理像素）
    alternatives: tuple[str, ...] = ()          # 只差标点、分不清时的其他候选名称
    stage_rating: AugmentRating | None = None   # 当前阶段的数据
    synergy: CardSynergy | None = None          # 和装备、海克斯的联动（还没算好或算不了时为 None）


@dataclass(frozen=True)
class AugmentSnapshot:
    champion_id: int = 0
    game_rect: Rect | None = None
    cards: tuple[CardView, ...] = ()
    note: str = ""
    champion_name: str = ""
    ocr_lines: tuple[str, ...] = ()   # 这次截图里认出的所有文字，给主窗口显示、排查问题用
    stage: int = 0                    # 这局第几次选海克斯（1~4），不知道时为 0
    missing: tuple[Rect, ...] = ()    # 推算出有卡、但没认出来的位置（标题大概在屏幕上的位置）
    chosen: tuple[str, ...] = ()      # 这局之前几次选了的海克斯（按鼠标位置推测）
    synergy_pending: bool = False     # 联动还在后台计算，算好后会再发一次
    # 最近一次拿去识别的截图（游戏画面中间放海克斯标题的一条），只放内存里，导出诊断信息时用
    capture: Image.Image | None = field(default=None, compare=False, repr=False)

    @property
    def visible(self) -> bool:
        return bool(self.cards) and self.game_rect is not None


class AugmentWatcher:
    def __init__(
        self,
        aramkit: AramKitClient,
        *,
        find_window: Callable[[], GameWindow | None] = find_game_window,
        make_grabber: Callable[[], ScreenGrabber] = make_grabber,
        make_engine: Callable[[], OcrEngine] = create_engine,
        make_live_client: Callable[[], LiveClient] = LiveClient,
        clock: Callable[[], float] = time.monotonic,
        cursor: Callable[[], tuple[int, int] | None] = cursor_position,
        own_areas: Callable[[], Iterable[Rect]] = own_window_rects,
        synergy_executor: Executor | None = None,
    ) -> None:
        """own_areas：本程序自己画在屏幕上的东西现在在哪（物理像素），识别前从截图里涂黑。"""
        self._aramkit = aramkit
        self._find_window = find_window
        self._make_grabber = make_grabber
        self._make_engine = make_engine
        self._make_live_client = make_live_client
        self._clock = clock
        self._cursor = cursor
        self._own_areas = own_areas
        self._own_error = ""
        self._grabber: ScreenGrabber | None = None
        self._engine: OcrEngine | None = None
        self._engine_error = ""
        self._live: LiveClient | None = None
        self._index: AugmentIndex | None = None
        self._index_key: tuple[str, tuple[str, ...]] = ("", ())
        self._live_champion = 0
        self._live_tried_at = float("-inf")
        self._level_value: int | None = None             # 最近一次问到的等级
        self._level_at = float("-inf")
        self._level_error = ""
        self._synergy_on = True                          # 要不要算联动（主窗口里可以关掉）
        self._last: AugmentSnapshot | None = None      # 正在显示的卡片
        self._last_at = float("-inf")                    # 上次认出卡片的时间
        self._last_ocr_at = float("-inf")
        self._idle: AugmentSnapshot | None = None      # 上次没认出卡片时的结果
        self._expected = 0                               # 这次选择界面最多认出过几张卡
        self._prints: list[tuple[tuple[int, int, int, int], np.ndarray]] = []
        self._slots: list[_SlotState] = []               # 推算出来、整条横带里没认出的卡
        self._last_note = ""
        self._last_logged_cards: tuple[int, ...] = ()
        self.ocr_count = 0                               # 一共识别了几次（测试和诊断用）
        # 这局的海克斯选择次数
        self._picks_done = 0                             # 已经选完几次
        self._screen_ids: frozenset[int] = frozenset()   # 当前这次选择界面里出现过的海克斯
        self._screen_stage = 0
        self._prev_screen_ids: frozenset[int] = frozenset()
        self._prev_screen_end = float("-inf")
        self._seen_screen = False                        # 这局是否已经见过选择界面
        # 联动：身上的装备、这局已选的海克斯、后台计算
        self._owned: tuple[int, ...] = ()
        self._owned_at = float("-inf")
        self._chosen: list[int] = []                     # 这局已选的海克斯（推测）
        self._hover: int | None = None                   # 鼠标现在停在哪张卡上
        self._pending_pick: int | None = None            # 选择界面关掉时鼠标停在哪张卡上
        self._executor = synergy_executor or DaemonExecutor()
        self._syn_key: tuple | None = None
        self._syn_future: Future | None = None
        self._syn_error = ""

    # ---- 准备 -----------------------------------------------------------

    def _ensure_engine(self) -> OcrEngine | None:
        if self._engine is None and not self._engine_error:
            started = time.monotonic()
            try:
                self._engine = self._make_engine()
            except OcrUnavailable as exc:
                self._engine_error = str(exc)
                logger.warning(tr("文字识别不可用：%s"), exc)
            else:
                logger.info(tr("文字识别引擎已加载：%s（%.1f 秒）"), self._engine.name, time.monotonic() - started)
        return self._engine

    def _name_locales(self, game_locale: str) -> tuple[str, ...]:
        """除了界面语言的名称（数据客户端用的那种）以外，还要认哪些语言的名称：游戏用的那种。"""
        wanted = name_locale_for(game_locale)
        locales = FALLBACK_NAME_LOCALES if wanted is None else (wanted,)
        return tuple(loc for loc in locales if loc != self._aramkit.locale)

    def _ensure_index(self, game_locale: str) -> AugmentIndex:
        key = (self._aramkit.version().version, self._name_locales(game_locale))
        if self._index is None or key != self._index_key:
            catalog = self._aramkit.augments()
            extra = []
            for locale in key[1]:
                try:
                    names = self._aramkit.augment_names(locale)
                except AramKitError as exc:
                    logger.warning(tr("读取 %s 海克斯名称失败：%s"), locale, exc)
                    continue
                extra.extend((name, catalog[aid]) for aid, name in names.items() if aid in catalog)
            self._index = AugmentIndex(catalog.values(), extra)
            self._index_key = key
            langs = sep().join(tr(LOCALE_LABEL[loc]) if loc in LOCALE_LABEL else loc
                               for loc in (self._aramkit.locale, *key[1]))
            logger.info(tr("海克斯名称已加载：%d 个（%s）"), len(self._index), langs)
        return self._index

    def _champion(self, hint: int) -> int:
        if hint:
            return hint
        if not self._live_champion:
            now = self._clock()
            if now - self._live_tried_at < LIVE_RETRY_S:
                return 0
            self._live_tried_at = now
            if self._live is None:
                self._live = self._make_live_client()
            key = self._live.active_champion_key()
            self._live_champion = champion_id_from_key(key, self._aramkit.champions())
        return self._live_champion

    @property
    def live_champion_id(self) -> int:
        """从游戏接口查到的自己的英雄（程序在对局中途才打开时用），不知道时为 0。"""
        return self._live_champion

    def _level(self) -> int | None:
        """向游戏问自己现在的等级（顺便记下来），问不到返回 None。"""
        try:
            if self._live is None:
                self._live = self._make_live_client()
            level = self._live.active_level()
            self._level_error = ""
        except Exception as exc:  # 查不到等级不影响识别
            if str(exc) != self._level_error:   # 同样的错误只记一次
                logger.info(tr("查询等级失败：%s"), exc)
                self._level_error = str(exc)
            level = None
        self._level_value, self._level_at = level, self._clock()
        return level

    def _pick_possible(self, now: float) -> bool:
        """现在画面上可能出现海克斯选择界面吗。拿不准时都当作可能。

        选择界面只在开局和升到 7、11、15 级以后出现（还要等阵亡或者回到泉水才弹出来）。
        这局见过的选择次数已经追上等级能拿到的次数时，要等升到下一个等级才会有新的选择界面。
        """
        if not self._seen_screen or self._screen_ids:   # 开局那次还没出现，或者程序是对局中途才打开的
            return True
        if now - self._prev_screen_end < RESUME_S:      # 刚关掉：可能只是按 Tab 或点了隐藏，马上还会出现
            return True
        level = self._level_value if now - self._level_at < LEVEL_POLL_S else self._level()
        return level is None or earned_stages(level) > self._screen_stage

    def _stage_for(self, ids: frozenset[int], now: float) -> int:
        """这次认出的卡属于这局第几次选择。上一次选完了的话，顺便记下上一次选了哪张。"""
        previous_stage = self._screen_stage
        if self._screen_ids:
            if ids & self._screen_ids or len(ids) < 2:
                self._screen_ids |= ids          # 同一次选择，只是刷新了其中一张
                return self._screen_stage
            self._picks_done += 1                # 整组都换了：上一次已经选完，接着是下一次
            picked, picked_from = self._hover, self._screen_ids
        elif self._prev_screen_ids:
            if ids & self._prev_screen_ids and now - self._prev_screen_end < RESUME_S:
                self._screen_ids = self._prev_screen_ids | ids   # 刚才被挡住了，还是那一次
                self._prev_screen_ids = frozenset()
                self._pending_pick = None
                return self._screen_stage
            self._picks_done += 1
            picked, picked_from = self._pending_pick, self._prev_screen_ids
        else:
            picked, picked_from = None, frozenset()
        self._pending_pick = None
        self._prev_screen_ids = frozenset()
        self._screen_ids = ids
        stage = self._picks_done + 1
        level = self._level()
        if level is not None:
            earned = earned_stages(level)
            if not self._seen_screen and earned > 1:
                # 这局第一次见到选择界面就已经过了 7 级：程序是中途打开的，按前面几次都选过了算
                stage = earned
            stage = min(stage, earned)
        self._seen_screen = True
        self._screen_stage = max(1, min(MAX_STAGE, stage))
        self._picks_done = self._screen_stage - 1
        if self._screen_stage > previous_stage and picked in picked_from and picked not in self._chosen:
            self._chosen.append(picked)
            logger.info(tr("上一次选的海克斯（按鼠标位置推测）：%s"), self._augment_name(picked))
        logger.info(tr("第 %d 次选择海克斯%s"), self._screen_stage, tr("（{level} 级）", level=level) if level else "")
        return self._screen_stage

    # ---- 联动 -----------------------------------------------------------

    def _augment_name(self, augment_id: int) -> str:
        try:
            info = self._aramkit.augments().get(augment_id)
        except AramKitError:
            info = None
        return info.name if info else str(augment_id)

    @property
    def chosen_augments(self) -> tuple[int, ...]:
        """这局已选的海克斯（按鼠标位置推测）。"""
        return tuple(self._chosen)

    def _owned_items(self, now: float) -> tuple[int, ...]:
        """身上现在的装备。问不到时沿用上一次的。"""
        if now - self._owned_at >= ITEMS_REFRESH_S:
            self._owned_at = now
            try:
                if self._live is None:
                    self._live = self._make_live_client()
                items = self._live.active_items()
            except Exception as exc:  # 问不到装备不影响识别
                logger.info(tr("查询装备失败：%s"), exc)
                items = None
            if items is not None:
                self._owned = tuple(sorted(set(items)))
        return self._owned

    def _track_cursor(self, game: Rect | None, cards: tuple[CardView, ...]) -> None:
        """记下鼠标现在停在哪张卡上（卡片确实还在屏幕上时才调用）。"""
        try:
            point = self._cursor()
        except Exception:
            point = None
        self._hover = card_at(point, game, cards)

    def _synergies(self, champion: int, ids: list[int], stage: int, now: float) -> dict[int, CardSynergy] | None:
        """几张卡的联动。还在后台计算时返回 None；算不了时返回空字典。"""
        key = (champion, tuple(ids), self._owned_items(now), tuple(self._chosen), stage)
        if key != self._syn_key:
            self._syn_key = key
            self._syn_future = self._executor.submit(
                self._aramkit.synergies, champion, list(ids), owned_items=key[2], chosen=key[3], stage=stage
            )
        future = self._syn_future
        if future is None or not future.done():
            return None
        try:
            result = future.result()
        except Exception as exc:
            if str(exc) != self._syn_error:
                logger.warning(tr("海克斯联动数据加载失败：%s"), exc)
                self._syn_error = str(exc)
            return {}
        self._syn_error = ""
        return {card.augment_id: card for card in result}

    def _with_synergy(self, snap: AugmentSnapshot) -> AugmentSnapshot:
        """联动在后台算好了就补到正在显示的结果里。"""
        if not snap.synergy_pending or self._syn_key is None or not self._synergy_on:
            return snap
        champion, ids, _, _, stage = self._syn_key
        if snap.champion_id != champion or tuple(c.rating.augment.id for c in snap.cards) != ids:
            return snap
        found = self._synergies(champion, list(ids), stage, self._clock())
        if found is None:
            return snap
        cards = tuple(dataclasses.replace(c, synergy=found.get(c.rating.augment.id)) for c in snap.cards)
        snap = dataclasses.replace(snap, cards=cards, synergy_pending=False)
        self._last = snap
        return snap

    # ---- 每次轮询 -------------------------------------------------------

    def poll(self, champion_hint: int = 0, locale: str = "", *, synergy: bool = True) -> AugmentSnapshot:
        """对局中每次轮询调用。synergy=False（主窗口里关掉了联动）时不算联动、不下载联动数据。"""
        self._synergy_on = synergy
        snap = self._poll(champion_hint, locale)
        if snap.note != self._last_note:
            if snap.note:
                logger.info(tr("海克斯识别：%s"), snap.note)
            self._last_note = snap.note
        ids = tuple(c.rating.augment.id for c in snap.cards)
        if ids and ids != self._last_logged_cards:
            logger.info(tr("认出海克斯：%s"), sep().join(c.rating.augment.name for c in snap.cards))
        self._last_logged_cards = ids
        return snap

    def standby(self, champion_hint: int = 0) -> AugmentSnapshot:
        """主窗口里关掉了海克斯评级：不截图、不识别，文字识别引擎也放掉。

        只在需要时向游戏查一下自己的英雄（程序在对局中途才打开时，出装小窗要用）。
        之后重新打开时，按程序在对局中途才打开处理（第几次选择按等级推算）。
        """
        self._forget_screens()
        self._release()
        champion = champion_hint
        if not champion:
            try:
                champion = self._champion(0)
            except AramKitError:
                champion = 0
        return AugmentSnapshot(champion_id=champion, champion_name=self._champion_name(champion) if champion else "",
                               note=tr(OFF_NOTE))

    def _champion_name(self, champion_id: int) -> str:
        try:
            info = self._aramkit.champions().get(champion_id)
        except AramKitError:
            return ""
        return info.display_name if info else ""

    def _poll(self, champion_hint: int, locale: str) -> AugmentSnapshot:
        window = self._find_window()
        if window is None:
            return AugmentSnapshot(note=tr("找不到游戏窗口（请把游戏设成无边框或窗口模式）"))
        if not window.foreground:
            return AugmentSnapshot(game_rect=window.rect, note=tr("游戏不在前台，暂停识别"))
        name_locale = name_locale_for(locale)
        if name_locale is not None and name_locale not in OCR_READABLE_LOCALES:
            label = tr(LOCALE_LABEL[name_locale]) if name_locale in LOCALE_LABEL else locale
            return AugmentSnapshot(game_rect=window.rect,
                                   note=tr("暂时认不了{language}的海克斯名称，请把游戏语言改成中文或英文", language=label))
        engine = self._ensure_engine()
        if engine is None:
            return AugmentSnapshot(game_rect=window.rect, note=tr("文字识别不可用：{error}", error=self._engine_error))
        try:
            champion = self._champion(champion_hint)
            index = self._ensure_index(locale)
        except AramKitError as exc:
            return AugmentSnapshot(game_rect=window.rect, note=tr("ARAMKit 数据加载失败：{error}", error=exc))
        if not champion:
            return AugmentSnapshot(game_rect=window.rect, note=tr("还不知道你用的英雄"))
        champion_name = self._champion_name(champion)

        band = window.rect.sub(*TITLE_BAND)
        now = self._clock()
        showing = self._last is not None and self._last.game_rect == window.rect
        idle = self._idle
        since = now - self._last_ocr_at
        if (not showing and idle is not None and idle.game_rect == window.rect and idle.champion_id == champion
                and (since < IDLE_OCR_S or (since < QUIET_OCR_S and not self._pick_possible(now)))):
            return idle
        try:
            if self._grabber is None:
                self._grabber = self._make_grabber()
            image = self._grabber.grab(band)
        except Exception as exc:  # 锁屏、弹出管理员权限确认框时截不到图
            self._close_grabber()
            return AugmentSnapshot(game_rect=window.rect, note=tr("截图失败：{error}", error=exc))
        self._cover_own(image, band)
        if showing and not self._should_rescan(image, now):
            self._track_cursor(window.rect, self._last.cards)
            return self._with_synergy(self._last)

        self._last_ocr_at = now
        if is_black_frame(image):
            self._forget_cards(now)
            self._idle = AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                                         note=tr("截到的画面是黑的，请把游戏设成无边框模式"), capture=image)
            return self._idle
        scale = ocr_scale(window.rect.height)
        ocr_image = image
        if scale > 1.0:
            ocr_image = image.resize((round(image.width * scale), round(image.height * scale)), Image.BICUBIC)
        lines = unscale_lines(engine.recognize(ocr_image), scale)
        self.ocr_count += 1
        ocr_text = tuple(line.text for line in lines)
        cards = detect_cards(lines, index, band.width, band.height)
        missing: list[tuple[int, int, int, int]] = []
        if cards:
            cards, missing, slot_text = self._recover_missing(engine, image, cards, index, window.rect.height)
            ocr_text += slot_text

        if not cards:
            if self._last is not None and now - self._last_at < HOLD_S:
                return self._last
            self._forget_cards(now)
            self._idle = AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                                         ocr_lines=ocr_text, capture=image)
            return self._idle

        ids = [c.match.augment.id for c in cards]
        stage = self._stage_for(frozenset(ids), now)
        try:
            ratings = self._aramkit.rate_augments(champion, ids)
            stage_ratings = self._aramkit.rate_augments(champion, ids, stage=stage)
        except AramKitError as exc:
            return AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                                   note=tr("ARAMKit 数据加载失败：{error}", error=exc))
        synergies = self._synergies(champion, ids, stage, now) if self._synergy_on else {}
        # 联动还在重新算（比如刚买了装备）时，先接着显示上一次的，免得那几行闪一下
        before = {c.rating.augment.id: c.synergy for c in self._last.cards} if self._last is not None else {}
        views = []
        for card, rating, stage_rating in zip(cards, ratings, stage_ratings):
            line = card.line
            rect = Rect(band.left + round(line.x), band.top + round(line.y), round(line.w), round(line.h))
            others = tuple(a.name for a in card.match.candidates if a.id != card.match.augment.id)
            synergy = (synergies if synergies is not None else before).get(card.match.augment.id)
            views.append(CardView(rating, rect, others, stage_rating, synergy))
        chosen = tuple(self._augment_name(a) for a in self._chosen)
        gaps = tuple(Rect(band.left + x0, band.top + y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in missing)
        snap = AugmentSnapshot(champion_id=champion, champion_name=champion_name, game_rect=window.rect,
                               cards=tuple(views), ocr_lines=ocr_text, stage=stage, capture=image,
                               missing=gaps, chosen=chosen, synergy_pending=synergies is None)
        self._track_cursor(window.rect, snap.cards)
        if self._last is not None and snap == self._last:
            snap = self._last  # 内容没变就沿用原来的对象，界面不用重画
        self._expected = max(self._expected, len(cards))
        boxes = [title_box(card.line, image.width, image.height) for card in cards]
        # 推算出来但没认出的卡、这次没认出来的卡（比如正在播刷新动画）也继续盯着它们的位置，
        # 标题一出来或者一变就重新识别
        boxes += [box for box in missing if not any(_same_column(box, b) for b in boxes)]
        boxes += [box for box, _ in self._prints if not any(_same_column(box, b) for b in boxes)]
        self._prints = [(box, thumbnail(image, box)) for box in boxes]
        self._last, self._last_at, self._idle = snap, now, None
        return snap

    def _cover_own(self, image: Image.Image, band: Rect) -> None:
        """把截图里本程序自己的小窗、评级标签涂黑。"""
        try:
            areas = tuple(self._own_areas())
        except Exception as exc:  # 查不到自己的窗口在哪，就按截到的画面识别
            if str(exc) != self._own_error:
                logger.warning(tr("查询自己的窗口位置失败：%s"), exc)
                self._own_error = str(exc)
            return
        self._own_error = ""
        cover_areas(image, band, areas)

    def _recover_missing(
        self, engine: OcrEngine, image: Image.Image, cards: list[DetectedCard], index: AugmentIndex, game_height: int
    ) -> tuple[list[DetectedCard], list[tuple[int, int, int, int]], tuple[str, ...]]:
        """按左右对称推算有没有漏掉的卡，漏掉的单独截出来放大再认。

        返回 (加上补认出来的卡, 还是没认出的卡的标题区域, 单独识别时读到的文字)。
        刚出现或者还在变（比如正在播动画）的卡先不单独识别，等下一次画面没变时再认；
        同一个画面只单独认一次，之后一直沿用那次的结果。画面变了（比如鼠标移上去卡片发亮）
        但还没重新认出来之前，先接着显示上次认出的，免得标签一闪一闪。
        """
        slots = missing_slots(cards, image.width, game_height)
        order = sorted([c.line.cx for c in cards] + [slot.cx for slot in slots])
        states: list[_SlotState] = []
        missing: list[tuple[int, int, int, int]] = []
        texts: list[str] = []
        found: list[DetectedCard] = []
        for slot in slots:
            box = slot_title_box(slot, cards, image.width, image.height)
            thumb = thumbnail(image, box)
            state = next((s for s in self._slots if _same_column(s.box, box)), None)
            if state is None or _changed(state.thumb, thumb):
                # 新出现的，或者画面变了：等它稳定下来再认
                state = _SlotState(box, thumb, card=state.card if state is not None else None)
            elif not state.tried:
                state.card, text = self._read_slot(engine, image, slot, cards, index, game_height)
                state.tried = True
                position = order.index(slot.cx) + 1
                texts.append(tr("[单独识别第 {position} 张] {text}", position=position, text=text))
                if state.card is None:
                    logger.info(tr("第 %d 张卡没认出来，单独识别读到：%s"), position, text or tr("（没有文字）"))
                else:
                    logger.info(tr("第 %d 张卡单独识别认出：%s"), position, state.card.match.augment.name)
            states.append(state)
            if state.card is not None and all(state.card.match.augment.id != c.match.augment.id for c in cards):
                found.append(state.card)
            else:
                missing.append(box)
        self._slots = states
        if found:
            cards = sorted([*cards, *found], key=lambda c: c.line.cx)
        return cards, missing, tuple(texts)

    def _read_slot(self, engine: OcrEngine, image: Image.Image, slot: Slot, cards: list[DetectedCard],
                   index: AugmentIndex, game_height: int) -> tuple[DetectedCard | None, str]:
        """把一张卡单独截出来、放大后识别。"""
        x0, y0, x1, y1 = slot_crop(slot, image.width, image.height)
        crop = image.crop((x0, y0, x1, y1))
        scale = min(MAX_SLOT_SCALE, ocr_scale(game_height) * SLOT_UPSCALE)
        crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.BICUBIC)
        lines = [
            OcrLine(line.text, line.x + x0, line.y + y0, line.w, line.h, line.score)
            for line in unscale_lines(engine.recognize(crop), scale)
        ]
        self.ocr_count += 1
        return recover_card(lines, index, cards, slot, image.height), " ".join(line.text for line in lines)

    def _should_rescan(self, image: Image.Image, now: float) -> bool:
        """卡片在屏幕上时，这次要不要重新识别。"""
        since = now - self._last_ocr_at
        if since >= REFRESH_S or self._titles_changed(image):
            return True
        missing = self._last is not None and len(self._last.cards) < self._expected
        # 推算出来的卡还没单独认过：隔一会儿画面稳定了再认
        waiting = any(not state.tried for state in self._slots)
        return (missing or waiting) and since >= MISSING_RESCAN_S

    def _titles_changed(self, image: Image.Image) -> bool:
        for box, before in self._prints:
            if box[2] > image.width or box[3] > image.height:
                return True
            if _changed(before, thumbnail(image, box)):
                return True
        return False

    def _forget_cards(self, now: float = float("-inf")) -> None:
        self._last = None
        self._expected = 0
        self._prints = []
        self._slots = []
        if self._screen_ids:  # 选择界面关掉了（多半是选完了），记下来，下次出现时再判断是不是同一次
            self._prev_screen_ids, self._prev_screen_end = self._screen_ids, now
            self._screen_ids = frozenset()
            self._pending_pick = self._hover   # 关掉前鼠标停在的那张，多半就是选了的
        self._hover = None

    def _forget_screens(self) -> None:
        """忘掉这局见过的选择界面（第几次选择重新按等级推算）。英雄、已选的海克斯不动。"""
        self._forget_cards()
        self._picks_done = 0
        self._screen_ids = self._prev_screen_ids = frozenset()
        self._screen_stage = 0
        self._prev_screen_end = float("-inf")
        self._seen_screen = False
        self._pending_pick = None
        self._idle = None
        self._last_at = float("-inf")
        self._last_ocr_at = float("-inf")
        self._level_value, self._level_at = None, float("-inf")

    def _release(self) -> None:
        """放掉文字识别引擎（几十 MB）和截图用的内存，下次要识别时再加载。"""
        if self._engine is not None:
            release_engine(self._engine)
            self._engine = None
        self._engine_error = ""   # 这次加载失败的，下一局再试一次
        self._close_grabber()

    def reset(self) -> None:
        """离开对局时调用：清掉这局的英雄和上次结果，放掉文字识别引擎。"""
        self._live_champion = 0
        self._live_tried_at = float("-inf")
        self._forget_screens()
        self._release()
        self._last_note = ""
        self._last_logged_cards = ()
        self._owned = ()
        self._owned_at = float("-inf")
        self._chosen = []
        self._hover = None
        self._syn_key = self._syn_future = None
        self._syn_error = ""

    def _close_grabber(self) -> None:
        if self._grabber is not None:
            try:
                self._grabber.close()
            except Exception:
                pass
            self._grabber = None

    def close(self) -> None:
        self._release()
        if self._live is not None:
            self._live.close()
