"""把诊断信息导出成一个文件，方便发给别人。

只在用户点“导出诊断文件”时才写一个文件，平时不往硬盘写任何东西。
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

FILE_PREFIX = "海克斯助手诊断"
TEXT_NAME = "诊断信息.txt"
CAPTURE_NAME = "海克斯截图.png"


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


def export_diagnostics(text: str, capture: Image.Image | None = None, folder: Path | None = None,
                       now: float | None = None) -> Path:
    """写出诊断文件，返回它的路径。"""
    folder = folder or default_folder()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    # Windows 记事本对带 BOM 的 UTF-8 最友好，中文不会乱码
    data = text.replace("\n", "\r\n").encode("utf-8-sig")
    if capture is None:
        path = _unique(folder / f"{FILE_PREFIX}_{stamp}.txt")
        path.write_bytes(data)
        return path
    png = io.BytesIO()
    capture.save(png, format="PNG")
    path = _unique(folder / f"{FILE_PREFIX}_{stamp}.zip")
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(TEXT_NAME, data)
        zf.writestr(CAPTURE_NAME, png.getvalue())
    return path


def reveal_in_folder(path: Path) -> None:
    """打开文件所在的文件夹，并选中这个文件。"""
    if sys.platform == "win32":
        # explorer 的 /select 参数要写成 /select,"路径"，交给 subprocess 自动加引号会失效
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])
