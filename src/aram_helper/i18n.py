"""界面语言：中文 / English。

- 源码里的界面文字都用中文写，显示前过一下 tr()：选了英文就换成 i18n_en.EN 里对应的英文，
  没有对应的英文时照原样显示中文（tests/test_i18n.py 会检查每一句都有英文）。
- 带变量的句子写成模板：tr("已认出 {count} 张", count=3)；日志用 % 格式的也一样：
  logger.info(tr("客户端语言：%s"), locale)。
- 模块里先定义好、用的时候才翻译的文字（字典、常量）用 N_() 标出来，用的时候再 tr()：
  启动时才知道用哪种语言，导入模块时还不知道。
- 英雄、海克斯、装备这些名称不在这里翻译：ARAMKit 有各语言的名称数据，按 data_locale() 下载对应语言的。

语言在程序启动时定好，运行中不变：在主窗口或托盘菜单里换语言会重启助手。
选了哪种语言记在注册表 HKCU\\Software\\AramHexHelper 的 Language 值里（只在用户自己换语言时才写，
不写任何文件；卸载时整个键一起删掉）。没选过时按 Windows 的显示语言：中文系统用中文，其他用英文。
"""

from __future__ import annotations

import logging
import os
import sys

logger = logging.getLogger(__name__)

ZH = "zh-CN"
EN = "en-US"
# 每种语言用它自己的文字写（不翻译），谁都认得出自己的语言
LANGUAGE_NAMES = {ZH: "中文", EN: "English"}

# 换语言重启时，新的进程从这个环境变量拿到选的语言（注册表写不进去时也能换过去）；也方便测试
ENV_LANG = "ARAM_HELPER_LANG"
REG_KEY = r"Software\AramHexHelper"
REG_VALUE = "Language"

_current = ZH
_initialized = False


def _english() -> dict[str, str]:
    from aram_helper.i18n_en import EN as table

    return table


def normalize(value: str | None) -> str | None:
    """把 zh / zh_CN / en / en-GB 之类的写法换成 ZH 或 EN；不认识的返回 None。"""
    if not value:
        return None
    lang = value.strip().replace("_", "-").split("-")[0].lower()
    return {"zh": ZH, "en": EN}.get(lang)


def language() -> str:
    return _current


def set_language(lang: str) -> None:
    global _current
    _current = normalize(lang) or ZH


def is_english() -> bool:
    return _current == EN


def data_locale() -> str:
    """ARAMKit 名称数据（英雄、海克斯、装备、技能改动说明）用哪种语言。"""
    return _current


def N_(text: str) -> str:
    """只是标出“这句要翻译”，原样返回；用的时候再 tr()。"""
    return text


def tr_for(lang: str, text: str, /, **values: object) -> str:
    """把一句中文换成 lang 这种语言（模板里的 {变量} 填上 values）。"""
    if lang == EN:
        text = _english().get(text, text)
    return text.format(**values) if values else text


def tr(text: str, /, **values: object) -> str:
    """把一句中文换成现在的界面语言。"""
    return tr_for(_current, text, **values)


def both(zh: str, en: str) -> str:
    """两种语言都写上（例如托盘菜单里的“语言 / Language”：不管现在是哪种语言，都要找得到它）。"""
    return f"{zh} / {en}"


def sep() -> str:
    """列举时的分隔：中文用顿号，英文用逗号。"""
    return tr("、")


# ---- 选哪种语言 -----------------------------------------------------------------


def system_language() -> str:
    """Windows 显示语言是中文就用中文，否则用英文。"""
    if sys.platform == "win32":
        try:
            import ctypes

            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return ZH if langid & 0x3FF == 0x04 else EN   # 0x04 = LANG_CHINESE（简体、繁体都是）
        except Exception:
            pass
    for name in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        value = os.environ.get(name)
        if value:
            return ZH if value.lower().startswith("zh") else EN
    return ZH


def saved_language() -> str | None:
    """用户在助手里选过的语言（注册表里），没选过返回 None。"""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            value, _ = winreg.QueryValueEx(key, REG_VALUE)
    except OSError:
        return None
    return normalize(str(value))


def save_language(lang: str) -> bool:
    """记下选的语言（只写这一个注册表值）。写不进去返回 False（这次重启照样能换过去）。"""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            winreg.SetValueEx(key, REG_VALUE, 0, winreg.REG_SZ, lang)
        return True
    except OSError as exc:
        logger.warning(tr("没能记下选的语言：%s"), exc)
        return False


def startup_language() -> str:
    """启动时用哪种语言：换语言重启时带过来的 > 用户选过的 > Windows 显示语言。"""
    passed = normalize(os.environ.pop(ENV_LANG, None))   # 取出来就删掉，免得传给之后打开的别的进程
    return passed or saved_language() or system_language()


def init() -> str:
    """程序启动时调用：定下这次用哪种语言（只定一次，再调用不变）。"""
    global _initialized
    if not _initialized:
        set_language(startup_language())
        _initialized = True
    return _current
