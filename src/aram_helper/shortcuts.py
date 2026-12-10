"""快捷方式：在桌面和“开始”菜单放一个“海克斯大乱斗助手”，以后不用再打开程序文件夹找 exe。

- 只在用户点了（主窗口、托盘菜单，或程序文件夹里的“创建快捷方式.bat”）才创建，程序从不自己加；
- 只放在当前用户自己的桌面和开始菜单（不需要管理员权限），名字固定，卸载时一起删掉（见 assets/uninstall.ps1）；
  名字跟着界面语言：中文是“海克斯大乱斗助手”，英文是“ARAM Mayhem Helper”（LINK_NAMES）。
  换过语言时两个名字都认：哪个指向这里都算已经有了，删的时候两个都删；
- 用 Qt 的 QFile.link 建：在 Windows 上它就是系统的 IShellLink，中文路径也没问题。

快捷方式的三种状态：
  ours     有一个（两个名字里任何一个）指向现在运行的这个 exe；
  other    现在语言的那个名字的快捷方式指向别处（比如另一个文件夹里的旧版本），用户点“创建”时会改成指向这里；
  missing  没有。
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from aram_helper import i18n
from aram_helper.i18n import N_, tr

logger = logging.getLogger(__name__)

APP_NAME = N_("海克斯大乱斗助手")
# 快捷方式的名字：每种界面语言一个（卸载时按指向删，不看名字）
LINK_NAMES = {i18n.ZH: "海克斯大乱斗助手.lnk", i18n.EN: "ARAM Mayhem Helper.lnk"}
LINK_NAME = LINK_NAMES[i18n.ZH]

DESKTOP = "desktop"
START_MENU = "start_menu"
PLACES = (DESKTOP, START_MENU)
PLACE_LABEL = {DESKTOP: N_("桌面"), START_MENU: N_("开始菜单")}


def link_name() -> str:
    """现在的界面语言用的快捷方式名字。"""
    return LINK_NAMES.get(i18n.language(), LINK_NAME)

OURS = "ours"
OTHER = "other"
MISSING = "missing"

# 双击“创建快捷方式.bat”时，exe 收到的参数
CLI_FLAG = "--create-shortcuts"
QUIET_FLAG = "--quiet"


class ShortcutError(Exception):
    pass


def current_exe() -> Path | None:
    """打包后的 exe；从源码运行时没有可以指向的 exe，返回 None。"""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve()


def standard_folders() -> dict[str, Path | None]:
    """当前用户的桌面和“开始”菜单的“程序”文件夹（桌面被 OneDrive 接管时也能找对）。"""
    from PySide6.QtCore import QStandardPaths

    where = {
        DESKTOP: QStandardPaths.StandardLocation.DesktopLocation,
        # Windows 上是 %APPDATA%\Microsoft\Windows\Start Menu\Programs
        START_MENU: QStandardPaths.StandardLocation.ApplicationsLocation,
    }
    folders: dict[str, Path | None] = {}
    for place, location in where.items():
        path = QStandardPaths.writableLocation(location)
        folders[place] = Path(path) if path else None
    return folders


def launched_from_shortcut() -> bool:
    """这次是不是从快捷方式（桌面、开始菜单、任务栏固定的图标）打开的。是的话用户已经有办法打开了，不用再提示。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class STARTUPINFOW(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
            ]

        info = STARTUPINFOW()
        info.cb = ctypes.sizeof(info)
        ctypes.windll.kernel32.GetStartupInfoW(ctypes.byref(info))
        return bool(info.dwFlags & 0x800)   # STARTF_TITLEISLINKNAME：lpTitle 是快捷方式的路径
    except Exception:
        return False


