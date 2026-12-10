"""在线更新：只在用户点“检查更新”时联网，程序自己从不自动检查。

1. 检查：问 GitHub 这个仓库最新发布的版本（api.github.com；它用不了时看 github.com/…/releases/latest
   跳到哪个版本，这种情况没有发布说明）。
2. 下载：把新版本的 zip 下载到程序文件夹里的 _update 文件夹，边下载边算 SHA256，和 GitHub 给的校验值对比：
   GitHub 在发布时自己算的 digest（API 里有），以及发布流程附带的 <zip>.sha256 文件。两个都有时必须一样；
   一个都没有、或者对不上，就不安装。
3. 解压到 _update\\new（压缩包里的路径先检查一遍，不能跑到外面去），让新版本的 exe 先跑一遍自检
   （--self-test），确认它在这台电脑上能打开；现在这一版 exe 有数字签名时，还要求新 exe 也签名有效、签名者相同。
4. 交给 assets/update.ps1：程序退出后，脚本把旧文件挪到 _update\\old、新文件挪进来（同一个磁盘里改名，很快），
   出错就全部挪回去；成功后打开新版本，最后删掉 _update。脚本先复制到临时文件夹再运行（和卸载一样），
   因为程序还开着时，程序文件夹里的文件挪不动。

全程不需要管理员权限，只动程序文件夹里本程序自己的文件；用户放在程序文件夹里的别的文件不动。
快捷方式、固定到任务栏的图标都指向原来的位置，更新后不用重建。
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable
from urllib.parse import unquote

import httpx

from aram_helper import __version__, i18n
from aram_helper.data.aramkit import _reason
from aram_helper.i18n import tr
from aram_helper.uninstall import EXE_NAME, _allow_foreground, powershell_exe

REPO = "HHCreator/aram-hextech-helper"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE_LATEST = f"https://github.com/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
DOWNLOAD_BASE = f"https://github.com/{REPO}/releases/download"
USER_AGENT = f"AramHextechHelper/{__version__} (+update check)"

# 程序文件夹里放更新文件的地方：下载的 zip、解压出来的新版本（new）、换下来的旧版本（old）。更新完就删掉
UPDATE_DIR = "_update"
NEW_DIR = "new"
SCRIPT_NAME = "update.ps1"
# 更新脚本打开新版本时，用这个环境变量告诉它更新前是哪个版本（老版本不认识它，也不会出错）
ENV_UPDATED_FROM = "ARAM_HELPER_UPDATED_FROM"
# 发布的 zip 里所有文件都在这一层文件夹下面（见 build.yml 的 release）
ZIP_ROOT = "AramHexHelper"

CONNECT_TIMEOUT_S = 10.0
READ_TIMEOUT_S = 30.0
SELF_TEST_TIMEOUT_S = 180.0
CHUNK = 256 * 1024
MAX_NOTES = 20000
# 需要的空间：zip（解压完就删）+ 解压后（约 zip 的 2.4 倍），再留点余量
SPACE_FACTOR = 4
UNKNOWN_ZIP_SIZE = 150 * 2**20
# 没开长路径支持的 Windows 上，完整路径最多 259 个字符
MAX_PATH = 259

_VERSION = re.compile(r"^v?(\d+(?:\.\d+)*)$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

Progress = Callable[[str, int, "int | None"], None]


class UpdateError(RuntimeError):
    """更新没法继续；消息直接给用户看。"""


class Cancelled(UpdateError):
    def __init__(self) -> None:
        super().__init__(tr("已取消"))


# ---- 版本号 ------------------------------------------------------------------


def parse_version(text: str) -> tuple[int, ...] | None:
    """"v0.3.10" -> (0, 3, 10)。末尾的 0 不算（0.4 和 0.4.0 一样）。看不懂时返回 None。"""
    match = _VERSION.match((text or "").strip())
    if not match:
        return None
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(latest: str, current: str = __version__) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


# ---- 最新版本 ----------------------------------------------------------------


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int | None = None
    sha256: str | None = None       # GitHub 发布时自己算的 digest
    sha256_url: str | None = None   # 发布流程附带的 <zip>.sha256


@dataclass(frozen=True)
class Release:
    version: str                    # "0.3.4"
    tag: str                        # "v0.3.4"
    page_url: str
    notes: str = ""                 # 发布说明（Markdown）
    published: str = ""             # "2026-12-09"
    asset: Asset | None = None
    source: str = "api"             # api / page（API 用不了时从网页跳转得到，没有发布说明）

    def newer_than(self, current: str = __version__) -> bool:
        return is_newer(self.version, current)


def asset_name(tag: str) -> str:
    return f"AramHexHelper-{tag}-win64.zip"


def page_url(tag: str) -> str:
    return f"{RELEASES_PAGE}/tag/{tag}"


def _ours(url: str) -> bool:
    """只从这个仓库的发布里下载。"""
    return isinstance(url, str) and url.startswith(DOWNLOAD_BASE + "/")


def _version_of(tag: str) -> str:
    version = tag[1:] if tag.startswith("v") else tag
    if parse_version(version) is None:
        raise UpdateError(tr("看不懂最新版本的版本号：{tag}", tag=repr(tag)))
    return version


def parse_release(data: dict) -> Release:
    """GitHub API 的 releases/latest -> Release。"""
    if not isinstance(data, dict):
        raise UpdateError(tr("GitHub 返回的内容看不懂"))
    tag = str(data.get("tag_name") or "")
    version = _version_of(tag)
    assets = {a.get("name"): a for a in data.get("assets") or [] if isinstance(a, dict) and _ours(a.get("browser_download_url"))}
    raw = assets.get(asset_name(tag)) or next(
        (a for name, a in assets.items() if isinstance(name, str) and name.endswith("-win64.zip")), None)
    asset = None
    if raw is not None:
        digest = str(raw.get("digest") or "").lower()
        sha = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
        sha_file = assets.get(f"{raw['name']}.sha256")
        size = raw.get("size")
        asset = Asset(
            name=raw["name"],
            url=raw["browser_download_url"],
            size=size if isinstance(size, int) and size > 0 else None,
            sha256=sha if _SHA256.match(sha) else None,
            sha256_url=sha_file["browser_download_url"] if sha_file else None,
        )
    html_url = data.get("html_url")
    return Release(
        version=version,
        tag=tag,
        page_url=html_url if isinstance(html_url, str) and html_url.startswith("https://github.com/") else page_url(tag),
        notes=str(data.get("body") or "")[:MAX_NOTES],
        published=str(data.get("published_at") or "")[:10],
        asset=asset,
        source="api",
    )


def _http_reason(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        if response.status_code in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
            return tr("GitHub 限制了查询次数（同一网络一小时 60 次），过一会儿再试")
        return f"HTTP {response.status_code}"
    if isinstance(exc, httpx.HTTPError):
        return _reason(exc)
    return str(exc)


def _from_api(http: httpx.Client) -> Release:
    response = http.get(API_LATEST, headers={"accept": "application/vnd.github+json",
                                             "x-github-api-version": "2022-11-28"})
    if response.status_code == 404:
        raise UpdateError(tr("还没有发布过任何版本"))
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError as exc:
        raise UpdateError(tr("GitHub 返回的不是 JSON（可能被网络拦截了）")) from exc
    return parse_release(data)


def _from_page(http: httpx.Client) -> Release:
    """不用 API：github.com/…/releases/latest 会跳转到最新版本的页面，从跳转地址里读出版本号。"""
    response = http.get(PAGE_LATEST, follow_redirects=False)
    location = response.headers.get("location", "")
    match = re.search(r"/releases/tag/([^/?#]+)$", location)
    if response.status_code not in (301, 302, 303, 307, 308) or not match:
        raise UpdateError(tr("没找到最新版本（HTTP {status}）", status=response.status_code))
    tag = unquote(match.group(1))
    version = _version_of(tag)
    name = asset_name(tag)
    url = f"{DOWNLOAD_BASE}/{tag}/{name}"
    return Release(version=version, tag=tag, page_url=page_url(tag),
                   asset=Asset(name=name, url=url, sha256_url=url + ".sha256"), source="page")


def fetch_latest(http: httpx.Client) -> Release:
    """问 GitHub 最新发布的版本。先用 API（有发布说明和校验值），用不了再看网页跳转。"""
    errors = []
    try:
        return _from_api(http)
    except (httpx.HTTPError, UpdateError) as exc:
        errors.append(tr("{host}：{reason}", host="api.github.com", reason=_http_reason(exc)))
    try:
        return _from_page(http)
    except (httpx.HTTPError, UpdateError) as exc:
        errors.append(tr("{host}：{reason}", host="github.com", reason=_http_reason(exc)))
    raise UpdateError(tr("没查到最新版本（{errors}）", errors=tr("；").join(errors)))


def http_client() -> httpx.Client:
    """读 Windows 的代理设置（和浏览器一样），跟随 GitHub 下载地址的跳转。"""
    return httpx.Client(
        timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
        headers={"user-agent": USER_AGENT},
        follow_redirects=True,
    )


# ---- 下载和校验 --------------------------------------------------------------


def expected_sha256(http: httpx.Client, asset: Asset) -> str:
    """新版本 zip 应该有的 SHA256。GitHub 的 digest 和 .sha256 文件都有时必须一样；一个都没有就不安装。"""
    found: dict[str, str] = {}
    if asset.sha256:
        found["GitHub"] = asset.sha256
    if asset.sha256_url:
        try:
            response = http.get(asset.sha256_url)
            if response.status_code != 404:
                response.raise_for_status()
                match = re.search(r"\b[0-9a-fA-F]{64}\b", response.text[:4096])
                if not match:
                    raise UpdateError(tr("发布附带的校验文件格式不对，为了安全不安装"))
                found["sha256 file"] = match.group(0).lower()
        except httpx.HTTPError as exc:
            if not found:
                raise UpdateError(tr("下载校验文件失败：{reason}", reason=_http_reason(exc))) from exc
    if not found:
        raise UpdateError(tr("这个版本没有附带校验值，为了安全不自动安装，请到下载页手动下载"))
    if len(set(found.values())) > 1:
        raise UpdateError(tr("GitHub 给的校验值和发布附带的校验文件对不上，为了安全不安装"))
    return next(iter(found.values()))


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def download(http: httpx.Client, asset: Asset, folder: Path, sha256: str, *,
             progress: Callable[[int, int | None], None] | None = None,
             cancelled: Callable[[], bool] = lambda: False) -> Path:
    """下载到 folder，边下载边算 SHA256；大小或校验值不对就删掉并报错。"""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / asset.name
    part = folder / (asset.name + ".part")
    digest = hashlib.sha256()
    done = 0
    try:
        with http.stream("GET", asset.url) as response:
            response.raise_for_status()
            total = asset.size or int(response.headers.get("content-length") or 0) or None
            with open(part, "wb") as out:
                for chunk in response.iter_bytes(CHUNK):
                    if cancelled():
                        raise Cancelled()
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress is not None:
                        progress(done, total)
    except httpx.HTTPError as exc:
        _unlink(part)
        raise UpdateError(tr("下载失败：{reason}", reason=_http_reason(exc))) from exc
    except BaseException:
        _unlink(part)
        raise
    if asset.size is not None and done != asset.size:
        _unlink(part)
        raise UpdateError(tr("下载的文件大小不对（{done} 字节，应该是 {size}），可能没下载完，再试一次",
                             done=f"{done:,}", size=f"{asset.size:,}"))
    if digest.hexdigest() != sha256:
        _unlink(part)
        raise UpdateError(tr("下载的文件和 GitHub 给的校验值对不上（可能下载出错，或者被改过），已经删掉，没有安装"))
    os.replace(part, target)
    return target


def _member_parts(name: str) -> tuple[str, ...] | None:
    """zip 里的路径拆成几段；绝对路径、盘符、.. 这类可能写到外面去的返回 None。"""
    if not name or name.startswith("/") or "\\" in name or ":" in name:
        return None
    parts = name.rstrip("/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    return tuple(parts)


def extract(zip_path: Path, target: Path, *,
            progress: Callable[[int, int | None], None] | None = None,
            cancelled: Callable[[], bool] = lambda: False) -> Path:
    """把 zip 里 AramHexHelper/ 下面的东西解压到 target（去掉这一层），返回 target。"""
    try:
        archive = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise UpdateError(tr("压缩包打不开：{error}", error=exc)) from exc
    with archive:
        members = []
        for info in archive.infolist():
            parts = _member_parts(info.filename)
            if parts is None:
                raise UpdateError(tr("压缩包里有不安全的路径，不安装：{path}", path=repr(info.filename)))
            if parts == (ZIP_ROOT,):
                continue
            if len(parts) < 2 or parts[0] != ZIP_ROOT:
                raise UpdateError(tr("压缩包的结构不对（{path}），不像是这个程序的发布包", path=info.filename))
            members.append((info, parts[1:]))
        names = {"/".join(parts) for _, parts in members}
        if EXE_NAME not in names or not any(n.startswith("_internal/aram_helper/") for n in names):
            raise UpdateError(tr("压缩包里没有 {exe} 和 _internal，不像是这个程序的发布包", exe=EXE_NAME))
        longest = max(len(str(target)) + 1 + len("\\".join(parts)) for _, parts in members)
        if sys.platform == "win32" and longest > MAX_PATH:
            raise UpdateError(tr("程序文件夹的路径太长了，解压时会超过 Windows 的路径长度限制：{folder}\n"
                                 "把整个文件夹挪到短一点的位置（比如 D:\\Apps\\海克斯助手）再更新", folder=target.parent.parent))
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        for index, (info, parts) in enumerate(members, 1):
            if cancelled():
                raise Cancelled()
            dest = target.joinpath(*parts)
            if info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out, CHUNK)
            if progress is not None:
                progress(index, len(members))
    return target


# ---- 新版本能不能用 ----------------------------------------------------------


def _report_tail(path: Path, lines: int = 6) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def self_test(exe: Path, report: Path, *, timeout: float = SELF_TEST_TIMEOUT_S,
              cancelled: Callable[[], bool] = lambda: False, popen=subprocess.Popen, sleep=time.sleep) -> None:
    """让新版本的 exe 跑一遍 --self-test（界面、文字识别模型能不能加载），不通过就不安装。"""
    env = dict(os.environ, ARAM_HELPER_SELFTEST_REPORT=str(report))
    env.pop(ENV_UPDATED_FROM, None)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        proc = popen([str(exe), "--self-test"], cwd=str(exe.parent), env=env, creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise UpdateError(tr("新版本打不开（{error}），可能被杀毒软件拦了，没有安装", error=exc)) from exc
    deadline = time.monotonic() + timeout
    while (code := proc.poll()) is None:
        if cancelled() or time.monotonic() > deadline:
            proc.kill()
            proc.wait()
            if cancelled():
                raise Cancelled()
            raise UpdateError(tr("新版本自检 {minutes} 分钟还没结束，没有安装", minutes=f"{timeout / 60:.0f}"))
        sleep(0.2)
    if code != 0:
        detail = _report_tail(report)
        raise UpdateError(tr("新版本在这台电脑上自检没通过（退出码 {code}），没有安装。", code=code)
                          + (f"\n{detail}" if detail else ""))


def signature(path: Path, *, run=subprocess.run) -> tuple[str, str]:
    """(状态, 签名者)：用 Windows 自带的 Get-AuthenticodeSignature 看 exe 的数字签名，Valid 表示有效。"""
    script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
              "$s = Get-AuthenticodeSignature -LiteralPath $env:ARAM_HELPER_SIGNED_FILE; "
              "Write-Output (\"{0}|{1}\" -f $s.Status, $s.SignerCertificate.Subject)")
    env = dict(os.environ, ARAM_HELPER_SIGNED_FILE=str(path))
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    result = run([powershell_exe(), "-NoProfile", "-NonInteractive", "-Command", script], env=env,
                 capture_output=True, timeout=60, creationflags=flags)
    status, _, subject = result.stdout.decode("utf-8", "replace").strip().partition("|")
    return status.strip(), subject.strip()


def check_signature(current: Path, new: Path, *, signature=signature) -> str:
    """现在这一版 exe 签过名时，新 exe 也必须签名有效、签名者相同；不然不安装。
    现在这一版没签名（代码签名还没启用）时不检查。返回给用户看的一句说明（没检查时是空的）。"""
    try:
        status, subject = signature(current)
    except Exception:
        return ""
    if status != "Valid":
        return ""
    try:
        new_status, new_subject = signature(new)
    except Exception as exc:
        raise UpdateError(tr("查不了新版本 exe 的数字签名（{error}），为了安全不安装", error=exc)) from exc
    if new_status != "Valid":
        raise UpdateError(tr("现在这一版有数字签名，新版本的 exe 却没有有效签名（{status}），为了安全不安装",
                             status=new_status or tr("未知")))
    if new_subject != subject:
        raise UpdateError(tr("新版本 exe 的签名者和现在这一版不一样，为了安全不安装"))
    name = re.search(r"CN=([^,]+)", subject)
    return tr("数字签名有效（{signer}）", signer=name.group(1) if name else subject)


# ---- 准备好新版本 ------------------------------------------------------------


@dataclass
class Prepared:
    release: Release
    app_dir: Path
    staged: Path
    notes: list[str] = field(default_factory=list)   # 检查过什么，给用户看


def clean(app_dir: Path) -> bool:
    """删掉 _update（上次没弄完留下的，或者这次出错了）。删干净返回 True。"""
    folder = app_dir / UPDATE_DIR
    if not folder.exists():
        return True
    shutil.rmtree(folder, ignore_errors=True)
    return not folder.exists()


def _not_writable(app_dir: Path, exc: OSError) -> UpdateError:
    return UpdateError(tr("程序文件夹不能写入（{error}）：{folder}\n"
                          "可能放在了需要管理员权限的位置（比如 Program Files）。"
                          "把整个文件夹挪到别处（比如 D:\\Apps）再更新，或者到下载页手动下载新版本。",
                          error=exc.strerror or exc, folder=app_dir))


def prepare(release: Release, app_dir: Path, *, http: httpx.Client, current_exe: Path | None = None,
            progress: Progress | None = None, cancelled: Callable[[], bool] = lambda: False,
            self_test=self_test, check_signature=check_signature) -> Prepared:
    """下载、校验、解压、自检，新版本放在 app_dir\\_update\\new。出错或取消时删掉 _update 再抛出 UpdateError。

    progress(阶段, 完成数, 总数)：阶段是 check / download / extract / selftest。"""
    report = progress or (lambda stage, done, total: None)
    asset = release.asset
    if asset is None:
        raise UpdateError(tr("这个版本没有 Windows 压缩包，请到下载页看看"))
    clean(app_dir)
    folder = app_dir / UPDATE_DIR
    try:
        try:
            folder.mkdir()
        except OSError as exc:
            raise _not_writable(app_dir, exc) from exc
        needed = (asset.size or UNKNOWN_ZIP_SIZE) * SPACE_FACTOR
        free = shutil.disk_usage(folder).free
        if free < needed:
            raise UpdateError(tr("磁盘空间不够：更新要大约 {needed} MB，{drive} 现在只剩 {free} MB",
                                 needed=f"{needed / 2**20:.0f}", drive=app_dir.anchor or app_dir,
                                 free=f"{free / 2**20:.0f}"))
        report("check", 0, None)
        sha = expected_sha256(http, asset)
        zip_path = download(http, asset, folder, sha, cancelled=cancelled,
                            progress=lambda done, total: report("download", done, total))
        notes = [tr("SHA256 校验通过（{sha}…）", sha=sha[:12])]
        staged = extract(zip_path, folder / NEW_DIR, cancelled=cancelled,
                         progress=lambda done, total: report("extract", done, total))
        _unlink(zip_path)
        report("selftest", 0, None)
        self_test(staged / EXE_NAME, folder / "selftest.txt", cancelled=cancelled)
        notes.append(tr("新版本自检通过"))
        if current_exe is not None:
            signed = check_signature(current_exe, staged / EXE_NAME)
            if signed:
                notes.append(signed)
        return Prepared(release, app_dir, staged, notes)
    except OSError as exc:
        clean(app_dir)
        if isinstance(exc, PermissionError):
            raise _not_writable(app_dir, exc) from exc
        raise UpdateError(tr("更新文件没能写入：{error}", error=exc)) from exc
    except BaseException:
        clean(app_dir)
        raise


# ---- 换成新版本 --------------------------------------------------------------


def script_bytes() -> bytes:
    return resources.files("aram_helper").joinpath("assets", SCRIPT_NAME).read_bytes()


def command(script: Path, app_dir: Path, pid: int, from_version: str, to_version: str,
            powershell: str = "powershell.exe") -> list[str]:
    return [
        powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
        "-File", str(script),
        "-AppDir", str(app_dir),
        "-WaitPid", str(pid),
        "-FromVersion", from_version,
        "-ToVersion", to_version,
        "-Lang", i18n.language(),   # 结果窗口用程序现在的界面语言，更新完的新版本也接着用
        "-CleanupScript",
    ]


def launch(app_dir: Path, to_version: str, pid: int | None = None, *, from_version: str = __version__,
           popen=subprocess.Popen) -> object:
    """把更新脚本放到临时文件夹并启动它。调用方随后应该马上退出程序（脚本等程序退出才开始换文件）。"""
    pid = os.getpid() if pid is None else pid
    temp = Path(tempfile.gettempdir())
    script = temp / f"aram-helper-update-{pid}.ps1"
    script.write_bytes(script_bytes())
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    env = dict(os.environ)
    env.pop(ENV_UPDATED_FROM, None)
    proc = popen(
        command(script, app_dir, pid, from_version, to_version, powershell_exe()),
        cwd=str(temp),   # 不能停在程序文件夹里
        env=env,
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    _allow_foreground(getattr(proc, "pid", 0))
    return proc


def take_updated_from() -> str | None:
    """新版本由更新脚本打开时，环境变量里有更新前的版本号。取出来后删掉，免得传给程序再打开的别的进程。"""
    value = os.environ.pop(ENV_UPDATED_FROM, None)
    return value if value and parse_version(value) else None
