"""中英文切换：每一句界面文字都有英文，英文里没有漏掉的中文，模板里的变量两边一样。"""

from __future__ import annotations

import ast
import re
import string
from pathlib import Path

import pytest

from aram_helper import i18n
from aram_helper.i18n_en import EN

SRC = Path(__file__).resolve().parents[1] / "src" / "aram_helper"
# 中文字、中文标点、全角符号
CJK = re.compile("[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef\u201c\u201d\u2018\u2019]")
# 不翻译的文件：开发用的查询工具、命令行（只给开发看）、英文表本身
SKIP = {"kit", "__main__.py", "selftest.py", "i18n_en.py"}
# 标出“要翻译”的函数：第一个参数是中文原文（tr_for 是第二个）
MARKERS = {"tr": 0, "N_": 0, "tr_for": 1}
# 这些不是界面文字，不用翻译
ALLOWED = {
    "game/lcu.py": lambda text: "英雄联盟" in text,   # 国服客户端的安装路径
    "data/augment_index.py": lambda text: True,         # 认海克斯名称时忽略的标点
    "shortcuts.py": lambda text: text.endswith(".lnk"),   # 快捷方式的文件名（每种语言一个）
    "i18n.py": lambda text: text == "中文",               # 语言选项里每种语言用它自己的文字写
}


def _sources() -> list[Path]:
    return [p for p in sorted(SRC.rglob("*.py"))
            if not (set(p.relative_to(SRC).parts) & SKIP)]


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                found.add(id(body[0].value))
    return found


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _scan(path: Path) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(要翻译的原文, 没标出来的中文)。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = _docstrings(tree)
    marked: list[tuple[int, str]] = []
    marked_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name == "both" and node.args:   # 两种语言都写在代码里
                marked_ids.update(id(a) for a in node.args)
            index = MARKERS.get(name)
            if index is None or len(node.args) <= index:
                continue
            arg = node.args[index]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                marked.append((arg.lineno, arg.value))
                marked_ids.add(id(arg))
    allowed = ALLOWED.get(path.relative_to(SRC).as_posix(), lambda text: False)
    loose = [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value)
        and id(node) not in skip and id(node) not in marked_ids and not allowed(node.value)
    ]
    return marked, loose


def _fields(template: str) -> set[str]:
    names = {name for _, name, _, _ in string.Formatter().parse(template) if name is not None}
    return names | set(re.findall(r"%[sd]|%\.\d+f", template))


def test_every_chinese_text_is_marked_for_translation():
    """界面上会显示的中文都要经过 tr()（或先用 N_() 标出来），不能直接写在 f-string 里。"""
    problems = []
    for path in _sources():
        _, loose = _scan(path)
        problems += [f"{path.relative_to(SRC)}:{line}: {text!r}" for line, text in loose]
    assert not problems, "没有经过 tr() 的中文：\n" + "\n".join(problems)


def test_every_marked_text_has_english():
    missing = []
    for path in _sources():
        marked, _ = _scan(path)
        missing += [f"{path.relative_to(SRC)}:{line}: {text!r}" for line, text in marked if text not in EN]
    assert not missing, "缺英文：\n" + "\n".join(missing)


# 程序文件夹里这几个文件的名字是中文的（两种语言共用一个压缩包），英文里提到时照写
DIST_FILES = ("卸载.bat", "创建快捷方式.bat", "使用说明.txt")


def test_english_has_no_chinese_and_same_placeholders():
    bad = []
    for zh, en in EN.items():
        plain = en
        for name in DIST_FILES:
            plain = plain.replace(name, "")
        if CJK.search(plain):
            bad.append(f"英文里有中文：{zh!r} -> {en!r}")
        if _fields(zh) != _fields(en):
            bad.append(f"变量不一样：{zh!r} -> {en!r}")
    assert not bad, "\n".join(bad)


def test_no_unused_english():
    """删掉的句子，英文也删掉，免得越攒越多。"""
    used = {text for path in _sources() for _, text in _scan(path)[0]}
    unused = sorted(set(EN) - used)
    assert not unused, "没用到的英文：\n" + "\n".join(map(repr, unused))


# ---- 运行时 -----------------------------------------------------------------------


@pytest.fixture
def english():
    i18n.set_language(i18n.EN)
    yield
    i18n.set_language(i18n.ZH)


def test_tr_switches_language(english):
    assert i18n.tr("检查更新") == EN["检查更新"]
    assert i18n.tr_for(i18n.ZH, "检查更新") == "检查更新"
    i18n.set_language(i18n.ZH)
    assert i18n.tr("检查更新") == "检查更新"


def test_tr_fills_template(english):
    assert i18n.tr("已更新到 v{version}", version="0.3.3") == "Updated to v0.3.3"
    assert i18n.tr("客户端语言：%s") % "en_US" == "Client language: en_US"


