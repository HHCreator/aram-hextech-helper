"""主窗口：在任务栏里显示，看各环节的状态、开关小窗、建快捷方式、导出或复制诊断信息、检查更新、换语言、卸载。

最小化或点关闭都会收进托盘，程序继续在后台运行；从托盘菜单“退出”才真正关掉。
桌面和开始菜单里都还没有快捷方式时，顶上提示一次“创建桌面快捷方式”（点 × 这次不再提示，不记到硬盘上）。
"""

from __future__ import annotations

import logging
import platform
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from aram_helper import __version__, i18n
from aram_helper.data import name_locale_for
from aram_helper.game.augment_watcher import LOCALE_LABEL, AugmentSnapshot
from aram_helper.game.watcher import IN_GAME_PHASES, Snapshot
from aram_helper.i18n import N_, tr
from aram_helper.shortcuts import DESKTOP, OTHER, OURS, START_MENU
from aram_helper.ui.diagnostics import (
    capture_name,
    default_folder,
    reveal_in_folder,
    suggested_name,
    write_diagnostics,
)
from aram_helper.ui.icon import app_icon

logger = logging.getLogger(__name__)

MAX_LOG_LINES = 500
MAX_OCR_TEXT = 240
# 数据加载失败时告诉用户怎么办
DATA_HINT = N_("能打开 aramkit.com 或 aramkit.cn 其中一个网站就能用，程序会自动换着试；都打不开时请检查网络或代理设置")

STYLE = """
QWidget { font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; font-size: 13px; }
#appTitle { font-size: 18px; font-weight: bold; }
#version { color: #7a8194; }
#version[updated="true"] { color: #1f9d55; }
#updateButton { border: none; background: transparent; color: #2a6fd6; padding: 0 4px; }
#updateButton:hover { text-decoration: underline; }
#updateButton:disabled { color: #7a8194; }
#updateButton[highlight="true"] { color: #1f9d55; font-weight: bold; }
#language { padding: 1px 6px; }
QGroupBox { font-weight: bold; margin-top: 8px; }
QGroupBox QLabel, QGroupBox QCheckBox { font-weight: normal; }
#fieldName { color: #7a8194; }
#ok { color: #1f9d55; }
#warn { color: #c77700; }
QPlainTextEdit { font-family: Consolas, "Microsoft YaHei UI", monospace; font-size: 12px; }
#hint { background: #eef5ff; border: 1px solid #b9d3f5; border-radius: 6px; }
#hint[done="true"] { background: #ecf8f0; border-color: #a8dcb9; }
#hint QToolButton { border: none; color: #7a8194; font-size: 15px; padding: 0 4px; }
"""

HINT_OFFER = N_("每次都要打开文件夹才能启动？在桌面放一个快捷方式，以后双击图标就能打开。")
HINT_REPLACE = N_("桌面上的“海克斯大乱斗助手”打开的是另一个文件夹里的程序（可能是旧版本）。改成打开这一个吗？")
HINT_DONE = N_("已在桌面创建“海克斯大乱斗助手”，以后双击它就能打开。")
# 创建成功的提示显示多久（毫秒）
HINT_DONE_MS = 8000
# 状态里的各项：（键，名称）。诊断信息里也按这个顺序列出来
FIELDS = (
    ("client", N_("客户端")),
    ("phase", N_("阶段")),
    ("locale", N_("游戏语言")),
    ("champion", N_("我的英雄")),
    ("augments", N_("海克斯识别")),
    ("chosen", N_("这局已选")),
    ("ocr", N_("识别到的文字")),
    ("data", N_("数据")),
)


def locale_text(locale: str) -> str:
    if not locale:
        return tr("未知")
    name_locale = name_locale_for(locale)
    label = tr(LOCALE_LABEL.get(name_locale or "", N_("不支持")))
    return tr("{language}（{code}）", language=label, code=locale)


