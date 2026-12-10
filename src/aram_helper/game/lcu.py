"""英雄联盟客户端（LCU）本地接口的只读连接。

LCU 是客户端在本机开的 HTTPS 服务（自签名证书），用户名固定为 riot，
端口和密码每次启动客户端都会变。找连接信息的顺序：

1. 环境变量 ARAM_HELPER_LOCKFILE 指定的 lockfile（手动兜底）
2. 正在运行的 LeagueClientUx.exe 旁边的 lockfile
3. 注册表和各盘常见安装目录里的 lockfile
4. 最新的 LeagueClientUx 日志里的 --app-port / --remoting-auth-token
   （WeGame 版的 lockfile 有时是 0 字节，靠这个兜底）
5. LeagueClientUx.exe 的命令行（客户端以管理员身份运行时普通权限读不到，会跳过）

客户端没开时，先看一眼进程列表（只看进程名）就返回，不去翻各个盘的安装目录：
那要查几十个路径，碰到断开的网络盘还可能卡上好几秒。

这里所有操作都是只读的：只读文件、只读注册表、只读进程信息，
对客户端只发 GET 请求。不写文件，不需要管理员权限。
"""

from __future__ import annotations

import logging
import os
import re
import socket
import string
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

import httpx

from aram_helper.i18n import tr

logger = logging.getLogger(__name__)

CLIENT_PROCESS_NAMES = ("leagueclientux.exe", "leagueclient.exe")
LOCKFILE_ENV = "ARAM_HELPER_LOCKFILE"

# 相对盘符根目录的常见安装位置（国服 WeGame / 腾讯游戏 / 外服 Riot）
_INSTALL_SUBDIRS = (
    r"WeGameApps\英雄联盟",
    r"Program Files\WeGameApps\英雄联盟",
    r"Program Files (x86)\WeGameApps\英雄联盟",
    r"腾讯游戏\英雄联盟",
    r"Tencent Games\英雄联盟",
    r"Program Files\Tencent Games\英雄联盟",
    r"Program Files (x86)\Tencent Games\英雄联盟",
    r"英雄联盟",
    r"Games\英雄联盟",
    r"Riot Games\League of Legends",
    r"Program Files\Riot Games\League of Legends",
    r"Program Files (x86)\Riot Games\League of Legends",
)

_PORT_RE = re.compile(r"--app-port=(\d+)")
_TOKEN_RE = re.compile(r"--remoting-auth-token=([^\s\"'\\]+)")
_LOG_READ_BYTES = 256 * 1024


@dataclass(frozen=True)
class LcuCredentials:
    port: int
    password: str
    protocol: str = "https"
    source: str = ""

    def __repr__(self) -> str:  # 不把密码打进日志
        return f"LcuCredentials(port={self.port}, source={self.source!r})"


# ---- 解析 --------------------------------------------------------------


def parse_lockfile(text: str, source: str = "lockfile") -> LcuCredentials | None:
    """lockfile 格式：LeagueClient:PID:PORT:PASSWORD:https"""
    parts = (text or "").strip().split(":")
    if len(parts) < 5:
        return None
    try:
        port = int(parts[2])
    except ValueError:
        return None
    password = parts[3]
    if port <= 0 or not password:
        return None
    protocol = "http" if parts[4].strip() == "http" else "https"
    return LcuCredentials(port=port, password=password, protocol=protocol, source=source)


def parse_command_line(text: str, source: str) -> LcuCredentials | None:
    """从 LeagueClientUx 的命令行或日志里找端口和令牌。"""
    port = _PORT_RE.search(text or "")
    token = _TOKEN_RE.search(text or "")
    if not port or not token:
        return None
    return LcuCredentials(port=int(port.group(1)), password=token.group(1), source=source)


# ---- 找安装目录 ----------------------------------------------------------


def _exists(path: Path) -> bool:
    """Path.exists() 碰到 BitLocker 锁住的盘、断开的网络盘会直接抛错，这里统一当作不存在。"""
    try:
        return path.exists()
    except OSError:
        return False


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _client_processes() -> Iterator[Any]:
    try:
        import psutil
    except ImportError:  # 非 Windows 开发环境
        return
    for proc in psutil.process_iter(["name"]):
        name = (proc.info.get("name") or "").lower()
        if name in CLIENT_PROCESS_NAMES:
            yield proc


def client_running() -> bool | None:
    """有没有英雄联盟客户端的进程。看不了进程列表时返回 None（不知道）。只看进程名。"""
    try:
        import psutil
    except ImportError:  # 非 Windows 开发环境
        return None
    try:
        return any((proc.info.get("name") or "").lower() in CLIENT_PROCESS_NAMES
                   for proc in psutil.process_iter(["name"]))
    except Exception:
        return None


def _dirs_from_processes() -> list[Path]:
    dirs = []
    for proc in _client_processes():
        try:
            dirs.append(Path(proc.exe()).parent)
        except Exception:  # 管理员权限运行的客户端读不到路径，跳过
            continue
    return dirs