def _same_file(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _exists(path: Path) -> bool:
    try:
        return os.path.lexists(path)
    except OSError:   # 例如 BitLocker 锁住的盘
        return False


def link_target(link: Path) -> str:
    """快捷方式指向的程序；读不出来时返回空字符串。"""
    from PySide6.QtCore import QFileInfo

    try:
        return QFileInfo(str(link)).symLinkTarget()
    except Exception:
        return ""


class Shortcuts:
    """管理“海克斯大乱斗助手”这一个名字的快捷方式。exe 为 None（从源码运行）时什么都不做。"""

    def __init__(self, exe: Path | None, folders: dict[str, Path | None] | None = None,
                 from_shortcut: bool | None = None) -> None:
        self.exe = exe
        self._folders = folders
        self.from_shortcut = launched_from_shortcut() if from_shortcut is None else from_shortcut

    @classmethod
    def for_this_app(cls) -> "Shortcuts":
        return cls(current_exe())

    @property
    def available(self) -> bool:
        return self.exe is not None

    def folder(self, place: str) -> Path | None:
        if self._folders is None:
            try:
                self._folders = standard_folders()
            except Exception as exc:
                logger.warning(tr("找不到桌面和开始菜单的位置：%s"), exc)
                self._folders = {}
        return self._folders.get(place)

    def link(self, place: str) -> Path | None:
        """现在的界面语言用的那个名字的快捷方式（不管有没有）。"""
        folder = self.folder(place)
        return folder / link_name() if folder is not None else None

    def _ours(self, place: str) -> list[Path]:
        """这个地方指向这里的快捷方式（两种语言的名字都看，现在语言的排在前面）。"""
        folder = self.folder(place)
        if self.exe is None or folder is None:
            return []
        names = dict.fromkeys((link_name(), *LINK_NAMES.values()))
        found = []
        for name in names:
            link = folder / name
            if _exists(link):
                target = link_target(link)
                if target and _same_file(target, self.exe):
                    found.append(link)
        return found

    def state(self, place: str) -> str:
        if self._ours(place):
            return OURS
        link = self.link(place)
        if self.exe is None or link is None or not _exists(link):
            return MISSING
        return OTHER

    def states(self) -> dict[str, str] | None:
        if not self.available:
            return None
        return {place: self.state(place) for place in PLACES}

    def should_offer(self) -> bool:
        """主窗口要不要提示“创建桌面快捷方式”：不是从快捷方式打开的，桌面和开始菜单里也都还没有指向这里的。"""
        states = self.states()
        return states is not None and not self.from_shortcut and OURS not in states.values()

    def create(self, place: str) -> Path:
        """创建（或改成指向这里）。成功返回快捷方式的路径，失败抛出 ShortcutError。"""
        from PySide6.QtCore import QFile

        label = tr(PLACE_LABEL[place])
        if self.exe is None:
            raise ShortcutError(tr("现在是从源码运行的，没有可以指向的程序"))
        link = self.link(place)
        if link is None:
            raise ShortcutError(tr("找不到{place}的位置", place=label))
        ours = self._ours(place)
        if ours:
            return ours[0]
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            if _exists(link):
                link.unlink()   # 同名的旧快捷方式（指向别的文件夹），换成指向这里的
        except OSError as exc:
            raise ShortcutError(tr("{place}上原来的“{name}”删不掉：{error}", place=label, name=link.name,
                                   error=exc)) from exc
        if not QFile.link(str(self.exe), str(link)):
            raise ShortcutError(tr("没能在{place}创建快捷方式：{link}", place=label, link=link))
        if self.state(place) != OURS:
            raise ShortcutError(tr("{place}的快捷方式建好了，但读回来不是指向这个程序：{link}", place=label, link=link))
        return link

    def remove(self, place: str) -> bool:
        """只删指向这里的（两种语言的名字都删）；同名但指向别处的不动。返回是否删了。"""
        ours = self._ours(place)
        for link in ours:
            try:
                link.unlink()
            except OSError as exc:
                raise ShortcutError(tr("{place}的快捷方式删不掉：{error}", place=tr(PLACE_LABEL[place]),
                                       error=exc)) from exc
        return bool(ours)

    def create_all(self) -> tuple[list[str], list[str]]:
        """桌面和开始菜单都建。返回 (建好的地方, 出错信息)。"""
        done: list[str] = []
        errors: list[str] = []
        for place in PLACES:
            try:
                self.create(place)
                done.append(tr(PLACE_LABEL[place]))
            except Exception as exc:
                errors.append(str(exc))
        return done, errors


# ---- 程序文件夹里的“创建快捷方式.bat” ----------------------------------------------


def command_line(argv: list[str], shortcuts: Shortcuts | None = None) -> int:
    """AramHexHelper.exe --create-shortcuts [--quiet]：在桌面和开始菜单创建快捷方式，
    然后问要不要现在打开助手。--quiet 不弹窗（自动测试用）。退出码：0 成功；1 有地方没建好；2 不是打包后的程序。"""
    quiet = QUIET_FLAG in argv
    if not quiet:
        # 弹窗才要界面库；--quiet 只用 QtCore（建快捷方式、找桌面位置都不需要窗口）
        from PySide6.QtWidgets import QApplication, QMessageBox

        from aram_helper.ui.icon import app_icon

        app = QApplication.instance() or QApplication(sys.argv[:1])
        app.setApplicationName(tr(APP_NAME))
        app.setWindowIcon(app_icon())
    shortcuts = shortcuts or Shortcuts.for_this_app()

    title = tr("{app} - 快捷方式", app=tr(APP_NAME))
    if not shortcuts.available:
        text = tr("现在是从源码运行的，没有可以指向的程序，没有创建快捷方式。")
        if quiet:
            print(text)
        else:
            QMessageBox.information(None, title, text)
        return 2

    done, errors = shortcuts.create_all()
    lines = []
    if done:
        lines.append(tr("已经在{places}创建了快捷方式“{app}”。", places=tr("和").join(done), app=tr(APP_NAME)))
        lines.append(tr("以后双击桌面上的图标，或者按 Win 键搜索“海克斯”就能打开，不用再进这个文件夹。"))
        lines.append(tr("想固定到任务栏：打开助手后，右键任务栏上它的图标，选“固定到任务栏”。"))
    if errors:
        lines.append("")
        lines.append(tr("有地方没建好："))
        lines += [f"· {e}" for e in errors]
    code = 1 if errors else 0
    if quiet:
        print("\n".join(lines))
        return code

    box = QMessageBox(QMessageBox.Icon.Warning if errors else QMessageBox.Icon.Information,
                      title, "\n".join(lines) + "\n\n" + tr("现在打开助手吗？"),
                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.button(QMessageBox.StandardButton.Yes).setText(tr("打开助手"))
    box.button(QMessageBox.StandardButton.No).setText(tr("关闭"))
    box.setDefaultButton(QMessageBox.StandardButton.Yes)
    if box.exec() != QMessageBox.StandardButton.Yes:
        return code
    from aram_helper.ui.app import run

    return run()
