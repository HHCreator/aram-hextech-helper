"""“检查更新”的界面流程：按钮、对话框、进度、出错、交给更新脚本后退出。用 Qt 的 offscreen 模式跑。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)

from aram_helper import __version__, update  # noqa: E402
from aram_helper.update import Asset, Release, UpdateError  # noqa: E402

NEWER = Release("9.9.9", "v9.9.9", "https://github.com/HHCreator/aram-hextech-helper/releases/tag/v9.9.9",
                notes="## 新增\n- 在线更新", published="2026-12-20",
                asset=Asset("AramHexHelper-v9.9.9-win64.zip", "https://github.com/x.zip", 100, "a" * 64))
SAME = Release(__version__, f"v{__version__}", "https://github.com/HHCreator/aram-hextech-helper/releases/latest",
               asset=NEWER.asset)


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def controller(qapp, tmp_path):
    from aram_helper.ui.updater import UpdateController

    c = UpdateController()
    c.run_in_background = lambda fn: fn()     # 测试里不开线程，信号直接送到
    c.platform = "win32"
    c.app_folder = lambda: tmp_path
    c.messages = []
    c.opened = []

    def message(title, text, offer_page):
        c.messages.append(text)
        return c.answer_page

    c.answer_page = False
    c.message = message
    c.open_url = c.opened.append
    c.buttons = []
    c.button_changed.connect(lambda text, tip, hot, enabled: c.buttons.append((text, hot)))
    yield c
    if c.dialog is not None:
        c.dialog.working = False
        c.dialog.close()


def test_up_to_date_just_says_so(controller):
    controller.fetch = lambda: SAME
    controller.check(force=False)
    assert controller.messages == [f"已经是最新版本 v{__version__}。"]
    assert controller.dialog is None
    assert controller.buttons[0] == ("正在检查…", False) and controller.buttons[-1] == ("检查更新", False)


def test_newer_version_shows_notes_and_update_button(controller):
    controller.fetch = lambda: NEWER
    controller.check(force=False)
    dialog = controller.dialog
    assert dialog is not None and dialog.isVisible()
    assert "v9.9.9" in dialog.head.text() and f"v{__version__}" in dialog.head.text()
    assert "在线更新" in dialog.notes.toPlainText()
    assert dialog.install_button.isVisibleTo(dialog) and dialog.install_button.text() == "立即更新"
    assert controller.buttons[-1] == ("有新版本 v9.9.9", True)
    dialog.page_button.click()
    assert controller.opened == [NEWER.page_url]


def test_shift_click_offers_reinstall(controller):
    controller.fetch = lambda: SAME
    controller.check(force=True)
    dialog = controller.dialog
    assert dialog is not None and dialog.install_button.text() == "重新安装"
    assert "Shift" in dialog.head.text()
    assert controller.messages == []


def test_check_failure_offers_the_download_page(controller):
    def fail():
        raise UpdateError("没查到最新版本（api.github.com：连不上）")

    controller.fetch = fail
    controller.answer_page = True
    controller.check(force=False)
    assert "没查到最新版本" in controller.messages[0]
    assert controller.opened == [update.PAGE_LATEST]
    assert controller.buttons[-1] == ("检查更新", False)


def test_source_run_cannot_install(controller):
    controller.app_folder = lambda: None
    controller.fetch = lambda: NEWER
    controller.check(force=False)
    dialog = controller.dialog
    assert not dialog.install_button.isVisibleTo(dialog)
    assert "源码" in dialog.status.text()


def test_install_downloads_then_hands_over_and_quits(controller, qapp, tmp_path):
    controller.fetch = lambda: NEWER
    controller.ready_delay_ms = 0
    seen = {}

    def prepare(release, folder, progress, cancelled):
        progress("check", 0, None)
        progress("download", 50, 100)
        seen["status"] = controller.dialog.status.text()
        progress("download", 100, 100)
        progress("extract", 3, 3)
        progress("selftest", 0, None)
        return update.Prepared(release, folder, folder / "_update" / "new", ["SHA256 校验通过（aaaaaaaaaaaa…）", "新版本自检通过"])

    launched, quits = [], []
    controller.prepare = prepare
    controller.launch = lambda folder, version: launched.append((folder, version))
    controller.quit_requested.connect(lambda: quits.append(True))
    controller.check(force=False)
    controller.dialog.install_button.click()
    assert "正在下载" in seen["status"]
    assert "准备好了" in controller.dialog.status.text() and "自检通过" in controller.dialog.status.text()
    for _ in range(5):
        qapp.processEvents()
    assert launched == [(tmp_path, "9.9.9")]
    assert quits == [True]


def test_install_failure_keeps_running_and_offers_retry(controller):
    controller.fetch = lambda: NEWER

    def prepare(release, folder, progress, cancelled):
        raise UpdateError("下载的文件和 GitHub 给的校验值对不上")

    quits = []
    controller.prepare = prepare
    controller.quit_requested.connect(lambda: quits.append(True))
    controller.check(force=False)
    dialog = controller.dialog
    dialog.install_button.click()
    assert "校验值对不上" in dialog.status.text() and "原来的程序没有动" in dialog.status.text()
    assert dialog.install_button.text() == "重试" and dialog.install_button.isEnabled()
    assert not dialog.working and quits == []


def test_cancel_while_downloading(controller):
    controller.fetch = lambda: NEWER
    controller.check(force=False)
    dialog = controller.dialog
    started = []
    controller.run_in_background = started.append   # 后台的活先不做
    dialog.install_button.click()
    assert dialog.working and dialog.close_button.text() == "取消"
    dialog.close_button.click()   # 用户点“取消”
    assert controller._cancel.is_set()

    def prepare(release, folder, progress, cancelled):
        assert cancelled()
        raise update.Cancelled()

    controller.prepare = prepare
    started[0]()
    assert "已取消" in dialog.status.text() and not dialog.working


def test_launch_failure_keeps_running(controller, qapp, tmp_path):
    controller.fetch = lambda: NEWER
    controller.ready_delay_ms = 0
    controller.prepare = lambda release, folder, progress, cancelled: update.Prepared(release, folder, folder, ["新版本自检通过"])
    (tmp_path / "_update").mkdir()

    def launch(folder, version):
        raise OSError("拒绝访问")

    quits = []
    controller.launch = launch
    controller.quit_requested.connect(lambda: quits.append(True))
    controller.check(force=False)
    controller.dialog.install_button.click()
    for _ in range(5):
        qapp.processEvents()
    assert quits == [] and "没能启动更新" in controller.dialog.status.text()
    assert not (tmp_path / "_update").exists()


# ---- 和主窗口、托盘的连接 ------------------------------------------------------


@pytest.fixture
def helper(qapp):
    from aram_helper.ui.app import HelperApp

    h = HelperApp(qapp, start_worker=False)
    yield h
    for w in (h.main, h.tier, h.overlay):
        w.hide()
        w.deleteLater()


def test_main_window_button_follows_the_check(helper):
    helper.updater.run_in_background = lambda fn: None
    helper.main.update_button.click()
    assert helper.main.update_button.text() == "正在检查…" and not helper.main.update_button.isEnabled()
    helper.updater.latest = NEWER
    helper.updater._reset_button()
    assert helper.main.update_button.text() == "有新版本 v9.9.9" and helper.main.update_button.isEnabled()
    assert helper.main.update_button.property("highlight") is True


def test_tray_menu_offers_update_check(helper):
    if helper.tray is None:
        pytest.skip("没有托盘")
    texts = [a.text() for a in helper._tray_menu.actions()]
    assert "检查更新…" in texts


def test_after_update_main_window_says_so(helper, monkeypatch):
    monkeypatch.setattr(helper, "app_folder", lambda: None)
    helper.show_updated("0.3.3")
    assert "已从 v0.3.3 更新" in helper.main.version_label.text()


def test_update_quits_the_app(helper, monkeypatch):
    quits = []
    monkeypatch.setattr(helper._app, "quit", lambda: quits.append(True))
    helper.updater.quit_requested.emit()
    assert quits == [True]


def test_release_note_headings_are_toned_down():
    from aram_helper.ui.updater import notes_markdown

    assert notes_markdown("## 新增\n- a\n### 小节\n#没空格") == "#### 新增\n- a\n##### 小节\n#没空格"
