"""英雄头像、装备和召唤师技能的小图标。

图片在 ARAMKit 的数据服务器上，和数据是同一个地方（data.aramkit.cn / data.aramkit.com），
地址来自名称文件里的 icon，例如 assets/champion/157-617df344cd83.webp（英雄 128×128、装备 64×64，
每张 2~3 KB）。文件名里带内容哈希，同一个地址的图片不会变。

- 用到时才在后台线程下载（同时最多 WORKERS 张），下好一批后发 changed 信号，小窗重画。
  下载线程不碰 Qt：下好的图片放进一个队列，界面线程有下载在进行时每 BATCH_MS 毫秒取一次；
- 只放在内存里，不往硬盘写（和数据一样，程序关掉就没了），最多留 MAX_IMAGES 张，最久没用的先扔；
- 一个数据地址下载失败时换另一个；都失败的过 RETRY_S 秒再试。没下载好之前：
  英雄头像画一个写着名字第一个字的方块，装备、召唤师技能只显示名字。
"""

from __future__ import annotations

import base64
import logging
import math
import queue
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import httpx
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPixmap

from aram_helper.data.aramkit import CONNECT_TIMEOUT_S, DATA_ORIGINS, USER_AGENT
from aram_helper.i18n import tr

logger = logging.getLogger(__name__)

WORKERS = 4
# 内存里最多留多少张原图（每张 2~3 KB）和多少张缩好的图（按显示大小，几 KB）
MAX_IMAGES = 400
MAX_RENDERED = 300
# 下载失败的图片，隔这么久再试
RETRY_S = 60.0
# 一张小图不会这么大；比这大的不是我们要的图片
MAX_BYTES = 512 * 1024
READ_TIMEOUT_S = 10.0
# 有下载在进行时，界面线程每隔这么久取一次下好的图片（一批陆续下好的合并成一次重画）
BATCH_MS = 80

Fetch = Callable[[str], bytes]


class IconError(RuntimeError):
    pass


def candidate_urls(url: str, prefer: str | None = None) -> list[str]:
    """先用给的地址；它在 ARAMKit 的数据服务器上时，失败了再换另一个服务器上的同一个文件。

    prefer：最近下载成功过的服务器，排在最前面（另一个服务器连不上时不用每张图都先等它超时）。
    """
    for origin in DATA_ORIGINS:
        if url.startswith(origin + "/"):
            path = url[len(origin):]
            order = [origin] + [o for o in DATA_ORIGINS if o != origin]
            if prefer in order:
                order.remove(prefer)
                order.insert(0, prefer)
            return [o + path for o in order]
    return [url]


def origin_of(url: str) -> str | None:
    return next((o for o in DATA_ORIGINS if url.startswith(o + "/")), None)


class HttpFetcher:
    """每个下载线程一个 httpx.Client（连接复用，不跨线程共用）。"""

    def __init__(self) -> None:
        self._local = threading.local()

    def __call__(self, url: str) -> bytes:
        client = getattr(self._local, "client", None)
        if client is None:
            client = httpx.Client(
                timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
                headers={"user-agent": USER_AGENT, "accept": "image/webp,image/png,image/*"},
                follow_redirects=True,
            )
            self._local.client = client
        origin = origin_of(url)
        # 和打开网站时一样带上网站地址作为来源（数据文件也是这样取的）
        headers = {"referer": DATA_ORIGINS[origin]} if origin else {}
        response = client.get(url, headers=headers)
        if response.status_code != 200:
            raise IconError(f"HTTP {response.status_code}")
        if not response.headers.get("content-type", "").startswith("image/"):
            raise IconError("not an image")
        if len(response.content) > MAX_BYTES:
            raise IconError("too large")
        return response.content


def device_ratio() -> int:
    """屏幕缩放（125%、150% 的屏幕按 2 倍画，图标不发糊）。"""
    screen = QGuiApplication.primaryScreen()
    ratio = screen.devicePixelRatio() if screen is not None else 1.0
    return max(1, min(3, math.ceil(ratio - 0.01)))


