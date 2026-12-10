"""文字识别（OCR）。

默认用 RapidOCR（PaddleOCR 模型的 ONNX 版本，模型随程序一起安装，运行时不下载）；
也可以用 Windows 自带的 OCR（需要系统装了中文 OCR 语言包），
通过环境变量 ARAM_HELPER_OCR=rapid|winrt 指定。

两种引擎都只处理我们自己截下来的图片，不碰游戏进程。

RapidOCR 默认会把所有 CPU 核都用上，而且推理结束后线程还会空转一阵子等下一个任务，
和游戏抢 CPU、拉低帧数。这里改成：最多用 OCR_THREADS 个线程、不空转、
不跑文字方向分类（卡片标题都是横的）、检测时不把截图放大（默认会把短边放大到 736，
我们的横带只有两百来像素高，放大后计算量是原图的十几倍）。
RapidOCR 处理图片时用的 OpenCV 也会按 CPU 核数开一组线程，我们的图很小，用一个就够了。

引擎加载后占几十 MB 内存，不用时（离开对局）调用 release_engine() 放掉，下一局开始时再加载（一两秒）。
"""

from __future__ import annotations

import inspect
import logging
import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Protocol

from PIL import Image

from aram_helper.i18n import tr

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OcrLine:
    """一行文字和它在输入图片里的位置（像素）。"""

    text: str
    x: float
    y: float
    w: float
    h: float
    score: float = 1.0

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


class OcrEngine(Protocol):
    name: str

    def recognize(self, image: Image.Image) -> list[OcrLine]: ...


def release_engine(engine: Any) -> None:
    """不用了：有 close() 的调一下，其余的交给垃圾回收（模型占的内存随之释放）。"""
    close = getattr(engine, "close", None)
    if close is not None:
        try:
            close()
        except Exception:
            pass


class OcrUnavailable(RuntimeError):
    pass


# 文字识别最多用几个 CPU 线程
OCR_THREADS = 2
# 检测时图片最长边的上限：不放大，只有超过这个尺寸（比如 4K 屏）才缩小
DET_MAX_SIDE = 2000


def tune_rapid_config(config: dict[str, Any]) -> dict[str, Any]:
    """改 RapidOCR 读到的 config.yaml（1.2.x 和 1.4.x 的写法都兼容）。"""
    glob = config.get("Global") or {}
    for key in ("use_angle_cls", "use_cls"):
        if key in glob:
            glob[key] = False
    # 默认宽高比超过 8 时，1.2.x 会跳过文字检测、把整张图当成一行字，1.4.x 会在上下补一大块空白；
    # 我们的横带又宽又扁（带鱼屏更扁），两种处理都不要
    glob["width_height_ratio"] = -1
    det = config.get("Det") or {}
    det["limit_type"] = "max"
    det["limit_side_len"] = DET_MAX_SIDE
    for section in ("Global", "Det", "Cls", "Rec"):
        part = config.get(section) or {}
        if "intra_op_num_threads" in part:
            part["intra_op_num_threads"] = OCR_THREADS
        if "inter_op_num_threads" in part:
            part["inter_op_num_threads"] = 1
    return config


def limit_opencv_threads() -> None:
    """OpenCV 默认按 CPU 核数开线程；RapidOCR 只用它缩放、裁剪很小的图，一个线程就够。"""
    try:
        import cv2

        cv2.setNumThreads(1)
    except Exception:  # 没装 OpenCV（只用 Windows 自带 OCR）时跳过
        pass


def quiet_session_options(options: Any) -> Any:
    import onnxruntime as ort

    options = options if options is not None else ort.SessionOptions()
    options.intra_op_num_threads = OCR_THREADS
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    # 推理结束后线程不要空转等活，空转会一直占着 CPU
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    options.add_session_config_entry("session.inter_op.allow_spinning", "0")
    return options


