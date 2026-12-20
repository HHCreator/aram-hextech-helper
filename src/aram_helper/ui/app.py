"""程序主入口。

- 主窗口在任务栏里显示状态；最小化或关闭时收进托盘，程序继续在后台运行。
- 选人时自动弹出英雄强度小窗，对局中在海克斯卡片上叠加评级，评级下面是和装备、海克斯的联动（可以关掉）。
- 小窗挡视线时可以最小化成一个小按钮，点一下展开；每次选人、每局开始时自动展开一次。
- 后台线程每秒问一次客户端状态；对局中每 0.25 秒看一眼海克斯卡片的标题（只截一小条图对比，
  很便宜），标题变了才做文字识别；没有可选的海克斯时只是偶尔识别一次（见 game/augment_watcher.py）。
  不在对局中、或者关掉了海克斯评级时，每秒才醒一次。结果有变化才通知界面，主线程只负责刷新界面。
- 程序以低优先级、效率模式运行，游戏要用 CPU 时先让游戏用。
- 同一时间只运行一个：再次双击时，把已经在运行的那个主窗口叫出来。
- 主窗口和托盘菜单里有“卸载…”：确认后交给卸载脚本，程序退出，脚本删掉程序文件（见 uninstall.py）。
- 主窗口和托盘菜单里可以在桌面、开始菜单放快捷方式（见 shortcuts.py）；都还没有时主窗口顶上提示一次。
- 主窗口标题旁边和托盘菜单里有“检查更新”：只在点的时候问 GitHub，有新版本可以直接更新（见 ui/updater.py、update.py）。
- 界面可以选中文或英文（主窗口右上角、托盘菜单“语言 / Language”）：换语言会重启助手（见 i18n.py）。
"""

from __future__ import annotations

import dataclasses
import getpass
import hashlib
import logging
import os
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from aram_helper import __version__, i18n, shortcuts, uninstall, update
from aram_helper.data import AramKitClient
from aram_helper.i18n import N_, both, tr
from aram_helper.priority import yield_to_game
from aram_helper.game.augment_watcher import AugmentSnapshot, AugmentWatcher
from aram_helper.game.watcher import IN_GAME_PHASES, ChampSelectWatcher, Snapshot
from aram_helper.ui.augment_overlay import AugmentOverlay
from aram_helper.ui.icon import app_icon
from aram_helper.ui.main_window import MainWindow
from aram_helper.ui.icons import IconStore
from aram_helper.ui.tier_window import TierWindow
from aram_helper.ui.updater import UpdateController

logger = logging.getLogger(__name__)