class IconStore(QObject):
    """图标的内存缓存。只在界面线程里用（下载在后台线程，下好的放进队列，界面线程去取）。"""

    changed = Signal()

    def __init__(self, fetch: Fetch | None = None, *, workers: int = WORKERS,
                 clock: Callable[[], float] = time.monotonic) -> None:
        """fetch=None 时不下载（测试、自检用）：没放进来的图标一直显示占位。"""
        super().__init__()
        self._fetch = fetch
        self._workers = workers
        self._clock = clock
        self._raw: OrderedDict[str, bytes] = OrderedDict()
        self._rendered: OrderedDict[tuple[str, int, int, int], QPixmap] = OrderedDict()
        self._data_urls: OrderedDict[tuple[str, int, int], str] = OrderedDict()
        self._pending: set[str] = set()
        self._failed: dict[str, float] = {}
        self._failures = 0
        self._prefer: str | None = None   # 最近下载成功的数据服务器（下载线程写，读写都是一个引用，不用加锁）
        self._pool: ThreadPoolExecutor | None = None
        self._closed = False
        # 下载线程放进来的结果：(地址, 图片字节或 None, 失败原因)
        self._results: queue.SimpleQueue[tuple[str, bytes | None, str]] = queue.SimpleQueue()
        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(BATCH_MS)
        self._drain_timer.timeout.connect(self._drain)
        self._changed_timer = QTimer(self)   # put() 放进来的图片：合并成一次 changed
        self._changed_timer.setSingleShot(True)
        self._changed_timer.setInterval(0)
        self._changed_timer.timeout.connect(self.changed.emit)

    @classmethod
    def online(cls) -> "IconStore":
        return cls(HttpFetcher())

    # ---- 界面线程 ----

    def has(self, url: str) -> bool:
        return url in self._raw

    def put(self, url: str, data: bytes) -> bool:
        """放进一张图片（测试、自检用）。不是能认出来的图片时返回 False。"""
        if not self._keep(url, data):
            return False
        self._changed_timer.start()
        return True

    def _keep(self, url: str, data: bytes) -> bool:
        image = QImage()
        if not url or not image.loadFromData(data):
            return False
        self._raw[url] = bytes(data)
        self._raw.move_to_end(url)
        self._failed.pop(url, None)
        while len(self._raw) > MAX_IMAGES:
            old, _ = self._raw.popitem(last=False)
            self._forget_rendered(old)
        return True

    def request(self, url: str) -> None:
        """还没有这张图时在后台下载（正在下载、刚失败过的不重复下载）。"""
        if not url or self._closed or self._fetch is None or url in self._raw or url in self._pending:
            return
        failed_at = self._failed.get(url)
        if failed_at is not None and self._clock() - failed_at < RETRY_S:
            return
        if self._pool is None:
            self._pool = ThreadPoolExecutor(self._workers, thread_name_prefix="aram-icon")
        self._pending.add(url)
        self._pool.submit(self._load, url)
        if not self._drain_timer.isActive():
            self._drain_timer.start()

    def prefetch(self, urls) -> None:
        for url in urls:
            self.request(url)

    def pixmap(self, url: str, size: int, *, radius: int = 0) -> QPixmap | None:
        """缩到 size×size（逻辑像素，按屏幕缩放画清楚）的图；还没有时返回 None 并开始下载。"""
        data = self._raw.get(url) if url else None
        if data is None:
            self.request(url)
            return None
        self._raw.move_to_end(url)
        ratio = device_ratio()
        key = (url, size, radius, ratio)
        cached = self._rendered.get(key)
        if cached is not None:
            self._rendered.move_to_end(key)
            return cached
        pixmap = _render(data, size, ratio, radius)
        if pixmap is None:
            return None
        self._rendered[key] = pixmap
        while len(self._rendered) > MAX_RENDERED:
            self._rendered.popitem(last=False)
        return pixmap

    def img_html(self, url: str, size: int) -> str:
        """放在小窗文字里的图标：<img>（图片直接写在地址里，不用文件）。还没有时返回空字符串并开始下载。"""
        ratio = device_ratio()
        key = (url, size, ratio)
        src = self._data_urls.get(key)
        if src is None:
            pixmap = self.pixmap(url, size)
            if pixmap is None:
                return ""
            src = _data_url(pixmap)
            self._data_urls[key] = src
            while len(self._data_urls) > MAX_RENDERED:
                self._data_urls.popitem(last=False)
        else:
            self._data_urls.move_to_end(key)
            self._raw.move_to_end(url)
        return f'<img src="{src}" width="{size}" height="{size}" style="vertical-align: middle">'

    def shutdown(self, *, wait: bool = False) -> None:
        """程序退出：不再下载，正在排队的取消（正在下的几张让它在后台下完；wait=True 时等它们下完，测试用）。"""
        self._closed = True
        self._drain_timer.stop()
        if self._pool is not None:
            self._pool.shutdown(wait=wait, cancel_futures=True)
            self._pool = None

    @property
    def counts(self) -> tuple[int, int, int]:
        """（内存里的图片数，正在下载的，下载失败的）——诊断信息用。"""
        return len(self._raw), len(self._pending), len(self._failed)

    def _forget_rendered(self, url: str) -> None:
        for key in [k for k in self._rendered if k[0] == url]:
            del self._rendered[key]
        for key in [k for k in self._data_urls if k[0] == url]:
            del self._data_urls[key]

    def _drain(self) -> None:
        """界面线程：取出下好的图片；有新图片时发一次 changed。都下完了就不再定时取。"""
        arrived = False
        while True:
            try:
                url, data, reason = self._results.get_nowait()
            except queue.Empty:
                break
            self._pending.discard(url)
            if data and self._keep(url, data):
                arrived = True
            else:
                self._on_missing(url, reason or "not an image")
        if not self._pending:
            self._drain_timer.stop()
        if arrived:
            self.changed.emit()

    def _on_missing(self, url: str, reason: str) -> None:
        self._failed[url] = self._clock()
        self._failures += 1
        if self._failures == 1:   # 网络不通时每张图都会失败，只记第一次
            logger.info(tr("图标下载失败（之后的不再记录）：%s（%s）"), url, reason)

    # ---- 下载线程（不碰 Qt 的任何东西） ----

    def _load(self, url: str) -> None:
        data: bytes | None = None
        reason = ""
        for candidate in candidate_urls(url, self._prefer):
            try:
                data = self._fetch(candidate)
            except Exception as exc:  # noqa: BLE001 — 连不上、404、不是图片：换下一个地址，最后显示占位
                reason = str(exc) or type(exc).__name__
                data = None
                continue
            self._prefer = origin_of(candidate) or self._prefer
            break
        self._results.put((url, data, reason))


def _render(data: bytes, size: int, ratio: int, radius: int) -> QPixmap | None:
    image = QImage()
    if not image.loadFromData(data):
        return None
    px = size * ratio
    scaled = image.scaled(px, px, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if radius:
        rounded = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        rounded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, px, px), radius * ratio, radius * ratio)
        painter.setClipPath(path)
        painter.drawImage(0, 0, scaled)
        painter.end()
        scaled = rounded
    pixmap = QPixmap.fromImage(scaled)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def _data_url(pixmap: QPixmap) -> str:
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.toImage().save(buffer, "PNG")
    buffer.close()
    return "data:image/png;base64," + base64.b64encode(bytes(raw)).decode("ascii")


def placeholder(text: str, size: int, *, radius: int = 4) -> QPixmap:
    """头像还没下载好时的占位：深色圆角方块，中间写名字的第一个字。"""
    ratio = device_ratio()
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2a3142"))
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
    if text:
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(max(8, round(size * 0.5)))
        painter.setFont(font)
        painter.setPen(QColor("#9aa3b5"))
        painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, text[:1])
    painter.end()
    return pixmap
