"""从 OCR 结果里认出海克斯选择界面上的几张卡。

不靠固定坐标：只截屏幕中间一条横带（卡片标题所在的高度），把每行文字和
ARAMKit 的海克斯名称比对。至少认出两张、标题高度一致、而且左右位置像一排卡，才算选择界面
真的打开了，这样平时画面上偶然出现的文字不会误报。卡片按从左到右的顺序返回。

英文名称比较长，标题可能折成两行（例如 Courage of the / Colossus），四张卡时卡片窄，
甚至折成三行，所以上下紧挨着、左右对齐的两三行也会拼起来再匹配一次。

卡片总是左右对称地排在画面正中（平时三张，“音乐大师”场地四张）。这有两个用处：
- 站不到卡片位置上的文字不算卡。比如画面右边一列装备名里的“风暴狂涌”“海克斯科技枪刃”，
  很像海克斯“升级：风暴狂涌”“海克斯科技龙魂”，但它们上下叠在一起，又不在卡片的位置上；
- 认出的几张如果不对称，就能推算出漏掉的那张在哪（missing_slots），交给调用方把那一张
  单独截出来放大再认。

标题位置参考 1920×1080 的真实截图：三张或四张卡的标题都在画面高度约 39%~40% 处。
横带只截到标题和下面一行（折行的标题、标签），不截卡片说明：说明文字行数多，
识别它们占了大部分时间，而我们用不到。
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from statistics import median
from typing import Iterable

from aram_helper.data.augment_index import AugmentIndex, AugmentMatch
from aram_helper.vision.ocr import OcrLine

# 截取区域（占游戏画面的比例）：左、上、右、下。
TITLE_BAND = (0.08, 0.33, 0.92, 0.45)
# 同一排标题的高度差不能超过画面高度的这个比例
SAME_ROW_TOLERANCE = 0.02
MIN_CARDS = 2
MAX_CARDS = 4
# 一个标题最多折成几行
MAX_TITLE_LINES = 3
# 分辨率低于 1080p 时，先把截图放大到相当于 1080p 的大小再识别（字太小会认错）
REFERENCE_HEIGHT = 1080
MAX_UPSCALE = 2.5


# ---- 推算漏掉的卡 ----
# 选择界面至少有三张卡
MIN_LAYOUT_CARDS = 3
# 相邻两张卡中心的距离占游戏画面高度的范围（卡片大小跟着画面高度缩放，
# 1080p 下三张卡时约 0.33，四张卡时约 0.36），和最常见的值
SLOT_SPACING = (0.22, 0.48)
TYPICAL_SPACING = 0.34
# 认出的标题中心离推算的卡片中心最多差多少（占间距的比例）
SLOT_FIT = 0.2
# 单独识别一张卡时，标题中心离这张卡的中心最多差多少（占间距的比例）
SLOT_SEARCH = 0.3
# 挑哪几行文字是卡片时，最多考虑这么多行（像海克斯名称的文字一般只有几行，防止组合太多）
MAX_CANDIDATES = 10


def ocr_scale(game_height: int) -> float:
    """识别前截图要放大几倍。"""
    return min(MAX_UPSCALE, max(1.0, REFERENCE_HEIGHT / max(1, game_height)))


def unscale_lines(lines: Iterable[OcrLine], scale: float) -> list[OcrLine]:
    """把放大后图片上的坐标换回原截图的坐标。"""
    if scale == 1.0:
        return list(lines)
    return [OcrLine(l.text, l.x / scale, l.y / scale, l.w / scale, l.h / scale, l.score) for l in lines]


@dataclass(frozen=True)
class DetectedCard:
    match: AugmentMatch
    line: OcrLine  # 坐标是相对截取区域的像素；几行拼起来时是这几行合起来的范围
    row_y: float   # 标题第一行的中心高度，用来判断几张卡是不是在同一排
    last_y: float  # 标题最后一行的中心高度（只有一行时和 row_y 一样）

    @property
    def anchors(self) -> tuple[float, float, float]:
        """第一行、整个标题、最后一行的中心高度。

        折成两行的标题，游戏可能是顶端对齐、居中或者底端对齐，三种高度里只要有一种
        和别的卡对得上，就算同一排。
        """
        return self.row_y, self.line.cy, self.last_y


@dataclass(frozen=True)
class Slot:
    """推算出来的一张卡的位置（截取区域里的像素）。"""

    cx: float       # 卡片中心的横坐标
    spacing: float  # 相邻两张卡中心的距离


def _stacked(upper: OcrLine, lower: OcrLine) -> bool:
    """lower 是不是紧接在 upper 下面的同一个标题的第二行。"""
    gap = lower.y - (upper.y + upper.h)
    height = max(upper.h, lower.h)
    if not (-0.3 * height <= gap <= 0.8 * height):
        return False
    return abs(upper.cx - lower.cx) <= 0.5 * max(upper.w, lower.w)


def _join(parts: list[OcrLine]) -> OcrLine:
    x0, y0 = min(p.x for p in parts), min(p.y for p in parts)
    x1 = max(p.x + p.w for p in parts)
    y1 = max(p.y + p.h for p in parts)
    text = " ".join(p.text for p in parts)
    return OcrLine(text, x0, y0, x1 - x0, y1 - y0, min(p.score for p in parts))


def _chains(lines: list[OcrLine]) -> list[tuple[int, ...]]:
    """上下紧挨着、左右对齐的两三行（可能是折行的标题），按从上到下给出行号。"""
    below = [[j for j, lower in enumerate(lines) if j != i and _stacked(upper, lower)] for i, upper in enumerate(lines)]
    chains: list[tuple[int, ...]] = []

    def extend(chain: tuple[int, ...]) -> None:
        if len(chain) >= 2:
            chains.append(chain)
        if len(chain) < MAX_TITLE_LINES:
            for j in below[chain[-1]]:
                if j not in chain:
                    extend(chain + (j,))

    for i in range(len(lines)):
        extend((i,))
    return chains


def _candidates(lines: list[OcrLine], index: AugmentIndex) -> list[tuple[DetectedCard, frozenset[int]]]:
    singles = [index.match(line.text) for line in lines]
    joined = []
    continuation: set[int] = set()
    for chain in _chains(lines):
        parts = [lines[k] for k in chain]
        both = _join(parts)
        match = index.match(both.text)
        if match is None:
            continue
        joined.append((DetectedCard(match, both, parts[0].cy, parts[-1].cy), frozenset(chain)))
        # 第一行自己不是完整的名称、拼上下面几行才对得上，说明下面几行是折过去的后半截。
        # 后半截单独也可能恰好是别的海克斯（Stats on Stats on / Stats!），不能单独算。
        first = singles[chain[0]]
        if first is None or first.score < 1.0:
            continuation.update(chain[1:])
    found = [
        (DetectedCard(match, lines[i], lines[i].cy, lines[i].cy), frozenset({i}))
        for i, match in enumerate(singles)
        if match is not None and i not in continuation
    ]
    return found + joined


def _image_height(band_height: float) -> float:
    """由截取区域的高度换算整个游戏画面的高度。"""
    return band_height / (TITLE_BAND[3] - TITLE_BAND[1])


def _row_tolerance(band_height: float) -> float:
    return _image_height(band_height) * SAME_ROW_TOLERANCE


def _rows(cards: list[DetectedCard]) -> tuple[float, ...]:
    return tuple(median(c.anchors[k] for c in cards) for k in range(3))


def _on_row(card: DetectedCard, rows: tuple[float, ...], tolerance: float) -> bool:
    return any(abs(a - r) <= tolerance for a, r in zip(card.anchors, rows))


def _same_row(cards: Iterable[DetectedCard], tolerance: float) -> list[DetectedCard]:
    """只留下和大多数标题在同一排的。"""
    cards = list(cards)
    if not cards:
        return []
    rows = _rows(cards)
    return [c for c in cards if _on_row(c, rows, tolerance)]


def _pick_row(cards: list[DetectedCard], band_width: float, band_height: float) -> list[DetectedCard]:
    """从像海克斯名称的几行文字里挑出真正的一排卡：同一排、而且都站在卡片的位置上，张数越多越好。

    cards 按分数从高到低排。高度和左右位置要一起看：先按多数定哪一排的话，别处的文字多了会把真的卡挤掉。
    """
    tolerance = _row_tolerance(band_height)
    game_height = _image_height(band_height)
    cards = cards[:MAX_CANDIDATES]
    for size in range(min(MAX_CARDS, len(cards)), MIN_CARDS - 1, -1):
        rows = [
            group for group in combinations(cards, size)
            if len(_same_row(group, tolerance)) == size
            and _layout([c.line.cx for c in group], band_width, game_height) is not None
        ]
        if rows:
            return list(max(rows, key=lambda group: sum(c.match.score for c in group)))
    # 怎么挑都排不成对称的一排（没见过的版面）：同一排有三张以上左右错开的标题，仍然算
    columns: list[DetectedCard] = []
    for card in _same_row(cards, tolerance):
        if not any(_overlap_x(card.line, other.line) for other in columns):
            columns.append(card)
    return columns[:MAX_CARDS] if len(columns) >= MIN_LAYOUT_CARDS else []


def detect_cards(
    lines: Iterable[OcrLine], index: AugmentIndex, band_width: float, band_height: float
) -> list[DetectedCard]:
    """band_width、band_height 是截取区域的像素大小，用来换算“同一排”的容差和卡片的位置。"""
    lines = list(lines)
    # 分数高的先占（同分时两行拼起来的优先）：一行文字只能属于一张卡，一个海克斯也只出现一次
    ranked = sorted(_candidates(lines, index), key=lambda c: (c[0].match.score, len(c[1])), reverse=True)
    used_lines: set[int] = set()
    used_ids: set[int] = set()
    cards: list[DetectedCard] = []
    for card, members in ranked:
        aid = card.match.augment.id
        if aid in used_ids or members & used_lines:
            continue
        used_ids.add(aid)
        used_lines |= members
        cards.append(card)
    return sorted(_pick_row(cards, band_width, band_height), key=lambda c: c.line.cx)


# ---- 卡片的位置 ---------------------------------------------------------------


def _overlap_x(a: OcrLine, b: OcrLine) -> bool:
    return a.x < b.x + b.w and b.x < a.x + a.w


def _assign(centers: list[float], slots: list[float], tolerance: float) -> set[int] | None:
    """每个认出的标题对上一个推算的卡片位置（不能两张对上同一个），对不上返回 None。"""
    taken: set[int] = set()
    for x in centers:
        i = min(range(len(slots)), key=lambda k: abs(slots[k] - x))
        if abs(slots[i] - x) > tolerance or i in taken:
            return None
        taken.add(i)
    return taken


def _layout(centers: Iterable[float], band_width: float, game_height: float) -> tuple[list[Slot], set[int]] | None:
    """这几个标题是一排对称的三张或四张卡里的哪几张：(这一排所有卡的位置, 认出的是第几个)。

    怎么排都解释不了时返回 None。
    """
    centers = sorted(centers)
    if len(centers) < MIN_CARDS:
        return None
    lo, hi = SLOT_SPACING[0] * game_height, SLOT_SPACING[1] * game_height
    spacings: set[float] = set()
    for a, b in zip(centers, centers[1:]):
        for k in range(1, MAX_CARDS):   # 两张认出的卡之间可能隔着几张没认出的
            if lo <= (b - a) / k <= hi:
                spacings.add((b - a) / k)
    typical = TYPICAL_SPACING * game_height
    mid = band_width / 2
    for total in range(max(len(centers), MIN_LAYOUT_CARDS), MAX_CARDS + 1):
        for spacing in sorted(spacings, key=lambda s: abs(s - typical)):
            slots = [mid + (i - (total - 1) / 2) * spacing for i in range(total)]
            if slots[0] < 0 or slots[-1] > band_width:
                continue
            taken = _assign(centers, slots, SLOT_FIT * spacing)
            if taken is not None:
                return [Slot(x, spacing) for x in slots], taken
    return None


# ---- 漏掉的卡 -----------------------------------------------------------------


def missing_slots(cards: list[DetectedCard], band_width: float, game_height: float) -> list[Slot]:
    """按“卡片左右对称地排在画面正中”推算还有哪几张没认出来。

    认出的卡正好是一排对称的三张或四张时返回空列表；怎么排都解释不了（没见过的版面）
    时也返回空列表，不瞎猜。
    """
    layout = _layout([c.line.cx for c in cards], band_width, game_height)
    if layout is None:
        return []
    slots, taken = layout
    return [slot for i, slot in enumerate(slots) if i not in taken]


def slot_crop(slot: Slot, band_width: int, band_height: int) -> tuple[int, int, int, int]:
    """单独识别这张卡时截取的范围（截取区域里的像素）：这张卡那一列，上下和横带一样高。"""
    x0 = max(0, round(slot.cx - slot.spacing / 2))
    x1 = min(band_width, round(slot.cx + slot.spacing / 2))
    return x0, 0, x1, band_height


def slot_title_box(slot: Slot, cards: list[DetectedCard], band_width: int, band_height: int) -> tuple[int, int, int, int]:
    """这张卡的标题大概在哪：左右是这张卡的宽度，上下和认出的那几张卡的标题一样。"""
    pad = median(c.line.h for c in cards) / 2
    y0 = max(0, round(min(c.line.y for c in cards) - pad))
    y1 = min(band_height, round(max(c.line.y + c.line.h for c in cards) + pad))
    x0 = max(0, round(slot.cx - slot.spacing * 0.4))
    x1 = min(band_width, round(slot.cx + slot.spacing * 0.4))
    return x0, y0, x1, y1


def recover_card(lines: Iterable[OcrLine], index: AugmentIndex, cards: list[DetectedCard], slot: Slot,
                 band_height: float) -> DetectedCard | None:
    """在单独识别的一张卡里找它的标题。lines 的坐标要先换回截取区域的坐标。

    只认这张卡位置上的、和已经认出的卡在同一排的、还没出现过的海克斯。
    """
    used = {c.match.augment.id for c in cards}
    rows = _rows(cards)
    # 已经知道左右位置了，上下放宽一些
    tolerance = 2 * _row_tolerance(band_height)
    best: tuple[tuple[float, int], DetectedCard] | None = None
    for card, members in _candidates(list(lines), index):
        if card.match.augment.id in used:
            continue
        if abs(card.line.cx - slot.cx) > SLOT_SEARCH * slot.spacing or not _on_row(card, rows, tolerance):
            continue
        key = (card.match.score, len(members))
        if best is None or key > best[0]:
            best = (key, card)
    return best[1] if best else None