# 对局中多久看一眼海克斯卡片（选择界面打开时，刷新后多快能反应过来）
TICK_MS = 250
# 不在对局中（或者关掉了海克斯评级）时多久醒一次：只问客户端状态，没必要更快
IDLE_TICK_MS = 1000
# 客户端状态多久问一次
LCU_POLL_S = 1.0
# 定时器不是分毫不差（可能早几十毫秒），留点余量，免得每秒一次变成每两秒一次
POLL_SLACK_S = 0.1
# 刚更新完时，等更新脚本删 _update 删一会儿，再看一眼有没有删干净
UPDATE_CLEANUP_DELAY_S = 20
APP_NAME = N_("海克斯大乱斗助手")
# 一起打包的云顶之弈助手（src/tft_helper，单独的程序，和大乱斗助手共用 _internal）
TFT_NAME = N_("云顶之弈助手")
TFT_EXE = "TftHelper.exe"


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
        self.aramkit: AramKitClient | None = None   # 数据客户端（诊断信息里要列出各数据地址的成败）
        # 主窗口里的开关，由界面线程直接改：对局中识别海克斯、在评级下面算联动
        self.recognize = True
        self.synergy = True
        self.interval_ms = TICK_MS   # 现在多久醒一次

    @Slot()
    def start(self) -> None:
        # 网络请求、截图和文字识别都在这个线程里做，避免卡住界面
        if self._watcher is None or self._augments is None:
            self.aramkit = AramKitClient(locale=i18n.data_locale())   # 英雄、海克斯、装备的名称用界面的语言
            self._watcher = self._watcher or ChampSelectWatcher(self.aramkit)
            self._augments = self._augments or AugmentWatcher(self.aramkit)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self._timer.start(self.interval_ms)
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
        if self._snap is None or now - self._snap_at >= LCU_POLL_S - POLL_SLACK_S:
            self._snap_at = now
            try:
                snap = self._watcher.poll()
                if snap.phase in IN_GAME_PHASES:
                    # 对局中小窗显示自己英雄的出装和加点（程序中途打开时，英雄从游戏的接口查）
                    champion = self._watcher.last_my_champion_id or self._augments.live_champion_id
                    snap = dataclasses.replace(snap, guide=self._watcher.guide_for(champion))
                self._report(tr("轮询出错"), None)
            except Exception as exc:  # 任何意外都不能让轮询停下来
                self._report(tr("轮询出错"), exc)
                snap = Snapshot(False, "", tr("出错了：{error}", error=exc))
            if snap != self._snap:
                self._snap = snap
                self.snapshot.emit(snap)

        aug: AugmentSnapshot | None = None
        in_game = self._snap.phase in IN_GAME_PHASES
        recognize = self.recognize
        try:
            if in_game and recognize:
                aug = self._augments.poll(self._watcher.last_my_champion_id, self._watcher.locale,
                                          synergy=self.synergy)
            elif in_game:
                # 关掉了海克斯评级：不截图、不识别，只在需要时查一下自己的英雄（出装小窗要用）
                aug = self._augments.standby(self._watcher.last_my_champion_id)
            else:
                self._augments.reset()   # 离开对局：清掉这局的记录，放掉文字识别引擎
            self._report(tr("海克斯识别出错"), None)
        except Exception as exc:
            self._report(tr("海克斯识别出错"), exc)
            aug = AugmentSnapshot(note=tr("出错了：{error}", error=exc))
        if aug != self._aug:
            self._aug = aug
            self.augments.emit(aug)
        self._set_interval(TICK_MS if in_game and recognize else IDLE_TICK_MS)

    def _set_interval(self, ms: int) -> None:
        if ms == self.interval_ms:
            return
        self.interval_ms = ms
        if self._timer is not None:
            self._timer.setInterval(ms)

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
    def __init__(self, app: QApplication, *, start_worker: bool = True, icons: IconStore | None = None) -> None:
        """icons：小窗里的英雄头像、装备图标从哪里取（程序里是 IconStore.online()，从 ARAMKit 的数据服务器下载，
        只放在内存里）；不给时不下载，只显示名字和占位（测试、自检用）。"""
        super().__init__()
        self._app = app
        self._quitting = False
        self._chosen_language = i18n.language()   # 在主窗口里选的语言（点了“稍后”时和现在用的不一样）
        self.show_tier = True
        self.show_overlay = True
        self.show_build = True
        self.show_synergy = True
        self._dismissed_phase = ""   # 在哪个阶段点了 ×（这次选人 / 这局游戏里不再弹出）
        self._tier_placed = False

        self.log_bridge = LogBridge()
        self.main = MainWindow()
        self.icons = icons if icons is not None else IconStore()
        self.tier = TierWindow(self.icons)
        self.overlay = AugmentOverlay()
        self.log_bridge.line.connect(self.main.append_log)

        self.main.tier_option_changed.connect(self.set_show_tier)
        self.main.overlay_option_changed.connect(self.set_show_overlay)
        self.main.build_option_changed.connect(self.set_show_build)
        self.main.synergy_option_changed.connect(self.set_show_synergy)
        self.main.quit_requested.connect(self.quit)
        self.main.uninstall_requested.connect(self.uninstall)
        self.main.language_requested.connect(self.change_language)
        self.tier.hide_requested.connect(self.dismiss_tier)
        # 快捷方式：测试里换成指向临时文件夹的
        self.shortcuts = shortcuts.Shortcuts.for_this_app()
        self.main.shortcut_toggled.connect(self.set_shortcut)
        self.main.shown.connect(self.refresh_shortcuts)
        # 检查更新
        self.updater = UpdateController(self.main)
        self.main.check_update_requested.connect(lambda: self.updater.check())
        self.updater.button_changed.connect(self.main.set_update_button)
        self.updater.quit_requested.connect(self.quit)

        self._phase = ""
        self._snap: Snapshot | None = None
        self.tray = self._make_tray()
        self.main.tray_available = self.tray is not None
        self.main.on_hidden_to_tray = self._hidden_hint
        self.main.data_report = self.data_report

        self._thread: QThread | None = None
        self._worker: PollWorker | None = None
        # 卸载用到的几样东西，测试里换掉
        self.app_folder = uninstall.app_folder
        self.launch_uninstaller = uninstall.launch
        self.confirm = self._confirm
        self.inform = self._inform
        # 换语言重启用到的几样东西，测试里换掉
        self.instance_server: QLocalServer | None = None   # “只运行一个”的服务：重启前先关掉，新的那个才不会退出
        self.confirm_restart = self._confirm_restart
        self.save_language = i18n.save_language
        self.launch_process = _launch_detached
        self.tft_command = tft_command   # 打开云顶之弈助手的命令，测试里换掉
        if start_worker:
            self.start()

    # ---- 托盘 -----------------------------------------------------------

    def _make_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip(tr(APP_NAME))
        menu = QMenu()
        menu.setToolTipsVisible(True)
        open_action = QAction(tr("打开主窗口"), menu)
        open_action.triggered.connect(self.main.show_normal)
        small_action = QAction(tr("显示小窗"), menu)
        small_action.setToolTip(tr("把最小化或关掉的小窗重新显示出来"))
        small_action.triggered.connect(self.restore_small_window)
        self._tier_action = QAction(tr("选人时显示英雄强度"), menu)
        self._build_action = QAction(tr("对局中显示出装和加点"), menu)
        self._overlay_action = QAction(tr("对局中显示海克斯评级"), menu)
        self._synergy_action = QAction(tr("海克斯评级下显示联动"), menu)
        for action, value, slot in (
            (self._tier_action, self.show_tier, self.set_show_tier),
            (self._build_action, self.show_build, self.set_show_build),
            (self._overlay_action, self.show_overlay, self.set_show_overlay),
            (self._synergy_action, self.show_synergy, self.set_show_synergy),
        ):
            action.setCheckable(True)
            action.setChecked(value)
            action.toggled.connect(slot)
        links = QMenu(tr("快捷方式"), menu)
        self._link_actions: dict[str, QAction] = {}
        for place, text in ((shortcuts.DESKTOP, tr("桌面快捷方式")), (shortcuts.START_MENU, tr("开始菜单快捷方式"))):
            action = QAction(text, links)
            action.setCheckable(True)
            # triggered 只在用户点的时候发出
            action.triggered.connect(lambda checked, p=place: self.set_shortcut(p, checked))
            links.addAction(action)
            self._link_actions[place] = action
        self._links_menu = links
        menu.aboutToShow.connect(self.refresh_shortcuts)
        # 语言：两种语言都写上，现在是哪种语言都找得到
        languages = QMenu(both("语言", "Language"), menu)
        self._language_actions: dict[str, QAction] = {}
        for lang, name in i18n.LANGUAGE_NAMES.items():
            action = QAction(name, languages)
            action.setCheckable(True)
            action.setChecked(lang == i18n.language())
            action.triggered.connect(lambda checked, value=lang: self.change_language(value))
            languages.addAction(action)
            self._language_actions[lang] = action
        self._languages_menu = languages
        tft_action = QAction(tr("打开云顶之弈助手"), menu)
        tft_action.setToolTip(tr("云顶之弈的阵容推荐小窗（原型，只有中文）。它是单独的程序，"
                                 "也可以直接双击程序文件夹里的 TftHelper.exe"))
        tft_action.triggered.connect(self.open_tft_helper)
        self._update_action = QAction(tr("检查更新…"), menu)
        self._update_action.triggered.connect(self.check_update_from_tray)
        uninstall_action = QAction(tr("卸载…"), menu)
        uninstall_action.triggered.connect(self.uninstall)
        quit_action = QAction(tr("退出"), menu)
        quit_action.triggered.connect(self.quit)
        menu.addAction(open_action)
        menu.addAction(small_action)
        menu.addSeparator()
        menu.addAction(self._tier_action)
        menu.addAction(self._build_action)
        menu.addAction(self._overlay_action)
        menu.addAction(self._synergy_action)
        menu.addSeparator()
        menu.addAction(tft_action)
        menu.addSeparator()
        self._links_menu_action = menu.addMenu(links)
        menu.addMenu(languages)
        menu.addAction(self._update_action)
        menu.addAction(uninstall_action)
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
            self.tray.showMessage(tr(APP_NAME), tr("还在后台运行。单击托盘图标打开主窗口，右键可以退出。"),
                                  app_icon(), 4000)

    # ---- 选项 -----------------------------------------------------------

    def _sync_options(self) -> None:
        self.main.set_options(self.show_tier, self.show_overlay, self.show_build, self.show_synergy)
        if self.tray is not None:
            for action, value in ((self._tier_action, self.show_tier), (self._overlay_action, self.show_overlay),
                                  (self._build_action, self.show_build), (self._synergy_action, self.show_synergy)):
                action.blockSignals(True)
                action.setChecked(value)
                action.blockSignals(False)

    @Slot(bool)
    def set_show_tier(self, value: bool) -> None:
        self.show_tier = value
        self._sync_options()
        self._update_small_window()

    @Slot(bool)
    def set_show_build(self, value: bool) -> None:
        self.show_build = value
        self._sync_options()
        self._update_small_window()

    @Slot(bool)
    def set_show_overlay(self, value: bool) -> None:
        self.show_overlay = value
        self._sync_options()
        if not value:
            self.overlay.show_snapshot(None)
        if self._worker is not None:
            self._worker.recognize = value   # 关掉后不再截图识别，省 CPU 和内存

    @Slot(bool)
    def set_show_synergy(self, value: bool) -> None:
        self.show_synergy = value
        self._sync_options()
        self.overlay.set_show_synergy(value)
        if self._worker is not None:
            self._worker.synergy = value     # 关掉后不再算联动、不下载联动数据

    @Slot()
    def dismiss_tier(self) -> None:
        self._dismissed_phase = self._phase
        self.tier.hide()

    @Slot()
    def restore_small_window(self) -> None:
        """托盘菜单“显示小窗”：最小化了就展开，这次点过 × 的也重新显示。"""
        self._dismissed_phase = ""
        self.tier.expand()
        self._update_small_window()

    # ---- 轮询结果 -------------------------------------------------------

    @Slot(object)
    def on_snapshot(self, snap: Snapshot) -> None:
        if snap.phase != self._phase:
            # 换了阶段（下次选人、下一局）：点过 × 的小窗再出现，最小化的展开（新一局先看一眼出装）
            self._dismissed_phase = ""
            self.tier.expand()
        self._phase = snap.phase
        self._snap = snap
        self.tier.show_snapshot(snap)
        self.main.show_snapshot(snap)
        if self.tray is not None:
            self.tray.setToolTip(f"{tr(APP_NAME)}\n{snap.status}")
        self._update_small_window()

    def _update_small_window(self) -> None:
        snap = self._snap
        mode = self.tier.mode
        want = (
            snap is not None
            and snap.phase != self._dismissed_phase
            and ((mode == "champ_select" and self.show_tier) or (mode == "in_game" and self.show_build))
        )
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

    def data_report(self) -> str:
        """各数据地址的成败记录（导出诊断信息时用）。只读内存里的记录，不会卡住界面。"""
        aramkit = self._worker.aramkit if self._worker is not None else None
        return aramkit.endpoint_report() if aramkit is not None else ""

    # ---- 快捷方式 -------------------------------------------------------

    @Slot()
    def refresh_shortcuts(self) -> None:
        """按桌面和开始菜单里现在的样子更新勾选状态（用户可能自己删过）。"""
        try:
            states = self.shortcuts.states()
            offer = self.shortcuts.should_offer()
        except Exception as exc:   # 查不了就当没有这个功能，不能影响别的
            logger.warning(tr("查看快捷方式失败：%s"), exc)
            states, offer = None, False
        self.main.set_shortcuts(states, offer)
        if self.tray is not None:
            self._links_menu_action.setVisible(states is not None)
            for place, action in self._link_actions.items():
                action.setChecked(bool(states) and states.get(place) == shortcuts.OURS)

    @Slot(str, bool)
    def set_shortcut(self, place: str, on: bool) -> bool:
        """在桌面或开始菜单创建 / 删除快捷方式。返回是否成功。"""
        label = tr(shortcuts.PLACE_LABEL.get(place, place))
        try:
            if on:
                link = self.shortcuts.create(place)
                logger.info(tr("已在%s创建快捷方式：%s"), label, link)
            elif self.shortcuts.remove(place):
                logger.info(tr("已删掉%s的快捷方式"), label)
            ok = True
        except Exception as exc:
            logger.warning(tr("%s快捷方式没弄好：%s"), label, exc)
            self.inform(tr("快捷方式"), tr("{error}\n\n也可以右键 AramHexHelper.exe →“发送到”→“桌面快捷方式”。",
                                          error=exc))
            ok = False
        self.refresh_shortcuts()
        return ok

    # ---- 更新 -----------------------------------------------------------

    @Slot()
    def check_update_from_tray(self) -> None:
        """托盘菜单“检查更新…”：先把主窗口叫出来，结果和更新进度都显示在它上面。"""
        self.main.show_normal()
        self.updater.check()

    def show_updated(self, from_version: str) -> None:
        """由更新脚本打开的新版本：告诉用户已经更新好了，过一会儿再看看 _update 删干净没有。"""
        logger.info(tr("已从 v%s 更新到 v%s"), from_version, __version__)
        self.main.show_updated(from_version)
        if self.tray is not None:
            self.tray.showMessage(tr(APP_NAME), tr("已更新到 v{version}", version=__version__), app_icon(), 4000)
        folder = self.app_folder()
        if folder is not None:
            def later() -> None:
                time.sleep(UPDATE_CLEANUP_DELAY_S)
                if not self.updater.installing:   # 这期间用户又点了更新：那是新的 _update，不能删
                    update.clean(folder)
            threading.Thread(target=later, name="update-cleanup", daemon=True).start()

    # ---- 卸载 -----------------------------------------------------------

    def _confirm(self, title: str, text: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self.main)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText(tr("卸载"))
        box.button(QMessageBox.StandardButton.No).setText(tr("取消"))
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)   # 从托盘点的时候主窗口可能藏着
        return box.exec() == QMessageBox.StandardButton.Yes

    def _inform(self, title: str, text: str) -> None:
        QMessageBox.information(self.main, title, text)

    @Slot()
    def uninstall(self) -> bool:
        """确认后启动卸载脚本并退出。返回是否真的开始卸载了。"""
        folder = self.app_folder()
        if folder is None:
            self.inform(tr("卸载"), tr("现在是从源码运行的，没有要卸载的程序文件夹。\n"
                                       "（用 pip 装的可以运行 py -m pip uninstall aram-hextech-helper）"))
            return False
        text = tr("要卸载{app}吗？\n\n"
                  "程序会先退出，然后删除程序文件：\n{folder}\n\n"
                  "同时清理 Windows 记下的托盘图标、通知设置等记录（只限本程序）。\n"
                  "不会动英雄联盟的任何文件；你导出的诊断文件也不会删。", app=tr(APP_NAME), folder=folder)
        if not self.confirm(tr("卸载{app}", app=tr(APP_NAME)), text):
            return False
        try:
            self.launch_uninstaller(folder, os.getpid())
        except Exception as exc:
            logger.warning(tr("启动卸载失败：%s"), exc)
            self.inform(tr("卸载"), tr("没能启动卸载：{error}\n\n可以先退出程序，再双击程序文件夹里的“卸载.bat”。",
                                       error=exc))
            return False
        logger.info(tr("开始卸载，程序退出"))
        self.quit()
        return True

    # ---- 语言 -----------------------------------------------------------

    def _confirm_restart(self, lang: str) -> bool:
        """换语言要重启：两种语言都写上（刚选的那种在前），不管看得懂哪种都知道在问什么。"""
        text = "\n\n".join(
            i18n.tr_for(code, "换成 {language} 要重启助手，现在重启吗？\n（选“稍后”就下次打开时再换）",
                        language=i18n.LANGUAGE_NAMES[lang])
            for code in dict.fromkeys((lang, i18n.language())))
        box = QMessageBox(QMessageBox.Icon.Question, both("语言", "Language"), text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self.main)
        box.setDefaultButton(QMessageBox.StandardButton.Yes)
        box.button(QMessageBox.StandardButton.Yes).setText(both("重启", "Restart"))
        box.button(QMessageBox.StandardButton.No).setText(both("稍后", "Later"))
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)   # 从托盘点的时候主窗口可能藏着
        return box.exec() == QMessageBox.StandardButton.Yes

    @Slot(str)
    def change_language(self, lang: str) -> bool:
        """换界面语言：记下来，问要不要马上重启。返回是否开始重启了。"""
        lang = i18n.normalize(lang) or i18n.ZH
        self._sync_language(lang)
        if lang == self._chosen_language:
            return False
        self._chosen_language = lang
        saved = self.save_language(lang)
        if lang == i18n.language():   # 选回了现在用的语言（之前选了别的、点了“稍后”）
            return False
        if not self.confirm_restart(lang):
            if saved:
                logger.info(tr("下次打开助手时换成 %s"), i18n.LANGUAGE_NAMES[lang])
            return False
        return self.restart(lang)

    def _sync_language(self, lang: str) -> None:
        self.main.set_language(lang)
        if self.tray is not None:
            for code, action in self._language_actions.items():
                action.setChecked(code == lang)

    @Slot()
    def open_tft_helper(self) -> bool:
        """打开一起打包的云顶之弈助手。它是单独的程序：已经开着的话，它会把自己的窗口叫出来。"""
        command = self.tft_command()
        if command is None:
            self.inform(tr(TFT_NAME), tr("程序文件夹里没有 TftHelper.exe。\n"
                                         "到下载页下载完整的新版本，解压到新的文件夹再用。"))
            return False
        try:
            self.launch_process(command, dict(os.environ))
        except Exception as exc:   # noqa: BLE001 — 打不开就告诉用户，不影响大乱斗助手
            logger.warning(tr("打不开云顶之弈助手：%s"), exc)
            self.inform(tr(TFT_NAME), tr("打不开云顶之弈助手：{error}", error=exc))
            return False
        logger.info(tr("已打开云顶之弈助手"))
        return True

    def restart(self, lang: str | None = None) -> bool:
        """重新打开助手（换语言用）：先打开新的，这个再退出。"""
        env = dict(os.environ)
        if lang:
            env[i18n.ENV_LANG] = lang   # 注册表写不进去时也能换过去
        if self.instance_server is not None:
            self.instance_server.close()   # 不然新的那个会以为已经在运行，把这个叫出来就退出了
        try:
            self.launch_process(restart_command(), env)
        except Exception as exc:
            logger.warning(tr("重启失败：%s"), exc)
            if self.instance_server is not None:
                self.instance_server.listen(_instance_name())
            self.inform(both("语言", "Language"), tr("没能重启：{error}\n请从托盘菜单退出，再重新打开助手。", error=exc))
            return False
        logger.info(tr("重启助手"))
        self.quit()
        return True

    # ---- 启动和退出 -----------------------------------------------------

    def start(self) -> None:
        """开始后台轮询。"""
        self._thread = QThread()
        self._worker = PollWorker()
        self._worker.recognize, self._worker.synergy = self.show_overlay, self.show_synergy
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
        self.icons.shutdown()
        if self.tray is not None:
            self.tray.hide()
        self._app.quit()


