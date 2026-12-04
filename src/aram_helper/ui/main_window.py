"""主窗口：在任务栏里显示，看各环节的状态、开关小窗、导出或复制诊断信息、卸载。

最小化或点关闭都会收进托盘，程序继续在后台运行；从托盘菜单“退出”才真正关掉。
"""

from __future__ import annotations

import logging
import platform
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aram_helper import __version__
from aram_helper.data import name_locale_for
from aram_helper.game.augment_watcher import LOCALE_LABEL, AugmentSnapshot
from aram_helper.game.watcher import IN_GAME_PHASES, Snapshot
from aram_helper.ui.diagnostics import default_folder, reveal_in_folder, suggested_name, write_diagnostics
from aram_helper.ui.icon import app_icon

logger = logging.getLogger(__name__)

MAX_LOG_LINES = 500
MAX_OCR_TEXT = 240
# 数据加载失败时告诉用户怎么办
DATA_HINT = "能打开 aramkit.com 或 aramkit.cn 其中一个网站就能用，程序会自动换着试；都打不开时请检查网络或代理设置"

STYLE = """
QWidget { font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; font-size: 13px; }
#appTitle { font-size: 18px; font-weight: bold; }
#version { color: #7a8194; }
QGroupBox { font-weight: bold; margin-top: 8px; }
QGroupBox QLabel, QGroupBox QCheckBox { font-weight: normal; }
#fieldName { color: #7a8194; }
#ok { color: #1f9d55; }
#warn { color: #c77700; }
QPlainTextEdit { font-family: Consolas, "Microsoft YaHei UI", monospace; font-size: 12px; }
"""


def locale_text(locale: str) -> str:
    if not locale:
        return "未知"
    name_locale = name_locale_for(locale)
    label = LOCALE_LABEL.get(name_locale or "", "不支持")
    return f"{label}（{locale}）"


