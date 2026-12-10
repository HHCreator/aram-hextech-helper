"""在线更新：查最新版本、下载校验、解压、准备新版本、启动更新脚本。

更新脚本本身（换文件、出错时恢复）在 Windows 上由 GitHub Actions 实际跑一遍（packaging/test_update.ps1）。
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path

import httpx
import pytest

from aram_helper import i18n, update
from aram_helper.update import Asset, Release, UpdateError

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "src" / "aram_helper" / "assets" / "update.ps1"
UNINSTALL = ROOT / "src" / "aram_helper" / "assets" / "uninstall.ps1"
BUILD = ROOT / ".github" / "workflows" / "build.yml"
DOWNLOAD = "https://github.com/HHCreator/aram-hextech-helper/releases/download"

# 2026-12-10 GitHub API releases/latest 的真实返回（只留了用到的字段，发布说明截短）
API_V033 = {
    "tag_name": "v0.3.3",
    "html_url": "https://github.com/HHCreator/aram-hextech-helper/releases/tag/v0.3.3",
    "published_at": "2026-12-09T08:30:35Z",
    "body": "## 新增\n- 局内小窗可以换一套出装",
    "assets": [{
        "name": "AramHexHelper-v0.3.3-win64.zip",
        "size": 116425004,
        "digest": "sha256:3024e44c3d38b322bd01d5c5b66db4a222993b941c8681ebc99b3c4e214a2b04",
        "browser_download_url": f"{DOWNLOAD}/v0.3.3/AramHexHelper-v0.3.3-win64.zip",
    }],
}


def make_zip(files: dict[str, bytes] | None = None, *, root: str = "AramHexHelper") -> bytes:
    """和发布流程打出来的一样：所有文件都在 AramHexHelper/ 下面。"""
    files = files or {
        "AramHexHelper.exe": b"MZ new exe",
        "_internal/aram_helper/assets/update.ps1": b"script",
        "_internal/python312.dll": b"dll",
        "使用说明.txt": "新版本".encode(),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{root}/_internal/", b"")
        for name, data in files.items():
            z.writestr(f"{root}/{name}" if root else name, data)
    return buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FakeGitHub:
    def __init__(self, payload: bytes = b"") -> None:
        self.payload = payload or make_zip()
        self.api: dict | None = None
        self.api_status = 200
        self.api_headers: dict[str, str] = {}
        self.latest_tag = "v0.4.0"
        self.page_status = 302
        self.sha_file: str | None = None     # .sha256 文件内容；None 表示没有（404）
        self.requests: list[str] = []

    def release_json(self, tag: str = "v0.4.0", *, digest: bool = True, sha_file: bool = False) -> dict:
        name = f"AramHexHelper-{tag}-win64.zip"
        asset = {"name": name, "size": len(self.payload), "browser_download_url": f"{DOWNLOAD}/{tag}/{name}"}
        if digest:
            asset["digest"] = "sha256:" + sha(self.payload)
        assets = [asset]
        if sha_file:
            assets.append({"name": name + ".sha256", "size": 100,
                           "browser_download_url": f"{DOWNLOAD}/{tag}/{name}.sha256"})
        return {"tag_name": tag, "html_url": f"https://github.com/HHCreator/aram-hextech-helper/releases/tag/{tag}",
                "published_at": "2026-12-20T01:02:03Z", "body": "## 新增\n- 在线更新", "assets": assets}

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url == update.API_LATEST:
            if self.api_status != 200:
                return httpx.Response(self.api_status, headers=self.api_headers, text="nope")
            return httpx.Response(200, json=self.api)
        if url == update.PAGE_LATEST:
            location = f"https://github.com/HHCreator/aram-hextech-helper/releases/tag/{self.latest_tag}"
            return httpx.Response(self.page_status, headers={"location": location} if self.page_status == 302 else {})
        if url.endswith(".sha256"):
            if self.sha_file is None:
                return httpx.Response(404, text="Not Found")
            return httpx.Response(200, text=self.sha_file)
        if url.endswith(".zip"):
            return httpx.Response(200, content=self.payload, headers={"content-length": str(len(self.payload))})
        return httpx.Response(404)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler), follow_redirects=True)


# ---- 版本号 ------------------------------------------------------------------


def test_versions_compare_as_numbers():
    assert update.parse_version("v0.3.10") == (0, 3, 10)
    assert update.parse_version("0.4.0") == update.parse_version("0.4")
    assert update.parse_version("v1.0-beta") is None
    assert update.is_newer("0.3.10", "0.3.9")
    assert update.is_newer("v0.4.0", "0.3.3")
    assert not update.is_newer("0.3.3", "0.3.3")
    assert not update.is_newer("0.3.2", "0.3.3")
    assert not update.is_newer("garbage", "0.3.3")


# ---- 最新版本 ----------------------------------------------------------------


def test_parse_real_release_uses_github_digest():
    release = update.parse_release(API_V033)
    assert release.version == "0.3.3" and release.tag == "v0.3.3"
    assert release.published == "2026-12-09"
    assert release.page_url.endswith("/releases/tag/v0.3.3")
    assert release.notes.startswith("## 新增")
    asset = release.asset
    assert asset.name == "AramHexHelper-v0.3.3-win64.zip"
    assert asset.size == 116425004
    assert asset.sha256 == "3024e44c3d38b322bd01d5c5b66db4a222993b941c8681ebc99b3c4e214a2b04"
    assert asset.sha256_url is None   # v0.3.3 发布时还没有 .sha256 文件
    assert release.source == "api"


def test_parse_release_finds_the_sha256_file_and_ignores_foreign_downloads():
    data = FakeGitHub().release_json("v0.4.0", sha_file=True)
    data["assets"].insert(0, {"name": "AramHexHelper-v0.4.0-win64.zip",
                              "browser_download_url": "https://evil.example/AramHexHelper-v0.4.0-win64.zip"})
    asset = update.parse_release(data).asset
    assert asset.url.startswith(DOWNLOAD + "/v0.4.0/")
    assert asset.sha256_url == asset.url + ".sha256"


def test_parse_release_rejects_strange_tags():
    with pytest.raises(UpdateError):
        update.parse_release({"tag_name": "nightly"})


def test_fetch_latest_from_api():
    gh = FakeGitHub()
    gh.api = gh.release_json("v0.4.0")
    with gh.client() as http:
        release = update.fetch_latest(http)
    assert release.version == "0.4.0" and release.asset.sha256 == sha(gh.payload)
    assert release.newer_than("0.3.3") and not release.newer_than("0.4.0")


def test_fetch_latest_falls_back_to_the_release_page_when_rate_limited():
    gh = FakeGitHub()
    gh.api_status = 403
    gh.api_headers = {"x-ratelimit-remaining": "0"}
    gh.latest_tag = "v0.4.1"
    with gh.client() as http:
        release = update.fetch_latest(http)
    assert release.source == "page" and release.version == "0.4.1" and release.notes == ""
    assert release.asset.url == f"{DOWNLOAD}/v0.4.1/AramHexHelper-v0.4.1-win64.zip"
    assert release.asset.sha256_url == release.asset.url + ".sha256"
    assert release.asset.sha256 is None
    # 没有真的跟着跳转去下载网页
    assert not any("/releases/tag/" in url for url in gh.requests)


def test_fetch_latest_reports_both_failures():
    gh = FakeGitHub()
    gh.api_status = 403
    gh.api_headers = {"x-ratelimit-remaining": "0"}
    gh.page_status = 500
    with gh.client() as http, pytest.raises(UpdateError) as info:
        update.fetch_latest(http)
    text = str(info.value)
    assert "api.github.com" in text and "查询次数" in text and "github.com：" in text


def test_fetch_latest_offline():
    def offline(request):
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=request)

    with httpx.Client(transport=httpx.MockTransport(offline)) as http, pytest.raises(UpdateError) as info:
        update.fetch_latest(http)
    assert "连不上" in str(info.value)


# ---- 校验值 ------------------------------------------------------------------


def _asset(gh: FakeGitHub, *, digest: str | None, sha_url: bool) -> Asset:
    url = f"{DOWNLOAD}/v0.4.0/AramHexHelper-v0.4.0-win64.zip"
    return Asset("AramHexHelper-v0.4.0-win64.zip", url, len(gh.payload), digest, url + ".sha256" if sha_url else None)


def test_sha256_from_github_digest_or_file():
    gh = FakeGitHub()
    good = sha(gh.payload)
    with gh.client() as http:
        assert update.expected_sha256(http, _asset(gh, digest=good, sha_url=False)) == good
        gh.sha_file = f"{good.upper()}  AramHexHelper-v0.4.0-win64.zip\n"
        assert update.expected_sha256(http, _asset(gh, digest=None, sha_url=True)) == good
        assert update.expected_sha256(http, _asset(gh, digest=good, sha_url=True)) == good
        gh.sha_file = None   # 校验文件不存在，但有 GitHub 的 digest
        assert update.expected_sha256(http, _asset(gh, digest=good, sha_url=True)) == good


def test_sha256_missing_or_conflicting_refuses():
    gh = FakeGitHub()
    with gh.client() as http:
        with pytest.raises(UpdateError, match="没有附带校验值"):
            update.expected_sha256(http, _asset(gh, digest=None, sha_url=True))
        gh.sha_file = "0" * 64
        with pytest.raises(UpdateError, match="对不上"):
            update.expected_sha256(http, _asset(gh, digest=sha(gh.payload), sha_url=True))
        gh.sha_file = "<html>blocked</html>"
        with pytest.raises(UpdateError, match="格式不对"):
            update.expected_sha256(http, _asset(gh, digest=None, sha_url=True))


# ---- 下载 --------------------------------------------------------------------


def test_download_checks_size_and_hash(tmp_path):
    gh = FakeGitHub()
    asset = _asset(gh, digest=None, sha_url=False)
    seen = []
    with gh.client() as http:
        path = update.download(http, asset, tmp_path, sha(gh.payload), progress=lambda d, t: seen.append((d, t)))
    assert path.read_bytes() == gh.payload and path.name == asset.name
    assert seen[-1] == (len(gh.payload), len(gh.payload))
    assert not list(tmp_path.glob("*.part"))


def test_download_with_wrong_hash_leaves_nothing(tmp_path):
    gh = FakeGitHub()
    with gh.client() as http, pytest.raises(UpdateError, match="校验值对不上"):
        update.download(http, _asset(gh, digest=None, sha_url=False), tmp_path, "0" * 64)
    assert list(tmp_path.iterdir()) == []


def test_download_with_wrong_size_leaves_nothing(tmp_path):
    gh = FakeGitHub()
    asset = Asset("a.zip", f"{DOWNLOAD}/v0.4.0/a.zip", len(gh.payload) + 1)
    with gh.client() as http, pytest.raises(UpdateError, match="大小不对"):
        update.download(http, asset, tmp_path, sha(gh.payload))
    assert list(tmp_path.iterdir()) == []


def test_download_can_be_cancelled(tmp_path):
    gh = FakeGitHub()
    with gh.client() as http, pytest.raises(update.Cancelled):
        update.download(http, _asset(gh, digest=None, sha_url=False), tmp_path, sha(gh.payload), cancelled=lambda: True)
    assert list(tmp_path.iterdir()) == []


# ---- 解压 --------------------------------------------------------------------


def test_extract_strips_the_top_folder(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip())
    target = update.extract(archive, tmp_path / "new")
    assert (target / "AramHexHelper.exe").read_bytes() == b"MZ new exe"
    assert (target / "_internal" / "aram_helper" / "assets" / "update.ps1").exists()
    assert (target / "使用说明.txt").read_text(encoding="utf-8") == "新版本"


@pytest.mark.parametrize("bad", ["AramHexHelper/../evil.txt", "/etc/evil", "C:/evil", "AramHexHelper\\..\\evil",
                                 "AramHexHelper/./x"])
def test_extract_refuses_paths_that_escape(tmp_path, bad):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("AramHexHelper/AramHexHelper.exe", b"x")
        z.writestr("AramHexHelper/_internal/aram_helper/x", b"x")
        z.writestr(bad, b"x")
    archive = tmp_path / "a.zip"
    archive.write_bytes(buf.getvalue())
    with pytest.raises(UpdateError, match="不安全"):
        update.extract(archive, tmp_path / "new")
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path / "new").exists()


def test_extract_refuses_other_archives(tmp_path):
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip(root="Other"))
    with pytest.raises(UpdateError, match="结构不对"):
        update.extract(archive, tmp_path / "new")
    archive.write_bytes(make_zip({"readme.txt": b"x"}))
    with pytest.raises(UpdateError, match="不像是这个程序"):
        update.extract(archive, tmp_path / "new")
    archive.write_bytes(b"not a zip")
    with pytest.raises(UpdateError, match="打不开"):
        update.extract(archive, tmp_path / "new")


def test_extract_refuses_paths_too_long_for_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(update.sys, "platform", "win32")
    archive = tmp_path / "a.zip"
    archive.write_bytes(make_zip())
    deep = tmp_path / ("x" * 250)
    with pytest.raises(UpdateError, match="路径太长"):
        update.extract(archive, deep)


def test_real_release_zip_layout_is_accepted(tmp_path):
    """发布流程 release 一步打 zip 的方式（每个文件、每个文件夹都写进去，外面一层 AramHexHelper）。"""
    dist = tmp_path / "dist" / "AramHexHelper"
    (dist / "_internal" / "aram_helper" / "assets").mkdir(parents=True)
    (dist / "AramHexHelper.exe").write_bytes(b"MZ")
    (dist / "_internal" / "aram_helper" / "assets" / "update.ps1").write_bytes(b"x")
    (dist / "卸载.bat").write_bytes(b"x")
    archive = tmp_path / "AramHexHelper-v0.4.0-win64.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(dist.rglob("*")):
            z.write(path, Path("AramHexHelper") / path.relative_to(dist))
    target = update.extract(archive, tmp_path / "new")
    assert sorted(p.name for p in target.iterdir()) == sorted(["AramHexHelper.exe", "_internal", "卸载.bat"])


# ---- 准备新版本 --------------------------------------------------------------


def _release(gh: FakeGitHub) -> Release:
    return update.parse_release(gh.release_json("v0.4.0"))


def test_prepare_downloads_checks_and_self_tests(tmp_path):
    gh = FakeGitHub()
    app = tmp_path / "app"
    (app / "_update" / "old").mkdir(parents=True)   # 上次没弄完留下的
    (app / "_update" / "old" / "junk").write_text("x", encoding="utf-8")
    stages, tested, signed = [], [], []

    def fake_self_test(exe, report, **kwargs):
        tested.append(exe)

    def fake_signature(current, new):
        signed.append((current, new))
        return ""

    with gh.client() as http:
        prepared = update.prepare(_release(gh), app, http=http, current_exe=app / "AramHexHelper.exe",
                                  progress=lambda stage, done, total: stages.append(stage),
                                  self_test=fake_self_test, check_signature=fake_signature)
    staged = app / "_update" / "new"
    assert prepared.staged == staged and prepared.release.version == "0.4.0"
    assert (staged / "AramHexHelper.exe").read_bytes() == b"MZ new exe"
    assert not (app / "_update" / "old").exists()
    assert not list((app / "_update").glob("*.zip*"))          # 解压完 zip 就删了
    assert tested == [staged / "AramHexHelper.exe"]
    assert signed == [(app / "AramHexHelper.exe", staged / "AramHexHelper.exe")]
    assert stages[0] == "check" and "download" in stages and "extract" in stages and stages[-1] == "selftest"
    assert any("SHA256" in note for note in prepared.notes) and "新版本自检通过" in prepared.notes


def test_prepare_failure_removes_everything(tmp_path):
    gh = FakeGitHub()
    app = tmp_path / "app"
    app.mkdir()

    def failing_self_test(exe, report, **kwargs):
        raise UpdateError("新版本在这台电脑上自检没通过")

    with gh.client() as http, pytest.raises(UpdateError, match="自检没通过"):
        update.prepare(_release(gh), app, http=http, self_test=failing_self_test)
    assert not (app / "_update").exists()


def test_prepare_cancelled_removes_everything(tmp_path):
    gh = FakeGitHub()
    app = tmp_path / "app"
    app.mkdir()
    with gh.client() as http, pytest.raises(update.Cancelled):
        update.prepare(_release(gh), app, http=http, cancelled=lambda: True, self_test=lambda *a, **k: None)
    assert not (app / "_update").exists()


def test_prepare_explains_a_folder_that_cannot_be_written(tmp_path):
    gh = FakeGitHub()
    app = tmp_path / "app"
    app.write_text("not a folder", encoding="utf-8")   # 在它下面建 _update 会失败，就像 Program Files 里没有权限
    with gh.client() as http, pytest.raises(UpdateError, match="不能写入") as info:
        update.prepare(_release(gh), app, http=http, self_test=lambda *a, **k: None)
    assert "管理员" in str(info.value)
    assert gh.requests == []   # 还没下载


def test_prepare_checks_free_space(tmp_path, monkeypatch):
    gh = FakeGitHub()
    app = tmp_path / "app"
    app.mkdir()
    monkeypatch.setattr(update.shutil, "disk_usage", lambda path: type("U", (), {"free": 10})())
    with gh.client() as http, pytest.raises(UpdateError, match="空间不够"):
        update.prepare(_release(gh), app, http=http, self_test=lambda *a, **k: None)
    assert not (app / "_update").exists()


def test_prepare_without_checksum_downloads_nothing(tmp_path):
    gh = FakeGitHub()
    app = tmp_path / "app"
    app.mkdir()
    release = update.parse_release(gh.release_json("v0.4.0", digest=False))
    with gh.client() as http, pytest.raises(UpdateError, match="没有附带校验值"):
        update.prepare(release, app, http=http, self_test=lambda *a, **k: None)
    assert not any(url.endswith(".zip") for url in gh.requests)
    assert not (app / "_update").exists()


# ---- 自检、签名 --------------------------------------------------------------


class FakeProc:
    def __init__(self, codes):
        self.codes = list(codes)
        self.killed = False

    def poll(self):
        return self.codes.pop(0) if self.codes else None

    def kill(self):
        self.killed = True

    def wait(self):
        return -9


def test_self_test_runs_new_exe_with_a_report_file(tmp_path, monkeypatch):
    monkeypatch.setenv(update.ENV_UPDATED_FROM, "0.3.3")
    calls = []

    def popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return FakeProc([None, 0])

    exe = tmp_path / "new" / "AramHexHelper.exe"
    update.self_test(exe, tmp_path / "report.txt", popen=popen, sleep=lambda s: None)
    (cmd, kwargs), = calls
    assert cmd == [str(exe), "--self-test"]
    assert kwargs["env"]["ARAM_HELPER_SELFTEST_REPORT"] == str(tmp_path / "report.txt")
    assert update.ENV_UPDATED_FROM not in kwargs["env"]
    assert kwargs["cwd"] == str(exe.parent)


def test_self_test_failure_shows_the_report(tmp_path):
    report = tmp_path / "report.txt"
    report.write_text("版本 0.4.0\n自检失败：\nImportError: DLL load failed", encoding="utf-8")
    with pytest.raises(UpdateError) as info:
        update.self_test(tmp_path / "x.exe", report, popen=lambda cmd, **k: FakeProc([1]), sleep=lambda s: None)
    assert "退出码 1" in str(info.value) and "DLL load failed" in str(info.value)


def test_self_test_timeout_kills_it(tmp_path):
    proc = FakeProc([])
    with pytest.raises(UpdateError, match="还没结束"):
        update.self_test(tmp_path / "x.exe", tmp_path / "r.txt", timeout=0, popen=lambda cmd, **k: proc,
                         sleep=lambda s: None)
    assert proc.killed


def test_signature_check_only_when_current_exe_is_signed(tmp_path):
    current, new = tmp_path / "old.exe", tmp_path / "new.exe"
    foundation = "CN=SignPath Foundation, O=SignPath Foundation, C=US"
    sigs = {current: ("NotSigned", ""), new: ("NotSigned", "")}
    assert update.check_signature(current, new, signature=sigs.__getitem__) == ""
    sigs[current] = ("Valid", foundation)
    with pytest.raises(UpdateError, match="没有有效签名"):
        update.check_signature(current, new, signature=sigs.__getitem__)
    sigs[new] = ("Valid", "CN=Someone Else")
    with pytest.raises(UpdateError, match="签名者"):
        update.check_signature(current, new, signature=sigs.__getitem__)
    sigs[new] = ("Valid", foundation)
    assert "SignPath Foundation" in update.check_signature(current, new, signature=sigs.__getitem__)


def test_signature_reads_powershell_output(tmp_path):
    class Result:
        stdout = "Valid|CN=SignPath Foundation, O=SignPath Foundation\r\n".encode()

    calls = []

    def run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return Result()

    assert update.signature(tmp_path / "a.exe", run=run) == ("Valid", "CN=SignPath Foundation, O=SignPath Foundation")
    (cmd, kwargs), = calls
    # 路径经环境变量传过去，不拼进命令里（中文、空格、引号都不用转义）
    assert kwargs["env"]["ARAM_HELPER_SIGNED_FILE"] == str(tmp_path / "a.exe")
    assert str(tmp_path) not in " ".join(cmd)


# ---- 启动更新脚本 ------------------------------------------------------------


def _script_params() -> set[str]:
    text = SCRIPT.read_text(encoding="utf-8-sig")
    block = re.search(r"param\((.*?)\n\)", text, re.S).group(1)
    return set(re.findall(r"\$(\w+)", block))


def test_command_matches_the_script_parameters(tmp_path):
    cmd = update.command(tmp_path / "u.ps1", Path(r"C:\Games\AramHexHelper"), 1234, "0.3.3", "0.4.0", "ps.exe")
    assert cmd[0] == "ps.exe"
    assert cmd[cmd.index("-File") + 1] == str(tmp_path / "u.ps1")
    assert cmd[cmd.index("-AppDir") + 1] == r"C:\Games\AramHexHelper"
    assert cmd[cmd.index("-WaitPid") + 1] == "1234"
    assert cmd[cmd.index("-FromVersion") + 1] == "0.3.3"
    assert cmd[cmd.index("-ToVersion") + 1] == "0.4.0"
    assert cmd[cmd.index("-Lang") + 1] == i18n.language()   # 结果窗口和新版本用程序现在的界面语言
    assert "-Silent" not in cmd and "-NoLaunch" not in cmd   # 用户要看到结果，更新完要自动打开
    params = _script_params()
    for arg in cmd[cmd.index("-File") + 2:]:
        if arg.startswith("-"):
            assert arg[1:] in params, arg


def test_launch_copies_script_to_temp(tmp_path, monkeypatch):
    monkeypatch.setattr(update.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv(update.ENV_UPDATED_FROM, "0.3.2")
    calls = []

    class Proc:
        pid = 0

    def popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return Proc()

    app = tmp_path / "AramHexHelper"
    update.launch(app, "0.4.0", 42, from_version="0.3.3", popen=popen)
    (cmd, kwargs), = calls
    script = tmp_path / "aram-helper-update-42.ps1"
    assert script.read_bytes() == SCRIPT.read_bytes()
    assert cmd[cmd.index("-File") + 1] == str(script)
    assert cmd[cmd.index("-AppDir") + 1] == str(app)
    assert cmd[cmd.index("-FromVersion") + 1] == "0.3.3"
    assert kwargs["cwd"] == str(tmp_path)
    assert update.ENV_UPDATED_FROM not in kwargs["env"]


def test_take_updated_from_clears_the_variable(monkeypatch):
    monkeypatch.setenv(update.ENV_UPDATED_FROM, "0.3.3")
    assert update.take_updated_from() == "0.3.3"
    assert update.take_updated_from() is None
    monkeypatch.setenv(update.ENV_UPDATED_FROM, "")
    assert update.take_updated_from() is None


def test_clean_removes_the_update_folder(tmp_path):
    (tmp_path / "_update" / "new" / "_internal").mkdir(parents=True)
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8")
    assert update.clean(tmp_path)
    assert not (tmp_path / "_update").exists() and (tmp_path / "keep.txt").exists()
    assert update.clean(tmp_path)


# ---- 脚本和发布流程 ----------------------------------------------------------


def test_script_is_utf8_with_bom_and_crlf():
    data = SCRIPT.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    data.decode("utf-8")
    assert update.script_bytes() == data


def test_script_stays_inside_the_app_folder():
    script = SCRIPT.read_text(encoding="utf-8-sig")
    lowered = script.lower()
    for word in ("riot games", "league of legends", "hklm", "localmachine", "runas", "-verb", "registry"):
        assert word not in lowered, word
    # 只在同一个文件夹里改名：旧的进 _update\old，新的从 _update\new 来
    assert "Join-Path $AppDir '_update'" in script
    assert "[System.IO.Directory]::Move" in script and "[System.IO.File]::Move" in script
    # 成功后告诉新版本更新前的版本号
    assert f"$env:{update.ENV_UPDATED_FROM}" in script


SMART_DOUBLE = "\u201c\u201d\u201e"   # “ ” „
SMART_SINGLE = "\u2018\u2019\u201a\u201b"   # ‘ ’ ‚ ‛


def smart_quote_problems(text: str) -> list[tuple[int, str]]:
    """PowerShell 把中文双引号“”当成英文双引号、中文单引号‘’当成英文单引号：写在同一种字符串里会把字符串提前截断
    （2026-12-10 更新脚本就因为这个在 Windows 上解析失败）。返回出问题的 (行号, 行)。"""
    problems = []
    state = None   # None：不在字符串里；'"' / "'"：在哪种字符串里（字符串可以跨行）
    in_block = False
    for no, line in enumerate(text.splitlines(), 1):
        i = 0
        while i < len(line):
            ch = line[i]
            if in_block:
                if line.startswith("#>", i):
                    in_block = False
                    i += 1
            elif state is None:
                if line.startswith("<#", i):
                    in_block = True
                    i += 1
                elif ch == "#":
                    break
                elif ch in "\"'":
                    state = ch
            elif state == '"':
                if ch == "`":
                    i += 1
                elif ch == '"':
                    state = None
                elif ch in SMART_DOUBLE:
                    problems.append((no, line.strip()))
            elif ch == "'":
                state = None
            elif ch in SMART_SINGLE:
                problems.append((no, line.strip()))
            i += 1
    return list(dict.fromkeys(problems))   # 一行只报一次


def test_smart_quote_checker_finds_the_real_bug():
    bad = 'Show-Box ("恢复了。" +\n          "再点一次\u201c检查更新\u201d。") \'Warning\''
    assert smart_quote_problems(bad) == [(2, '"再点一次\u201c检查更新\u201d。") \'Warning\'')]
    good = "$t = '再点一次\u201c检查更新\u201d'  # 注释里\u201c随便\u201d写\n<# 块注释 \u201c也行\u201d #>\nShow-Box \"$t`n\""
    assert smart_quote_problems(good) == []


@pytest.mark.parametrize("script", sorted([*ROOT.glob("src/aram_helper/assets/*.ps1"), *ROOT.glob("packaging/*.ps1")]),
                         ids=lambda p: p.name)
def test_powershell_strings_have_no_smart_quotes(script):
    assert smart_quote_problems(script.read_text(encoding="utf-8-sig")) == []


@pytest.mark.parametrize("script", sorted([*ROOT.glob("src/aram_helper/assets/*.ps1"), *ROOT.glob("packaging/*.ps1")]),
                         ids=lambda p: p.name)
def test_powershell_variables_are_not_glued_to_chinese(script):
    """PowerShell 的变量名可以有中文：\"$name的\" 会被当成变量 $name的，要写成 \"$($name)的\"。"""
    glued = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*(?=[\u3400-\u9fff\uf900-\ufaff])")
    lines = script.read_text(encoding="utf-8-sig").splitlines()
    assert [line for line in lines if not line.lstrip().startswith("#") and glued.search(line)] == []


