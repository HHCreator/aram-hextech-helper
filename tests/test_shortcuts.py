"""快捷方式：创建、识别指向、替换同名的旧快捷方式、只删自己的。

在 Windows 上（CI 的 windows-latest）建的是真正的 .lnk 快捷方式，在 Linux 上 Qt 建的是符号链接，
两边走的是同一套代码。打包后的 exe 和“创建快捷方式.bat”另外在 packaging/test_uninstall.ps1 里实际跑一遍。
"""

from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore", reason="没有可用的 Qt", exc_type=ImportError)

from aram_helper import shortcuts  # noqa: E402
from aram_helper.shortcuts import DESKTOP, LINK_NAME, MISSING, OTHER, OURS, START_MENU, Shortcuts  # noqa: E402


@pytest.fixture
def places(tmp_path):
    """假的程序文件夹（路径带中文和空格）、桌面和开始菜单。"""
    app = tmp_path / "海克斯 助手 (测试)"
    app.mkdir()
    exe = app / "AramHexHelper.exe"
    exe.write_bytes(b"MZ")
    folders = {DESKTOP: tmp_path / "Desktop", START_MENU: tmp_path / "Start Menu" / "Programs"}
    folders[DESKTOP].mkdir()
    return exe, folders


def make(places, **kwargs) -> Shortcuts:
    exe, folders = places
    kwargs.setdefault("from_shortcut", False)
    return Shortcuts(exe, folders, **kwargs)


def test_create_and_remove(places):
    exe, folders = places
    s = make(places)
    assert s.states() == {DESKTOP: MISSING, START_MENU: MISSING}
    link = s.create(DESKTOP)
    assert link == folders[DESKTOP] / LINK_NAME
    assert os.path.lexists(link)
    if sys.platform == "win32":
        assert not os.path.islink(link)   # 真正的 .lnk 文件，不是符号链接
    assert s.state(DESKTOP) == OURS
    assert s.create(DESKTOP) == link       # 已经有了再建一次没关系
    # 开始菜单的文件夹不存在时自己建出来
    s.create(START_MENU)
    assert s.states() == {DESKTOP: OURS, START_MENU: OURS}
    assert s.remove(DESKTOP) is True
    assert not os.path.lexists(link)
    assert s.remove(DESKTOP) is False
    assert s.states() == {DESKTOP: MISSING, START_MENU: OURS}


def test_link_to_another_copy_is_other_and_gets_replaced(places, tmp_path):
    exe, folders = places
    old = tmp_path / "旧版本" / "AramHexHelper.exe"
    old.parent.mkdir()
    old.write_bytes(b"MZ")
    Shortcuts(old, folders, from_shortcut=False).create(DESKTOP)

    s = make(places)
    assert s.state(DESKTOP) == OTHER
    assert s.remove(DESKTOP) is False          # 不是指向这里的，不删
    assert os.path.lexists(folders[DESKTOP] / LINK_NAME)
    assert s.should_offer()
    s.create(DESKTOP)                          # 用户点“改成这一个”
    assert s.state(DESKTOP) == OURS
    assert Shortcuts(old, folders, from_shortcut=False).state(DESKTOP) == OTHER


@pytest.fixture
def english():
    from aram_helper import i18n

    i18n.set_language(i18n.EN)
    yield
    i18n.set_language(i18n.ZH)


def test_english_interface_uses_english_name(places, english):
    exe, folders = places
    s = make(places)
    link = s.create(DESKTOP)
    assert link == folders[DESKTOP] / "ARAM Mayhem Helper.lnk"
    assert s.state(DESKTOP) == OURS
    assert not os.path.lexists(folders[DESKTOP] / LINK_NAME)


