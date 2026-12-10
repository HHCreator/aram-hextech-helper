"""英文界面：窗口里不留中文，英雄、海克斯、装备用英文名称；换语言会问要不要重启。

用 Qt 的 offscreen 模式跑，不弹真窗口。数据用 tests/fixtures/aramkit 里的 en-US 名称。
"""

from __future__ import annotations

import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)

from aram_helper import i18n  # noqa: E402
from aram_helper.game.watcher import Snapshot  # noqa: E402

CJK = re.compile("[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef\u201c\u201d]")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def english():
    i18n.set_language(i18n.EN)
    yield
    i18n.set_language(i18n.ZH)


def _texts(widget) -> list[str]:
    """一个窗口里看得到的字：标题、文字、按钮、提示、分组标题、下拉框选项。"""
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QGroupBox, QLabel, QWidget

    texts = [widget.windowTitle()]
    for w in [widget, *widget.findChildren(QWidget)]:
        texts.append(w.toolTip())
        if isinstance(w, QLabel):
            texts.append(w.text())
        elif isinstance(w, QAbstractButton):
            texts.append(w.text())
        elif isinstance(w, QGroupBox):
            texts.append(w.title())
        elif isinstance(w, QComboBox):
            texts += [w.itemText(i) for i in range(w.count()) if w.itemData(i) != i18n.ZH]   # “中文”选项本来就是中文
    return [t for t in texts if t]


def _chinese(texts: list[str]) -> list[str]:
    """有中文的那些（故意两种语言都写的“中文 / English”不算）。"""
    def bilingual(t: str) -> bool:
        return " / " in t and not CJK.search(t.split(" / ", 1)[1])

    return [t for t in texts if CJK.search(t.replace("\u2060", "")) and not bilingual(t)]


@pytest.fixture
def helper(qapp, english):
    from aram_helper.ui.app import HelperApp

    h = HelperApp(qapp, start_worker=False)
    yield h
    for w in (h.main, h.tier, h.overlay):
        w.hide()
        w.deleteLater()


@pytest.fixture
def en_client(fake):
    return fake.client(locale="en-US")


def test_english_names_come_from_aramkit(en_client, fake):
    champions = en_client.champions()
    assert champions[157].display_name == "Yasuo"
    assert champions[157].epithet == "the Unforgiven"
    zh = fake.client().champions()[157]
    assert (zh.display_name, zh.epithet) == ("亚索", "疾风剑豪")


def test_english_guide_uses_english_names(english, en_client):
    from aram_helper.game.guide import GuideBook

    guide = GuideBook(en_client).guide(157)
    assert guide.name == "Yasuo"
    names = [n for core in guide.build.cores for n in core.items.names]
    assert names and not _chinese(names)
    assert not _chinese([n for s in guide.build.summoners for n in s.names])
    assert guide.balance.ability_changes[0].ability == "Wind Wall"
    assert guide.build.core.archetype_label == "Crit"


def test_main_window_and_small_window_have_no_chinese(helper, en_client):
    from aram_helper.game.champ_select import ChampSelectState, build_rows
    from aram_helper.game.guide import GuideBook

    guide = GuideBook(en_client).guide(157)
    state = ChampSelectState(157, (84, 526), (7, 22))
    balances = {cid: en_client.champion_balance(cid) for cid in (157, 84, 526, 7, 22)}
    rows = tuple(build_rows(state, en_client.champion_tier_map(), balances))
    assert [r.name for r in rows][0] == "Yasuo"
    snap = Snapshot(True, "ChampSelect", i18n.tr("选人中"), rows=rows, data_version="16.23", guide=guide,
                    locale="en_US", data_source="data.aramkit.com")
    helper.on_snapshot(snap)
    assert helper.tier.isVisible()
    assert not _chinese(_texts(helper.main)), _chinese(_texts(helper.main))
    assert not _chinese(_texts(helper.tier)), _chinese(_texts(helper.tier))

    helper.on_snapshot(Snapshot(True, "InProgress", i18n.tr("对局进行中"), locale="en_US", guide=guide))
    helper.on_augments(None)
    assert helper.tier.mode == "in_game"
    assert not _chinese(_texts(helper.tier)), _chinese(_texts(helper.tier))
    assert not _chinese(_texts(helper.main)), _chinese(_texts(helper.main))
    # 展开“更多出装”和补充装备
    helper.tier._on_detail_link("build:open")
    helper.tier._on_detail_link("later:more")
    assert not _chinese(_texts(helper.tier)), _chinese(_texts(helper.tier))
    assert "Yasuo" in helper.tier._title.text()


