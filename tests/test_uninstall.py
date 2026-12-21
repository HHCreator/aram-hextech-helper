"""卸载：脚本文件的格式、程序里启动脚本的方式。

脚本本身在 Windows 上由 GitHub Actions 实际跑一遍（packaging/test_uninstall.ps1）。
"""

from __future__ import annotations

import re
from pathlib import Path

from aram_helper import i18n, uninstall

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "src" / "aram_helper" / "assets" / "uninstall.ps1"
BAT = ROOT / "packaging" / "uninstall.bat"
SHORTCUT_BAT = ROOT / "packaging" / "create-shortcuts.bat"
README = ROOT / "packaging" / "README-dist.txt"
SPEC = ROOT / "packaging" / "AramHexHelper.spec"


def test_script_is_utf8_with_bom():
    # Windows PowerShell 5.1 读没有 BOM 的脚本时按系统代码页解码，中文会变乱码
    data = SCRIPT.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    data.decode("utf-8")
    assert uninstall.script_bytes() == data


def test_bat_is_ascii_and_calls_bundled_script():
    text = BAT.read_bytes().decode("ascii")   # cmd 按系统代码页读 .bat，只能是 ASCII
    assert r"_internal\aram_helper\assets\uninstall.ps1" in text
    assert '-AppDir "%APPDIR%."' in text       # 结尾的 \" 会被当成转义的引号
    assert 'cd /d "%TEMP%"' in text             # 先离开程序文件夹，不然删不掉


def test_shortcut_bat_is_ascii_and_calls_the_exe():
    data = SHORTCUT_BAT.read_bytes()
    text = data.decode("ascii")
    assert 'start "" "%EXE%" --create-shortcuts %*' in text   # start：黑窗口马上关掉
    assert "%~dp0AramHexHelper.exe" in text


def test_script_removes_our_shortcuts():
    script = SCRIPT.read_text(encoding="utf-8-sig")
    # 程序建的快捷方式在当前用户的桌面和“开始”菜单（见 shortcuts.py），卸载脚本要找这两个地方
    assert "GetFolderPath('Desktop')" in script and "GetFolderPath('Programs')" in script


def test_script_deletes_only_what_the_spec_ships():
    spec = SPEC.read_text(encoding="utf-8")
    shipped = set(re.findall(r'"([^"]+\.(?:bat|txt))", "(?:ascii|utf-8-sig)"', spec))
    assert shipped == {"创建快捷方式.bat", "卸载.bat", "使用说明.txt"}
    script = SCRIPT.read_text(encoding="utf-8-sig")
    own = re.search(r"\$OwnFiles = @\(([^)]*)\)", script).group(1)
    assert set(re.findall(r"'([^']+)'", own)) == shipped
    assert "$ExeName" in own
    # 两个 exe：大乱斗助手和一起打包的云顶之弈助手
    exes = set(re.findall(r'^\s*name="([^"]+)",$', spec, flags=re.M))
    assert exes == {"AramHexHelper", "TftHelper"}
    assert "$ExeName = 'AramHexHelper.exe'" in script and "$TftExeName = 'TftHelper.exe'" in script
    assert "$TftExeName" in own


def test_script_cleans_only_the_tft_helpers_own_data(monkeypatch, tmp_path):
    script = SCRIPT.read_text(encoding="utf-8-sig")
    # 和 tft_helper.settings.data_dir() 一致：只删设置和图标缓存，文件夹空了才删
    assert "Join-Path $env:LOCALAPPDATA 'tft-helper'" in script
    assert "'settings.json', 'settings.tmp', 'icons'" in script
    assert "[void](Remove-IfEmpty $tftData)" in script
    from tft_helper import settings
    monkeypatch.delenv("TFT_HELPER_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert settings.data_dir() == tmp_path / "tft-helper"
    assert settings.Settings.default().path == tmp_path / "tft-helper" / "settings.json"
    app_source = (ROOT / "src" / "tft_helper" / "ui" / "app.py").read_text(encoding="utf-8")
    assert 'data_dir() / "icons"' in app_source


def test_script_never_targets_game_or_machine_wide_places():
    script = SCRIPT.read_text(encoding="utf-8-sig")
    lowered = script.lower()
    for word in ("riot games", "league of legends", "hklm", "localmachine", "runas", "_mei"):
        assert word not in lowered, word
    # 注册表只动当前用户
    assert "[Microsoft.Win32.Registry]::CurrentUser" in script
    # WScript.Shell 读不了系统代码页以外的字符（英文系统上的中文快捷方式），用 Shell.Application
    assert "-ComObject WScript.Shell" not in script


def test_readme_mentions_uninstall_and_smartscreen():
    text = README.read_bytes()
    assert text.startswith(b"\xef\xbb\xbf")
    body = text.decode("utf-8-sig")
    assert "卸载.bat" in body and "仍要运行" in body and "创建快捷方式.bat" in body


def test_command_waits_for_app_and_skips_question(tmp_path):
    cmd = uninstall.command(tmp_path / "u.ps1", Path(r"C:\Games\AramHexHelper"), 1234, "ps.exe")
    assert cmd[0] == "ps.exe"
    assert cmd[cmd.index("-File") + 1] == str(tmp_path / "u.ps1")
    assert cmd[cmd.index("-AppDir") + 1] == r"C:\Games\AramHexHelper"
    assert cmd[cmd.index("-WaitPid") + 1] == "1234"
    assert "-Yes" in cmd and "-CleanupScript" in cmd
    assert "-Silent" not in cmd   # 结果要弹窗告诉用户
    assert cmd[cmd.index("-Lang") + 1] == i18n.language()   # 用程序现在的界面语言


def test_command_passes_the_interface_language(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "_current", i18n.EN)
    cmd = uninstall.command(tmp_path / "u.ps1", Path(r"C:\Games\AramHexHelper"), 1234, "ps.exe")
    assert cmd[cmd.index("-Lang") + 1] == "en-US"


def test_command_matches_the_script_parameters(tmp_path):
    text = SCRIPT.read_text(encoding="utf-8-sig")
    params = set(re.findall(r"\$(\w+)", re.search(r"param\((.*?)\n\)", text, re.S).group(1)))
    cmd = uninstall.command(tmp_path / "u.ps1", Path(r"C:\Games\AramHexHelper"), 1234, "ps.exe")
    for arg in cmd[cmd.index("-File") + 2:]:
        if arg.startswith("-"):
            assert arg[1:] in params, arg


def test_launch_copies_script_to_temp_and_starts_outside_app_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(uninstall.tempfile, "gettempdir", lambda: str(tmp_path))
    calls = []

    class FakeProc:
        pid = 0

    def fake_popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return FakeProc()

    folder = tmp_path / "AramHexHelper"
    uninstall.launch(folder, 42, popen=fake_popen)
    (cmd, kwargs), = calls
    script = tmp_path / "aram-helper-uninstall-42.ps1"
    assert script.read_bytes() == SCRIPT.read_bytes()
    assert cmd[cmd.index("-File") + 1] == str(script)
    assert cmd[cmd.index("-AppDir") + 1] == str(folder)
    assert kwargs["cwd"] == str(tmp_path)


def test_app_folder_only_when_frozen(monkeypatch, tmp_path):
    assert uninstall.app_folder() is None
    exe = tmp_path / "AramHexHelper.exe"
    monkeypatch.setattr(uninstall.sys, "frozen", True, raising=False)
    monkeypatch.setattr(uninstall.sys, "executable", str(exe))
    assert uninstall.app_folder() == tmp_path.resolve()
