"""程序主入口。

- 主窗口在任务栏里显示状态；最小化或关闭时收进托盘，程序继续在后台运行。
- 选人时自动弹出英雄强度小窗，对局中在海克斯卡片上叠加评级。
- 后台线程每秒问一次客户端状态；对局中每 0.25 秒看一眼海克斯卡片的标题（只截一小条图对比，
  很便宜），标题变了才做文字识别。结果有变化才通知界面，主线程只负责刷新界面。
- 程序以低优先级、效率模式运行，游戏要用 CPU 时先让游戏用。
- 同一时间只运行一个：再次双击时，把已经在运行的那个主窗口叫出来。
"""

from __future__ import annotations

import getpass
import hashlib
import logging
import sys
import time

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from aram_helper.data import AramKitClient
from aram_helper.priority import yield_to_game
from aram_helper.game.augment_watcher import AugmentSnapshot, AugmentWatcher
from aram_helper.game.watcher import ChampSelectWatcher, Snapshot
from aram_helper.ui.augment_overlay import AugmentOverlay
from aram_helper.ui.icon import app_icon
from aram_helper.ui.main_window import IN_GAME_PHASES, MainWindow
from aram_helper.ui.tier_window import TierWindow

logger = logging.getLogger(__name__)

# 对局中多久看一眼海克斯卡片（选择界面打开时，刷新后多快能反应过来）
TICK_MS = 250
# 客户端状态多久问一次
LCU_POLL_S = 1.0
APP_NAME = "海克斯大乱斗助手"


# ---- 日志：显示在主窗口里，不写文件 ------------------------------------------


class LogBridge(QObject):
    line = Signal(str)


class QtLogHandler(logging.Handler):
    """把日志转成信号；从后台线程发出也没关系，Qt 会排队送到主线程。"""

    def __init__(self, bridge: LogBridge) -> None:
        super().__init__(logging.INFO)
        self._bridge = bridge
        self.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._bridge.line.emit(self.format(record))
        except Exception:  # 退出过程中窗口可能已经没了
            pass


