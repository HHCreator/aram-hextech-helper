# -*- mode: python ; coding: utf-8 -*-
"""把程序打包成一个文件夹（里面是 AramHexHelper.exe、TftHelper.exe 和它们共用的库）。

    py -m pip install -e ".[build]"
    py -m PyInstaller packaging/AramHexHelper.spec --noconfirm

结果在 dist/AramHexHelper/（另外放了 创建快捷方式.bat、卸载.bat 和 使用说明.txt）。不用单文件模式：单文件每次启动都要先解压到临时目录，
启动慢，也更容易被杀毒软件误报。

两个程序：
- AramHexHelper.exe：海克斯大乱斗助手（src/aram_helper）；
- TftHelper.exe：只弹一个提示，说云顶之弈助手已经单独发布（https://github.com/HHCreator/tft-helper），
  点一下打开它的下载页（src/aram_helper/tft_moved.py）。v0.5.1 一起打包过云顶之弈助手；那一版的在线更新
  只替换同名文件，所以要留一个同名的 exe 把旧的换掉（不然旧的配上新的 _internal 打不开）。只用到 Qt，共用 _internal。
"""

import importlib.util
import os
import re

import yaml
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32 import versioninfo as vi

ROOT = os.path.dirname(SPECPATH)
SRC = os.path.join(ROOT, "src")

# exe 的“详细信息”（右键 → 属性 → 详细信息）。代码签名（SignPath）会检查产品名称和产品版本，
# 所以产品名称固定不变，产品版本直接用 src/aram_helper/__init__.py 里的 __version__。
PRODUCT_NAME = "ARAM Hextech Helper"
with open(os.path.join(SRC, "aram_helper", "__init__.py"), encoding="utf-8") as f:
    VERSION = re.search(r'__version__ = "(.+?)"', f.read()).group(1)
_numbers = [int(n) for n in re.findall(r"\d+", VERSION)[:4]]
VERSION_TUPLE = tuple(_numbers + [0] * (4 - len(_numbers)))


def version_resource(name, description):
    """exe 的版本信息。两个 exe 是同一个发布包里的，产品名称、版本号一样（代码签名按这个核对），说明不一样。"""
    return vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=VERSION_TUPLE, prodvers=VERSION_TUPLE),
        kids=[
            vi.StringFileInfo([
                # 0804 = 简体中文，04B0 = Unicode
                vi.StringTable("080404B0", [
                    vi.StringStruct("FileDescription", description),
                    vi.StringStruct("FileVersion", VERSION),
                    vi.StringStruct("InternalName", name),
                    vi.StringStruct("OriginalFilename", f"{name}.exe"),
                    vi.StringStruct("ProductName", PRODUCT_NAME),
                    vi.StringStruct("ProductVersion", VERSION),
                    vi.StringStruct("LegalCopyright", "Copyright (c) 2026 Hao. MIT License."),
                ]),
            ]),
            vi.VarFileInfo([vi.VarStruct("Translation", [0x0804, 1200])]),
        ],
    )


version_info = version_resource("AramHexHelper", "海克斯大乱斗助手")
tft_version_info = version_resource("TftHelper", "云顶之弈助手（已单独发布）")

# 老版本的 RapidOCR（1.2.x）把自己的目录加进 sys.path，再按 config.yaml 里的
# module_name 动态导入 ch_ppocr_v3_det 这类顶层模块，PyInstaller 分析不到，要手动加上。
OCR_DIR = os.path.dirname(importlib.util.find_spec("rapidocr_onnxruntime").origin)
ocr_modules = collect_submodules("rapidocr_onnxruntime")
with open(os.path.join(OCR_DIR, "config.yaml"), encoding="utf-8") as f:
    ocr_config = yaml.safe_load(f) or {}
for section in ("Det", "Cls", "Rec"):
    name = (ocr_config.get(section) or {}).get("module_name")
    if name and os.path.isdir(os.path.join(OCR_DIR, name)):
        ocr_modules.append(name)

