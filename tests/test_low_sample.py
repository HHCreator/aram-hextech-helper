"""样本太少的标记：和 ARAMKit 网站一样，少于 200 场的出装、装备、召唤师技能、加点标上“样本少”。"""

from __future__ import annotations

import dataclasses
import os

import pytest

from aram_helper.data.models import LOW_SAMPLE_GAMES, OptionStat

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_low_sample_threshold_matches_aramkit_site():
    # ARAMKit 网站的默认设置：少于 200 场才警告；没有场次的不算
    assert LOW_SAMPLE_GAMES == 200
    assert OptionStat(("花晓之剑",), 0.665, 0.053, 199).low_sample
    assert not OptionStat(("花晓之剑",), 0.665, 0.053, 200).low_sample
    assert not OptionStat(("E", "Q", "W"), 0.6, 0.2).low_sample


def test_build_rows_from_real_data_keep_sample_counts(fake):
    core = fake.client().champion_build(157).core
    assert core.items.sample_count == 409008 and not core.items.low_sample
    assert [o.sample_count for o in core.later] == [11605, 3605]


@pytest.fixture
def guide(fake):
    from aram_helper.game.guide import GuideBook

    return GuideBook(fake.client()).guide(157)


def plain(text: str) -> str:
    return text.replace("⁠", "").replace("&nbsp;", " ")


def few(option: OptionStat, games: int = 182) -> OptionStat:
    return dataclasses.replace(option, sample_count=games)


def test_in_game_rows_mark_low_sample_items(guide):
    from aram_helper.ui.tier_window import in_game_rows

    core = guide.build.core
    later = (core.later[0], OptionStat(("花晓之剑",), 0.665, 0.053, 182, (6621,)), core.later[1])
    guide = dataclasses.replace(guide, build=dataclasses.replace(
        guide.build, core=dataclasses.replace(core, boots=few(core.boots), later=later)))
    rows = {label: plain(value) for label, value in in_game_rows(guide)}
    assert rows["鞋子"].startswith("暴食胫甲 <span") and "样本少" in rows["鞋子"]
    assert "样本少" not in rows["出门装"] and "样本少" not in rows["核心出装"]
    later_text = rows["之后常补"]
    assert later_text.startswith("振奋盔甲、花晓之剑 <span")
    assert later_text.count("样本少") == 1 and later_text.endswith("</span>、饮血剑")


def test_low_sample_core_build_shows_how_few_games(guide):
    from aram_helper.ui.tier_window import in_game_rows

    core = guide.build.core
    guide = dataclasses.replace(guide, build=dataclasses.replace(
        guide.build, core=dataclasses.replace(core, items=few(core.items, 57))))
    rows = {label: plain(value) for label, value in in_game_rows(guide)}
    assert "死亡之舞</b> <span" in rows["核心出装"] and "样本少" in rows["核心出装"]
    assert "仅 57 场" in rows["核心出装"]
    assert "仅" not in rows["技能加点"]


def test_champ_select_marks_low_sample_spells(guide):
    from aram_helper.ui.tier_window import champ_select_rows

    build = guide.build
    guide = dataclasses.replace(guide, build=dataclasses.replace(
        build, summoners=(few(build.summoners[0], 150),) + build.summoners[1:]))
    rows = {label: plain(value) for label, value in champ_select_rows(guide)}
    assert "样本少" in rows["召唤师技能"] and "仅 150 场" in rows["召唤师技能"]
    assert "样本少" not in rows["技能加点"]


def test_tag_stays_on_the_same_line_as_the_item(guide):
    """窗口窄、装备多时会换行：标记不能和装备名分到两行，“样本少”三个字也不拆开。"""
    QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)
    from PySide6.QtGui import QTextDocument

    from aram_helper.ui.tier_window import sample_tag

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    html = "、".join(f"装备{i}" + sample_tag(OptionStat((f"装备{i}",), 0.6, 0.01, 10)) for i in range(8))
    doc = QTextDocument()
    doc.setHtml(html)
    doc.setTextWidth(120)
    doc.documentLayout().documentSize()   # 排版
    layout = doc.firstBlock().layout()
    text = doc.firstBlock().text()
    assert layout.lineCount() > 1
    for n in range(layout.lineCount()):
        line = layout.lineAt(n)
        piece = text[line.textStart():line.textStart() + line.textLength()].replace("⁠", "")
        assert not piece.lstrip().startswith(("样本少", "本少", "少")), piece   # 标记跟着前面的装备名
