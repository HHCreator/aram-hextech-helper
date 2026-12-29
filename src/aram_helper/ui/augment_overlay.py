"""盖在游戏画面上的透明悬浮层：在每张海克斯卡的标题上方显示评级。

每个标签最上面一行小字是列名，下面两行：上面是全阶段数据，下面是这一次选择（阶段 1~4）的数据。
每行是 tier、你这个英雄拿这张卡的胜率、选取率、收益率（比你这个英雄的平均胜率高多少，
和 ARAMKit 网站上的一样，绿色高于平均，红色低于平均）；★ 是几张里全阶段胜率最高的。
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
from PySide6.QtGui import QColor, QFont, QFontMetrics, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from aram_helper.data.models import AugmentRating, CardSynergy, Synergy
from aram_helper.game.augment_watcher import AugmentSnapshot, CardView
from aram_helper.vision.screen import Rect
from aram_helper import i18n
from aram_helper.i18n import N_, tr
from aram_helper.ui.tier_window import STAT_COLUMNS, TIER_COLORS

FONT = "Microsoft YaHei UI"
# 标签宽度：100% 缩放时 Windows 按整像素量字宽，比别的情况宽一些，这样 11 号字的三列数字也放得下
LABEL_W = 264
# 英文界面的标签宽度：右边的 All stages、收益率那一列的 Low sample、联动里的名称都比中文长。
# 1080p 125% 缩放时 280 是 350 物理像素，相邻两张卡（中心相距约 356）的标签仍然碰不到
LABEL_W_EN = 280
ROW_H = 24
PAD = 6
GAP = 10
# 最上面列名（胜率 / 选取率 / 收益率）那一行的高度
HEAD_H = 16
# 每行右边“全阶段 / 阶段 2”小字至少占这么宽（英文宽一些时按字的宽度来，见 tag_width）
TAG_W = 40
# tier 方块右边的文字从哪开始（方块在 6~34）
TEXT_LEFT = 42
# 三列数字占的范围：从方块右边到右边小字前（每列前面还会自动留空，见 column_edges）
NUM_LEFT = 36
NUM_RIGHT_PAD = 6
MIN_COL_GAP = 4
# 数字的字号：先用 11 号，放不下再用小的
NUMBER_SIZES = (11, 10, 9)
# 三列的列名，和每列最宽时的数字（用来算每列要多宽）
COLUMNS = tuple(zip(STAT_COLUMNS, ("88.8%", "88.8%", "+88.8%")))
# 收益率那一列没有数字时写的小字（英文比数字宽，排列的时候也要算上）
GLOBAL_TEXT = N_("通用数据")
LOW_SAMPLE_TEXT = N_("样本少")
# 窗口比标签外框多留的边（描边有 2 像素宽）
MARGIN = 3
# 联动每行的高度、和上面评级之间的间隔、左边“已有 / 装备 / 海克斯”小字占的宽度
SYN_ROW_H = 19
SYN_GAP = 6
SYN_TAG_W = 40
# 一行里两个联动之间的空隙
SYN_SPACING = 10
# 联动三行左边的小字
SYNERGY_TAGS = (N_("已有"), N_("装备"), N_("海克斯"))
GOOD, BAD = "#3ec28f", "#ff6b6b"
WHITE, LIGHT, GREY = "#e8ebf2", "#c3c9d6", "#9aa3b5"


def has_stage_rows(snap: AugmentSnapshot) -> bool:
    return any(card.stage_rating is not None for card in snap.cards)


def synergy_rows(synergy: CardSynergy | None) -> list[tuple[str, tuple[Synergy, ...]]]:
    """标签下面要画的联动行：（左边的小字，这一行的联动）。没有的行不画。"""
    if synergy is None:
        return []
    rows = zip(SYNERGY_TAGS, (synergy.active, synergy.items, synergy.augments))
    return [(tr(tag), entries) for tag, entries in rows if entries]


def label_width() -> int:
    return LABEL_W_EN if i18n.is_english() else LABEL_W


def label_height(snap: AugmentSnapshot, card: CardView | None = None, show_synergy: bool = False) -> float:
    rows = 2 if has_stage_rows(snap) else 1
    height = PAD * 2 + HEAD_H + ROW_H * rows + 2 * (rows - 1)
    extra = len(synergy_rows(card.synergy)) if (show_synergy and card is not None) else 0
    if extra:
        height += SYN_GAP + SYN_ROW_H * extra
    return height


def label_rects(snap: AugmentSnapshot, dpr: float, show_synergy: bool = False) -> list[QRectF]:
    """每张卡的标签位置：相对游戏画面左上角的逻辑坐标，在卡片标题上方居中，底边对齐。"""
    g = snap.game_rect
    width = label_width()
    rects = []
    for card in snap.cards:
        height = label_height(snap, card, show_synergy)
        t = card.title_rect
        cx = (t.left - g.left + t.width / 2) / dpr
        top = (t.top - g.top) / dpr
        rects.append(QRectF(cx - width / 2, top - height - GAP - t.height / dpr * 0.6, width, height))
    return rects


def missing_rects(snap: AugmentSnapshot, dpr: float) -> list[QRectF]:
    """没认出来的卡的提示标签：和别的标签一样大，放在那张卡标题的上方。"""
    g = snap.game_rect
    height = label_height(snap)
    width = label_width()
    rects = []
    for m in snap.missing:
        cx = (m.left - g.left + m.width / 2) / dpr
        top = (m.top - g.top) / dpr
        rects.append(QRectF(cx - width / 2, top - height - GAP, width, height))
    return rects


def screen_areas(rects: list[QRectF], game: Rect, dpr: float) -> tuple[Rect, ...]:
    """标签（相对游戏画面左上角的逻辑坐标）在屏幕上占的范围：物理像素，连描边一起。"""
    areas = []
    for r in rects:
        r = r.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN)
        left, top = math.floor(r.left() * dpr), math.floor(r.top() * dpr)
        right, bottom = math.ceil(r.right() * dpr), math.ceil(r.bottom() * dpr)
        areas.append(Rect(game.left + left, game.top + top, right - left, bottom - top))
    return tuple(areas)


def _shown_part(snap: AugmentSnapshot) -> tuple:
    """悬浮层上画出来的那些内容。"""
    return snap.game_rect, snap.cards, snap.missing, snap.stage


def synergy_text(s: Synergy) -> str:
    return f"{s.value * 100:+.1f}%"


def pct_text(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def gain_text(value: float) -> str:
    return f"{value * 100:+.1f}%"


def row_cells(r: AugmentRating) -> tuple[tuple[str, str, bool], ...]:
    """一行里胜率、选取率、收益率三列要写的字：（文字，颜色，是不是小字）。

    收益率和 ARAMKit 网站上的一样，是这张卡的胜率减这个英雄的平均胜率。通用数据是全英雄的胜率，
    减这个英雄的平均胜率没有意义，那一列写“通用数据”；样本太少时写“样本少”。这两种情况数字用灰色，只做参考。
    """
    plain = r.source == "champion" and not r.low_sample
    win = (pct_text(r.win_rate), WHITE if plain else GREY, False)
    pick = (pct_text(r.pick_rate), LIGHT if plain else GREY, False)
    gain = r.gain
    if r.source == "global":
        last = (tr(GLOBAL_TEXT), GREY, True)
    elif r.low_sample:
        last = (tr(LOW_SAMPLE_TEXT), GREY, True)
    elif gain is None:
        last = ("-", GREY, False)
    else:
        last = (gain_text(gain), GOOD if gain >= 0 else BAD, False)   # 高于该英雄平均胜率是绿色，低是红色
    return win, pick, last


def stage_tag(stage: int | None) -> str:
    """第二行右边的小字：这是第几次选择（阶段）的数据。"""
    return tr("阶段 {stage}", stage=stage) if stage else tr("本阶段")


def tag_width() -> float:
    """每行右边“全阶段 / 阶段 2”小字占的宽度：中文是 TAG_W；英文（All stages、Stage 2）宽一些，按最宽的那个。"""
    if not i18n.is_english():
        return TAG_W
    metrics = QFontMetricsF(QFont(FONT, 9))
    return max(TAG_W, *(math.ceil(metrics.horizontalAdvance(t)) + 2
                        for t in (tr("全阶段"), stage_tag(4), stage_tag(None))))


def syn_tag_width() -> float:
    """联动每行左边“已有 / 装备 / 海克斯”小字占的宽度：中文是 SYN_TAG_W；英文（Owned）按最宽的那个。"""
    if not i18n.is_english():
        return SYN_TAG_W
    metrics = QFontMetricsF(QFont(FONT, 9))
    return max(SYN_TAG_W, *(math.ceil(metrics.horizontalAdvance(tr(t))) + 6 for t in SYNERGY_TAGS))


def column_edges(metrics: QFontMetrics, left: float, right: float) -> list[float]:
    """胜率、选取率、收益率三列数字的右边缘（数字靠右对齐，小数点上下对齐）。

    三列按最宽的数字排，剩下的空平均分到各列前面（至少留 MIN_COL_GAP）。
    收益率那一列有时写“通用数据”“样本少”（9 号小字），英文的比数字宽，按宽的排。
    """
    widths = [metrics.horizontalAdvance(sample) for _, sample in COLUMNS]
    small = QFontMetricsF(QFont(FONT, 9))
    widths[-1] = max(widths[-1], *(small.horizontalAdvance(tr(t)) for t in (GLOBAL_TEXT, LOW_SAMPLE_TEXT)))
    gap = max(MIN_COL_GAP, (right - left - sum(widths)) / len(widths))
    edges, x = [], left
    for w in widths:
        x += gap + w
        edges.append(x)
    return edges


def number_layout(left: float, right: float) -> tuple[QFont, list[float]]:
    """数字用的字体和三列的右边缘。11 号字放不下时（系统字体比微软雅黑宽）换小一号。"""
    for size in NUMBER_SIZES:
        font = QFont(FONT, size)
        edges = column_edges(QFontMetrics(font), left, right)
        if edges[-1] <= right:
            break
    return font, edges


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
        self.setWindowTitle(tr("海克斯评级"))
        self._snap = AugmentSnapshot()
        self._labels: list[QRectF] = []   # 每张卡的标签在本窗口里的位置
        self._gaps: list[QRectF] = []     # 没认出来的卡的提示在本窗口里的位置
        # 标签现在在屏幕上的位置（物理像素）。识别线程会读它，所以每次整个换掉，不在原地改
        self.areas: tuple[Rect, ...] = ()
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
            self.areas = ()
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
        self.areas = screen_areas(rects + gaps, snap.game_rect, dpr)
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
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr("这张没认出来"))

    def _paint_label(self, p: QPainter, rect: QRectF, card: CardView, is_best: bool) -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.fillPath(path, QColor(16, 20, 30, 230))
        border = QColor("#ffd166") if is_best else QColor(255, 255, 255, 60)
        p.setPen(QPen(border, 2 if is_best else 1))
        p.drawPath(path)

        two_rows = has_stage_rows(self._snap)
        layout = number_layout(rect.left() + NUM_LEFT, rect.right() - 8 - tag_width() - NUM_RIGHT_PAD)
        head = QRectF(rect.left(), rect.top() + PAD, rect.width(), HEAD_H)
        self._paint_head(p, head, layout[1], is_best)
        row = QRectF(rect.left(), head.bottom(), rect.width(), ROW_H)
        self._paint_row(p, row, card.rating, tr("全阶段") if two_rows else "", layout)
        if two_rows:
            row = row.translated(0, ROW_H + 2)
            stage = stage_tag(self._snap.stage)
            if card.stage_rating is None:
                p.setPen(QColor("#9aa3b5"))
                p.setFont(QFont(FONT, 10))
                p.drawText(row.adjusted(40, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter,
                           tr("{stage}：暂无数据", stage=stage))
            else:
                self._paint_row(p, row, card.stage_rating, stage, layout)
        if self.show_synergy:
            self._paint_synergy(p, QRectF(rect.left(), row.bottom() + SYN_GAP, rect.width(), SYN_ROW_H), card)

    def _paint_synergy(self, p: QPainter, row: QRectF, card: CardView) -> None:
        rows = synergy_rows(card.synergy)
        if not rows:
            return
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(row.topLeft() + QPointF(8, -SYN_GAP / 2), row.topRight() + QPointF(-8, -SYN_GAP / 2))
        font = QFont(FONT, 9)
        metrics = QFontMetricsF(font)   # 带小数的字宽：英文字母的宽度不是整像素，取整后会把放得下的名字也缩略掉
        p.setFont(font)
        tag_w = syn_tag_width()
        for tag, entries in rows:
            p.setPen(QColor("#8a93a6"))
            p.drawText(row.adjusted(8, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, tag)
            x, right = row.left() + 8 + tag_w, row.right() - 8
            for i, s in enumerate(entries):
                value = synergy_text(s)
                value_w = metrics.horizontalAdvance(value)
                name, name_w = s.name, metrics.horizontalAdvance(s.name)
                if x + name_w + 4 + value_w > right:
                    if i:            # 放不下第二个就不放
                        break
                    # 第一个放不下就把名字缩略
                    name = metrics.elidedText(s.name, Qt.TextElideMode.ElideRight, max(0.0, right - x - 4 - value_w))
                    name_w = metrics.horizontalAdvance(name)
                p.setPen(QColor("#d5dae5"))
                p.drawText(QRectF(x, row.top(), name_w + 1, row.height()), Qt.AlignmentFlag.AlignVCenter, name)
                x += name_w + 4
                p.setPen(QColor(GOOD if s.value >= 0 else BAD))
                p.drawText(QRectF(x, row.top(), value_w + 1, row.height()), Qt.AlignmentFlag.AlignVCenter, value)
                x += value_w + SYN_SPACING
            row = row.translated(0, SYN_ROW_H)

    def _paint_head(self, p: QPainter, head: QRectF, edges: list[float], star: bool) -> None:
        """列名：胜率、选取率、收益率，对齐下面的数字；★ 放在右上角。"""
        p.setFont(QFont(FONT, 9))
        p.setPen(QColor("#8a93a6"))
        right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        for (name, _), edge in zip(COLUMNS, edges):
            p.drawText(QRectF(edge - 60, head.top(), 60, head.height()), right, tr(name))
        if star:
            p.setPen(QColor("#ffd166"))
            p.setFont(QFont(FONT, 10))
            p.drawText(head.adjusted(0, 0, -8, 0), right, "★")

    def _paint_row(
        self, p: QPainter, row: QRectF, r: AugmentRating, tag: str, layout: tuple[QFont, list[float]]
    ) -> None:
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

        left = Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        if tag:
            p.setPen(QColor("#8a93a6"))
            p.setFont(QFont(FONT, 9))
            p.drawText(row.adjusted(0, 0, -8, 0), right, tag)
        number_font, edges = layout
        if r.source == "none":
            p.setPen(QColor(GREY))
            p.setFont(number_font)
            p.drawText(row.adjusted(TEXT_LEFT, 0, 0, 0), left, tr("暂无数据"))
            return
        small = QFont(FONT, 9)
        for (text, color, is_small), edge in zip(row_cells(r), edges):
            p.setPen(QColor(color))
            p.setFont(small if is_small else number_font)
            p.drawText(QRectF(edge - 80, row.top(), 80, row.height()), right, text)
