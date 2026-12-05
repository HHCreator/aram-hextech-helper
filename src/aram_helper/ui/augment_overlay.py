"""盖在游戏画面上的透明悬浮层：在每张海克斯卡的标题上方显示评级。

每个标签两行：上面是全阶段数据，下面是这一次选择（阶段 1~4）的数据。每行是 tier、
你这个英雄拿这张卡的胜率、和你这个英雄平均胜率的差距；★ 是几张里全阶段胜率最高的。
推算出有卡、但没认出来的位置，显示一个灰色的“这张没认出来”，免得以为只有这几张。

下面再加最多三行联动（可以在主窗口关掉），没有就不占地方：
  已有    和身上的装备、这局已选的海克斯的联动（绿色是配合得好，红色是互相拖后腿）
  装备    还没出、出了会配合得好的装备
  海克斯  之后几次选择可以去配的海克斯
每行放得下几个就放几个（至少一个，名字太长时缩略），数字是联动值（见 data/synergy.py）。
有联动的标签会长一些，标签底边都贴着卡片标题，往上长，盖住的是卡片的图标，不挡标题和说明文字。

鼠标点击会穿透这个窗口落到游戏上，它不接收任何输入，也不改动游戏画面。
窗口只有几个标签那么大（不是整个游戏画面），而且只在识别结果变化时重画，
尽量少给系统合成画面添负担。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from aram_helper.data.models import AugmentRating, CardSynergy, Synergy
from aram_helper.game.augment_watcher import AugmentSnapshot, CardView
from aram_helper.ui.tier_window import TIER_COLORS

FONT = "Microsoft YaHei UI"
LABEL_W = 252
ROW_H = 24
PAD = 6
GAP = 10
# 每行右边“全阶段 / 阶段 2”小字占的宽度
TAG_W = 40
# 窗口比标签外框多留的边（描边有 2 像素宽）
MARGIN = 3
# 联动每行的高度、和上面评级之间的间隔、左边“已有 / 装备 / 海克斯”小字占的宽度
SYN_ROW_H = 19
SYN_GAP = 6
SYN_TAG_W = 40
# 一行里两个联动之间的空隙
SYN_SPACING = 10
GOOD, BAD = "#3ec28f", "#ff6b6b"


def has_stage_rows(snap: AugmentSnapshot) -> bool:
    return any(card.stage_rating is not None for card in snap.cards)


def synergy_rows(synergy: CardSynergy | None) -> list[tuple[str, tuple[Synergy, ...]]]:
    """标签下面要画的联动行：（左边的小字，这一行的联动）。没有的行不画。"""
    if synergy is None:
        return []
    rows = [("已有", synergy.active), ("装备", synergy.items), ("海克斯", synergy.augments)]
    return [(tag, entries) for tag, entries in rows if entries]


def label_height(snap: AugmentSnapshot, card: CardView | None = None, show_synergy: bool = False) -> float:
    rows = 2 if has_stage_rows(snap) else 1
    height = PAD * 2 + ROW_H * rows + 2 * (rows - 1)
    extra = len(synergy_rows(card.synergy)) if (show_synergy and card is not None) else 0
    if extra:
        height += SYN_GAP + SYN_ROW_H * extra
    return height


def label_rects(snap: AugmentSnapshot, dpr: float, show_synergy: bool = False) -> list[QRectF]:
    """每张卡的标签位置：相对游戏画面左上角的逻辑坐标，在卡片标题上方居中，底边对齐。"""
    g = snap.game_rect
    rects = []
    for card in snap.cards:
        height = label_height(snap, card, show_synergy)
        t = card.title_rect
        cx = (t.left - g.left + t.width / 2) / dpr
        top = (t.top - g.top) / dpr
        rects.append(QRectF(cx - LABEL_W / 2, top - height - GAP - t.height / dpr * 0.6, LABEL_W, height))
    return rects


def missing_rects(snap: AugmentSnapshot, dpr: float) -> list[QRectF]:
    """没认出来的卡的提示标签：和别的标签一样大，放在那张卡标题的上方。"""
    g = snap.game_rect
    height = label_height(snap)
    rects = []
    for m in snap.missing:
        cx = (m.left - g.left + m.width / 2) / dpr
        top = (m.top - g.top) / dpr
        rects.append(QRectF(cx - LABEL_W / 2, top - height - GAP, LABEL_W, height))
    return rects


def _shown_part(snap: AugmentSnapshot) -> tuple:
    """悬浮层上画出来的那些内容。"""
    return snap.game_rect, snap.cards, snap.missing, snap.stage


def synergy_text(s: Synergy) -> str:
    return f"{s.value * 100:+.1f}%"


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
        self._gaps: list[QRectF] = []     # 没认出来的卡的提示在本窗口里的位置
        self.show_synergy = True          # 标签下面显示装备、海克斯联动

    def set_show_synergy(self, value: bool) -> None:
        if value == self.show_synergy:
            return
        self.show_synergy = value
        if self._snap.visible:
            snap, self._snap = self._snap, AugmentSnapshot()
            self.show_snapshot(snap)   # 标签高度变了，重新排

    def show_snapshot(self, snap: AugmentSnapshot | None) -> None:
        if snap is None or not snap.visible:
            self._snap = AugmentSnapshot()
            self._labels = []
            self._gaps = []
            self.hide()
            return
        if _shown_part(snap) == _shown_part(self._snap) and self.isVisible():
            return  # 只是识别到的其他文字变了，标签不用重画
        screen = QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        rects = label_rects(snap, dpr, self.show_synergy)
        gaps = missing_rects(snap, dpr)
        bounds = rects[0]
        for rect in rects[1:] + gaps:
            bounds = bounds.united(rect)
        bounds = bounds.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        left = math.floor(snap.game_rect.left / dpr + bounds.left())
        top = math.floor(snap.game_rect.top / dpr + bounds.top())
        right = math.ceil(snap.game_rect.left / dpr + bounds.right())
        bottom = math.ceil(snap.game_rect.top / dpr + bounds.bottom())
        offset_x = left - snap.game_rect.left / dpr
        offset_y = top - snap.game_rect.top / dpr
        self._labels = [rect.translated(-offset_x, -offset_y) for rect in rects]
        self._gaps = [rect.translated(-offset_x, -offset_y) for rect in gaps]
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
        for rect in self._gaps:
            self._paint_missing(painter, rect)
        painter.end()

    def _paint_missing(self, p: QPainter, rect: QRectF) -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(16, 20, 30, 170))
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawPath(path)
        p.setPen(QColor("#9aa3b5"))
        p.setFont(QFont(FONT, 10))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "这张没认出来")

    def _paint_label(self, p: QPainter, rect: QRectF, card: CardView, is_best: bool) -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(16, 20, 30, 230))
        border = QColor("#ffd166") if is_best else QColor(255, 255, 255, 60)
        p.setPen(QPen(border, 2 if is_best else 1))
        p.drawPath(path)

        two_rows = has_stage_rows(self._snap)
        row = QRectF(rect.left(), rect.top() + PAD, rect.width(), ROW_H)
        self._paint_row(p, row, card.rating, "全阶段" if two_rows else "", is_best)
        if two_rows:
            row = row.translated(0, ROW_H + 2)
            stage = f"阶段 {self._snap.stage}" if self._snap.stage else "本阶段"
            if card.stage_rating is None:
                p.setPen(QColor("#9aa3b5"))
                p.setFont(QFont(FONT, 10))
                p.drawText(row.adjusted(40, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, f"{stage}：暂无数据")
            else:
                self._paint_row(p, row, card.stage_rating, stage, False)
        if self.show_synergy:
            self._paint_synergy(p, QRectF(rect.left(), row.bottom() + SYN_GAP, rect.width(), SYN_ROW_H), card)

    def _paint_synergy(self, p: QPainter, row: QRectF, card: CardView) -> None:
        rows = synergy_rows(card.synergy)
        if not rows:
            return
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(row.topLeft() + QPointF(8, -SYN_GAP / 2), row.topRight() + QPointF(-8, -SYN_GAP / 2))
        font = QFont(FONT, 9)
        metrics = QFontMetrics(font)
        p.setFont(font)
        for tag, entries in rows:
            p.setPen(QColor("#8a93a6"))
            p.drawText(row.adjusted(8, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, tag)
            x, right = row.left() + 8 + SYN_TAG_W, row.right() - 8
            for i, s in enumerate(entries):
                value = synergy_text(s)
                value_w = metrics.horizontalAdvance(value)
                name_w = metrics.horizontalAdvance(s.name)
                need = name_w + 4 + value_w
                if x + need > right:
                    if i:            # 放不下第二个就不放
                        break
                    name_w = max(0, right - x - 4 - value_w)   # 第一个放不下就把名字缩略
                name = metrics.elidedText(s.name, Qt.TextElideMode.ElideRight, name_w)
                name_w = metrics.horizontalAdvance(name)
                p.setPen(QColor("#d5dae5"))
                p.drawText(QRectF(x, row.top(), name_w + 1, row.height()), Qt.AlignmentFlag.AlignVCenter, name)
                x += name_w + 4
                p.setPen(QColor(GOOD if s.value >= 0 else BAD))
                p.drawText(QRectF(x, row.top(), value_w + 1, row.height()), Qt.AlignmentFlag.AlignVCenter, value)
                x += value_w + SYN_SPACING
            row = row.translated(0, SYN_ROW_H)

    def _paint_row(self, p: QPainter, row: QRectF, r: AugmentRating, tag: str, star: bool) -> None:
        # tier 方块
        badge = QRectF(row.left() + 6, row.top() + 1, 28, row.height() - 2)
        color = QColor(TIER_COLORS.get(r.tier, "#5a6275"))
        if r.source != "champion":
            color.setAlpha(140)
        badge_path = QPainterPath()
        badge_path.addRoundedRect(badge, 4, 4)
        p.fillPath(badge_path, color)
        p.setPen(QColor("#10141e"))
        p.setFont(QFont(FONT, 11, QFont.Weight.Bold))
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, r.tier or "?")

        text = row.adjusted(42, 0, -8, 0)
        left = Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        if tag:
            p.setPen(QColor("#8a93a6"))
            p.setFont(QFont(FONT, 9))
            p.drawText(text, right, tag)
            text = text.adjusted(0, 0, -TAG_W, 0)
        p.setFont(QFont(FONT, 11))
        if r.source == "none":
            p.setPen(QColor("#9aa3b5"))
            p.drawText(text, left, "暂无数据")
            return
        rate = f"{r.win_rate * 100:.1f}%" if r.win_rate is not None else "-"
        if r.source == "global":
            p.setPen(QColor("#9aa3b5"))
            p.drawText(text, left, f"{rate}  通用数据")
            return
        p.setPen(QColor("#e8ebf2"))
        p.drawText(text, left, rate)
        if star:
            p.setPen(QColor("#ffd166"))
            p.drawText(text, right, "★")
            text = text.adjusted(0, 0, -18, 0)
        if r.low_sample:
            p.setPen(QColor("#9aa3b5"))
            p.drawText(text, right, "样本少")
            return
        delta = r.win_rate_delta
        if delta is not None:
            # 和该英雄平均胜率比：高于平均是绿色，低于是红色
            p.setPen(QColor("#3ec28f") if delta >= 0 else QColor("#ff6b6b"))
            p.drawText(text, right, f"{delta * 100:+.1f}%")
