"""从 OCR 结果里认出海克斯选择界面上的几张卡。

不靠固定坐标：只截屏幕中间一条横带（卡片标题所在的高度），把每行文字和
ARAMKit 的海克斯名称比对。至少认出两张、而且标题高度一致，才算选择界面真的打开了，
这样平时画面上偶然出现的文字不会误报。卡片按从左到右的顺序返回。

英文名称比较长，标题可能折成两行（例如 Courage of the / Colossus），
所以上下紧挨着、左右对齐的两行也会拼起来再匹配一次。

标题位置参考 1920×1080 的真实截图：三张或四张卡的标题都在画面高度约 39%~40% 处。
横带只截到标题和下面一行（折行的标题、标签），不截卡片说明：说明文字行数多，
识别它们占了大部分时间，而我们用不到。
"""

from __future__ import annotations

from dataclasses import dataclass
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
# 分辨率低于 1080p 时，先把截图放大到相当于 1080p 的大小再识别（字太小会认错）
REFERENCE_HEIGHT = 1080
MAX_UPSCALE = 2.5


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
    line: OcrLine  # 坐标是相对截取区域的像素；两行拼起来时是两行合起来的范围
    row_y: float   # 标题第一行的中心高度，用来判断几张卡是不是在同一排


def _stacked(upper: OcrLine, lower: OcrLine) -> bool:
    """lower 是不是紧接在 upper 下面的同一个标题的第二行。"""
    gap = lower.y - (upper.y + upper.h)
    height = max(upper.h, lower.h)
    if not (-0.3 * height <= gap <= 0.8 * height):
        return False
    return abs(upper.cx - lower.cx) <= 0.5 * max(upper.w, lower.w)


def _join(upper: OcrLine, lower: OcrLine) -> OcrLine:
    x0, y0 = min(upper.x, lower.x), min(upper.y, lower.y)
    x1 = max(upper.x + upper.w, lower.x + lower.w)
    y1 = max(upper.y + upper.h, lower.y + lower.h)
    return OcrLine(f"{upper.text} {lower.text}", x0, y0, x1 - x0, y1 - y0, min(upper.score, lower.score))


def _candidates(lines: list[OcrLine], index: AugmentIndex) -> list[tuple[DetectedCard, frozenset[int]]]:
    singles = [index.match(line.text) for line in lines]
    joined = []
    continuation: set[int] = set()
    for i, upper in enumerate(lines):
        for j, lower in enumerate(lines):
            if j == i or not _stacked(upper, lower):
                continue
            both = _join(upper, lower)
            match = index.match(both.text)
            if match is None:
                continue
            joined.append((DetectedCard(match, both, upper.cy), frozenset({i, j})))
            # 上一行自己不是完整的名称、拼上下一行才对得上，说明下一行是折过去的后半截。
            # 后半截单独也可能恰好是别的海克斯（Stats on Stats on / Stats!），不能单独算。
            if singles[i] is None or singles[i].score < 1.0:
                continuation.add(j)
    found = [
        (DetectedCard(match, lines[i], lines[i].cy), frozenset({i}))
        for i, match in enumerate(singles)
        if match is not None and i not in continuation
    ]
    return found + joined


def detect_cards(lines: Iterable[OcrLine], index: AugmentIndex, band_height: float) -> list[DetectedCard]:
    """band_height 是截取区域的像素高度，用来换算“同一排”的容差。"""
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
    if len(cards) < MIN_CARDS:
        return []

    # 只保留和大多数标题在同一排的
    row_y = median(c.row_y for c in cards)
    image_height = band_height / (TITLE_BAND[3] - TITLE_BAND[1])
    tolerance = image_height * SAME_ROW_TOLERANCE
    cards = [c for c in cards if abs(c.row_y - row_y) <= tolerance]
    if len(cards) < MIN_CARDS:
        return []

    cards.sort(key=lambda c: c.line.cx)
    if len(cards) > MAX_CARDS:
        cards = sorted(cards, key=lambda c: c.match.score, reverse=True)[:MAX_CARDS]
        cards.sort(key=lambda c: c.line.cx)
    return cards
