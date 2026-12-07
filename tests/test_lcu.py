from __future__ import annotations

import socket

import httpx
import pytest

from aram_helper.game import lcu
from aram_helper.game.lcu import LcuClient, LcuCredentials, LcuError, parse_command_line, parse_lockfile


def test_parse_lockfile():
    creds = parse_lockfile("LeagueClient:12345:54321:s3cr3t-Token_x:https")
    assert (creds.port, creds.password, creds.protocol) == (54321, "s3cr3t-Token_x", "https")
    assert parse_lockfile("") is None
    assert parse_lockfile("LeagueClient:1:notaport:pw:https") is None
    assert parse_lockfile("LeagueClient:1:0:pw:https") is None
    assert parse_lockfile("LeagueClient:1:123::https") is None


def test_repr_hides_password():
    assert "s3cr3t" not in repr(LcuCredentials(port=1, password="s3cr3t", source="x"))


def test_parse_command_line_ignores_riot_client_token():
    line = ('"LeagueClientUx.exe" "--riotclient-auth-token=RIOTCLIENT" "--riotclient-app-port=1111" '
            '"--remoting-auth-token=LCUTOKEN" "--app-port=2222" "--install-directory=D:\\WeGameApps\\英雄联盟\\LeagueClient"')
    creds = parse_command_line(line, source="log")
    assert (creds.port, creds.password, creds.source) == (2222, "LCUTOKEN", "log")
    assert parse_command_line("nothing here", source="log") is None


@pytest.fixture
def listening_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    yield sock.getsockname()[1]
    sock.close()


@pytest.fixture
def isolated(monkeypatch):
    """不扫描真实的进程、注册表和磁盘。"""
    monkeypatch.setattr(lcu, "_dirs_from_processes", lambda: [])
    monkeypatch.setattr(lcu, "_dirs_from_registry", lambda: [])
    monkeypatch.setattr(lcu, "_dirs_from_drives", lambda: [])
    monkeypatch.setattr(lcu, "_from_process_cmdline", lambda: None)
    monkeypatch.setattr(lcu, "client_running", lambda: None)   # 测试机上没有客户端进程：当作不知道，照常找
    monkeypatch.delenv(lcu.LOCKFILE_ENV, raising=False)


def test_find_from_lockfile_in_league_client_subdir(tmp_path, listening_port, isolated):
    (tmp_path / "LeagueClient").mkdir()
    (tmp_path / "LeagueClient" / "lockfile").write_text(f"LeagueClient:1:{listening_port}:pw:https")
    creds = lcu.find_credentials([tmp_path])
    assert creds.port == listening_port and creds.password == "pw"


def test_skips_stale_lockfile_and_empty_lockfile_then_uses_log(tmp_path, listening_port, isolated):
    # 0 字节 lockfile（WeGame 常见）+ 端口已关闭的旧 lockfile，都要跳过
    (tmp_path / "lockfile").write_text("")
    client_dir = tmp_path / "LeagueClient"
    client_dir.mkdir()
    (client_dir / "lockfile").write_text("LeagueClient:1:1:stale:https")
    logs = tmp_path / "Logs" / "LeagueClient Logs"
    logs.mkdir(parents=True)
    (logs / "2026-12-02T20-00-00_1234_LeagueClientUx.log").write_text(
        f'... "--remoting-auth-token=FROMLOG" "--app-port={listening_port}" ...', encoding="utf-8")
    creds = lcu.find_credentials([tmp_path])
    assert creds.password == "FROMLOG" and creds.port == listening_port


def test_env_override(tmp_path, monkeypatch, isolated):
    f = tmp_path / "my-lockfile"
    f.write_text("LeagueClient:1:4321:pw2:https")
    monkeypatch.setenv(lcu.LOCKFILE_ENV, str(f))
    assert lcu.find_credentials().password == "pw2"


def test_nothing_found(tmp_path, isolated):
    assert lcu.find_credentials([tmp_path]) is None


def test_no_client_process_means_no_disk_scan(tmp_path, listening_port, monkeypatch, isolated):
    (tmp_path / "lockfile").write_text(f"LeagueClient:1:{listening_port}:pw:https")   # 上次留下的
    monkeypatch.setattr(lcu, "client_running", lambda: False)

    def must_not_scan(extra=()):
        raise AssertionError("客户端没开时不该去翻目录")

    monkeypatch.setattr(lcu, "candidate_dirs", must_not_scan)
    assert lcu.find_credentials([tmp_path]) is None
    # 手动指定的 lockfile 照常先看
    monkeypatch.setenv(lcu.LOCKFILE_ENV, str(tmp_path / "lockfile"))
    assert lcu.find_credentials().password == "pw"


def test_client_running_looks_at_process_names(monkeypatch):
    psutil = pytest.importorskip("psutil")

    class Proc:
        def __init__(self, name):
            self.info = {"name": name}

    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter([Proc("explorer.exe"), Proc(None)]))
    assert lcu.client_running() is False
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter([Proc("LeagueClientUx.exe")]))
    assert lcu.client_running() is True

    def broken(attrs=None):
        raise OSError("不让看")

    monkeypatch.setattr(psutil, "process_iter", broken)
    assert lcu.client_running() is None   # 不知道：照常去找


def _client(handler):
    return LcuClient(LcuCredentials(port=1, password="pw"), transport=httpx.MockTransport(handler))


def test_client_sends_basic_auth_and_only_get():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers["authorization"]))
        if request.url.path == "/lol-gameflow/v1/gameflow-phase":
            return httpx.Response(200, json="ChampSelect")
        return httpx.Response(404, json={"message": "not found"})

    client = _client(handler)
    assert client.gameflow_phase() == "ChampSelect"
    assert client.champ_select_session() is None
    assert client.gameflow_session() == {}
    assert {m for m, _, _ in seen} == {"GET"}
    assert seen[0][2] == "Basic " + __import__("base64").b64encode(b"riot:pw").decode()
    # 只读客户端没有任何写方法
    for name in ("post", "put", "patch", "delete", "request"):
        assert not hasattr(client, name)


def test_client_errors_raise_lcu_error():
    def boom(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(LcuError):
        _client(boom).gameflow_phase()
    with pytest.raises(LcuError):
        _client(lambda r: httpx.Response(500)).gameflow_phase()


def test_locked_drive_is_skipped(monkeypatch, tmp_path):
    """BitLocker 锁住的盘在 exists() 时会抛 OSError，不能让整个查找崩掉。"""
    from pathlib import Path

    real_stat = Path.stat

    def stat(self, *args, **kwargs):
        if str(self).startswith("D:"):
            raise OSError("This drive is locked by BitLocker Drive Encryption")
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)
    monkeypatch.setattr(lcu.sys, "platform", "win32")
    monkeypatch.setattr(lcu.string, "ascii_uppercase", "D")
    assert lcu._dirs_from_drives() == []
    assert lcu._exists(Path("D:\\")) is False
    assert lcu._mtime(Path("D:\\x.log")) == 0.0


def test_region_locale():
    def handler(request):
        assert request.url.path == "/riotclient/region-locale"
        return httpx.Response(200, json={"locale": "en_US", "region": "NA", "webLanguage": "en"})

    assert _client(handler).region_locale() == "en_US"
    assert _client(lambda r: httpx.Response(404)).region_locale() is None
