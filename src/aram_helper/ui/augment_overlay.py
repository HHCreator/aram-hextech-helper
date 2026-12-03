"""盖在游戏画面上的透明悬浮层：在每张海克斯卡的标题上方显示评级。

鼠标点击会穿透这个窗口落到游戏上，它不接收任何输入，也不改动游戏画面。
窗口只有几个标签那么大（不是整个游戏画面），而且只在识别结果变化时重画，
尽量少给系统合成画面添负担。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from aram_helper.game.augment_watcher import AugmentSnapshot, CardView
from aram_helper.ui.tier_window import TIER_COLORS

LABEL_W = 210
LABEL_H = 38
GAP = 10
# 窗口比标签外框多留的边（描边有 2 像素宽）
MARGIN = 3


def label_rects(snap: AugmentSnapshot, dpr: float) -> list[QRectF]:
    """每张卡的标签位置：相对游戏画面左上角的逻辑坐标，在卡片标题上方居中。"""
    g = snap.game_rect
    rects = []
    for card in snap.cards:
        t = card.title_rect
        cx = (t.left - g.left + t.width / 2) / dpr
        top = (t.top - g.top) / dpr
        rects.append(QRectF(cx - LABEL_W / 2, top - LABEL_H - GAP - t.height / dpr * 0.6, LABEL_W, LABEL_H))
    return rects


def _best_index(cards: tuple[CardView, ...]) -> int | None:
    """有英雄专属数据的卡里胜率最高的一张。"""
    best, best_rate = None, -1.0
    for i, card in enumerate(cards):
        r = card.rating
        if r.source == "champion" and r.win_rate is not None and r.win_rate > best_rate:
            best, best_rate = i, r.win_rate
    return best


class AugmentOverlay(QWidget):
    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("海克斯评级")
        self._snap = AugmentSnapshot()
        self._labels: list[QRectF] = []   # 每张卡的标签在本窗口里的位置

    def show_snapshot(self, snap: AugmentSnapshot | None) -> None:
        if snap is None or not snap.visible:
            self._snap = AugmentSnapshot()
            self._labels = []
            self.hide()
            return
        if snap == self._snap and self.isVisible():
            return
        screen = QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        rects = label_rects(snap, dpr)
        bounds = rects[0]
        for rect in rects[1:]:
            bounds = bounds.united(rect)
        bounds = bounds.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        left = math.floor(snap.game_rect.left / dpr + bounds.left())
        top = math.floor(snap.game_rect.top / dpr + bounds.top())
        right = math.ceil(snap.game_rect.left / dpr + bounds.right())
        bottom = math.ceil(snap.game_rect.top / dpr + bounds.bottom())
        offset_x = left - snap.game_rect.left / dpr
        offset_y = top - snap.game_rect.top / dpr
        self._labels = [rect.translated(-offset_x, -offset_y) for rect in rects]
        self._snap = snap
        self.setGeometry(left, top, right - left, bottom - top)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, event) -> None:
        snap = self._snap
        if not snap.visible:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        best = _best_index(snap.cards)
        for i, (card, rect) in enumerate(zip(snap.cards, self._labels)):
            self._paint_label(painter, rect, card, i == best)
        painter.end()

    def _paint_label(self, p: QPainter, rect: QRectF, card: CardView, is_best: bool) -> None:
        r = card.rating
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(16, 20, 30, 230))
        border = QColor("#ffd166") if is_best else QColor(255, 255, 255, 60)
        p.setPen(QPen(border, 2 if is_best else 1))
        p.drawPath(path)

        # tier 方块
        badge = QRectF(rect.left() + 6, rect.top() + 6, 28, rect.height() - 12)
        color = QColor(TIER_COLORS.get(r.tier, "#5a6275"))
        if r.source != "champion":
            color.setAlpha(140)
        badge_path = QPainterPath()
        badge_path.addRoundedRect(badge, 4, 4)
        p.fillPath(badge_path, color)
        p.setPen(QColor("#10141e"))
        p.setFont(QFont("Microsoft YaHei UI", 12, QFont.Weight.Bold))
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, r.tier or "?")

        # 文字
        text_rect = rect.adjusted(42, 0, -8, 0)
        p.setFont(QFont("Microsoft YaHei UI", 12))
        if r.source == "none":
            p.setPen(QColor("#9aa3b5"))
            p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, "暂无数据")
            return
        rate = f"{r.win_rate * 100:.1f}%" if r.win_rate is not None else "-"
        if r.source == "global":
            p.setPen(QColor("#9aa3b5"))
            p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, f"{rate}  通用数据")
            return
        p.setPen(QColor("#e8ebf2"))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, rate)
        right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        if is_best:
            p.setPen(QColor("#ffd166"))
            p.drawText(text_rect, right, "★")
            text_rect = text_rect.adjusted(0, 0, -20, 0)
        if r.low_sample:
            p.setPen(QColor("#9aa3b5"))
            p.drawText(text_rect, right, "样本少")
            return
        delta = r.win_rate_delta
        if delta is not None:
            # 和该英雄平均胜率比：高于平均是绿色，低于是红色
            p.setPen(QColor("#3ec28f") if delta >= 0 else QColor("#ff6b6b"))
            p.drawText(text_rect, right, f"{delta * 100:+.1f}%")
