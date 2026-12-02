"""文字识别（OCR）。

默认用 RapidOCR（PaddleOCR 模型的 ONNX 版本，模型随程序一起安装，运行时不下载）；
也可以用 Windows 自带的 OCR（需要系统装了中文 OCR 语言包），
通过环境变量 ARAM_HELPER_OCR=rapid|winrt 指定。

两种引擎都只处理我们自己截下来的图片，不碰游戏进程。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Protocol

from PIL import Image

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


class OcrUnavailable(RuntimeError):
    pass


class RapidOcrEngine:
    name = "rapid"

    def __init__(self) -> None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:
            raise OcrUnavailable("没有安装 rapidocr_onnxruntime") from exc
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
            raise OcrUnavailable("没有安装 winrt 相关包（pip install .[winrt]）") from exc
        engine = _WinOcr.try_create_from_language(Language(language))
        if engine is None:
            raise OcrUnavailable("Windows 没有中文 OCR 语言包：设置 → 时间和语言 → 语言 → 添加中文（简体）")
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
            logger.info("OCR 引擎：%s", engine.name)
            return engine
        except OcrUnavailable as exc:
            errors.append(str(exc))
    raise OcrUnavailable("；".join(errors))