class MainWindow(QWidget):
    tier_option_changed = Signal(bool)
    overlay_option_changed = Signal(bool)
    build_option_changed = Signal(bool)
    synergy_option_changed = Signal(bool)
    quit_requested = Signal()
    uninstall_requested = Signal()
    shortcut_toggled = Signal(str, bool)   # (DESKTOP / START_MENU, 要不要)
    check_update_requested = Signal()
    language_requested = Signal(str)   # 选了哪种语言（i18n.ZH / i18n.EN）
    shown = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(tr("海克斯大乱斗助手"))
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
        self._hint_mode = ""                   # "" 不显示 / "offer" 提示创建 / "done" 刚建好 / "closed" 这次不再提示

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(40, 40))
        title = QLabel(tr("海克斯大乱斗助手"))
        title.setObjectName("appTitle")
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setObjectName("version")
        # 只在点的时候联网问 GitHub（见 ui/updater.py）
        self.update_button = QPushButton(tr("检查更新"))
        self.update_button.setObjectName("updateButton")
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.setToolTip(tr("看看 GitHub 上有没有新版本（只在点的时候联网）"))
        self.update_button.clicked.connect(self.check_update_requested.emit)
        header.addWidget(logo)
        header.addWidget(title)
        header.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignBottom)
        header.addWidget(self.update_button, 0, Qt.AlignmentFlag.AlignBottom)
        header.addStretch(1)
        # 界面语言：每种语言用它自己的文字写，换了会问要不要重启（见 ui/app.py）
        self.language_box = QComboBox()
        self.language_box.setObjectName("language")
        for code, name in i18n.LANGUAGE_NAMES.items():
            self.language_box.addItem(name, code)
        self.language_box.setCurrentIndex(self.language_box.findData(i18n.language()))
        self.language_box.setToolTip(i18n.both("界面语言（换了要重启助手）", "Language (restarts the helper)"))
        # activated 只在用户选的时候发出，程序里改选中项不会误触发
        self.language_box.activated.connect(
            lambda index: self.language_requested.emit(self.language_box.itemData(index)))
        header.addWidget(self.language_box, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # 还没有快捷方式时的提示条
        self.hint = QFrame()
        self.hint.setObjectName("hint")
        hint_layout = QHBoxLayout(self.hint)
        hint_layout.setContentsMargins(10, 6, 4, 6)
        self.hint_text = QLabel(tr(HINT_OFFER))
        self.hint_text.setWordWrap(True)
        self.hint_button = QPushButton(tr("创建桌面快捷方式"))
        self.hint_button.clicked.connect(lambda: self.shortcut_toggled.emit(DESKTOP, True))
        hint_close = QToolButton()
        hint_close.setText("×")
        hint_close.setToolTip(tr("这次不再提示（以后可以在下面“快捷方式”里勾选）"))
        hint_close.clicked.connect(self.close_hint)
        hint_layout.addWidget(self.hint_text, 1)
        hint_layout.addWidget(self.hint_button)
        hint_layout.addWidget(hint_close, 0, Qt.AlignmentFlag.AlignTop)
        self.hint.hide()
        root.addWidget(self.hint)

        status_box = QGroupBox(tr("当前状态"))
        form = QFormLayout(status_box)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(6)
        self._fields: dict[str, QLabel] = {}
        for key, label in FIELDS:
            name = QLabel(tr(label))
            name.setObjectName("fieldName")
            value = QLabel("-")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(name, value)
            self._fields[key] = value
        root.addWidget(status_box)

        options = QGroupBox(tr("小窗"))
        opt_layout = QVBoxLayout(options)
        self._tier_check = QCheckBox(tr("选人时显示英雄强度、平衡调整、召唤师技能和加点"))
        self._build_check = QCheckBox(tr("对局中显示出装和加点小窗"))
        self._overlay_check = QCheckBox(tr("对局中在海克斯卡片上显示评级（游戏需要无边框模式）"))
        self._synergy_check = QCheckBox(tr("评级下面显示和装备、海克斯的联动（已有的 / 可以去配的）"))
        self._synergy_check.setToolTip(tr("身上的装备从游戏的只读接口取；这局选了哪张海克斯按选择界面关掉前鼠标停在哪张卡上推测"))
        for box, signal in (
            (self._tier_check, self.tier_option_changed),
            (self._build_check, self.build_option_changed),
            (self._overlay_check, self.overlay_option_changed),
            (self._synergy_check, self.synergy_option_changed),
        ):
            box.setChecked(True)
            box.toggled.connect(signal.emit)
            opt_layout.addWidget(box)
        root.addWidget(options)

        self.links_box = QGroupBox(tr("快捷方式"))
        links_layout = QHBoxLayout(self.links_box)
        self.desktop_check = QCheckBox(tr("桌面"))
        self.start_menu_check = QCheckBox(tr("开始菜单（按 Win 键搜“海克斯”就能找到）"))
        for box, place in ((self.desktop_check, DESKTOP), (self.start_menu_check, START_MENU)):
            box.setToolTip(tr("勾上就创建一个叫“海克斯大乱斗助手”的快捷方式，取消就删掉它；卸载时也会一起删掉"))
            # clicked 只在用户点的时候发出，程序里改勾选状态不会误触发
            box.clicked.connect(lambda checked, p=place: self.shortcut_toggled.emit(p, checked))
            links_layout.addWidget(box)
        links_layout.addStretch(1)
        self.links_box.hide()   # 从源码运行时没有 exe，不显示
        root.addWidget(self.links_box)

        log_box = QGroupBox(tr("运行记录"))
        log_layout = QVBoxLayout(log_box)
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(MAX_LOG_LINES)
        self._log.setMinimumHeight(140)
        log_layout.addWidget(self._log)
        root.addWidget(log_box, 1)

        buttons = QHBoxLayout()
        self._export = QPushButton(tr("导出诊断文件"))
        self._export.setToolTip(tr("把状态、运行记录和最近一次海克斯截图存成一个文件（位置自己选，默认桌面），"
                                   "并打开所在文件夹，出问题时直接把文件发出去"))
        self._export.clicked.connect(lambda: self.export_diagnostics())
        self._copy = QPushButton(tr("复制"))
        self._copy.setToolTip(tr("只把文字版诊断信息复制到剪贴板"))
        self._copy.clicked.connect(self._copy_diagnostics)
        self._uninstall = QPushButton(tr("卸载…"))
        self._uninstall.setToolTip(tr("关掉程序，删掉程序文件和 Windows 记下的托盘图标、通知设置等记录；"
                                      "不动游戏文件，也不删导出的诊断文件"))
        self._uninstall.clicked.connect(self.uninstall_requested.emit)
        to_tray = QPushButton(tr("收到托盘"))
        to_tray.clicked.connect(self.hide_to_tray)
        quit_button = QPushButton(tr("退出"))
        quit_button.clicked.connect(self.quit_requested.emit)
        buttons.addWidget(self._export)
        buttons.addWidget(self._copy)
        buttons.addStretch(1)
        buttons.addWidget(self._uninstall)
        buttons.addWidget(to_tray)
        buttons.addWidget(quit_button)
        root.addLayout(buttons)

        self.resize(540, 700)

    # ---- 选项 -----------------------------------------------------------

    def set_options(self, show_tier: bool, show_overlay: bool, show_build: bool = True,
                    show_synergy: bool = True) -> None:
        for box, value in ((self._tier_check, show_tier), (self._overlay_check, show_overlay),
                           (self._build_check, show_build), (self._synergy_check, show_synergy)):
            box.blockSignals(True)
            box.setChecked(value)
            box.blockSignals(False)

    # ---- 语言 -----------------------------------------------------------

    def set_language(self, lang: str) -> None:
        """语言下拉框选中 lang（托盘菜单里换了语言、或者点了“稍后”时跟着改）。"""
        index = self.language_box.findData(lang)
        if index >= 0:
            self.language_box.setCurrentIndex(index)

    # ---- 更新 -----------------------------------------------------------

    def set_update_button(self, text: str, tooltip: str, highlight: bool, enabled: bool = True) -> None:
        self.update_button.setText(text)
        self.update_button.setToolTip(tooltip)
        self.update_button.setEnabled(enabled)
        if self.update_button.property("highlight") != highlight:
            self.update_button.setProperty("highlight", highlight)
            self.update_button.style().unpolish(self.update_button)
            self.update_button.style().polish(self.update_button)

    def show_updated(self, from_version: str) -> None:
        """刚由更新脚本打开：版本号旁边写一句“已从 vX 更新”。"""
        self.version_label.setText(tr("v{current}（已从 v{previous} 更新）", current=__version__, previous=from_version))
        self.version_label.setProperty("updated", True)
        self.version_label.style().unpolish(self.version_label)
        self.version_label.style().polish(self.version_label)

    # ---- 快捷方式 -------------------------------------------------------

    def set_shortcuts(self, states: dict[str, str] | None, offer: bool) -> None:
        """states 为 None：从源码运行，不显示快捷方式相关的东西。offer：要不要提示创建。"""
        if states is None:
            self.links_box.hide()
            self.hint.hide()
            return
        self.links_box.show()
        for box, place in ((self.desktop_check, DESKTOP), (self.start_menu_check, START_MENU)):
            box.blockSignals(True)
            box.setChecked(states.get(place) == OURS)
            box.blockSignals(False)
        if self._hint_mode == "closed":
            return
        if offer:
            replace = states.get(DESKTOP) == OTHER
            self._show_hint("offer", tr(HINT_REPLACE if replace else HINT_OFFER),
                            tr("改成这一个") if replace else tr("创建桌面快捷方式"))
        elif self._hint_mode == "offer" and states.get(DESKTOP) == OURS:
            # 刚从提示条里建好：告诉一声，过一会儿自己收起来
            self._show_hint("done", tr(HINT_DONE))
            QTimer.singleShot(HINT_DONE_MS, self._hide_done_hint)
        elif self._hint_mode != "done":
            self._hint_mode = ""
            self.hint.hide()

    def _show_hint(self, mode: str, text: str, button: str = "") -> None:
        self._hint_mode = mode
        self.hint_text.setText(("✓ " if mode == "done" else "") + text)
        self.hint_button.setText(button)
        self.hint_button.setVisible(bool(button))
        self.hint.setProperty("done", mode == "done")
        self.hint.style().unpolish(self.hint)
        self.hint.style().polish(self.hint)
        self.hint.show()

    def _hide_done_hint(self) -> None:
        if self._hint_mode == "done":
            self._hint_mode = ""
            self.hint.hide()

    def close_hint(self) -> None:
        self._hint_mode = "closed"
        self.hint.hide()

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
            self._set("client", tr("已连接"), "ok")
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
                self._set("data", tr("ARAMKit 数据加载失败：{error}。{hint}", error=snap.data_error, hint=tr(DATA_HINT)),
                          "warn")
            else:
                self._set("data", "-")
            return
        text = f"ARAMKit {self._data_version}"
        if self._data_source:
            text += tr("（来自 {host}）", host=self._data_source)
        if snap.data_error:
            self._set("data", tr("{data}；最近一次加载失败：{error}", data=text, error=snap.data_error), "warn")
        else:
            self._set("data", text)

    def show_augments(self, aug: AugmentSnapshot | None) -> None:
        if self._phase not in IN_GAME_PHASES or aug is None:
            self._set("augments", tr("进入对局后自动识别"))
            self._set("chosen", "-")
            return
        if aug.visible:
            # 按选择界面关掉前鼠标停在哪张卡上推测的，可能不准
            self._set("chosen", tr("{names}（按鼠标位置推测）", names=i18n.sep().join(aug.chosen)) if aug.chosen else "-")
        if aug.champion_name:
            self._set("champion", aug.champion_name)
        if aug.visible:
            names = i18n.sep().join(card.rating.augment.name for card in aug.cards)
            stage = tr("（第 {stage} 次选择）", stage=aug.stage) if aug.stage else ""
            if aug.missing:
                self._set("augments", tr("已认出 {count} 张{stage}：{names}；还有 {missing} 张没认出", count=len(aug.cards),
                                         stage=stage, names=names, missing=len(aug.missing)), "warn")
            else:
                self._set("augments", tr("已认出 {count} 张{stage}：{names}", count=len(aug.cards), stage=stage,
                                         names=names), "ok")
        elif aug.note:
            self._set("augments", aug.note, "warn")
        else:
            self._set("augments", tr("等待海克斯选择界面"))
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
        lines = [f"{tr('海克斯大乱斗助手')} v{__version__}",
                 tr("系统：{system}，Python {python}", system=platform.platform(), python=platform.python_version()),
                 tr("界面语言：{language}", language=i18n.LANGUAGE_NAMES[i18n.language()])]
        for screen in QGuiApplication.screens():
            size = screen.size()
            ratio = screen.devicePixelRatio()
            lines.append(tr("屏幕：{width}x{height}，缩放 {scale}%", width=round(size.width() * ratio),
                            height=round(size.height() * ratio), scale=f"{ratio * 100:.0f}"))
        lines += [tr("{name}：{value}", name=tr(label), value=self._fields[key].text()) for key, label in FIELDS]
        try:
            report = self.data_report()
        except Exception as exc:  # 诊断信息本身不能出错
            report = tr("数据地址：读取失败（{error}）", error=exc)
        if report:
            lines.append(report)
        lines.append(tr("—— 运行记录 ——"))
        lines.append(self._log.toPlainText())
        return "\n".join(lines)

    def _copy_diagnostics(self) -> None:
        QGuiApplication.clipboard().setText(self.diagnostics_text())
        self._copy.setText(tr("已复制 ✓"))
        QTimer.singleShot(1500, lambda: self._copy.setText(tr("复制")))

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
        file_filter = tr("zip 压缩包 (*.zip)") if has_capture else tr("文本文件 (*.txt)")
        chosen, _ = QFileDialog.getSaveFileName(self, tr("保存诊断文件"), str(folder / name), file_filter)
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
                text += "\n" + tr("（附件里的“{file}”是最近一次拿去识别的画面，涂黑的地方是本程序自己的小窗和评级）", file=capture_name())
            path = write_diagnostics(path, text, capture)
        except Exception as exc:
            logger.warning(tr("导出诊断文件失败：%s"), exc)
            QMessageBox.warning(self, tr("导出失败"),
                                tr("诊断文件没能保存：{error}\n可以换个位置再试，或者先用“复制”把文字版复制出来。", error=exc))
            return None
        self._export_dir = path.parent
        logger.info(tr("诊断文件已保存：%s"), path)
        self._export.setText(tr("已导出 ✓"))
        QTimer.singleShot(1500, lambda: self._export.setText(tr("导出诊断文件")))
        try:
            self.reveal(path)
        except Exception as exc:
            logger.warning(tr("打开文件夹失败：%s"), exc)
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

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous():
            self.shown.emit()   # 用户可能刚在桌面上删了快捷方式，重新看一下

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