def restart_command() -> list[str]:
    """重新打开助手的命令：打包后就是 exe 自己，从源码运行时是 python -m aram_helper。"""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "aram_helper"]


def tft_command() -> list[str] | None:
    """打开云顶之弈助手的命令：打包后是同一个文件夹里的 TftHelper.exe（不在时返回 None），
    从源码运行时是 python -m tft_helper。"""
    if getattr(sys, "frozen", False):
        exe = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), TFT_EXE)
        return [exe] if os.path.isfile(exe) else None
    return [sys.executable, "-m", "tft_helper"]


def _launch_detached(command: list[str], env: dict[str, str]) -> None:
    """在后台打开一个新进程，不等它，这个进程退出也不影响它。"""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    folder = os.path.dirname(command[0]) if getattr(sys, "frozen", False) else None
    subprocess.Popen(command, env=env, cwd=folder, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run() -> int:
    # 打包成窗口程序时没有控制台（入口已经把 stdout/stderr 换成了空设备）
    has_console = not getattr(sys, "frozen", False)
    updated_from = update.take_updated_from()   # 由更新脚本打开时，更新前的版本号
    i18n.init()   # 这次用哪种语言（入口已经定过的话不变）
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(tr(APP_NAME))
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)

    name = _instance_name()
    if notify_running_instance(name):
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(name)  # 上次异常退出留下的
    server.listen(name)

    helper = HelperApp(app, start_worker=False, icons=IconStore.online())
    helper.instance_server = server
    setup_logging(helper.log_bridge, console=has_console)
    logger.info(tr("程序已启动（%s）"), i18n.LANGUAGE_NAMES[i18n.language()])
    applied = yield_to_game()
    if applied:
        logger.info(tr("已设为%s：游戏要用 CPU 时先让游戏用"), i18n.sep().join(applied))
    if updated_from:
        helper.show_updated(updated_from)

    def on_connection() -> None:
        while server.hasPendingConnections():
            server.nextPendingConnection().close()
        helper.main.show_normal()

    server.newConnection.connect(on_connection)
    helper.main.show()   # 顺便看一下有没有快捷方式（没有就在顶上提示）
    helper.start()
    code = app.exec()
    server.close()
    return code
