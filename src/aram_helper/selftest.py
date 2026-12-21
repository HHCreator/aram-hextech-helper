"""打包后的自检：`AramHexHelper.exe --self-test`。

在没有界面的环境里（GitHub Actions）检查 exe 里该带的东西都带上了：
界面能建出来、图标能读到、文字识别模型能加载并认出一行英文。不联网，不写任何文件
（除非设置了 ARAM_HELPER_SELFTEST_REPORT，把结果写到那个文件里方便 CI 查看）。
返回 0 表示通过。
"""

from __future__ import annotations

import gc
import os
import sys
import time
import traceback


def _checks(report: list[str]) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PIL import Image, ImageDraw, ImageFont
    from PySide6.QtWidgets import QApplication

    from aram_helper import __version__
    from aram_helper.game.augment_watcher import AugmentSnapshot
    from aram_helper.game.watcher import Snapshot
    from aram_helper.ui.app import HelperApp
    from aram_helper.ui.icon import app_icon
    from aram_helper.vision.ocr import create_engine

    report.append(f"版本 {__version__}，Python {sys.version.split()[0]}，frozen={getattr(sys, 'frozen', False)}")

    app = QApplication.instance() or QApplication(sys.argv[:1])
    if app_icon().isNull():
        raise RuntimeError("图标没打包进去")
    from aram_helper.data.models import ChampionBuild, CoreBuild, OptionStat
    from aram_helper.game.guide import ChampionGuide

    helper = HelperApp(app, start_worker=False)   # 不给 icons：不下载图标，自检不联网
    helper.on_snapshot(Snapshot(True, "ChampSelect", "选人中"))
    build = ChampionBuild(157, 0.5885, skills=(OptionStat(("E", "Q", "W"), 0.6189, 0.1712),),
                          cores=(CoreBuild("crit", OptionStat(("毁坏仪式", "育恩塔尔荒野箭", "死亡之舞"), 0.6601, 0.246)),
                                 CoreBuild("bruiser", OptionStat(("毁坏仪式", "破败王者之刃", "死亡之舞"), 0.6264, 0.8536))))
    guide = ChampionGuide(157, "亚索", "S", 0.5885, build=build)
    helper.on_snapshot(Snapshot(True, "InProgress", "对局进行中", locale="en_US", guide=guide))
    if helper.tier.mode != "in_game" or not helper.tier.isVisible():
        raise RuntimeError("局内的出装小窗没显示出来")
    helper.on_augments(AugmentSnapshot(note="自检"))
    report.append("界面：主窗口、选人小窗、局内出装小窗、悬浮层都能创建")

    # 英雄头像、装备图标是 ARAMKit 给的 webp：要有 Qt 的 webp 图片插件（imageformats/qwebp）
    import base64

    from aram_helper.ui.icons import IconStore

    store = IconStore()
    # 8×8 的蓝色方块（有损压缩，和 ARAMKit 的图标一样）
    tiny_webp = base64.b64decode("UklGRjwAAABXRUJQVlA4IDAAAAAwAgCdASoIAAgAAUAmJaACdLoB+AH4AAYeAAD+yL//2Dqbevfkxf/U4MHPn4/wAAA=")
    if not store.put("https://data.aramkit.cn/assets/selftest.webp", tiny_webp):
        raise RuntimeError("读不了 webp 图片（Qt 的 webp 插件没打包进去），英雄头像和装备图标会显示不出来")
    if "data:image/png;base64," not in store.img_html("https://data.aramkit.cn/assets/selftest.webp", 16):
        raise RuntimeError("装备图标转不成小窗里用的图片")
    report.append("图标：webp 能读，能放进小窗的文字里")

    from aram_helper import update
    from aram_helper.uninstall import script_bytes

    if not script_bytes().startswith(b"\xef\xbb\xbf"):
        raise RuntimeError("卸载脚本没打包进去，或者不是带 BOM 的 UTF-8")
    if not update.script_bytes().startswith(b"\xef\xbb\xbf"):
        raise RuntimeError("更新脚本没打包进去，或者不是带 BOM 的 UTF-8")
    report.append("卸载脚本、更新脚本：已打包")

    from aram_helper.priority import yield_to_game
    from aram_helper.vision.screen import Rect, make_grabber

    report.append(f"让着游戏：{'、'.join(yield_to_game()) or '不支持（不是 Windows）'}")
    if sys.platform == "win32":
        try:
            grabber = make_grabber()
            try:
                shot = grabber.grab(Rect(0, 0, 32, 16))
            finally:
                grabber.close()
            report.append(f"截图：{type(grabber).__name__} 正常，{shot.size}")
        except Exception as exc:  # 没有桌面的环境里截不到图，不算打包问题
            report.append(f"截图：失败（{exc}）")

    import psutil

    from aram_helper.vision.ocr import release_engine

    process = psutil.Process()

    def memory() -> str:
        return f"{process.memory_info().rss / 2**20:.0f} MB"

    before = memory()
    started = time.monotonic()
    engine = create_engine()
    report.append(f"文字识别引擎：{engine.name}，加载 {time.monotonic() - started:.1f} 秒")
    image = Image.new("RGB", (640, 120), (24, 28, 40))
    font = ImageFont.load_default(size=44)
    ImageDraw.Draw(image).text((30, 30), "Bouncing Bees", font=font, fill=(240, 230, 210))
    started = time.monotonic()
    text = " ".join(line.text for line in engine.recognize(image))
    report.append(f"识别测试图：{text!r}，{time.monotonic() - started:.2f} 秒")
    if "bouncing" not in text.lower():
        raise RuntimeError("文字识别没认出测试图里的英文")
    loaded, threads = memory(), process.num_threads()
    release_engine(engine)
    del engine
    gc.collect()
    try:
        import cv2

        opencv = f"，OpenCV 用 {cv2.getNumThreads()} 个线程"
    except ImportError:
        opencv = ""
    report.append(f"内存：加载文字识别前 {before}，识别后 {loaded}，放掉引擎后 {memory()}；"
                  f"识别时共 {threads} 个线程（CPU {os.cpu_count()} 核，"
                  f"OPENBLAS_NUM_THREADS={os.environ.get('OPENBLAS_NUM_THREADS', '未设置')}{opencv}）")


def run() -> int:
    report: list[str] = []
    code = 0
    try:
        _checks(report)
        report.append("自检通过")
    except Exception:
        report.append("自检失败：\n" + traceback.format_exc())
        code = 1
    text = "\n".join(report)
    path = os.environ.get("ARAM_HELPER_SELFTEST_REPORT")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    if sys.stdout is not None:
        print(text)
    return code