def test_diagnostics_text_is_english(helper):
    text = helper.main.diagnostics_text()
    assert "Language: English" in text
    assert not _chinese(text.splitlines())


def test_overlay_texts_are_english(english, en_client):
    from aram_helper.ui.augment_overlay import COLUMNS, row_cells, stage_tag, synergy_rows, tag_width
    from aram_helper.data.models import CardSynergy, Synergy

    ratings = en_client.rate_augments(157, [3048, 3078, 999999])
    cells = [text for r in ratings for text, _, _ in row_cells(r)]
    assert not _chinese(cells + [i18n.tr(name) for name, _ in COLUMNS] + [stage_tag(2), stage_tag(None)])
    assert not _chinese([r.augment.name for r in ratings])
    syn = CardSynergy(1, active=(Synergy("item", 1, "Infinity Edge", 0.02),), items=(Synergy("item", 2, "x", 0.01),),
                      augments=(Synergy("augment", 3, "y", 0.01),))
    assert [tag for tag, _ in synergy_rows(syn)] == ["Owned", "Items", "Augs"]
    assert tag_width() >= 40


def test_english_overlay_layout_fits(qapp, english):
    """英文的列名、All stages、Low sample 都比中文宽：标签加宽，三列数字和右边的小字不重叠。"""
    from PySide6.QtGui import QFont, QFontInfo, QFontMetricsF

    from aram_helper.ui import augment_overlay as ov

    if not QFontInfo(QFont(ov.FONT, 11)).family():
        pytest.skip("Qt 在这台机器上找不到可用的字体")
    assert ov.label_width() == ov.LABEL_W_EN > ov.LABEL_W
    left, right = ov.NUM_LEFT, ov.label_width() - 8 - ov.tag_width() - ov.NUM_RIGHT_PAD
    font, edges = ov.number_layout(left, right)
    assert left < edges[0] and edges[-1] <= right
    small = QFontMetricsF(QFont(ov.FONT, 9))
    # 收益率那一列写“Low sample”“All champs”时，也在这一列自己的宽度里，不压到选取率
    for text in (i18n.tr(ov.GLOBAL_TEXT), i18n.tr(ov.LOW_SAMPLE_TEXT)):
        assert edges[-1] - small.horizontalAdvance(text) >= edges[-2] + ov.MIN_COL_GAP - 0.01, text
    # 右边的小字放得下最宽的那个（This stage）
    assert ov.tag_width() >= small.horizontalAdvance(ov.stage_tag(None))
    # 联动左边的小字（Owned）不压到名称
    assert all(small.horizontalAdvance(i18n.tr(tag)) + 4 <= ov.syn_tag_width() for tag in ov.SYNERGY_TAGS)


def test_chinese_overlay_layout_is_unchanged(qapp):
    from aram_helper.ui import augment_overlay as ov

    assert i18n.language() == i18n.ZH
    assert (ov.label_width(), ov.tag_width(), ov.syn_tag_width()) == (ov.LABEL_W, ov.TAG_W, ov.SYN_TAG_W)


