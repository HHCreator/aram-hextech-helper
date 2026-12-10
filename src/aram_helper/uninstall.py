"""卸载：在主窗口或托盘菜单里点“卸载…”时用。

真正干活的是 assets/uninstall.ps1（程序文件夹里的“卸载.bat”调用的也是它）：
关掉程序、删除程序文件、清理 Windows 记下的只和本程序有关的记录，不需要管理员权限，不碰游戏文件。

程序删不掉正在运行的自己，所以先把脚本复制到临时文件夹，在那里启动它，然后程序退出；
脚本等程序退出后再删文件，最后把临时脚本也删掉。
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path

from aram_helper import i18n

EXE_NAME = "AramHexHelper.exe"
SCRIPT_NAME = "uninstall.ps1"


def script_bytes() -> bytes:
    return resources.files("aram_helper").joinpath("assets", SCRIPT_NAME).read_bytes()


def app_folder() -> Path | None:
    """打包后的 exe 所在的文件夹；从源码运行时没有要卸载的程序文件夹，返回 None。"""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


def powershell_exe() -> str:
    """用系统目录里的 Windows PowerShell，不按 PATH 找（防止被同名程序顶替）。"""
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    path = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        if path.is_file():
            return str(path)
    except OSError:
        pass
    return "powershell.exe"


def command(script: Path, folder: Path, pid: int, powershell: str = "powershell.exe") -> list[str]:
    """程序里已经问过“确定吗”，所以带 -Yes；脚本最后会弹窗告诉用户结果（用程序现在的界面语言）。"""
    return [
        powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
        "-File", str(script),
        "-AppDir", str(folder),
        "-WaitPid", str(pid),
        "-Lang", i18n.language(),
        "-Yes", "-CleanupScript",
    ]


def launch(folder: Path, pid: int | None = None, *, popen=subprocess.Popen) -> object:
    """把脚本放到临时文件夹并启动它。调用方随后应该马上退出程序。"""
    pid = os.getpid() if pid is None else pid
    temp = Path(tempfile.gettempdir())
    script = temp / f"aram-helper-uninstall-{pid}.ps1"
    script.write_bytes(script_bytes())
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    proc = popen(
        command(script, folder, pid, powershell_exe()),
        cwd=str(temp),   # 不能停在程序文件夹里，否则文件夹删不掉
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    _allow_foreground(getattr(proc, "pid", 0))
    return proc


def _allow_foreground(pid: int) -> None:
    """让脚本最后的结果窗口能显示在最前面。"""
    if sys.platform != "win32" or not pid:
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(int(pid))
    except Exception:
        pass