def test_unknown_text_falls_back_to_chinese(english):
    assert i18n.tr("这一句没有英文") == "这一句没有英文"


def test_normalize():
    assert i18n.normalize("zh_CN") == i18n.ZH
    assert i18n.normalize("zh-TW") == i18n.ZH
    assert i18n.normalize("en") == i18n.EN
    assert i18n.normalize("EN-gb") == i18n.EN
    assert i18n.normalize("fr-FR") is None
    assert i18n.normalize("") is None


def test_startup_language_prefers_restart_env(monkeypatch):
    monkeypatch.setenv(i18n.ENV_LANG, "en-US")
    monkeypatch.setattr(i18n, "saved_language", lambda: i18n.ZH)
    assert i18n.startup_language() == i18n.EN
    assert i18n.ENV_LANG not in __import__("os").environ   # 用过就删掉


def test_startup_language_then_saved_then_system(monkeypatch):
    monkeypatch.delenv(i18n.ENV_LANG, raising=False)
    monkeypatch.setattr(i18n, "saved_language", lambda: i18n.EN)
    monkeypatch.setattr(i18n, "system_language", lambda: i18n.ZH)
    assert i18n.startup_language() == i18n.EN
    monkeypatch.setattr(i18n, "saved_language", lambda: None)
    assert i18n.startup_language() == i18n.ZH


def test_system_language_from_env(monkeypatch):
    if __import__("sys").platform == "win32":
        pytest.skip("Windows 上看的是显示语言")
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    assert i18n.system_language() == i18n.EN
    monkeypatch.setenv("LANG", "zh_CN.UTF-8")
    assert i18n.system_language() == i18n.ZH


# ---- 卸载 / 更新脚本（PowerShell）：每句提示都有英文 ---------------------------------

PS_SCRIPTS = sorted((SRC / "assets").glob("*.ps1"))
# 不是提示文字：程序文件夹里的中文文件名、以本程序命名的设置（这两行里的中文不用翻译）
PS_NAME_LISTS = re.compile(r"^\s*\$(OwnFiles|OwnNames) = @\(")
# Tr '中文' 'English'（字符串里可以有 $(... '、' ...) 这样的子表达式）
PS_TR_CALL = re.compile(r"""\bTr\s+("[^"]*"|'[^']*')\s+("[^"]*"|'[^']*')""")


def _strip_ps_comment(line: str) -> str:
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#":
            return line[:i]
    return line


def untranslated_ps_lines(text: str) -> list[str]:
    """显示给用户、却没有英文的中文：既不在 Tr '中文' 'English' 的第一个参数里，
    也不在 if ($English) { 英文 } else { 中文 } 的中文分支里。"""
    text = re.sub(r"<#.*?#>", "", text, flags=re.S)
    problems = []
    block = None   # (缩进, "en" 或 "zh")
    for raw in text.splitlines():
        line = _strip_ps_comment(raw).rstrip()
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if stripped == "if ($English) {":
            block = (indent, "en")
            continue
        if block and indent == block[0]:
            if stripped == "} else {" and block[1] == "en":
                block = (indent, "zh")
                continue
            if stripped == "}" and block[1] == "zh":
                block = None
                continue
        if not CJK.search(line) or PS_NAME_LISTS.match(line):
            continue
        if block and block[1] == "zh":
            continue
        if block is None:
            calls = list(PS_TR_CALL.finditer(line))
            if calls and not CJK.search(PS_TR_CALL.sub("", line)) \
                    and not any(CJK.search(call.group(2)) for call in calls):
                continue
        problems.append(raw.strip())
    return problems


def test_powershell_checker_finds_chinese_without_english():
    bad = ("Show-Box '卸载完了' 'OK'\n"
           "$a = Tr '好' '好的'\n"
           "if ($English) {\n    $t = 'Done'\n} else {\n    $t = '完成'\n}\n"
           "if ($English) {\n    $t = '完成'\n}\n")
    assert untranslated_ps_lines(bad) == ["Show-Box '卸载完了' 'OK'", "$a = Tr '好' '好的'", "$t = '完成'"]
    good = ("<# 说明：随便写中文 #>\n"
            "$OwnFiles = @($ExeName, '卸载.bat')   # 文件名\n"
            "$lines += Tr \"删了 $($n) 个（$($x -join '、')）\" \"Deleted $($n) ($($x -join ', '))\"\n"
            "if ($English) {\n    $t = \"Done`n\" +\n        'Bye'\n} else {\n    $t = \"完成`n\" +\n        '再见'\n}\n")
    assert untranslated_ps_lines(good) == []


@pytest.mark.parametrize("script", PS_SCRIPTS, ids=lambda p: p.name)
def test_powershell_messages_have_english(script):
    text = script.read_text(encoding="utf-8-sig")
    assert untranslated_ps_lines(text) == []
    # 界面语言从程序传进来（-Lang），和程序用同一种
    assert "[string]$Lang = ''" in text and "function Tr(" in text
