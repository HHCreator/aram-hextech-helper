"""从 OCR 结果里认出海克斯选择界面上的几张卡。

不靠固定坐标：只截屏幕中间一条横带（卡片标题所在的高度），把每行文字和
ARAMKit 的海克斯名称比对。至少认出两张、而且标题高度一致，才算选择界面真的打开了，
这样平时画面上偶然出现的文字不会误报。卡片按从左到右的顺序返回。

标题位置参考 1920×1080 的真实截图：三张或四张卡的标题都在画面高度约 39%~40% 处。
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Iterable

from aram_helper.data.augment_index import AugmentIndex, AugmentMatch
from aram_helper.vision.ocr import OcrLine

# 截取区域（占游戏画面的比例）：左、上、右、下。
# 不能切得太窄：RapidOCR 会把短边放大到固定尺寸，横带太扁时反而什么都认不出。
TITLE_BAND = (0.08, 0.30, 0.92, 0.50)
# 同一排标题的高度差不能超过画面高度的这个比例
SAME_ROW_TOLERANCE = 0.02
MIN_CARDS = 2
MAX_CARDS = 4


@dataclass(frozen=True)
class DetectedCard:
    match: AugmentMatch
    line: OcrLine  # 坐标是相对截取区域的像素


def detect_cards(lines: Iterable[OcrLine], index: AugmentIndex, band_height: float) -> list[DetectedCard]:
    """band_height 是截取区域的像素高度，用来换算“同一排”的容差。"""
    best: dict[int, DetectedCard] = {}
    for line in lines:
        match = index.match(line.text)
        if match is None:
            continue
        aid = match.augment.id
        if aid not in best or match.score > best[aid].match.score:
            best[aid] = DetectedCard(match, line)
    cards = list(best.values())
    if len(cards) < MIN_CARDS:
        return []

    # 只保留和大多数标题在同一排的
    row_y = median(c.line.cy for c in cards)
    image_height = band_height / (TITLE_BAND[3] - TITLE_BAND[1])
    tolerance = image_height * SAME_ROW_TOLERANCE
    cards = [c for c in cards if abs(c.line.cy - row_y) <= tolerance]
    if len(cards) < MIN_CARDS:
        return []

    cards.sort(key=lambda c: c.line.cx)
    if len(cards) > MAX_CARDS:
        cards = sorted(cards, key=lambda c: c.match.score, reverse=True)[:MAX_CARDS]
        cards.sort(key=lambda c: c.line.cx)
    return cards