def _dirs_from_registry() -> list[Path]:
    if sys.platform != "win32":
        return []
    import winreg

    keys = (
        (winreg.HKEY_CURRENT_USER, r"Software\Tencent\LOL"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Tencent\LOL"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Tencent\LOL"),
    )
    dirs = []
    for hive, subkey in keys:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                for value_name in ("InstallPath", "InstallDir", "Path"):
                    try:
                        value, _ = winreg.QueryValueEx(key, value_name)
                    except OSError:
                        continue
                    if isinstance(value, str) and value.strip():
                        path = Path(value.strip().strip('"'))
                        dirs.append(path.parent if path.suffix.lower() == ".exe" else path)
        except OSError:
            continue
    return dirs


def _dirs_from_drives() -> list[Path]:
    if sys.platform != "win32":
        return []
    dirs = []
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:\\")
        if not _exists(root):
            continue
        for sub in _INSTALL_SUBDIRS:
            dirs.append(root / sub)
    return dirs


def _expand(base: Path) -> list[Path]:
    """一个安装目录可能是游戏根目录，也可能已经是 LeagueClient 子目录。"""
    return [base, base / "LeagueClient"]


def candidate_dirs(extra: Iterable[Path] = ()) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for group in (list(extra), _dirs_from_processes(), _dirs_from_registry(), _dirs_from_drives()):
        for base in group:
            for d in _expand(Path(base)):
                key = str(d).lower()
                if key not in seen:
                    seen.add(key)
                    result.append(d)
    return result


# ---- 找连接信息 ----------------------------------------------------------


def _read_lockfile(path: Path) -> LcuCredentials | None:
    try:
        if path.is_file() and path.stat().st_size > 0:
            return parse_lockfile(path.read_text(encoding="utf-8", errors="ignore"), source=str(path))
    except OSError:
        pass
    return None


def _log_files(dirs: Iterable[Path]) -> list[Path]:
    logs = []
    for d in dirs:
        for folder in (d, d / "Logs" / "LeagueClient Logs"):
            try:
                logs.extend(p for p in folder.glob("*LeagueClientUx*.log") if p.is_file())
            except OSError:
                continue
    logs = list({str(p).lower(): p for p in logs}.values())
    logs.sort(key=_mtime, reverse=True)
    return logs


def _read_log_head(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            return fh.read(_LOG_READ_BYTES).decode("utf-8", errors="ignore")
    except OSError:
        return ""


def port_open(port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _from_process_cmdline() -> LcuCredentials | None:
    for proc in _client_processes():
        try:
            creds = parse_command_line(" ".join(proc.cmdline()), source="process")
        except Exception:
            continue
        if creds:
            return creds
    return None


def find_credentials(extra_dirs: Iterable[Path] = ()) -> LcuCredentials | None:
    """按顺序找 LCU 连接信息，找不到返回 None（客户端没开或没登录）。"""
    override = os.environ.get(LOCKFILE_ENV)
    if override:
        creds = _read_lockfile(Path(override))
        if creds:
            return creds

    if client_running() is False:
        return None   # 客户端没开（lockfile 只在客户端运行时有用）

    dirs = candidate_dirs(extra_dirs)
    for d in dirs:
        creds = _read_lockfile(d / "lockfile")
        if creds and port_open(creds.port):
            return creds

    for log in _log_files([d for d in dirs if _exists(d)])[:8]:
        creds = parse_command_line(_read_log_head(log), source=str(log))
        if creds and port_open(creds.port):
            return creds

    creds = _from_process_cmdline()
    if creds and port_open(creds.port):
        return creds
    return None


# ---- 只读客户端 ----------------------------------------------------------


class LcuError(RuntimeError):
    pass


class LcuClient:
    """只提供 GET。故意不实现 POST/PUT/PATCH/DELETE，保证不会改动客户端状态。"""

    def __init__(self, creds: LcuCredentials, *, transport: httpx.BaseTransport | None = None) -> None:
        self.creds = creds
        self._http = httpx.Client(
            base_url=f"{creds.protocol}://127.0.0.1:{creds.port}",
            auth=("riot", creds.password),
            # LCU 用的是 Riot 自签名证书，而且只连本机 127.0.0.1
            verify=False,
            timeout=httpx.Timeout(3.0),
            headers={"accept": "application/json"},
            transport=transport,
        )

    def get(self, path: str) -> Any | None:
        """返回 JSON；404（比如不在选人阶段）返回 None。"""
        try:
            response = self._http.get(path)
        except httpx.HTTPError as exc:
            raise LcuError(tr("连接客户端失败：{error}", error=exc)) from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise LcuError(tr("客户端返回 HTTP {status}：{path}", status=response.status_code, path=path))
        try:
            return response.json()
        except ValueError:
            return None

    def gameflow_phase(self) -> str:
        phase = self.get("/lol-gameflow/v1/gameflow-phase")
        return phase if isinstance(phase, str) else "None"

    def gameflow_session(self) -> dict[str, Any]:
        session = self.get("/lol-gameflow/v1/session")
        return session if isinstance(session, dict) else {}

    def champ_select_session(self) -> dict[str, Any] | None:
        session = self.get("/lol-champ-select/v1/session")
        return session if isinstance(session, dict) else None

    def region_locale(self) -> str | None:
        """客户端（也就是游戏）用的语言，例如 en_US、zh_CN。"""
        info = self.get("/riotclient/region-locale")
        locale = info.get("locale") if isinstance(info, dict) else None
        return locale if isinstance(locale, str) and locale else None

    def close(self) -> None:
        self._http.close()
