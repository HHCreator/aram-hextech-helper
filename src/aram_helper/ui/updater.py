"""“检查更新”：主窗口标题旁边的按钮和托盘菜单里的“检查更新…”。

只在用户点的时候联网（GitHub），不自动检查。在后台问最新版本：
- 已经是最新：告诉一声；
- 有新版本：显示发布说明，可以“立即更新”或者“打开下载页”。点“立即更新”后在后台下载、核对 SHA256、
  解压、让新版本自检（见 update.py），都通过了才交给更新脚本，程序退出，几秒后新版本自动打开；
  任何一步出错都不动原来的程序，删掉下载的东西。
按住 Shift 点“检查更新”时，就算已经是最新版本，也可以重新下载安装一遍（修复程序文件用，也方便测试更新）。
从源码运行时只能查看有没有新版本，不能自动更新。
"""

from __future__ import annotations

import logging
import re
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from aram_helper import __version__, i18n, uninstall, update
from aram_helper.i18n import N_, tr
from aram_helper.ui.icon import app_icon

logger = logging.getLogger(__name__)

# 下载进度最多这么久报一次
PROGRESS_EVERY_S = 0.1
# “准备好了”显示多久再退出，让用户看到发生了什么
READY_DELAY_MS = 1500
STAGE_TEXT = {
    "check": N_("正在获取校验值…"),
    "selftest": N_("正在检查新版本能不能正常打开（十几秒）…"),
}


def _mb(value: float) -> str:
    return f"{value / 2**20:.1f}"


def notes_markdown(text: str) -> str:
    """发布说明里的 ## 标题在对话框里显得太大，降两级（## -> ####，和正文一样大、加粗）。"""
    return re.sub(r"^(#{1,4})(?=\s)", lambda m: "#" * (len(m.group(1)) + 2), text, flags=re.M)