@contextmanager
def _tuned_rapidocr(rapid_class: type) -> Iterator[None]:
    """创建 RapidOCR 期间，替换它读配置和建推理会话的两个函数。只影响 RapidOCR 自己。"""
    import onnxruntime as ort

    original_session = ort.InferenceSession

    class QuietSession(original_session):  # type: ignore[misc, valid-type]
        def __init__(self, path_or_bytes, sess_options=None, providers=None, provider_options=None, **kwargs):
            super().__init__(path_or_bytes, sess_options=quiet_session_options(sess_options),
                             providers=providers, provider_options=provider_options, **kwargs)

    patched: list[tuple[Any, str, Any]] = []
    for name, module in list(sys.modules.items()):
        if module is not None and name.startswith("rapidocr_onnxruntime"):
            if getattr(module, "InferenceSession", None) is original_session:
                patched.append((module, "InferenceSession", original_session))
                module.InferenceSession = QuietSession
    main_module = inspect.getmodule(rapid_class)
    original_read = getattr(main_module, "read_yaml", None)
    if original_read is not None:
        patched.append((main_module, "read_yaml", original_read))
        main_module.read_yaml = lambda *a, **kw: tune_rapid_config(original_read(*a, **kw))
    try:
        yield
    finally:
        for module, attr, value in patched:
            setattr(module, attr, value)


class RapidOcrEngine:
    name = "rapid"

    def __init__(self, *, tuned: bool = True) -> None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:
            raise OcrUnavailable(tr("没有安装 rapidocr_onnxruntime")) from exc
        if tuned:
            limit_opencv_threads()
            with _tuned_rapidocr(RapidOCR):
                self._ocr = RapidOCR()
        else:
            self._ocr = RapidOCR()

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        import numpy as np

        result, _ = self._ocr(np.asarray(image.convert("RGB")))
        lines = []
        for box, text, score in result or []:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            lines.append(OcrLine(str(text), min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys), float(score)))
        return lines


class WinRtOcrEngine:
    """Windows 自带 OCR。中文结果会在字之间插空格，匹配前会被去掉。"""

    name = "winrt"

    def __init__(self, language: str = "zh-Hans-CN") -> None:
        try:
            import asyncio

            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine as _WinOcr
        except ImportError as exc:
            raise OcrUnavailable(tr("没有安装 winrt 相关包（pip install .[winrt]）")) from exc
        engine = _WinOcr.try_create_from_language(Language(language))
        if engine is None:
            raise OcrUnavailable(tr("Windows 没有中文 OCR 语言包：设置 → 时间和语言 → 语言 → 添加中文（简体）"))
        self._engine = engine
        self._loop = asyncio.new_event_loop()

    async def _recognize(self, image: Image.Image) -> list[OcrLine]:
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        rgba = image.convert("RGBA")
        bgra = rgba.tobytes("raw", "BGRA")
        writer = DataWriter()
        writer.write_bytes(bgra)
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, rgba.width, rgba.height, BitmapAlphaMode.PREMULTIPLIED
        )
        result = await self._engine.recognize_async(bitmap)
        lines = []
        for line in result.lines:
            rects = [w.bounding_rect for w in line.words]
            if not rects:
                continue
            x0 = min(r.x for r in rects)
            y0 = min(r.y for r in rects)
            x1 = max(r.x + r.width for r in rects)
            y1 = max(r.y + r.height for r in rects)
            lines.append(OcrLine(line.text or "", x0, y0, x1 - x0, y1 - y0))
        return lines

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        return self._loop.run_until_complete(self._recognize(image))

    def close(self) -> None:
        self._loop.close()


def create_engine(preferred: str | None = None) -> OcrEngine:
    """按偏好创建 OCR 引擎；首选不可用时自动换另一个。"""
    preferred = (preferred or os.environ.get("ARAM_HELPER_OCR") or "rapid").lower()
    order = [RapidOcrEngine, WinRtOcrEngine]
    if preferred == "winrt":
        order.reverse()
    errors = []
    for factory in order:
        try:
            engine = factory()
            logger.info(tr("OCR 引擎：%s"), engine.name)
            return engine
        except OcrUnavailable as exc:
            errors.append(str(exc))
    raise OcrUnavailable(tr("；").join(errors))
