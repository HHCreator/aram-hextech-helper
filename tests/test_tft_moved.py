"""TftHelper.exe：提示云顶之弈助手已经单独发布（v0.5.1 一起打包过它，见 src/aram_helper/tft_moved.py）。"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)

from aram_helper import i18n, tft_moved  # noqa: E402

DOWNLOAD = "https://github.com/HHCreator/tft-helper/releases/latest"


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def chinese():
    i18n.set_language(i18n.ZH)
    yield
    i18n.set_language(i18n.ZH)


def test_notice_points_to_the_new_download_page(qapp, chinese):
    assert tft_moved.DOWNLOAD_URL == DOWNLOAD
    box, open_button = tft_moved.build_box()
    assert box.windowTitle() == "云顶之弈助手"
    assert "单独的软件" in box.text() and "TftHelper.exe" in box.text()
    assert [b.text() for b in box.buttons()] == ["打开下载页", "关闭"] and box.defaultButton() is open_button
    box.deleteLater()


def test_open_button_opens_the_download_page(qapp, chinese):
    opened = []

    def click(name):
        def exec_box(box):
            next(b for b in box.buttons() if b.text() == name).click()
        return exec_box

    assert tft_moved.show(opened.append, exec_box=click("打开下载页")) is True
    assert opened == [DOWNLOAD]
    assert tft_moved.show(opened.append, exec_box=click("关闭")) is False
    assert opened == [DOWNLOAD]


def test_notice_in_english(qapp):
    i18n.set_language(i18n.EN)
    try:
        box, _ = tft_moved.build_box()
        assert box.windowTitle() == "TFT Helper"
        assert "separate app" in box.text()
        assert [b.text() for b in box.buttons()] == ["Open download page", "Close"]
        box.deleteLater()
    finally:
        i18n.set_language(i18n.ZH)


def test_self_test_writes_report(qapp, tmp_path, monkeypatch):
    report = tmp_path / "selftest-tft.txt"
    monkeypatch.setenv("TFT_HELPER_SELFTEST_REPORT", str(report))
    assert tft_moved.main(["--self-test"]) == 0
    text = report.read_text(encoding="utf-8")
    assert "message box OK" in text and "failed" not in text


def test_launcher_runs_the_notice():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    launcher = (root / "packaging" / "tft_launcher.py").read_text(encoding="utf-8")
    assert "from aram_helper.tft_moved import main" in launcher
    spec = (root / "packaging" / "AramHexHelper.spec").read_text(encoding="utf-8")
    assert 'name="TftHelper"' in spec and "tft-icon.png" in spec and "tft_helper" not in spec
    assert (root / "packaging" / "tft-icon.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