class MainWindow(QWidget):
    tier_option_changed = Signal(bool)
    overlay_option_changed = Signal(bool)
    build_option_changed = Signal(bool)
    quit_requested = Signal()
    uninstall_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("海克斯大乱斗助手")
        self.setWindowIcon(app_icon())
        self.setStyleSheet(STYLE)
        self.tray_available = False   # 由主程序设置：没有托盘时，关窗口就是退出
        self._hint_shown = False
        self.on_hidden_to_tray = lambda: None
        self.data_report = lambda: ""   # 由主程序设置：各数据地址的成败记录，写进诊断信息

        self._phase = ""
        self._data_version = ""
        self._data_source = ""
        self._my_champion = ""
        self._last_ocr = ""
        self._last_capture = None          # 最近一次海克斯截图（只在内存里）
        self.reveal = reveal_in_folder     # 导出后打开所在文件夹；测试里换掉
        self._export_dir: Path | None = None   # 上次导出选的文件夹（只记在内存里，下次打开还是桌面）

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(40, 40))
        title = QLabel("海克斯大乱斗助手")
        title.setObjectName("appTitle")
        version = QLabel(f"v{__version__}")
        version.setObjectName("version")
        header.addWidget(logo)
        header.addWidget(title)
        header.addWidget(version, 0, Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)
        root.addLayout(header)

        status_box = QGroupBox("当前状态")
        form = QFormLayout(status_box)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(6)
        self._fields: dict[str, QLabel] = {}
        for key, label in (
            ("client", "客户端"),
            ("phase", "阶段"),
            ("locale", "游戏语言"),
            ("champion", "我的英雄"),
            ("augments", "海克斯识别"),
            ("ocr", "识别到的文字"),
            ("data", "数据"),
        ):
            name = QLabel(label)
            name.setObjectName("fieldName")
            value = QLabel("-")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(name, value)
            self._fields[key] = value
        root.addWidget(status_box)

        options = QGroupBox("小窗")
        opt_layout = QVBoxLayout(options)
        self._tier_check = QCheckBox("选人时显示英雄强度、平衡调整、召唤师技能和加点")
        self._build_check = QCheckBox("对局中显示出装和加点小窗")
        self._overlay_check = QCheckBox("对局中在海克斯卡片上显示评级（游戏需要无边框模式）")
        for box, signal in (
            (self._tier_check, self.tier_option_changed),
            (self._build_check, self.build_option_changed),
            (self._overlay_check, self.overlay_option_changed),
        ):
            box.setChecked(True)
            box.toggled.connect(signal.emit)
            opt_layout.addWidget(box)
        root.addWidget(options)

        log_box = QGroupBox("运行记录")
        log_layout = QVBoxLayout(log_box)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(MAX_LOG_LINES)
        self._log.setMinimumHeight(140)
        log_layout.addWidget(self._log)
        root.addWidget(log_box, 1)

        buttons = QHBoxLayout()
        self._export = QPushButton("导出诊断文件")
        self._export.setToolTip("把状态、运行记录和最近一次海克斯截图存成一个文件（位置自己选，默认桌面），"
                                "并打开所在文件夹，出问题时直接把文件发出去")
        self._export.clicked.connect(lambda: self.export_diagnostics())
        self._copy = QPushButton("复制")
        self._copy.setToolTip("只把文字版诊断信息复制到剪贴板")
        self._copy.clicked.connect(self._copy_diagnostics)
        self._uninstall = QPushButton("卸载…")
        self._uninstall.setToolTip("关掉程序，删掉程序文件和 Windows 记下的托盘图标、通知设置等记录；"
                                   "不动游戏文件，也不删导出的诊断文件")
        self._uninstall.clicked.connect(self.uninstall_requested.emit)
        to_tray = QPushButton("收到托盘")
        to_tray.clicked.connect(self.hide_to_tray)
        quit_button = QPushButton("退出")
        quit_button.clicked.connect(self.quit_requested.emit)
        buttons.addWidget(self._export)
        buttons.addWidget(self._copy)
        buttons.addStretch(1)
        buttons.addWidget(self._uninstall)
        buttons.addWidget(to_tray)
        buttons.addWidget(quit_button)
        root.addLayout(buttons)

        self.resize(540, 640)

    # ---- 选项 -----------------------------------------------------------

    def set_options(self, show_tier: bool, show_overlay: bool, show_build: bool = True) -> None:
        for box, value in ((self._tier_check, show_tier), (self._overlay_check, show_overlay),
                           (self._build_check, show_build)):
            box.blockSignals(True)
            box.setChecked(value)
            box.blockSignals(False)

    # ---- 状态 -----------------------------------------------------------

    def _set(self, key: str, text: str, style: str = "") -> None:
        label = self._fields[key]
        label.setText(text or "-")
        if label.objectName() != style:
            label.setObjectName(style)
            label.style().unpolish(label)
            label.style().polish(label)

    def show_snapshot(self, snap: Snapshot) -> None:
        self._phase = snap.phase
        if snap.connected:
            self._set("client", "已连接", "ok")
            self._set("phase", snap.status)
        else:
            self._set("client", snap.status, "warn")
            self._set("phase", "-")
        self._set("locale", locale_text(snap.locale))
        mine = next((row for row in snap.rows if row.source == "mine"), None)
        if mine is not None:
            self._my_champion = mine.name
        if snap.in_champ_select:
            self._set("champion", self._my_champion)
        elif snap.phase in IN_GAME_PHASES and snap.guide is not None:
            self._my_champion = snap.guide.name
            self._set("champion", self._my_champion)
        self._show_data(snap)

    def _show_data(self, snap: Snapshot) -> None:
        if snap.data_version:
            self._data_version = snap.data_version
        if snap.data_source:
            self._data_source = snap.data_source
        if not self._data_version:
            if snap.data_error:
                self._set("data", f"ARAMKit 数据加载失败：{snap.data_error}。{DATA_HINT}", "warn")
            else:
                self._set("data", "-")
            return
        text = f"ARAMKit {self._data_version}"
        if self._data_source:
            text += f"（来自 {self._data_source}）"
        if snap.data_error:
            self._set("data", f"{text}；最近一次加载失败：{snap.data_error}", "warn")
        else:
            self._set("data", text)

    def show_augments(self, aug: AugmentSnapshot | None) -> None:
        if self._phase not in IN_GAME_PHASES or aug is None:
            self._set("augments", "进入对局后自动识别")
            return
        if aug.champion_name:
            self._set("champion", aug.champion_name)
        if aug.visible:
            names = "、".join(card.rating.augment.name for card in aug.cards)
            stage = f"（第 {aug.stage} 次选择）" if aug.stage else ""
            self._set("augments", f"已认出 {len(aug.cards)} 张{stage}：{names}", "ok")
        elif aug.note:
            self._set("augments", aug.note, "warn")
        else:
            self._set("augments", "等待海克斯选择界面")
        if aug.capture is not None:
            self._last_capture = aug.capture
        if aug.ocr_lines:
            text = " | ".join(aug.ocr_lines)
            if len(text) > MAX_OCR_TEXT:
                text = text[:MAX_OCR_TEXT] + "…"
            self._last_ocr = f"{time.strftime('%H:%M:%S')}  {text}"
            self._set("ocr", self._last_ocr)

    def append_log(self, line: str) -> None:
        self._log.appendPlainText(line)

    # ---- 诊断信息 -------------------------------------------------------

    def diagnostics_text(self) -> str:
        lines = [f"海克斯大乱斗助手 v{__version__}", f"系统：{platform.platform()}，Python {platform.python_version()}"]
        for screen in QGuiApplication.screens():
            size = screen.size()
            ratio = screen.devicePixelRatio()
            lines.append(f"屏幕：{round(size.width() * ratio)}x{round(size.height() * ratio)}，缩放 {ratio * 100:.0f}%")
        names = {"client": "客户端", "phase": "阶段", "locale": "游戏语言", "champion": "我的英雄",
                 "augments": "海克斯识别", "ocr": "识别到的文字", "data": "数据"}
        lines += [f"{label}：{self._fields[key].text()}" for key, label in names.items()]
        try:
            report = self.data_report()
        except Exception as exc:  # 诊断信息本身不能出错
            report = f"数据地址：读取失败（{exc}）"
        if report:
            lines.append(report)
        lines.append("—— 运行记录 ——")
        lines.append(self._log.toPlainText())
        return "\n".join(lines)

    def _copy_diagnostics(self) -> None:
        QGuiApplication.clipboard().setText(self.diagnostics_text())
        self._copy.setText("已复制 ✓")
        QTimer.singleShot(1500, lambda: self._copy.setText("复制"))

    @staticmethod
    def export_folder() -> Path:
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        try:
            if desktop and Path(desktop).is_dir():
                return Path(desktop)   # 桌面被 OneDrive 接管时也能找对
        except OSError:
            pass
        return default_folder()

    def ask_export_path(self, has_capture: bool) -> Path | None:
        """弹出“另存为”窗口让用户选位置，默认桌面（或这次运行里上次选的文件夹）。取消时返回 None。"""
        folder = self._export_dir or self.export_folder()
        capture_hint = self._last_capture if has_capture else None
        name = suggested_name(capture_hint)
        file_filter = "zip 压缩包 (*.zip)" if has_capture else "文本文件 (*.txt)"
        chosen, _ = QFileDialog.getSaveFileName(self, "保存诊断文件", str(folder / name), file_filter)
        return Path(chosen) if chosen else None

    def export_diagnostics(self, path: Path | None = None) -> Path | None:
        """导出诊断文件（有截图时是 zip，否则是 txt），然后打开所在文件夹。
        不传 path 时先弹窗让用户选保存位置。"""
        capture = self._last_capture
        if path is None:
            path = self.ask_export_path(capture is not None)
            if path is None:
                return None
        try:
            text = self.diagnostics_text()
            if capture is not None:
                text += "\n（附件里的“海克斯截图.png”是最近一次拿去识别的画面）"
            path = write_diagnostics(path, text, capture)
        except Exception as exc:
            logger.warning("导出诊断文件失败：%s", exc)
            QMessageBox.warning(self, "导出失败", f"诊断文件没能保存：{exc}\n可以换个位置再试，或者先用“复制”把文字版复制出来。")
            return None
        self._export_dir = path.parent
        logger.info("诊断文件已保存：%s", path)
        self._export.setText("已导出 ✓")
        QTimer.singleShot(1500, lambda: self._export.setText("导出诊断文件"))
        try:
            self.reveal(path)
        except Exception as exc:
            logger.warning("打开文件夹失败：%s", exc)
        return path

    # ---- 托盘 -----------------------------------------------------------

    def show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def hide_to_tray(self) -> None:
        if not self.tray_available:
            self.showMinimized()
            return
        self.hide()
        if not self._hint_shown:
            self._hint_shown = True
            self.on_hidden_to_tray()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized() and self.tray_available:
            # 等最小化动画结束再藏起来，任务栏上就不留按钮了
            QTimer.singleShot(0, self.hide_to_tray)
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.tray_available:
            event.ignore()
            self.hide_to_tray()
        else:
            event.ignore()
            self.quit_requested.emit()