class UpdateDialog(QDialog):
    """发现新版本（或者按住 Shift 重新安装）：发布说明 + 立即更新 / 打开下载页 / 以后再说，以及更新进度。"""

    install_requested = Signal()
    cancel_requested = Signal()
    page_requested = Signal()

    def __init__(self, release: update.Release, *, newer: bool, can_install: bool, why_not: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.release = release
        self.working = False
        self._speed_from: tuple[float, int] | None = None
        self.setWindowTitle(tr("检查更新"))
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        date = tr("（{date} 发布）", date=release.published) if release.published else ""
        if newer:
            head = tr("发现新版本 <b>v{version}</b>{date}，你现在用的是 v{current}。", version=release.version, date=date,
                      current=__version__)
        else:
            head = tr("已经是最新版本 v{version}{date}。<br>按住了 Shift：可以重新下载安装这个版本（程序文件坏了时修复用）。",
                      version=release.version, date=date)
        self.head = QLabel(head)
        self.head.setWordWrap(True)
        layout.addWidget(self.head)

        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        if release.notes.strip():
            self.notes.setMarkdown(notes_markdown(release.notes))
        else:
            self.notes.setPlainText(tr("这里看不到发布说明，点“打开下载页”查看。"))
        self.notes.setMinimumHeight(220)
        layout.addWidget(self.notes, 1)

        self.status = QLabel(why_not)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status.setVisible(bool(why_not))
        layout.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        layout.addWidget(self.bar)

        buttons = QHBoxLayout()
        self.install_button = QPushButton(tr("立即更新") if newer else tr("重新安装"))
        self.install_button.setDefault(True)
        self.install_button.setToolTip(tr("下载新版本，核对校验值、试运行通过后替换程序文件，几秒后自动重新打开；"
                                          "不需要管理员权限，快捷方式不用重建"))
        self.install_button.setVisible(can_install)
        self.install_button.clicked.connect(self._install_clicked)
        self.page_button = QPushButton(tr("打开下载页"))
        self.page_button.clicked.connect(self.page_requested.emit)
        self.close_button = QPushButton(tr("以后再说") if newer else tr("关闭"))
        self.close_button.clicked.connect(self._close_clicked)
        buttons.addStretch(1)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.page_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        self.resize(540, 460)

    # ---- 用户操作 -------------------------------------------------------

    def _install_clicked(self) -> None:
        self.start_working()
        self.install_requested.emit()

    def _close_clicked(self) -> None:
        if self.working:
            self.close_button.setEnabled(False)
            self._set_status(tr("正在取消…"))
            self.cancel_requested.emit()
        else:
            self.reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.working:   # 点右上角 × 也是取消，等后台停下来再关
            event.ignore()
            self._close_clicked()
            return
        super().closeEvent(event)

    def reject(self) -> None:
        if self.working:
            self._close_clicked()
            return
        super().reject()

    # ---- 进度 -----------------------------------------------------------

    def _set_status(self, text: str, style: str = "") -> None:
        self.status.setText(text)
        self.status.setStyleSheet({"error": "color: #c0392b;", "ok": "color: #1f9d55;"}.get(style, ""))
        self.status.show()

    def start_working(self) -> None:
        self.working = True
        self._speed_from = None
        self.install_button.setEnabled(False)
        self.close_button.setText(tr("取消"))
        self.close_button.setEnabled(True)
        self.bar.setRange(0, 0)
        self.bar.show()
        self._set_status(tr("正在准备…"))

    def show_progress(self, stage: str, done: int, total: int | None) -> None:
        if stage == "download":
            now = time.monotonic()
            if self._speed_from is None:
                self._speed_from = (now, done)
            started, first = self._speed_from
            speed = (done - first) / (now - started) if now - started >= 1 else 0
            text = tr("正在下载 {done}", done=_mb(done))
            text += f" / {_mb(total)} MB" if total else " MB"
            if speed:
                text += tr("（{speed} MB/秒）", speed=_mb(speed))
            self._set_status(text + "…")
            if total:
                self.bar.setRange(0, 1000)
                self.bar.setValue(int(done * 1000 / total))
        elif stage == "extract":
            self._set_status(tr("正在解压…"))
            self.bar.setRange(0, total or 0)
            self.bar.setValue(done)
        else:
            self._set_status(tr(STAGE_TEXT.get(stage, N_("正在准备…"))))
            self.bar.setRange(0, 0)

    def show_ready(self, notes: list[str]) -> None:
        self.working = False
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.close_button.setEnabled(False)
        checked = i18n.sep().join(notes)
        self._set_status(tr("✓ 准备好了（{checked}）。助手马上关闭，几秒后自动打开 v{version}。", checked=checked,
                            version=self.release.version), "ok")

    def show_error(self, text: str, *, cancelled: bool = False) -> None:
        self.working = False
        self.bar.hide()
        self.install_button.setEnabled(True)
        self.install_button.setText(tr("重试"))
        self.close_button.setText(tr("关闭"))
        self.close_button.setEnabled(True)
        if cancelled:
            self._set_status(tr("已取消，下载的文件已经删掉。"))
        else:
            self._set_status(tr("更新没成功：{error}\n原来的程序没有动，可以照常使用。", error=text), "error")


class _Bridge(QObject):
    """后台线程把结果发回界面线程（Qt 会排队送到主线程）。"""

    checked = Signal(object, object, bool)    # (Release | None, 错误 | None, 是否按住了 Shift)
    progress = Signal(str, int, object)       # (阶段, 完成数, 总数)
    prepared = Signal(object, object, bool)   # (update.Prepared | None, 错误 | None, 是否取消了)


class UpdateController(QObject):
    """检查更新的流程。界面上的东西（按钮文字、对话框）都在主线程里改，联网和文件操作在后台线程里做。"""

    button_changed = Signal(str, str, bool, bool)   # (按钮文字, 提示, 是否突出显示有新版本, 能不能点)
    quit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__()
        self._parent = parent
        self._bridge = _Bridge()
        self._bridge.checked.connect(self._on_checked)
        self._bridge.progress.connect(self._on_progress)
        self._bridge.prepared.connect(self._on_prepared)
        self._checking = False
        self.installing = False   # 正在下载、准备新版本
        self._cancel = threading.Event()
        self.dialog: UpdateDialog | None = None
        self.latest: update.Release | None = None
        # 下面这些测试里换掉
        self.app_folder: Callable[[], Path | None] = uninstall.app_folder
        self.fetch: Callable[[], update.Release] = self._fetch
        self.prepare: Callable[..., update.Prepared] = self._prepare
        self.launch = update.launch
        self.open_url: Callable[[str], object] = lambda url: QDesktopServices.openUrl(QUrl(url))
        self.run_in_background: Callable[[Callable[[], None]], None] = \
            lambda fn: threading.Thread(target=fn, name="update", daemon=True).start()
        self.message: Callable[[str, str, bool], bool] = self._message
        self.platform = sys.platform
        self.ready_delay_ms = READY_DELAY_MS

    # ---- 检查 -----------------------------------------------------------

    @staticmethod
    def _fetch() -> update.Release:
        with update.http_client() as http:
            return update.fetch_latest(http)

    def check(self, force: bool | None = None) -> None:
        """问 GitHub 最新版本。force：已经是最新也提供重新安装（默认看有没有按住 Shift）。"""
        if force is None:
            force = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self.dialog is not None and self.dialog.isVisible():
            self.dialog.raise_()
            self.dialog.activateWindow()
            return
        if self._checking:
            return
        self._checking = True
        self.button_changed.emit(tr("正在检查…"), tr("正在问 GitHub 最新版本"), False, False)
        logger.info(tr("检查更新…"))

        def work() -> None:
            try:
                release, error = self.fetch(), None
            except update.UpdateError as exc:
                release, error = None, str(exc)
            except Exception as exc:   # 后台线程里的任何意外都要告诉界面
                release, error = None, tr("出错了：{error}", error=exc)
            self._bridge.checked.emit(release, error, force)

        self.run_in_background(work)

    def _reset_button(self) -> None:
        latest = self.latest
        if latest is not None and latest.newer_than(__version__):
            self.button_changed.emit(tr("有新版本 v{version}", version=latest.version), tr("点一下查看新版本，可以直接更新"),
                                     True, True)
        else:
            self.button_changed.emit(tr("检查更新"), tr("看看 GitHub 上有没有新版本（只在点的时候联网）"), False, True)

    @Slot(object, object, bool)
    def _on_checked(self, release: update.Release | None, error: str | None, force: bool) -> None:
        self._checking = False
        if release is None:
            self._reset_button()
            logger.warning(tr("检查更新失败：%s"), error)
            text = tr("检查更新失败：{error}\n\n可以过一会儿再试，或者打开下载页看看。", error=error)
            if self.message(tr("检查更新"), text, True):
                self.open_url(update.PAGE_LATEST)
            return
        self.latest = release
        self._reset_button()
        newer = release.newer_than(__version__)
        if newer:
            logger.info(tr("发现新版本 v%s（现在是 v%s）"), release.version, __version__)
        else:
            logger.info(tr("已经是最新版本（GitHub 上最新是 v%s，现在是 v%s）"), release.version, __version__)
            if not force:
                self.message(tr("检查更新"), tr("已经是最新版本 v{version}。", version=__version__), False)
                return
        self.show_offer(release, newer)

    def show_offer(self, release: update.Release, newer: bool) -> UpdateDialog:
        folder = self.app_folder()
        why_not = ""
        if folder is None:
            why_not = tr("现在是从源码运行的，不能自动更新：用 git pull 更新源码，或者到下载页下载打包好的程序。")
        elif self.platform != "win32":
            why_not = tr("只有 Windows 版能自动更新。")
        elif release.asset is None:
            why_not = tr("这个版本没有 Windows 压缩包，请到下载页看看。")
        can_install = not why_not
        dialog = UpdateDialog(release, newer=newer, can_install=can_install, why_not=why_not, parent=self._parent)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.install_requested.connect(lambda: self.install(release))
        dialog.cancel_requested.connect(self._cancel.set)
        dialog.page_requested.connect(lambda: self.open_url(release.page_url))
        dialog.destroyed.connect(lambda *_, d=dialog: self._forget(d))
        self.dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def _forget(self, dialog: UpdateDialog) -> None:
        if self.dialog is dialog:
            self.dialog = None

    # ---- 更新 -----------------------------------------------------------

    def _prepare(self, release: update.Release, folder: Path, progress, cancelled) -> update.Prepared:
        frozen_exe = Path(sys.executable) if getattr(sys, "frozen", False) and sys.platform == "win32" else None
        with update.http_client() as http:
            return update.prepare(release, folder, http=http, current_exe=frozen_exe,
                                  progress=progress, cancelled=cancelled)

    def install(self, release: update.Release) -> None:
        folder = self.app_folder()
        if folder is None:
            return
        self._cancel.clear()
        self.installing = True
        if self.dialog is not None and not self.dialog.working:
            self.dialog.start_working()
        logger.info(tr("开始更新到 v%s"), release.version)
        last = [float("-inf")]

        def progress(stage: str, done: int, total: int | None) -> None:
            if stage == "download":   # 每 256 KB 报一次太频繁，界面上每 0.1 秒更新一次就够了
                now = time.monotonic()
                if (not total or done < total) and now - last[0] < PROGRESS_EVERY_S:
                    return
                last[0] = now
            self._bridge.progress.emit(stage, done, total)

        def work() -> None:
            try:
                prepared = self.prepare(release, folder, progress, self._cancel.is_set)
                self._bridge.prepared.emit(prepared, None, False)
            except update.Cancelled:
                self._bridge.prepared.emit(None, tr("已取消"), True)
            except update.UpdateError as exc:
                self._bridge.prepared.emit(None, str(exc), False)
            except Exception as exc:
                self._bridge.prepared.emit(None, tr("出错了：{error}", error=exc), False)

        self.run_in_background(work)

    @Slot(str, int, object)
    def _on_progress(self, stage: str, done: int, total: int | None) -> None:
        if self.dialog is not None:
            self.dialog.show_progress(stage, done, total)

    @Slot(object, object, bool)
    def _on_prepared(self, prepared: update.Prepared | None, error: str | None, cancelled: bool) -> None:
        self.installing = prepared is not None   # 准备好了：马上交给更新脚本，_update 不能删
        if prepared is None:
            if cancelled:
                logger.info(tr("取消了更新"))
            else:
                logger.warning(tr("更新没成功：%s"), error)
            if self.dialog is not None:
                self.dialog.show_error(error or "", cancelled=cancelled)
            return
        logger.info(tr("新版本 v%s 已经准备好（%s），助手退出，由更新脚本换文件"), prepared.release.version,
                    i18n.sep().join(prepared.notes))
        if self.dialog is not None:
            self.dialog.show_ready(prepared.notes)
        QTimer.singleShot(self.ready_delay_ms, lambda: self._hand_over(prepared))

    def _hand_over(self, prepared: update.Prepared) -> None:
        try:
            self.launch(prepared.app_dir, prepared.release.version)
        except Exception as exc:
            logger.warning(tr("启动更新脚本失败：%s"), exc)
            self.installing = False
            update.clean(prepared.app_dir)
            if self.dialog is not None:
                self.dialog.show_error(tr("没能启动更新：{error}", error=exc))
            return
        self.quit_requested.emit()

    # ---- 提示框 ---------------------------------------------------------

    def _message(self, title: str, text: str, offer_page: bool) -> bool:
        """显示一句话；offer_page 时多一个“打开下载页”按钮，点了它返回 True。"""
        box = QMessageBox(QMessageBox.Icon.Warning if offer_page else QMessageBox.Icon.Information,
                          title, text, QMessageBox.StandardButton.Close, self._parent)
        page = box.addButton(tr("打开下载页"), QMessageBox.ButtonRole.ActionRole) if offer_page else None
        box.exec()
        return page is not None and box.clickedButton() is page
