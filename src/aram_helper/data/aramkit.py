"""ARAMKit 公开数据的读取与缓存。

数据都是 ARAMKit 数据服务器上的静态 JSON：

    data/versions.json                                   -> 最新版本和数据目录
    {dataPath}/stats/{all|high}/champion-rankings.json  -> 英雄 tier
    {dataPath}/stats/{all|high}/champion-details/{id}.json -> 该英雄的海克斯、召唤师技能、加点、出装数据
    {dataPath}/stats/{all|high}/augment-rankings.json   -> 全英雄通用海克斯数据（全阶段和分阶段）
    {dataPath}/stats/{all|high}/augment-details/{id}.json -> 某个海克斯和各装备、各海克斯一起时的胜率（算联动用，
                                                           有的海克斯没有这个文件）
    {resourcePath}/{locale}/resources/champions.json    -> 英雄名称、大乱斗平衡调整
    {resourcePath}/{locale}/resources/augments.json     -> 海克斯名称和品质
    {resourcePath}/{locale}/resources/items.json        -> 装备名称
    {resourcePath}/{locale}/resources/summoner-spells.json -> 召唤师技能名称
                                                           （有 zh-CN / zh-TW / en-US / ja-JP / ko-KR / pt-BR，
                                                            各语言的海克斯 id 相同）

数据服务器有两个，内容和路径完全一样：中文站 aramkit.cn 用 data.aramkit.cn，英文站 aramkit.com 用
data.aramkit.com（2026-12-04 从两个网站的页面配置里查到，两边的 versions.json 和数据文件逐字节相同）。
有的网络只能打开其中一个，所以：

- 第一次取数据时两个地址同时请求，谁先成功就用谁（顺便选出更快的那个）；
- 之后先用选中的地址，它出错就马上换另一个；
- 出错的地址先歇一会儿（ORIGIN_RETRY_S 秒）再用，免得每次都等它超时；
- 两个都出错时直接报错（写明每个地址错在哪），歇够了再自动重试，程序其余部分照常运行。

dataPath / resourcePath 里带内容哈希，同一路径的内容不会变，所以程序运行期间
下载过一次就留在内存里（没有的文件也记住，不再反复请求）；只有 versions.json 每小时检查一次。
从同一个文件整理出来的东西（比如全部英雄的名称表）也只整理一次，返回的字典和列表是大家共用的，不要改动。
不同的文件可以同时下载：后台在下载海克斯联动数据时，悬浮层要用的、已经在内存里的数据不用等它。
不往硬盘写任何文件：程序关掉，数据就没了，下次启动重新下载。

长时间开着也不会越占越多内存：
- 每个英雄、每个海克斯各一份的详情文件（英雄详情约 400 KB、海克斯详情约 200 KB，解析后在内存里要大好几倍），
  玩得越久见过的越多，所以每类只留最近用过的几份（CACHE_LIMITS），再用到时重新下载；
- ARAMKit 发布新数据后，旧版本的文件以后用不到了，换版本时从内存里清掉。
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Callable, Iterable, TypeVar
from urllib.parse import urlsplit

import httpx

from aram_helper import __version__
from aram_helper.i18n import tr

from aram_helper.data.models import (
    MIN_AUGMENT_SAMPLE,
    AbilityChange,
    AugmentInfo,
    AugmentRating,
    AugmentStat,
    BalanceModifier,
    CardSynergy,
    ChampionAugments,
    ChampionBalance,
    ChampionBuild,
    ChampionInfo,
    ChampionTier,
    CoreBuild,
    DataStatus,
    DataVersion,
    ItemInfo,
    OptionStat,
)
from aram_helper.data.synergy import card_synergy

logger = logging.getLogger(__name__)

# 数据服务器 -> 对应网站（请求时带上网站地址作为来源，和在浏览器里打开网站时一样）
DATA_ORIGINS = {
    "https://data.aramkit.cn": "https://aramkit.cn/",
    "https://data.aramkit.com": "https://aramkit.com/",
}
DATASETS = ("all", "high")
STAGES = (1, 2, 3, 4)
VERSIONS_TTL_S = 60 * 60
# 连不上时最多等多久；连上以后两次收到数据之间最多等多久（英雄详情有 400 KB 左右）
CONNECT_TIMEOUT_S = 5.0
READ_TIMEOUT_S = 15.0
# 一个地址出错后，隔这么久再用它
ORIGIN_RETRY_S = 30.0
# ARAMKit 提供名称的语言
NAME_LOCALES = ("zh-CN", "zh-TW", "en-US", "ja-JP", "ko-KR", "pt-BR")
USER_AGENT = f"AramHextechHelper/{__version__} (+read-only stats viewer)"
# 这几类文件每个英雄 / 每个海克斯各一份，各自只在内存里留最近用过的这么多份。
# 一次海克斯选择最多用到 4 张卡 + 之前选过的 3 张的详情，刷新几次也够用
CACHE_LIMITS = {"/champion-details/": 4, "/augment-details/": 32}

T = TypeVar("T")


class AramKitError(RuntimeError):
    pass


class AramKitMissing(AramKitError):
    """数据地址都正常，只是 ARAMKit 没有这个文件（HTTP 404），比如某个海克斯没有联动数据。"""


# 内存里记下“这个文件没有”
_MISSING = object()


class _OriginFailed(Exception):
    """一个数据地址这次没取到数据。missing=True 表示地址正常、只是没有这个文件（HTTP 404）。"""

    def __init__(self, reason: str, *, missing: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.missing = missing


@dataclass
class _OriginState:
    """一个数据地址的使用记录：用来挑地址，也写进诊断信息。"""

    origin: str
    ok: int = 0
    failed: int = 0
    last_ok_at: float | None = None
    latency_ms: int | None = None
    last_error: str = ""
    last_error_at: float | None = None
    down_until: float = float("-inf")   # 出错后在这之前先不用它

    @property
    def host(self) -> str:
        return host_of(self.origin)


def host_of(origin: str) -> str:
    return urlsplit(origin).hostname or origin


def _reason(exc: httpx.HTTPError) -> str:
    """把网络错误说成人话（后面附上原始信息，方便排查）。"""
    detail = str(exc).strip()
    if len(detail) > 120:
        detail = detail[:120] + "…"
    if isinstance(exc, httpx.ConnectTimeout):
        text = tr("连接超时")
    elif isinstance(exc, httpx.TimeoutException):
        text = tr("等待数据超时")
    elif isinstance(exc, httpx.ConnectError):
        text = tr("连不上")
    else:
        text = tr("网络出错")
    return tr("{reason}（{detail}）", reason=text, detail=detail) if detail else text


def name_locale_for(riot_locale: str | None) -> str | None:
    """把客户端的语言（例如 en_US、zh_TW）换成 ARAMKit 有名称数据的语言，没有就返回 None。"""
    if not riot_locale:
        return None
    lang, _, region = riot_locale.replace("-", "_").partition("_")
    lang, region = lang.lower(), region.upper()
    if lang == "zh":
        return "zh-TW" if region in ("TW", "HK", "MO") else "zh-CN"
    if lang == "en":
        return "en-US"
    exact = f"{lang}-{region}"
    if exact in NAME_LOCALES:
        return exact
    return next((loc for loc in NAME_LOCALES if loc.startswith(lang + "-")), None)


def normalize_dataset(dataset: str | None) -> str:
    return dataset if dataset in DATASETS else "all"


class AramKitClient:
    def __init__(
        self,
        *,
        http: httpx.Client | None = None,
        locale: str = "zh-CN",
        clock: Callable[[], float] = time.time,
        origins: Iterable[str] = tuple(DATA_ORIGINS),
        prefer: str | None = None,
    ) -> None:
        """prefer：先用这个数据地址、它出错再换别的，第一次取数据时不再同时请求所有地址
        （命令行查询工具用：进程很快就退出，不用等慢的那个地址跑完）。"""
        self._http = http or httpx.Client(
            timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            headers={"accept": "application/json", "user-agent": USER_AGENT},
            follow_redirects=True,
        )
        self._locale = locale
        self._clock = clock
        self._lock = threading.RLock()
        self._memory: dict[str, Any] = {}
        self._loading: dict[str, threading.Lock] = {}   # 正在下载的文件各一把锁：同一个文件只下载一次
        self._recent: dict[str, OrderedDict[str, None]] = {}   # 有数量上限的几类文件，最近用过的排在后面
        self._derived: dict[tuple[str, ...], Any] = {}         # 从文件整理出来的结果
        self._version: DataVersion | None = None
        self._version_checked_at = 0.0
        # 数据地址的情况。单独一把锁：取数据时 self._lock 会被占着等网络，界面线程看状态不能跟着等
        self._origins = tuple(o.rstrip("/") for o in origins)
        self._states = {o: _OriginState(o) for o in self._origins}
        self._preferred: str | None = prefer.rstrip("/") if prefer and prefer.rstrip("/") in self._states else None
        self._last_error = ""
        self._state_lock = threading.Lock()

    # ---- 底层取数 -------------------------------------------------------

    def _fetch(self, origin: str, path: str) -> Any:
        """从一个地址取一个文件，记下成败。失败时抛 _OriginFailed。"""
        url = f"{origin}/{path.lstrip('/')}"
        headers = {"referer": DATA_ORIGINS.get(origin, origin + "/")}
        started = time.monotonic()
        try:
            try:
                response = self._http.get(url, headers=headers)
            except httpx.HTTPError as exc:
                raise _OriginFailed(_reason(exc)) from exc
            if response.status_code == 404:
                raise _OriginFailed(tr("HTTP 404（没有这个文件）"), missing=True)
            if response.status_code != 200:
                raise _OriginFailed(f"HTTP {response.status_code}")
            try:
                data = response.json()
            except ValueError as exc:
                raise _OriginFailed(tr("返回的不是数据（可能被网络拦截了）")) from exc
        except _OriginFailed as exc:
            if not exc.missing:
                self._mark_failed(origin, exc.reason)
            raise
        self._mark_ok(origin, round((time.monotonic() - started) * 1000))
        return data

    def _mark_ok(self, origin: str, latency_ms: int) -> None:
        with self._state_lock:
            state = self._states[origin]
            recovered = state.failed and state.down_until != float("-inf")
            state.ok += 1
            state.last_ok_at = self._clock()
            state.latency_ms = latency_ms
            state.down_until = float("-inf")
        if recovered:
            logger.info(tr("数据地址 %s 恢复正常"), state.host)

    def _mark_failed(self, origin: str, reason: str) -> None:
        with self._state_lock:
            state = self._states[origin]
            repeated = reason == state.last_error and state.down_until != float("-inf")
            state.failed += 1
            state.last_error = reason
            state.last_error_at = self._clock()
            state.down_until = self._clock() + ORIGIN_RETRY_S
        if not repeated:  # 同一个错误一直重复时只记一次
            logger.warning(tr("数据地址 %s 出错：%s"), state.host, reason)

    def _use(self, origin: str) -> None:
        with self._state_lock:
            changed = origin != self._preferred
            previous = self._preferred
            self._preferred = origin
            self._last_error = ""
            state = self._states[origin]
        if changed:
            ms = tr("（{ms} ms）", ms=state.latency_ms) if state.latency_ms is not None else ""
            if previous is None:
                logger.info(tr("ARAMKit 数据地址：%s%s"), state.host, ms)
            else:
                logger.info(tr("ARAMKit 数据地址改用 %s%s"), state.host, ms)

    def _candidates(self) -> list[str]:
        """这次按什么顺序试哪些地址：选中的在前，正在歇着的不试。"""
        now = self._clock()
        with self._state_lock:
            usable = [o for o in self._origins if self._states[o].down_until <= now]
            if self._preferred in usable:
                usable.remove(self._preferred)
                usable.insert(0, self._preferred)
            return usable

    def _all_failed(self, path: str, failures: dict[str, _OriginFailed]) -> AramKitError:
        if failures and all(f.missing for f in failures.values()):
            # 地址都好好的，只是没有这个文件（比如某个英雄没有数据）：不算网络问题
            return AramKitMissing(tr("ARAMKit 没有这份数据（HTTP 404）：{path}", path=path))
        with self._state_lock:
            self._preferred = None   # 下次重新一起试，谁先好用谁

            def reason(origin: str) -> str:
                failure = failures.get(origin)
                return failure.reason if failure else (self._states[origin].last_error or tr("出错"))

            detail = tr("；").join(tr("{host}：{reason}", host=self._states[o].host, reason=reason(o))
                                   for o in self._origins)
            if len(self._origins) > 1:
                self._last_error = tr("数据地址都连不上（{detail}）", detail=detail)
            else:
                self._last_error = tr("数据地址连不上（{detail}）", detail=detail)
        # 不写“还剩几秒”：同一个错误的文字保持不变，界面和运行记录才不会每秒刷一遍
        return AramKitError(tr("{error}，每 {seconds} 秒自动重试", error=self._last_error,
                               seconds=f"{ORIGIN_RETRY_S:.0f}"))

    def _race(self, origins: list[str], path: str) -> Any:
        """几个地址同时请求，用最先成功的那个。慢的那个在后台跑完，只记录成败。"""
        failures: dict[str, _OriginFailed] = {}
        pool = ThreadPoolExecutor(max_workers=len(origins), thread_name_prefix="aramkit")
        futures = {pool.submit(self._fetch, origin, path): origin for origin in origins}
        pool.shutdown(wait=False)
        for future in as_completed(futures):
            origin = futures[future]
            try:
                data = future.result()
            except _OriginFailed as exc:
                failures[origin] = exc
                continue
            except Exception as exc:  # 程序退出时连接被关掉之类
                failures[origin] = _OriginFailed(tr("出错（{error}）", error=exc))
                continue
            self._use(origin)
            return data
        raise self._all_failed(path, failures)

    def _get_json(self, path: str) -> Any:
        origins = self._candidates()
        if not origins:
            # 所有地址都刚出过错：不等网络，直接报上次的原因
            raise self._all_failed(path, {})
        if self._preferred is None and len(origins) > 1:
            return self._race(origins, path)
        failures: dict[str, _OriginFailed] = {}
        for origin in origins:
            try:
                data = self._fetch(origin, path)
            except _OriginFailed as exc:
                failures[origin] = exc
                continue
            self._use(origin)
            return data
        raise self._all_failed(path, failures)

    def _cached(self, path: str) -> Any:
        data = self._memory[path]
        if data is _MISSING:
            raise AramKitMissing(tr("ARAMKit 没有这份数据（HTTP 404）：{path}", path=path))
        return data

    def _touch(self, path: str) -> None:
        """记下这个文件刚用过；同一类文件超过上限时，扔掉最久没用的。要在 self._lock 里调用。"""
        for marker, limit in CACHE_LIMITS.items():
            if marker not in path:
                continue
            recent = self._recent.setdefault(marker, OrderedDict())
            recent[path] = None
            recent.move_to_end(path)
            while len(recent) > limit:
                old, _ = recent.popitem(last=False)
                self._memory.pop(old, None)
            return

    def _forget_version(self, old: DataVersion, new: DataVersion) -> None:
        """换了新版本的数据：旧版本的文件和整理结果以后用不到了，从内存里扔掉。要在 self._lock 里调用。"""
        keep = (new.data_path, new.resource_path)
        prefixes = tuple(f"{p}/" for p in (old.data_path, old.resource_path) if p not in keep)
        if not prefixes:
            return
        stale = [path for path in self._memory if path.startswith(prefixes)]
        for path in stale:
            del self._memory[path]
        for recent in self._recent.values():
            for path in [p for p in recent if p.startswith(prefixes)]:
                del recent[path]
        self._derived = {k: v for k, v in self._derived.items()
                         if not any(part.startswith(prefixes) for part in k[1:])}
        if stale:
            logger.info(tr("ARAMKit 数据更新到 %s，旧版本的 %d 个文件已从内存里清掉"), new.version, len(stale))

    def _derive(self, key: tuple[str, ...], build: Callable[[], T]) -> T:
        """key 是（用途, 用到的文件路径…）。这些文件的内容不会变，整理出来的结果也不会变，只整理一次。"""
        with self._lock:
            if key in self._derived:
                return self._derived[key]
        value = build()
        with self._lock:
            return self._derived.setdefault(key, value)

    def _immutable(self, path: str) -> Any:
        """内容哈希路径下的文件：每个只下载一次，之后从内存取。

        只有同一个文件的请求会互相等；下载一个文件时，别的文件照常下载、内存里的照常取。
        """
        with self._lock:
            if path in self._memory:
                self._touch(path)
                return self._cached(path)
            file_lock = self._loading.setdefault(path, threading.Lock())
        with file_lock:
            with self._lock:
                if path in self._memory:   # 等锁的时候别的线程已经下载好了
                    self._touch(path)
                    return self._cached(path)
            try:
                data = self._get_json(path)
            except AramKitMissing:
                data = _MISSING
            with self._lock:
                self._memory[path] = data
                self._loading.pop(path, None)
                self._touch(path)
                return self._cached(path)

    def _preload(self, paths: Iterable[str]) -> None:
        """几个文件同时下载（出错的先不管，真正用到时再报）。"""
        with self._lock:
            todo = list(dict.fromkeys(p for p in paths if p not in self._memory))
        if len(todo) < 2:
            return

        def load(path: str) -> None:
            try:
                self._immutable(path)
            except Exception:
                pass

        # daemon 线程：程序退出时不用等它们下载完
        threads = [threading.Thread(target=load, args=(p,), name="aramkit-load", daemon=True) for p in todo]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    # ---- 状态和诊断（只看内存，不发请求，哪个线程都能调用） --------------

    @property
    def data_origin(self) -> str:
        """正在用的数据地址；还没选出来时用第一个。"""
        return self._preferred or self._origins[0]

    def status(self) -> DataStatus:
        with self._state_lock:
            source = host_of(self._preferred) if self._preferred else ""
            error = self._last_error
        version = self._version
        return DataStatus(version.version if version else "", source, error)

    def endpoint_report(self) -> str:
        """每个数据地址的成败记录，写进诊断信息。"""

        def at(t: float | None) -> str:
            return time.strftime("%H:%M:%S", time.localtime(t)) if t is not None else "-"

        lines = [tr("数据地址：")]
        with self._state_lock:
            for origin in self._origins:
                s = self._states[origin]
                parts = [tr("成功 {ok} 次，失败 {failed} 次", ok=s.ok, failed=s.failed)]
                if s.last_ok_at is not None:
                    parts.append(tr("最近成功 {time}（{ms} ms）", time=at(s.last_ok_at), ms=s.latency_ms))
                if s.last_error:
                    parts.append(tr("最近失败 {time}：{error}", time=at(s.last_error_at), error=s.last_error))
                if s.ok == 0 and s.failed == 0:
                    parts = [tr("还没用过")]
                mark = tr("  ← 正在用") if origin == self._preferred else ""
                lines.append("  " + tr("{host}：{reason}", host=s.host, reason=tr("；").join(parts)) + mark)
            if self._last_error:
                lines.append("  " + tr("最近一次加载失败：{error}", error=self._last_error))
        return "\n".join(lines)

    # ---- 版本 -----------------------------------------------------------

    def version(self, *, force: bool = False) -> DataVersion:
        with self._lock:
            now = self._clock()
            if not force and self._version and now - self._version_checked_at < VERSIONS_TTL_S:
                return self._version
            try:
                payload = self._get_json("data/versions.json")
            except AramKitError:
                # 已经在用的数据还在内存里，检查新版本失败就继续用它
                if self._version is None:
                    raise
                logger.warning(tr("检查 ARAMKit 新版本失败，继续使用 %s"), self._version.version)
                self._version_checked_at = now
                return self._version
            old, self._version = self._version, _parse_version(payload)
            self._version_checked_at = now
            if old is not None and old != self._version:
                self._forget_version(old, self._version)
            return self._version

    # ---- 名称资源 -------------------------------------------------------

    def _resource_path(self, name: str, locale: str | None = None) -> str:
        v = self.version()
        return f"{v.resource_path}/{locale or self._locale}/resources/{name}.json"

    def _resource(self, name: str) -> dict[str, Any]:
        return self._immutable(self._resource_path(name))

    def champions(self) -> dict[int, ChampionInfo]:
        """全部英雄（id -> 名称等）。共用的字典，不要改动。"""
        path = self._resource_path("champions")

        def build() -> dict[int, ChampionInfo]:
            raw = self._immutable(path)
            return {
                int(key): ChampionInfo(
                    id=int(key),
                    name=row.get("name", key),
                    title=row.get("title", ""),
                    slug=row.get("slug", ""),
                    riot_id=row.get("riotId", ""),
                    icon=_asset(row.get("icon"), self.data_origin),
                    locale=self._locale,
                )
                for key, row in raw.items()
            }

        return self._derive(("champions", path), build)

    def augments(self) -> dict[int, AugmentInfo]:
        """全部海克斯（id -> 名称、品质等）。共用的字典，不要改动。"""
        path = self._resource_path("augments")

        def build() -> dict[int, AugmentInfo]:
            raw = self._immutable(path)
            return {
                int(key): AugmentInfo(
                    id=int(key),
                    name=row.get("name", key),
                    rarity=row.get("rarity", "silver"),
                    slug=row.get("slug", ""),
                    icon=_asset(row.get("icon"), self.data_origin),
                )
                for key, row in raw.items()
            }

        return self._derive(("augments", path), build)

    def champion_balance(self, champion_id: int) -> ChampionBalance:
        """英雄在大乱斗里的平衡调整（整体数值和技能改动），没有调整时返回空的。"""
        row = self._resource("champions").get(str(int(champion_id))) or {}
        balance = row.get("balance") or {}
        modifiers = []
        for m in balance.get("modifiers") or []:
            try:
                modifiers.append(BalanceModifier(str(m["key"]), str(m.get("unit", "percent")), float(m["value"])))
            except (KeyError, TypeError, ValueError):
                continue
        changes = []
        for c in balance.get("abilityChanges") or []:
            if not isinstance(c, dict):
                continue
            lines = tuple(str(line) for line in c.get("lines") or [] if line)
            changes.append(AbilityChange(str(c.get("key") or ""), str(c.get("ability") or ""), lines))
        return ChampionBalance(tuple(modifiers), tuple(changes))

    def _names(self, name: str, locale: str | None = None) -> dict[int, str]:
        """某个资源文件里 id -> 名称。共用的字典，不要改动。"""
        path = self._resource_path(name, locale)

        def build() -> dict[int, str]:
            raw = self._immutable(path)
            return {int(key): row.get("name", key) for key, row in raw.items() if isinstance(row, dict)}

        return self._derive(("names", path), build)

    def item_names(self) -> dict[int, str]:
        return self._names("items")

    def _icons(self, name: str) -> dict[int, str]:
        """某个资源文件里 id -> 图标地址（装备、召唤师技能的小图，和数据在同一个服务器上）。共用的字典，不要改动。

        图标文件名里带内容哈希（例如 assets/item/3031-1dd45a28b705.webp），同一个地址的图片不会变。
        """
        path = self._resource_path(name)

        def build() -> dict[int, str]:
            raw = self._immutable(path)
            origin = self.data_origin
            return {
                int(key): _asset(row["icon"], origin)
                for key, row in raw.items()
                if isinstance(row, dict) and isinstance(row.get("icon"), str) and row["icon"]
            }

        return self._derive(("icons", path), build)

    def item_icons(self) -> dict[int, str]:
        """装备 id -> 图标地址（64×64 的 webp，约 2 KB）。"""
        return self._icons("items")

    def summoner_spell_icons(self) -> dict[int, str]:
        """召唤师技能 id -> 图标地址。"""
        return self._icons("summoner-spells")

    def items(self) -> dict[int, ItemInfo]:
        """全部装备（id -> 名称、是不是鞋子）。共用的字典，不要改动。"""
        path = self._resource_path("items")

        def build() -> dict[int, ItemInfo]:
            raw = self._immutable(path)
            return {
                int(key): ItemInfo(int(key), str(row.get("name", key)), "Boots" in (row.get("categories") or ()))
                for key, row in raw.items()
                if isinstance(row, dict)
            }

        return self._derive(("items", path), build)

    def summoner_spell_names(self) -> dict[int, str]:
        return self._names("summoner-spells")

    def augment_names(self, locale: str) -> dict[int, str]:
        """某种语言的海克斯名称（id -> 名称），用来匹配非中文游戏里的卡片标题。共用的字典，不要改动。"""
        if locale != self._locale and locale not in NAME_LOCALES:
            raise AramKitError(tr("ARAMKit 没有 {locale} 的名称数据", locale=locale))
        return self._names("augments", locale)

    # ---- 统计 -----------------------------------------------------------

    def _stats_path(self, dataset: str, name: str) -> str:
        v = self.version()
        return f"{v.data_path}/stats/{normalize_dataset(dataset)}/{name}"

    def _stats(self, dataset: str, name: str) -> Any:
        return self._immutable(self._stats_path(dataset, name))

    def champion_tiers(self, dataset: str = "all") -> list[ChampionTier]:
        """全部英雄的 tier，按排名从高到低。共用的列表，不要改动。"""
        path = self._stats_path(dataset, "champion-rankings.json")

        def build() -> list[ChampionTier]:
            champions = self.champions()
            rows = self._immutable(path).get("rows", [])
            result = []
            for row in rows:
                info = champions.get(int(row["id"]))
                if info is None:
                    continue
                result.append(
                    ChampionTier(
                        champion=info,
                        tier=row.get("tier", ""),
                        rank=int(row.get("rank", 9999)),
                        win_rate=row.get("winRate"),
                        pick_rate=row.get("pickRate"),
                        sample_count=row.get("sampleCount"),
                    )
                )
            result.sort(key=lambda t: t.rank)
            return result

        return self._derive(("tiers", path, self._resource_path("champions")), build)

    def champion_tier_map(self, dataset: str = "all") -> dict[int, ChampionTier]:
        """英雄 id -> tier。共用的字典，不要改动。"""
        path = self._stats_path(dataset, "champion-rankings.json")
        return self._derive(("tier_map", path, self._resource_path("champions")),
                            lambda: {t.champion.id: t for t in self.champion_tiers(dataset)})

    def champion_augments(
        self, champion_id: int, dataset: str = "all", stage: int | None = None
    ) -> ChampionAugments:
        """某英雄拿每个海克斯的数据。stage 为 1~4 时取对应那一轮选择的数据。"""
        detail = self._stats(dataset, f"champion-details/{int(champion_id)}.json")
        augments = detail.get("augments") or {}
        if stage in STAGES:
            rows = (augments.get("stages") or {}).get(str(stage)) or []
        else:
            stage = None
            rows = augments.get("all") or []
        champion = detail.get("champion") or {}
        stats = {}
        for row in rows:
            stat = AugmentStat(
                augment_id=int(row["id"]),
                tier=row.get("tier", ""),
                rank=int(row.get("rank", 9999)),
                win_rate=row.get("winRate"),
                pick_rate=row.get("pickRate"),
                sample_count=row.get("sampleCount"),
                global_tier=row.get("augmentTier", ""),
                global_win_rate=row.get("augmentWinRate"),
                available_stages=tuple(row.get("availableStages") or ()),
            )
            stats[stat.augment_id] = stat
        return ChampionAugments(
            champion_id=int(champion_id),
            dataset=normalize_dataset(dataset),
            stage=stage,
            champion_tier=champion.get("tier", ""),
            champion_win_rate=(champion.get("stats") or {}).get("winRate"),
            stats=stats,
        )

    def champion_build(self, champion_id: int, dataset: str = "all") -> ChampionBuild:
        """某英雄的召唤师技能、技能加点和全部核心出装（都按 ARAMKit 的排名，第一个最好）。"""
        detail = self._stats(dataset, f"champion-details/{int(champion_id)}.json")
        champion_win_rate = ((detail.get("champion") or {}).get("stats") or {}).get("winRate")
        spell_names = self.summoner_spell_names()
        item_names = self.item_names()
        # 图标只是锦上添花：名称文件里没有图标地址（或者整理出错）时照常显示文字
        try:
            spell_icons = self.summoner_spell_icons()
            item_icons = self.item_icons()
        except (AramKitError, TypeError, ValueError):
            spell_icons, item_icons = {}, {}

        def ids_of(rows: Any) -> tuple[int, ...]:
            return tuple(int(r["id"]) for r in rows or [] if isinstance(r, dict) and "id" in r)

        def option(row: dict[str, Any], ids: tuple[int, ...], names: dict[int, str],
                   icons: dict[int, str]) -> OptionStat:
            return OptionStat(
                names=tuple(names.get(i, str(i)) for i in ids),
                win_rate=row.get("winRate"),
                pick_rate=row.get("pickRate"),
                sample_count=row.get("sampleCount"),
                ids=ids,
                icons=tuple(icons.get(i, "") for i in ids),
            )

        summoners = tuple(
            option(row, ids_of(row.get("spells")), spell_names, spell_icons)
            for row in _ranked(detail.get("summoners"))
        )
        skills = tuple(
            OptionStat(
                names=tuple(k.strip() for k in str(row.get("order") or "").split(">") if k.strip()),
                win_rate=row.get("winRate"),
                pick_rate=row.get("pickRate"),
                sample_count=row.get("sampleCount"),
            )
            for row in _ranked(detail.get("skills"))
            if row.get("order")
        )

        def core_build(archetype: dict[str, Any], profile: dict[str, Any]) -> CoreBuild:
            routes = _ranked(profile.get("routes"))
            route = routes[0] if routes else {}
            starters = _ranked(route.get("starters"))
            boots = _ranked(route.get("boots"))
            later = _ranked(route.get("laterItems"))
            return CoreBuild(
                archetype=str(archetype.get("key") or ""),
                items=option(profile, ids_of(profile.get("itemSet")), item_names, item_icons),
                starters=(option(starters[0], ids_of(starters[0].get("items")), item_names, item_icons)
                          if starters else None),
                boots=option(boots[0], ids_of([boots[0].get("item")]), item_names, item_icons) if boots else None,
                later=tuple(option(row, ids_of([row.get("item")]), item_names, item_icons) for row in later),
                rank=int(profile.get("rank") or 0),
                archetype_win_rate=archetype.get("winRate"),
                archetype_pick_rate=archetype.get("pickRate"),
            )

        # 和 ARAMKit 网站的“核心出装”一样：每个流派最多 5 套，流派按它的排名
        cores = tuple(
            core_build(archetype, profile)
            for archetype in _ranked(((detail.get("builds") or {}).get("filtered") or {}).get("archetypes"))
            for profile in _ranked(archetype.get("profiles"))
            if ids_of(profile.get("itemSet"))
        )
        return ChampionBuild(int(champion_id), champion_win_rate, summoners, skills, cores)

    def augment_detail(self, augment_id: int, dataset: str = "all") -> dict[str, Any] | None:
        """某个海克斯的详情（和各装备、各海克斯一起时的胜率）。ARAMKit 没有这个海克斯的详情时返回 None。"""
        try:
            detail = self._stats(dataset, f"augment-details/{int(augment_id)}.json")
        except AramKitMissing:
            return None
        return detail if isinstance(detail, dict) else None

    def synergies(
        self,
        champion_id: int,
        augment_ids: Iterable[int],
        *,
        owned_items: Iterable[int] = (),
        chosen: Iterable[int] = (),
        stage: int | None = None,
        dataset: str = "all",
    ) -> list[CardSynergy]:
        """海克斯选择界面上每张卡的联动，顺序与传入顺序一致（算法见 data/synergy.py）。

        owned_items：身上现在的装备 id；chosen：这局已经选了的海克斯 id；stage：这是第几次选择。
        """
        ids = [int(a) for a in augment_ids]
        picked = [int(a) for a in chosen]
        v = self.version()
        base = f"{v.data_path}/stats/{normalize_dataset(dataset)}"
        self._preload([f"{base}/augment-details/{a}.json" for a in dict.fromkeys(ids + picked)]
                      + [f"{base}/champion-details/{int(champion_id)}.json"])
        items, augments = self.items(), self.augments()
        global_rates = self.global_augment_stats(dataset)
        try:
            champion_detail = self._stats(dataset, f"champion-details/{int(champion_id)}.json")
            per_champion = self.champion_augments(champion_id, dataset)
            champion_rates = {a: s.win_rate for a, s in per_champion.stats.items() if not s.low_sample}
            champion_win_rate = per_champion.champion_win_rate
        except AramKitMissing:
            champion_detail, champion_rates, champion_win_rate = None, {}, None
        chosen_details = {a: self.augment_detail(a, dataset) for a in picked}
        owned = tuple(owned_items)
        return [
            card_synergy(
                augment_id,
                detail=self.augment_detail(augment_id, dataset),
                chosen_details=chosen_details,
                global_rates=global_rates,
                items=items,
                augments=augments,
                champion_detail=champion_detail,
                champion_rates=champion_rates,
                champion_win_rate=champion_win_rate,
                owned_items=owned,
                chosen=picked,
                stage=stage,
            )
            for augment_id in ids
        ]

    def global_augment_stats(self, dataset: str = "all", stage: int | None = None) -> dict[int, dict[str, Any]]:
        """全英雄通用的海克斯数据；stage 为 1~4 时取那一阶段的。"""
        payload = self._stats(dataset, "augment-rankings.json")
        rows = (payload.get("stages") or {}).get(str(stage)) if stage in STAGES else payload.get("all")
        return {int(row["id"]): row for row in rows or []}

    def rate_augments(
        self,
        champion_id: int,
        augment_ids: Iterable[int],
        dataset: str = "all",
        stage: int | None = None,
    ) -> list[AugmentRating]:
        """给海克斯选择界面上的几张卡打分，顺序与传入顺序一致。"""
        catalog = self.augments()
        per_champion = self.champion_augments(champion_id, dataset, stage)
        global_stats: dict[int, dict[str, Any]] | None = None
        ratings = []
        for augment_id in augment_ids:
            info = catalog.get(int(augment_id)) or AugmentInfo(
                id=int(augment_id), name=str(augment_id), rarity="", slug="", icon=""
            )
            stat = per_champion.stats.get(info.id)
            if stat is not None:
                ratings.append(
                    AugmentRating(
                        augment=info,
                        source="champion",
                        tier=stat.tier,
                        rank=stat.rank,
                        win_rate=stat.win_rate,
                        pick_rate=stat.pick_rate,
                        sample_count=stat.sample_count,
                        champion_win_rate=per_champion.champion_win_rate,
                        low_sample=stat.low_sample,
                    )
                )
                continue
            if global_stats is None:
                global_stats = self.global_augment_stats(dataset, per_champion.stage)
            row = global_stats.get(info.id)
            if row is not None:
                ratings.append(
                    AugmentRating(
                        augment=info,
                        source="global",
                        tier=row.get("tier", ""),
                        rank=row.get("rank"),
                        win_rate=row.get("winRate"),
                        pick_rate=row.get("pickRate"),
                        sample_count=row.get("sampleCount"),
                        low_sample=(row.get("sampleCount") or 0) < MIN_AUGMENT_SAMPLE,
                    )
                )
            else:
                ratings.append(
                    AugmentRating(
                        augment=info, source="none", tier="", rank=None,
                        win_rate=None, pick_rate=None, sample_count=None,
                    )
                )
        return ratings

    # ---- 任意文件（给开发用的查询工具 aram_helper.kit 用，主程序不用） --------

    @property
    def locale(self) -> str:
        return self._locale

    def resource_path(self, name: str, locale: str | None = None) -> str:
        """名称资源文件的完整路径，例如 resource_path("augments", "en-US")。name 不带 .json。"""
        return self._resource_path(name, locale)

    def stats_path(self, name: str, dataset: str = "all") -> str:
        """统计文件的完整路径，例如 stats_path("champion-details/157.json", "high")。"""
        return self._stats_path(dataset, name)

    def file(self, path: str) -> Any:
        """取数据服务器上任意一个文件（相对路径，例如 data/versions.json）。

        data/versions.json 每次都重新取；别的路径带内容哈希，和其他文件一样只下载一次、之后从内存取。
        ARAMKit 没有这个文件时抛 AramKitMissing。返回的是共用的数据，不要改动。
        """
        path = path.strip().lstrip("/")
        if path == "data/versions.json":
            return self._get_json(path)
        return self._immutable(path)

    def close(self) -> None:
        self._http.close()


def _ranked(rows: Any) -> list[dict[str, Any]]:
    """按 ARAMKit 给的 rank 从好到差排好（没有 rank 的放最后）。"""
    if not isinstance(rows, list):
        return []
    rows = [r for r in rows if isinstance(r, dict)]
    return sorted(rows, key=lambda r: r.get("rank") if isinstance(r.get("rank"), (int, float)) else 1e9)


def _parse_version(payload: Any) -> DataVersion:
    versions = payload.get("versions") if isinstance(payload, dict) else None
    if not versions:
        raise AramKitError(tr("versions.json 格式不对"))
    latest = next((v for v in versions if v.get("version") == payload.get("latest")), versions[0])
    if not latest.get("dataPath") or not latest.get("resourcePath"):
        raise AramKitError(tr("versions.json 缺少数据路径"))
    return DataVersion(
        version=str(latest["version"]),
        data_path=latest["dataPath"],
        resource_path=latest["resourcePath"],
        data_date=str(latest.get("dataDate", "")),
    )


def _asset(path: str | None, origin: str) -> str:
    if not path:
        return ""
    if path.startswith(("http://", "https://")):
        return path
    return f"{origin}/{path.lstrip('/')}"