datas = [
    (os.path.join(SRC, "aram_helper", "assets"), os.path.join("aram_helper", "assets")),
    # RapidOCR 的模型（.onnx）和配置文件放在它自己的包目录里
    *collect_data_files("rapidocr_onnxruntime"),
]
binaries = collect_dynamic_libs("onnxruntime")

# 用不到的大模块，不打进去
excludes = [
    "tkinter", "matplotlib", "IPython", "pytest", "setuptools", "pip",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtPdf", "PySide6.QtSql", "PySide6.QtTest",
]

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[SRC, OCR_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=["aram_helper.selftest", *ocr_modules],
    excludes=excludes,
    noarchive=False,
)

# 会被顺带收进来、但用不到的大文件：软件渲染的 OpenGL、视频解码、Qt 自带翻译、
# 虚拟键盘输入法插件（会连带 QtQuick / QML）、PDF 图片插件。
DROP = (
    "opengl32sw",
    "opencv_videoio_ffmpeg",
    "/translations/",
    "qtvirtualkeyboard",
    "qt6virtualkeyboard",
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "/imageformats/qpdf",
)


def _keep(entry):
    name = entry[0].replace("\\", "/").lower()
    return not any(part in name for part in DROP)


a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]

# TftHelper.exe（云顶之弈助手已单独发布的提示）：只用 Qt
tft = Analysis(
    [os.path.join(SPECPATH, "tft_launcher.py")],
    pathex=[SRC],
    binaries=[],
    datas=[],
    hiddenimports=[],
    excludes=excludes + ["rapidocr_onnxruntime", "onnxruntime", "cv2", "numpy", "PIL", "mss", "psutil", "httpx"],
    noarchive=False,
)
tft.binaries = [e for e in tft.binaries if _keep(e)]
tft.datas = [e for e in tft.datas if _keep(e)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AramHexHelper",
    icon=os.path.join(SRC, "aram_helper", "assets", "icon.png"),
    version=version_info,
    console=False,   # 窗口程序，不弹黑色命令行
    upx=False,       # 压缩壳容易被杀毒软件误报
    uac_admin=False,  # 不需要管理员权限
)
tft_exe = EXE(
    PYZ(tft.pure),
    tft.scripts,
    [],
    exclude_binaries=True,
    name="TftHelper",
    icon=os.path.join(SPECPATH, "tft-icon.png"),   # 云顶之弈助手的图标（从 HHCreator/tft-helper 复制来的）
    version=tft_version_info,
    console=False,
    upx=False,
    uac_admin=False,
)
# 两个 exe 放进同一个文件夹：同名的库只放一份（提示程序用到的库，大乱斗助手都有）
coll = COLLECT(exe, tft_exe, a.binaries, a.datas, tft.binaries, tft.datas, name="AramHexHelper", upx=False)

# 程序文件夹里再放几个给用户看的文件：创建快捷方式.bat（调用 exe --create-shortcuts）、
# 卸载.bat（调用 _internal 里的 uninstall.ps1）和使用说明.txt。
# .bat 只能是 ASCII + CRLF（cmd 按系统代码页读）；txt 用带 BOM 的 UTF-8，记事本一定能认出中文。
EXTRAS = (
    ("create-shortcuts.bat", "创建快捷方式.bat", "ascii"),
    ("uninstall.bat", "卸载.bat", "ascii"),
    ("README-dist.txt", "使用说明.txt", "utf-8-sig"),
)
for source, target, encoding in EXTRAS:
    with open(os.path.join(SPECPATH, source), encoding="utf-8-sig") as f:
        text = f.read().replace("\r\n", "\n").replace("\n", "\r\n")
    with open(os.path.join(DISTPATH, "AramHexHelper", target), "w", encoding=encoding, newline="") as f:
        f.write(text)
