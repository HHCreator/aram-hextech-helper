"""把诊断信息导出成一个文件，方便发给别人。

只在用户点“导出诊断文件”、选好保存位置后才写一个文件，平时不往硬盘写任何东西。
有海克斯截图时打包成 zip（诊断信息.txt + 截图.png），没有截图就是一个 txt。
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from PIL import Image

from aram_helper.i18n import N_, tr

FILE_PREFIX = N_("海克斯助手诊断")
TEXT_NAME = N_("诊断信息.txt")
CAPTURE_NAME = N_("海克斯截图.png")


def capture_name() -> str:
    """zip 里截图的文件名（跟着界面语言）。"""
    return tr(CAPTURE_NAME)


def default_folder() -> Path:
    """默认放在桌面；找不到桌面就放在用户目录。"""
    home = Path.home()
    for candidate in (os.environ.get("USERPROFILE"), str(home)):
        if not candidate:
            continue
        desktop = Path(candidate) / "Desktop"
        try:
            if desktop.is_dir():
                return desktop
        except OSError:
            pass
    return home


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    for n in range(2, 100):
        other = path.with_name(f"{path.stem}-{n}{path.suffix}")
        if not other.exists():
            return other
    return path


def suffix_for(capture: Image.Image | None) -> str:
    return ".txt" if capture is None else ".zip"


def suggested_name(capture: Image.Image | None = None, now: float | None = None) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    return f"{tr(FILE_PREFIX)}_{stamp}{suffix_for(capture)}"


def write_diagnostics(path: Path, text: str, capture: Image.Image | None = None) -> Path:
    """把诊断信息写到 path（扩展名不对时会自动改成 .zip / .txt），返回实际写入的路径。"""
    suffix = suffix_for(capture)
    if path.suffix.lower() != suffix:
        path = path.with_name(path.name + suffix)
    # Windows 记事本对带 BOM 的 UTF-8 最友好，中文不会乱码
    data = text.replace("\n", "\r\n").encode("utf-8-sig")
    if capture is None:
        path.write_bytes(data)
        return path
    png = io.BytesIO()
    capture.save(png, format="PNG")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(tr(TEXT_NAME), data)
        zf.writestr(capture_name(), png.getvalue())
    return path


def export_diagnostics(text: str, capture: Image.Image | None = None, folder: Path | None = None,
                       now: float | None = None) -> Path:
    """不问路径，直接写到 folder（默认桌面）里，同名时自动加序号。"""
    folder = folder or default_folder()
    return write_diagnostics(_unique(folder / suggested_name(capture, now)), text, capture)


def reveal_in_folder(path: Path) -> None:
    """打开文件所在的文件夹，并选中这个文件。"""
    if sys.platform == "win32":
        # explorer 的 /select 参数要写成 /select,"路径"，交给 subprocess 自动加引号会失效
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])
