"""TftHelper.exe：提示云顶之弈助手已经单独发布（打包见 packaging/AramHexHelper.spec）。

v0.5.1 的压缩包里带过云顶之弈助手（TftHelper.exe，和大乱斗助手共用 _internal）。云顶之弈助手现在是单独的软件，
在 https://github.com/HHCreator/tft-helper 下载、更新和卸载。

大乱斗助手的程序文件夹里还留着一个同名的 TftHelper.exe，打开只弹这个提示，点一下打开新的下载页。不能直接去掉：
v0.5.1 的在线更新只替换和新版本同名的文件，新版本里没有 TftHelper.exe 的话，旧的会留在文件夹里，
配上新版本的 _internal 就打不开了。卸载时它和大乱斗助手一起删掉。

    TftHelper.exe              弹出提示
    TftHelper.exe --self-test  只检查提示框能建出来（CI 用），结果写到 TFT_HELPER_SELFTEST_REPORT
"""

from __future__ import annotations

import os
import sys
import traceback
from typing import Callable

from aram_helper import __version__, i18n
from aram_helper.i18n import tr

DOWNLOAD_URL = "https://github.com/HHCreator/tft-helper/releases/latest"


def message() -> str:
    return tr("云顶之弈助手现在是单独的软件，不再和海克斯大乱斗助手放在一起。\n"
              "到它的下载页下载 TftHelper-版本号-win64.zip，解压后打开里面的 TftHelper.exe。"
              "以前选的段位会接着用。")


def build_box():
    """提示框和它的“打开下载页”按钮。"""
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(QMessageBox.Icon.Information, tr("云顶之弈助手"), message())
    open_button = box.addButton(tr("打开下载页"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("关闭"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(open_button)
    return box, open_button


def show(open_url: Callable[[str], object], exec_box: Callable[[object], object] | None = None) -> bool:
    """弹出提示；点了“打开下载页”就打开下载页，返回 True。"""
    box, open_button = build_box()
    (exec_box or (lambda b: b.exec()))(box)
    if box.clickedButton() is open_button:
        open_url(DOWNLOAD_URL)
        return True
    return False


def self_test() -> int:
    report = [f"TftHelper.exe (TFT Helper moved notice), ARAM helper {__version__}, "
              f"frozen={getattr(sys, 'frozen', False)}"]
    code = 0
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv[:1])
        box, open_button = build_box()
        if len(box.buttons()) != 2 or open_button not in box.buttons():
            raise RuntimeError("message box buttons missing")
        box.deleteLater()
        app.processEvents()
        report.append("notice: message box OK")
    except Exception:  # noqa: BLE001 — 任何问题都写进报告
        report.append("self-test failed:\n" + traceback.format_exc())
        code = 1
    text = "\n".join(report)
    path = os.environ.get("TFT_HELPER_SELFTEST_REPORT")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    return code


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    for stream in ("stdout", "stderr"):
        if getattr(sys, stream) is None:   # 打包成窗口程序时没有控制台
            setattr(sys, stream, open(os.devnull, "w", encoding="utf-8"))
    if "--self-test" in args:
        return self_test()
    i18n.init()   # 和大乱斗助手用同一种界面语言
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv[:1])   # 提示框要有 QApplication
    show(lambda url: QDesktopServices.openUrl(QUrl(url)))
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
