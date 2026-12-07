"""查询工具的硬盘缓存：只有传了 --cache 目录（或设置了环境变量 ARAMKIT_CACHE）才用。

主程序的规矩是数据只放内存、不写硬盘，这里不变：缓存只给开发用的查询工具，而且要自己打开。
查询工具每次运行都是一个新进程，内存里的数据跟着进程没了；查得多时（比如一个线程里连着查十几次），
可以让它把下载过的文件存在一个目录里，下次直接读。

ARAMKit 的数据路径里带内容哈希（data/16.23-20261207-757e6e9c9782/...），同一路径的内容不会变，
所以缓存一直有效；只有 data/versions.json 会变，存了超过 VERSIONS_TTL_S 才重新下载，
下载失败时继续用旧的。--offline 时只读缓存，一个请求也不发。

两个数据地址（data.aramkit.cn / data.aramkit.com）内容完全一样，所以缓存只按路径存，不分地址。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path, PurePosixPath
from typing import Callable

import httpx

VOLATILE_PATHS = frozenset({"data/versions.json"})
VERSIONS_TTL_S = 60 * 60


class DiskCacheTransport(httpx.BaseTransport):
    """先查缓存目录，没有再用 inner（一个普通的 httpx.Client，照常走系统代理）下载，下载到的数据存进目录。"""

    def __init__(
        self,
        root: str | os.PathLike[str],
        *,
        inner: httpx.Client | None = None,
        offline: bool = False,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.root = Path(root)
        self.offline = offline
        self._inner = inner
        self._clock = clock
        self.hits = 0        # 从缓存读了几个文件
        self.downloads = 0   # 下载了几个文件
        self.misses: list[str] = []   # 离线模式下缓存里没有的文件

    def _inner_client(self) -> httpx.Client:
        if self._inner is None:
            self._inner = httpx.Client(follow_redirects=True)
        return self._inner

    def path_for(self, url_path: str) -> Path:
        rel = PurePosixPath(url_path.lstrip("/"))
        if not rel.parts or any(part in ("..", "") for part in rel.parts) or rel.is_absolute():
            raise ValueError(f"不能缓存这个路径：{url_path}")
        return self.root.joinpath(*rel.parts)

    def _fresh(self, key: str, file: Path) -> bool:
        if key not in VOLATILE_PATHS:
            return True
        return self._clock() - file.stat().st_mtime < VERSIONS_TTL_S

    @staticmethod
    def _response(request: httpx.Request, body: bytes, status: int = 200) -> httpx.Response:
        return httpx.Response(status, content=body, headers={"content-type": "application/json"}, request=request)

    def _store(self, file: Path, body: bytes) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        temp = file.with_name(f"{file.name}.{os.getpid()}.tmp")
        temp.write_bytes(body)
        os.replace(temp, file)   # 先写临时文件再改名：别的进程不会读到写了一半的文件

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        key = request.url.path.lstrip("/")
        file = self.path_for(key)
        cached = file.is_file()
        if cached and (self.offline or self._fresh(key, file)):
            self.hits += 1
            return self._response(request, file.read_bytes())
        if self.offline:
            self.misses.append(key)
            raise httpx.ConnectError(f"离线模式，缓存里没有 {key}", request=request)
        try:
            response = self._inner_client().send(request)
        except httpx.HTTPError:
            if cached:   # 只可能是过期的 versions.json：网络不行就先用旧的
                self.hits += 1
                return self._response(request, file.read_bytes())
            raise
        body = response.content
        if response.status_code != 200:
            if cached:
                self.hits += 1
                return self._response(request, file.read_bytes())
            return self._response(request, body, response.status_code)
        try:
            json.loads(body)
        except ValueError:
            # 被网络拦截时可能返回一个网页：不存，原样交给上层去报错
            return self._response(request, body)
        self.downloads += 1
        self._store(file, body)
        return self._response(request, body)

    def close(self) -> None:
        if self._inner is not None:
            self._inner.close()
