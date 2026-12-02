"""选人阶段的置顶小窗：显示这局能拿到的英雄和各自的 tier。

独立的小窗口，不嵌入、不改动客户端；可以拖动。进入选人时自动出现、离开选人自动收起，
点 × 只收起这一次，右键菜单可以打开主窗口或退出。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aram_helper.game.watcher import Snapshot

TIER_COLORS = {
    "S": "#ff8a3d",
    "A": "#c56cf0",
    "B": "#4da3ff",
    "C": "#3ec28f",
    "D": "#8a93a6",
}
SOURCE_COLORS = {"mine": "#ffd166", "bench": "#9ad1ff", "teammate": "#c7c7d1"}

STYLE = """
#panel {
    background: rgba(16, 20, 30, 225);
    border: 1px solid rgba(255, 255, 255, 40);
    border-radius: 10px;
}
QLabel { color: #e8ebf2; font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }
#title { font-size: 13px; font-weight: bold; }
#status { font-size: 11px; color: #9aa3b5; }
#footer { font-size: 10px; color: #6c7488; }
#close { color: #9aa3b5; background: transparent; border: none; font-size: 14px; }
#close:hover { color: #ffffff; }
"""


class TierWindow(QWidget):
    quit_requested = Signal()
    hide_requested = Signal()
    open_main_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # 弹出来时不抢客户端的焦点
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("海克斯大乱斗助手")
        self.setStyleSheet(STYLE)
        self._drag_from: QPoint | None = None

        panel = QFrame(self)
        panel.setObjectName("panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("海克斯大乱斗 · 英雄强度")
        title.setObjectName("title")
        close = QPushButton("×")
        close.setObjectName("close")
        close.setFixedSize(20, 20)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setToolTip("收起小窗（下次选人还会出现）")
        close.clicked.connect(self.hide_requested.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)
        layout.addLayout(header)

        self._status = QLabel()
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._grid_host = QWidget()
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 2, 0, 0)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(4)
        layout.addWidget(self._grid_host)

        self._footer = QLabel()
        self._footer.setObjectName("footer")
        layout.addWidget(self._footer)

        self.setFixedWidth(260)
        self.show_snapshot(Snapshot(False, "", "正在启动…"))

    # ---- 显示 -----------------------------------------------------------

    def _clear_grid(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def show_snapshot(self, snap: Snapshot) -> None:
        self._status.setText(snap.status)
        self._clear_grid()
        for i, row in enumerate(snap.rows):
            color = TIER_COLORS.get(row.tier, "#5a6275")
            badge = QLabel(row.tier or "?")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(24, 20)
            badge.setStyleSheet(
                f"background:{color}; color:#10141e; border-radius:4px; font-weight:bold; font-size:12px;"
            )
            name = QLabel(row.name)
            name.setStyleSheet("font-size:13px;" + (" font-weight:bold;" if row.source == "mine" else ""))
            win = QLabel("-" if row.win_rate is None else f"{row.win_rate * 100:.1f}%")
            win.setStyleSheet("font-size:12px; color:#c9cfdb;")
            win.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            tag = QLabel(row.source_label)
            tag.setStyleSheet(f"font-size:11px; color:{SOURCE_COLORS.get(row.source, '#c7c7d1')};")
            tag.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(badge, i, 0)
            self._grid.addWidget(name, i, 1)
            self._grid.addWidget(win, i, 2)
            self._grid.addWidget(tag, i, 3)
        self._grid.setColumnStretch(1, 1)
        self._grid_host.setVisible(bool(snap.rows))
        footer = f"数据：ARAMKit {snap.data_version}" if snap.data_version else ""
        self._footer.setText(footer)
        self._footer.setVisible(bool(footer))
        self.adjustSize()

    def move_to_default_position(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.adjustSize()
        self.move(area.right() - self.width() - 24, area.top() + 120)

    # ---- 拖动和右键菜单 --------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_from)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_from = None
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        for text, signal in (
            ("打开主窗口", self.open_main_requested),
            ("收起小窗", self.hide_requested),
            ("退出", self.quit_requested),
        ):
            action = QAction(text, menu)
            action.triggered.connect(signal.emit)
            menu.addAction(action)
        menu.exec(event.globalPos())