def setup_logging(bridge: LogBridge, *, console: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(QtLogHandler(bridge))
    if console:  # 打包成窗口程序时没有控制台
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(console)
    # 每秒一次的网络请求不用记
    for noisy in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ---- 只运行一个 ---------------------------------------------------------------


def _instance_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return "aram-hextech-helper-" + hashlib.sha1(user.encode("utf-8")).hexdigest()[:10]


def notify_running_instance(name: str) -> bool:
    """已经有一个在运行时，让它把主窗口叫出来，返回 True。"""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(300):
        return False
    socket.write(b"show")
    socket.flush()
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


# ---- 后台轮询 -----------------------------------------------------------------


class PollWorker(QObject):
    """在后台线程里轮询。只有结果变了才发信号，界面不用每次都重画。"""

    snapshot = Signal(object)   # Snapshot：选人小窗、主窗口
    augments = Signal(object)   # AugmentSnapshot | None：海克斯悬浮层、主窗口

    def __init__(self, watcher: ChampSelectWatcher | None = None, augments: AugmentWatcher | None = None,
                 *, clock=time.monotonic) -> None:
        super().__init__()
        self._watcher = watcher
        self._augments = augments
        self._clock = clock
        self._timer: QTimer | None = None
        self._snap: Snapshot | None = None
        self._snap_at = float("-inf")
        self._aug: AugmentSnapshot | None = None
        self._errors: dict[str, str] = {}   # 每一类最近一次出的错

    @Slot()
    def start(self) -> None:
        # 网络请求、截图和文字识别都在这个线程里做，避免卡住界面
        if self._watcher is None or self._augments is None:
            aramkit = AramKitClient()
            self._watcher = self._watcher or ChampSelectWatcher(aramkit)
            self._augments = self._augments or AugmentWatcher(aramkit)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self._timer.start(TICK_MS)
        self.tick()

    def _report(self, what: str, exc: Exception | None) -> None:
        """同一个错误连续出现时只记一次，免得每 0.25 秒刷一屏。exc 为 None 表示这一类恢复正常了。"""
        if exc is None:
            self._errors.pop(what, None)
            return
        if self._errors.get(what) != str(exc):
            logger.exception(what)
            self._errors[what] = str(exc)

    @Slot()
    def tick(self) -> None:
        now = self._clock()
        if self._snap is None or now - self._snap_at >= LCU_POLL_S:
            self._snap_at = now
            try:
                snap = self._watcher.poll()
                self._report("轮询出错", None)
            except Exception as exc:  # 任何意外都不能让轮询停下来
                self._report("轮询出错", exc)
                snap = Snapshot(False, "", f"出错了：{exc}")
            if snap != self._snap:
                self._snap = snap
                self.snapshot.emit(snap)

        aug: AugmentSnapshot | None = None
        try:
            if self._snap.phase in IN_GAME_PHASES:
                aug = self._augments.poll(self._watcher.last_my_champion_id, self._watcher.locale)
            else:
                self._augments.reset()
            self._report("海克斯识别出错", None)
        except Exception as exc:
            self._report("海克斯识别出错", exc)
            aug = AugmentSnapshot(note=f"出错了：{exc}")
        if aug != self._aug:
            self._aug = aug
            self.augments.emit(aug)

    @Slot()
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        if self._watcher is not None:
            self._watcher.close()
        if self._augments is not None:
            self._augments.close()


# ---- 界面总控 -----------------------------------------------------------------


class HelperApp(QObject):
    def __init__(self, app: QApplication, *, start_worker: bool = True) -> None:
        super().__init__()
        self._app = app
        self._quitting = False
        self.show_tier = True
        self.show_overlay = True
        self._tier_dismissed = False
        self._tier_placed = False

        self.log_bridge = LogBridge()
        self.main = MainWindow()
        self.tier = TierWindow()
        self.overlay = AugmentOverlay()
        self.log_bridge.line.connect(self.main.append_log)

        self.main.tier_option_changed.connect(self.set_show_tier)
        self.main.overlay_option_changed.connect(self.set_show_overlay)
        self.main.quit_requested.connect(self.quit)
        self.tier.quit_requested.connect(self.quit)
        self.tier.hide_requested.connect(self.dismiss_tier)
        self.tier.open_main_requested.connect(self.main.show_normal)

        self.tray = self._make_tray()
        self.main.tray_available = self.tray is not None
        self.main.on_hidden_to_tray = self._hidden_hint

        self._thread: QThread | None = None
        self._worker: PollWorker | None = None
        if start_worker:
            self.start()

    # ---- 托盘 -----------------------------------------------------------

    def _make_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip(APP_NAME)
        menu = QMenu()
        open_action = QAction("打开主窗口", menu)
        open_action.triggered.connect(self.main.show_normal)
        self._tier_action = QAction("选人时显示英雄强度", menu)
        self._overlay_action = QAction("对局中显示海克斯评级", menu)
        for action, value, slot in (
            (self._tier_action, self.show_tier, self.set_show_tier),
            (self._overlay_action, self.show_overlay, self.set_show_overlay),
        ):
            action.setCheckable(True)
            action.setChecked(value)
            action.toggled.connect(slot)
        quit_action = QAction("退出", menu)
        quit_action.triggered.connect(self.quit)
        menu.addAction(open_action)
        menu.addSeparator()
        menu.addAction(self._tier_action)
        menu.addAction(self._overlay_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        self._tray_menu = menu  # 保持引用
        tray.activated.connect(self._tray_activated)
        tray.show()
        return tray

    def _tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.main.show_normal()

    def _hidden_hint(self) -> None:
        if self.tray is not None:
            self.tray.showMessage(APP_NAME, "还在后台运行。单击托盘图标打开主窗口，右键可以退出。",
                                  app_icon(), 4000)

    # ---- 选项 -----------------------------------------------------------

    def _sync_options(self) -> None:
        self.main.set_options(self.show_tier, self.show_overlay)
        if self.tray is not None:
            for action, value in ((self._tier_action, self.show_tier), (self._overlay_action, self.show_overlay)):
                action.blockSignals(True)
                action.setChecked(value)
                action.blockSignals(False)

    @Slot(bool)
    def set_show_tier(self, value: bool) -> None:
        self.show_tier = value
        self._tier_dismissed = False
        self._sync_options()
        if not value:
            self.tier.hide()

    @Slot(bool)
    def set_show_overlay(self, value: bool) -> None:
        self.show_overlay = value
        self._sync_options()
        if not value:
            self.overlay.show_snapshot(None)

    @Slot()
    def dismiss_tier(self) -> None:
        self._tier_dismissed = True
        self.tier.hide()

    # ---- 轮询结果 -------------------------------------------------------

    @Slot(object)
    def on_snapshot(self, snap: Snapshot) -> None:
        self.tier.show_snapshot(snap)
        self.main.show_snapshot(snap)
        if self.tray is not None:
            self.tray.setToolTip(f"{APP_NAME}\n{snap.status}")
        if not snap.in_champ_select:
            self._tier_dismissed = False  # 下次选人再出现
        want = self.show_tier and snap.in_champ_select and not self._tier_dismissed
        if want and not self.tier.isVisible():
            if not self._tier_placed:
                self.tier.move_to_default_position()
                self._tier_placed = True
            self.tier.show()
        elif not want and self.tier.isVisible():
            self.tier.hide()

    @Slot(object)
    def on_augments(self, aug: AugmentSnapshot | None) -> None:
        self.main.show_augments(aug)
        self.overlay.show_snapshot(aug if self.show_overlay else None)

    # ---- 启动和退出 -----------------------------------------------------

    def start(self) -> None:
        """开始后台轮询。"""
        self._thread = QThread()
        self._worker = PollWorker()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.start)
        self._worker.snapshot.connect(self.on_snapshot)
        self._worker.augments.connect(self.on_augments)
        self._thread.start()

    @Slot()
    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        if self._worker is not None and self._thread is not None:
            # 在工作线程里停掉定时器、断开客户端连接，等它做完再退出
            QMetaObject.invokeMethod(self._worker, "stop", Qt.ConnectionType.BlockingQueuedConnection)
            self._thread.quit()
            self._thread.wait(3000)
        if self.tray is not None:
            self.tray.hide()
        self._app.quit()


def run() -> int:
    # 打包成窗口程序时没有控制台（入口已经把 stdout/stderr 换成了空设备）
    has_console = not getattr(sys, "frozen", False)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)

    name = _instance_name()
    if notify_running_instance(name):
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(name)  # 上次异常退出留下的
    server.listen(name)

    helper = HelperApp(app, start_worker=False)
    setup_logging(helper.log_bridge, console=has_console)
    logger.info("程序已启动")
    applied = yield_to_game()
    if applied:
        logger.info("已设为%s：游戏要用 CPU 时先让游戏用", "、".join(applied))

    def on_connection() -> None:
        while server.hasPendingConnections():
            server.nextPendingConnection().close()
        helper.main.show_normal()

    server.newConnection.connect(on_connection)
    helper.main.show()
    helper.start()
    code = app.exec()
    server.close()
    return code
