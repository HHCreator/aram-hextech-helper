"""程序主入口：后台线程每秒问一次客户端状态，主线程只负责刷新小窗。"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from aram_helper.data import AramKitClient
from aram_helper.game.watcher import ChampSelectWatcher, Snapshot
from aram_helper.ui.tier_window import TierWindow

logger = logging.getLogger(__name__)

POLL_MS = 1000


class PollWorker(QObject):
    snapshot = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._watcher: ChampSelectWatcher | None = None
        self._timer: QTimer | None = None

    @Slot()
    def start(self) -> None:
        # 网络请求都在这个线程里做，避免卡住界面
        self._watcher = ChampSelectWatcher(AramKitClient())
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(POLL_MS)
        self._tick()

    @Slot()
    def _tick(self) -> None:
        try:
            snap = self._watcher.poll()
        except Exception as exc:  # 任何意外都不能让轮询停下来
            logger.exception("轮询出错")
            snap = Snapshot(False, "", f"出错了：{exc}")
        self.snapshot.emit(snap)

    @Slot()
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        if self._watcher is not None:
            self._watcher.close()


def run() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    window = TierWindow()
    window.move_to_default_position()
    window.show()

    thread = QThread()
    worker = PollWorker()
    worker.moveToThread(thread)
    thread.started.connect(worker.start)
    worker.snapshot.connect(window.show_snapshot)

    def quit_app() -> None:
        # 在工作线程里停掉定时器、断开客户端连接，等它做完再退出
        QMetaObject.invokeMethod(worker, "stop", Qt.ConnectionType.BlockingQueuedConnection)
        thread.quit()
        thread.wait(3000)
        app.quit()

    window.quit_requested.connect(quit_app)
    thread.start()
    return app.exec()