def test_update_dialog_is_english(qapp, english):
    from aram_helper import update
    from aram_helper.ui.updater import UpdateDialog

    release = update.Release(version="9.9.9", tag="v9.9.9", page_url="https://example.invalid", published="2026-12-10")
    dialog = UpdateDialog(release, newer=True, can_install=True)
    try:
        assert not _chinese(_texts(dialog))
        dialog.start_working()
        dialog.show_progress("download", 2**20, 2**21)
        assert not _chinese(_texts(dialog))
        dialog.show_error("boom")
        assert not _chinese(_texts(dialog))
    finally:
        dialog.deleteLater()


# ---- 换语言 -----------------------------------------------------------------------


@pytest.fixture
def chinese_helper(qapp):
    from aram_helper.ui.app import HelperApp

    h = HelperApp(qapp, start_worker=False)
    h.saved, h.launched, h.quits, h.asked, h.told = [], [], [], [], []
    h.save_language = lambda lang: h.saved.append(lang) or True
    h.launch_process = lambda command, env: h.launched.append((command, env))
    h.quit = lambda: h.quits.append(True)
    h.inform = lambda title, text: h.told.append(text)
    yield h
    for w in (h.main, h.tier, h.overlay):
        w.hide()
        w.deleteLater()


def test_main_window_offers_both_languages(chinese_helper):
    box = chinese_helper.main.language_box
    assert [box.itemText(i) for i in range(box.count())] == ["中文", "English"]
    assert box.currentData() == i18n.ZH


def test_switching_language_restarts_in_that_language(chinese_helper):
    h = chinese_helper
    h.confirm_restart = lambda lang: h.asked.append(lang) or True
    h.main.language_requested.emit(i18n.EN)
    assert h.saved == [i18n.EN] and h.asked == [i18n.EN]
    (command, env), = h.launched
    assert env[i18n.ENV_LANG] == i18n.EN
    assert command[-2:] == ["-m", "aram_helper"]   # 从源码运行时
    assert h.quits == [True]


def test_switching_language_later_only_saves(chinese_helper):
    h = chinese_helper
    h.confirm_restart = lambda lang: h.asked.append(lang) or False
    assert h.change_language(i18n.EN) is False
    assert h.saved == [i18n.EN] and not h.launched and not h.quits
    assert h.main.language_box.currentData() == i18n.EN
    # 再选回中文：不用重启，记下来就行
    assert h.change_language(i18n.ZH) is False
    assert h.saved == [i18n.EN, i18n.ZH] and h.asked == [i18n.EN]
    assert h.main.language_box.currentData() == i18n.ZH


def test_choosing_the_current_language_does_nothing(chinese_helper):
    h = chinese_helper
    h.confirm_restart = lambda lang: h.asked.append(lang) or True
    assert h.change_language(i18n.ZH) is False
    assert not h.saved and not h.asked and not h.launched


def test_restart_failure_keeps_running(chinese_helper):
    h = chinese_helper
    h.confirm_restart = lambda lang: True

    def broken(command, env):
        raise OSError("nope")

    h.launch_process = broken
    assert h.change_language(i18n.EN) is False
    assert not h.quits and h.told and "nope" in h.told[0]


def test_restart_closes_the_single_instance_server_first(chinese_helper):
    from PySide6.QtNetwork import QLocalServer

    h = chinese_helper
    server = QLocalServer()
    assert server.listen("aram-helper-i18n-test")
    h.instance_server = server
    order = []
    h.launch_process = lambda command, env: order.append(server.isListening())
    h.confirm_restart = lambda lang: True
    assert h.change_language(i18n.EN) is True
    assert order == [False]   # 新的那个启动时，旧的已经不接电话了，不会把它当成第二个而退出


def test_confirm_text_shows_both_languages(qapp):
    text = i18n.tr_for(i18n.EN, "换成 {language} 要重启助手，现在重启吗？\n（选“稍后”就下次打开时再换）",
                       language="English")
    assert text.startswith("Switching to English restarts the helper")