@pytest.mark.parametrize("script", sorted([*ROOT.glob("src/aram_helper/assets/*.ps1"), *ROOT.glob("packaging/*.ps1")]),
                         ids=lambda p: p.name)
def test_powershell_variables_are_not_followed_by_a_colon(script):
    """\"$name: x\" 在 PowerShell 里是语法错误（冒号前面的会被当成 env: 那样的驱动器名），要写成 \"$($name): x\"。"""
    scoped = r"(?!(?:env|script|global|local|private|using|function|variable|alias):)"
    colon = re.compile(r"\$" + scoped + r"[A-Za-z_][A-Za-z0-9_]*:(?!:)")
    lines = script.read_text(encoding="utf-8-sig").splitlines()
    assert [line for line in lines if not line.lstrip().startswith("#") and colon.search(line)] == []


def test_uninstaller_removes_leftover_update_folder():
    assert "Join-Path $AppDir '_update'" in UNINSTALL.read_text(encoding="utf-8-sig")


def test_release_publishes_a_sha256_file_next_to_the_zip():
    workflow = BUILD.read_text(encoding="utf-8")
    assert 'zip="AramHexHelper-${GITHUB_REF_NAME}-win64.zip"' in workflow
    assert update.asset_name("v0.4.0") == "AramHexHelper-v0.4.0-win64.zip"
    assert '"$zip.sha256"' in workflow