def test_shortcut_made_in_the_other_language_still_counts(places):
    """换过语言：原来的中文名字快捷方式指向这里，就算已经有了；删的时候两个名字都删。"""
    from aram_helper import i18n

    exe, folders = places
    s = make(places)
    zh_link = s.create(DESKTOP)
    i18n.set_language(i18n.EN)
    try:
        assert s.state(DESKTOP) == OURS and not s.should_offer()
        assert s.create(DESKTOP) == zh_link            # 不再多建一个英文名字的
        en_link = folders[DESKTOP] / shortcuts.LINK_NAMES[i18n.EN]
        from PySide6.QtCore import QFile

        assert QFile.link(str(exe), str(en_link))      # 两个名字都有
        assert s.remove(DESKTOP) is True
        assert not os.path.lexists(zh_link) and not os.path.lexists(en_link)
    finally:
        i18n.set_language(i18n.ZH)


def test_offer_only_when_there_is_no_way_to_open_it_yet(places):
    s = make(places)
    assert s.should_offer()
    s.create(START_MENU)
    assert not s.should_offer()               # 开始菜单里已经有了
    s.remove(START_MENU)
    assert not make(places, from_shortcut=True).should_offer()   # 从快捷方式（比如任务栏）打开的


def test_running_from_source_does_nothing(tmp_path):
    s = Shortcuts(None, {DESKTOP: tmp_path}, from_shortcut=False)
    assert not s.available
    assert s.states() is None
    assert not s.should_offer()
    with pytest.raises(shortcuts.ShortcutError):
        s.create(DESKTOP)
    assert s.remove(DESKTOP) is False
    assert list(tmp_path.iterdir()) == []


def test_unknown_folder_is_an_error_not_a_crash(places):
    exe, _ = places
    s = Shortcuts(exe, {DESKTOP: None, START_MENU: None}, from_shortcut=False)
    assert s.states() == {DESKTOP: MISSING, START_MENU: MISSING}
    with pytest.raises(shortcuts.ShortcutError, match="找不到桌面"):
        s.create(DESKTOP)
    done, errors = s.create_all()
    assert done == [] and len(errors) == 2


def test_standard_folders_are_desktop_and_start_menu():
    folders = shortcuts.standard_folders()
    assert set(folders) == {DESKTOP, START_MENU}
    if sys.platform == "win32":
        appdata = os.environ["APPDATA"]
        assert os.path.normcase(str(folders[START_MENU])) == os.path.normcase(
            os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs"))


def test_command_line_quiet_creates_both(places, capsys):
    s = make(places)
    assert shortcuts.command_line([shortcuts.CLI_FLAG, shortcuts.QUIET_FLAG], s) == 0
    assert s.states() == {DESKTOP: OURS, START_MENU: OURS}
    out = capsys.readouterr().out
    assert "桌面和开始菜单" in out and "海克斯" in out


def test_command_line_reports_failures(places, capsys):
    exe, folders = places
    s = Shortcuts(exe, {DESKTOP: folders[DESKTOP], START_MENU: None}, from_shortcut=False)
    assert shortcuts.command_line([shortcuts.CLI_FLAG, shortcuts.QUIET_FLAG], s) == 1
    assert s.state(DESKTOP) == OURS
    assert "找不到开始菜单" in capsys.readouterr().out


def test_command_line_from_source(tmp_path):
    s = Shortcuts(None, {DESKTOP: tmp_path}, from_shortcut=False)
    assert shortcuts.command_line([shortcuts.CLI_FLAG, shortcuts.QUIET_FLAG], s) == 2


def test_main_entry_handles_the_flag(monkeypatch):
    from aram_helper import __main__

    seen = []
    monkeypatch.setattr(shortcuts, "command_line", lambda argv: seen.append(argv) or 0)
    assert __main__.main([shortcuts.CLI_FLAG, shortcuts.QUIET_FLAG]) == 0
    assert seen == [[shortcuts.CLI_FLAG, shortcuts.QUIET_FLAG]]


def test_launched_from_shortcut_is_safe_to_call():
    assert shortcuts.launched_from_shortcut() in (True, False)
