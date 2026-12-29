"""界面总控的逻辑：小窗什么时候出现、收起，托盘相关的行为。用 Qt 的 offscreen 模式跑，不弹真窗口。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)

from aram_helper.game.augment_watcher import AugmentSnapshot, CardView  # noqa: E402
from aram_helper.game.watcher import Snapshot  # noqa: E402
from aram_helper.vision.screen import Rect  # noqa: E402

CHAMP_SELECT = Snapshot(True, "ChampSelect", "选人中")
IN_GAME = Snapshot(True, "InProgress", "对局进行中", locale="en_US")
LOBBY = Snapshot(True, "Lobby", "在房间里")


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    _add_windows_fonts()
    return app


def _add_windows_fonts() -> None:
    """Windows 上 Qt 的 offscreen 模式不读系统字体（只找 Qt 自己的 fonts 文件夹，PySide6 没带），
    界面用的微软雅黑要手动加进去，量出来的字宽才和玩家电脑上一样。"""
    if not sys.platform.startswith("win"):
        return
    from PySide6.QtGui import QFontDatabase

    fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
        if (fonts / name).exists():
            QFontDatabase.addApplicationFont(str(fonts / name))


@pytest.fixture
def helper(qapp):
    from aram_helper.ui.app import HelperApp

    h = HelperApp(qapp, start_worker=False)
    yield h
    for w in (h.main, h.tier, h.overlay):
        w.hide()
        w.deleteLater()


def test_tier_window_follows_champ_select(helper):
    helper.on_snapshot(LOBBY)
    assert not helper.tier.isVisible()
    helper.on_snapshot(CHAMP_SELECT)
    assert helper.tier.isVisible()
    helper.on_snapshot(IN_GAME)
    assert not helper.tier.isVisible()


def test_dismissed_tier_window_comes_back_next_champ_select(helper):
    helper.on_snapshot(CHAMP_SELECT)
    helper.tier.hide_requested.emit()   # 点了 ×
    helper.on_snapshot(CHAMP_SELECT)
    assert not helper.tier.isVisible()  # 这次选人不再弹
    helper.on_snapshot(LOBBY)
    helper.on_snapshot(CHAMP_SELECT)
    assert helper.tier.isVisible()


def test_tier_option_off(helper):
    helper.main.tier_option_changed.emit(False)
    helper.on_snapshot(CHAMP_SELECT)
    assert not helper.tier.isVisible() and not helper.show_tier


def test_overlay_option(helper, fake):
    client = fake.client()
    cards = tuple(CardView(r, Rect(0, 0, 10, 10)) for r in client.rate_augments(157, [3048, 1095]))
    aug = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), cards=cards)
    helper.on_snapshot(IN_GAME)
    helper.on_augments(aug)
    assert helper.overlay.isVisible()
    assert "已认出 2 张" in helper.main.diagnostics_text()
    helper.set_show_overlay(False)
    assert not helper.overlay.isVisible()
    helper.on_augments(aug)
    assert not helper.overlay.isVisible()


def test_closing_main_window_goes_to_tray(helper):
    quits = []
    helper.main.quit_requested.connect(lambda: quits.append(1))
    helper.main.tray_available = True
    helper.main.show()
    helper.main.close()
    assert not helper.main.isVisible() and not quits
    helper.main.tray_available = False  # 没有托盘时，关窗口就是退出
    helper.main.show()
    helper.main.close()
    assert quits == [1]


def test_main_window_shows_language_and_hints(helper):
    helper.on_snapshot(IN_GAME)
    helper.on_augments(AugmentSnapshot(note="游戏不在前台，暂停识别", ocr_lines=()))
    text = helper.main.diagnostics_text()
    assert "游戏语言：英文（en_US）" in text and "游戏不在前台" in text


def test_main_window_shows_where_data_comes_from(helper):
    helper.on_snapshot(Snapshot(True, "Lobby", "在房间里", data_version="16.23", data_source="data.aramkit.com"))
    assert helper.main._fields["data"].text() == "ARAMKit 16.23（来自 data.aramkit.com）"
    helper.main.data_report = lambda: "数据地址：\n  data.aramkit.cn：成功 0 次，失败 2 次"
    text = helper.main.diagnostics_text()
    assert "数据：ARAMKit 16.23（来自 data.aramkit.com）" in text
    assert "data.aramkit.cn：成功 0 次，失败 2 次" in text


def test_main_window_explains_data_failure(helper):
    from aram_helper.ui.main_window import DATA_HINT

    error = "数据地址都连不上（data.aramkit.cn：连接超时；data.aramkit.com：HTTP 403）"
    helper.on_snapshot(Snapshot(False, "", "未检测到英雄联盟客户端", data_error=error))
    field = helper.main._fields["data"]
    assert field.text() == f"ARAMKit 数据加载失败：{error}。{DATA_HINT}"
    assert field.objectName() == "warn"
    helper.on_snapshot(Snapshot(False, "", "未检测到英雄联盟客户端", data_version="16.23", data_source="data.aramkit.com"))
    assert field.text() == "ARAMKit 16.23（来自 data.aramkit.com）" and field.objectName() == ""


def test_diagnostics_survive_a_broken_data_report(helper):
    def broken():
        raise RuntimeError("坏了")

    helper.main.data_report = broken
    assert "数据地址：读取失败（坏了）" in helper.main.diagnostics_text()


def test_helper_reports_data_servers_from_the_worker(helper, fake):
    from conftest import CN, COM

    assert helper.data_report() == ""   # 还没开始轮询
    fake.broken["data.aramkit.cn"] = "connect"
    client = fake.client(origins=(CN, COM))
    client.version()

    class Worker:
        aramkit = client

    helper._worker = Worker()
    report = helper.main.data_report()
    assert "data.aramkit.com：成功 1 次" in report and "← 正在用" in report
    helper._worker = None


def test_overlay_only_covers_the_labels(helper, fake):
    ratings = fake.client().rate_augments(157, [3048, 1095])
    cards = (CardView(ratings[0], Rect(500, 420, 90, 22)), CardView(ratings[1], Rect(900, 420, 90, 22)))
    aug = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), cards=cards)
    helper.on_snapshot(IN_GAME)
    helper.on_augments(aug)
    g = helper.overlay.geometry()
    # 不是整个游戏画面，只是标题上方放标签的一条
    assert g.width() < 700 and g.height() < 60
    assert g.left() < 500 and g.right() > 990 and g.bottom() < 420
    # 标签在窗口里的位置：换算回屏幕后，仍然在各自卡片标题的正上方
    for card, rect in zip(cards, helper.overlay._labels):
        assert abs(g.left() + rect.center().x() - (card.title_rect.left + 45)) <= 1
        assert 0 <= rect.top() and rect.bottom() <= g.height()


def test_recognition_is_told_where_our_labels_are(helper, fake):
    """识别海克斯前要把自己的标签涂黑：位置要盖住整个标签，又不能碰到标题和标签之间露出来的画面。"""
    from aram_helper.ui.augment_overlay import screen_areas

    ratings = fake.client().rate_augments(157, [3048, 1095])
    cards = (CardView(ratings[0], Rect(500, 420, 90, 22)), CardView(ratings[1], Rect(900, 420, 90, 22)))
    aug = AugmentSnapshot(champion_id=157, game_rect=Rect(100, 50, 1920, 1080), cards=cards,
                          missing=(Rect(1383, 410, 307, 44),))
    assert helper.own_areas() == ()
    helper.on_snapshot(IN_GAME)
    helper.on_augments(aug)
    areas = helper.own_areas()
    assert len(areas) == 3                                   # 两张卡的标签，和“这张没认出来”
    for area, title in zip(areas, (cards[0].title_rect, cards[1].title_rect, aug.missing[0])):
        assert abs(area.left + area.width / 2 - (title.left + title.width / 2)) <= 2
        assert area.top + area.height < title.top            # 不碰标题
    assert areas[0].left + areas[0].width < areas[1].left    # 标签之间露出来的画面不算
    g = helper.overlay.geometry()
    for area, rect in zip(areas, helper.overlay._labels):
        assert area.left <= g.left() + rect.left() and area.left + area.width >= g.left() + rect.right()
        assert area.top <= g.top() + rect.top() and area.top + area.height >= g.top() + rect.bottom()

    # 缩放 150%：换算成物理像素
    (scaled,) = screen_areas([helper.overlay._labels[0]], Rect(0, 0, 1920, 1080), 1.5)
    assert abs(scaled.width - 1.5 * areas[0].width) <= 2

    helper.on_augments(None)
    assert helper.own_areas() == ()


# ---- 小窗：选人时的平衡调整和召唤师技能，对局中的出装和加点 ---------------------------


@pytest.fixture
def guide(fake):
    from aram_helper.game.guide import GuideBook

    return GuideBook(fake.client()).guide(157)


def champ_select_with_rows(fake, guide):
    from aram_helper.game.champ_select import ChampSelectState, build_rows

    client = fake.client()
    state = ChampSelectState(157, (84, 526), (7, 22))
    balances = {cid: client.champion_balance(cid) for cid in (157, 84, 526, 7, 22)}
    rows = tuple(build_rows(state, client.champion_tier_map(), balances))
    return Snapshot(True, "ChampSelect", "选人中", rows=rows, data_version="16.23", guide=guide)


def in_game_with(guide):
    return Snapshot(True, "InProgress", "对局进行中", locale="en_US", guide=guide)


def plain(text):
    return text.replace("\u2060", "").replace("&nbsp;", " ")


@pytest.fixture
def window(qapp):
    from aram_helper.ui.tier_window import TierWindow

    w = TierWindow()
    yield w
    w.hide()
    w.deleteLater()


def test_champ_select_shows_balance_spells_and_skills(window, fake, guide):
    window.show_snapshot(champ_select_with_rows(fake, guide))
    assert window.mode == "champ_select"
    notes = [plain(label.text()) for label in window.findChildren(QtWidgets.QLabel, "note")]
    assert len(notes) == 4                                    # 艾希没有调整，不加这一行
    assert any("技能改动 P R" in n and "韧性" in n for n in notes)
    assert any("护盾" in n and "-10%" in n for n in notes)
    detail = window._detail.text()
    assert "闪现 + 标记" in detail and "E &gt; Q &gt; W" in detail and "风之障壁" in detail
    assert window._heading.text() == "亚索"


def test_in_game_shows_build_and_skill_order(window, guide):
    window.show_snapshot(in_game_with(guide))
    assert window.mode == "in_game"
    assert "亚索" in window._title.text() and "S 级" in window._status.text()
    detail = window._detail.text()
    # 出门装、核心出装一件一行（前面是小图标，这里没给图标）
    for text in ("E &gt; Q &gt; W", "灵巧披风<br>增幅典籍 ×2", "毁坏仪式<br>育恩塔尔荒野箭<br>死亡之舞", "暴击 · 胜率 66.0%",
                 "暴食胫甲", "补充装备", "振奋盔甲", "饮血剑", "风之障壁"):
        assert text in detail
    assert "展开全部" not in detail                          # 只有 2 件补充装备，不用展开
    assert window._rows.count() == 0
    assert window._footer.text() == "数据：ARAMKit 16.23"


@pytest.fixture
def guide_many_later(fake):
    """亚索第一套出装有 18 件补充装备。"""
    from aram_helper.game.guide import GuideBook

    fake.add_later_items()
    return GuideBook(fake.client()).guide(157)


def later_names(window):
    """小窗里列出来的补充装备。"""
    detail = window._detail.text()
    return [o.names[0] for o in window._shown.guide.build.core.later if f"<td>{o.names[0]}" in detail]


def test_later_items_show_stats_relative_to_the_core_build(guide):
    from aram_helper.ui.tier_window import later_items_html

    html = later_items_html(guide.build.core)
    for text in ("胜率", "选取率", "收益率", "<td>振奋盔甲</td>", "65.0%", "15.3%", "-1.1%", "4.7%", "-1.9%"):
        assert text in html, text    # 收益率和网页一样是和核心出装的胜率比：64.95 - 66.01 = -1.1
    assert "later:more" not in html


def test_later_items_never_show_red_minus_zero(guide):
    import dataclasses

    from aram_helper.ui.tier_window import NERF_COLOR, later_items_html

    core = guide.build.core
    same = dataclasses.replace(core.later[0], win_rate=core.items.win_rate - 0.0004)
    html = later_items_html(dataclasses.replace(core, later=(same,)))
    assert "+0.0%" in html and "-0.0%" not in html and NERF_COLOR not in html


def test_later_items_fold_and_expand(qapp, window, guide_many_later):
    from aram_helper.ui.tier_window import LATER_LESS, LATER_MORE, LATER_SHOWN

    window.show_snapshot(in_game_with(guide_many_later))
    window.show()
    qapp.processEvents()
    assert later_names(window) == ["振奋盔甲", "饮血剑", "无尽之刃", "无穷饥渴", "幻影之舞", "千变者贾修"]
    assert len(later_names(window)) == LATER_SHOWN
    assert "展开全部 18 件" in window._detail.text() and f'href="{LATER_MORE}"' in window._detail.text()
    folded = window.height()

    window._detail.linkActivated.emit(LATER_MORE)            # 点「展开全部」
    qapp.processEvents()
    assert len(later_names(window)) == 18 and "三相之力" in later_names(window)
    # 收集者（161 场）、三相之力（57 场）样本少，名称后面有标记；默认的前 6 件都不少
    expanded = plain(window._detail.text())
    assert expanded.count("样本少") == 2 and "<td>三相之力 <span" in expanded
    assert "收起" in window._detail.text() and "展开全部" not in window._detail.text()
    assert window.height() > folded                           # 窗口跟着变高，内容没被截掉
    assert window._detail.height() >= window._detail.heightForWidth(window._detail.width())

    window.show_snapshot(Snapshot(True, "ChampSelect", "选人中"))
    window.show_snapshot(in_game_with(guide_many_later))      # 下一局还是展开的
    assert len(later_names(window)) == 18

    window._detail.linkActivated.emit(LATER_LESS)            # 点「收起」
    qapp.processEvents()
    assert len(later_names(window)) == LATER_SHOWN and "展开全部 18 件" in window._detail.text()
    assert window.height() == folded


def test_expanding_later_items_keeps_window_on_screen(qapp, window, guide_many_later):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    from aram_helper.ui.tier_window import LATER_MORE

    window.show_snapshot(in_game_with(guide_many_later))
    window.show()
    area = QGuiApplication.primaryScreen().availableGeometry()
    window.move(QPoint(area.left() + 50, area.bottom() + 1 - window.height()))   # 贴着屏幕下边
    qapp.processEvents()
    window._detail.linkActivated.emit(LATER_MORE)
    qapp.processEvents()
    assert window.geometry().bottom() <= area.bottom()


def test_later_items_link_is_clickable_with_the_mouse(qapp, window, guide_many_later):
    """小窗不抢焦点，但用鼠标点「展开全部」「收起」要能点到。"""
    from aram_helper.ui.tier_window import LATER_LESS, LATER_MORE, LATER_SHOWN

    window.show_snapshot(in_game_with(guide_many_later))
    window.show()
    _click_link(qapp, window, LATER_MORE)
    assert len(later_names(window)) == 18 and "收起" in window._detail.text()
    _click_link(qapp, window, LATER_LESS)
    assert len(later_names(window)) == LATER_SHOWN


def test_later_items_follow_the_chosen_build(qapp, window, guide_many_later):
    """换一套核心出装，补充装备跟着换成那一套的（收益率也和那一套的胜率比）；展开状态不变。"""
    from aram_helper.ui.tier_window import LATER_MORE, chosen_core

    window.show_snapshot(in_game_with(guide_many_later))
    window.show()
    _click_link(qapp, window, LATER_MORE)
    build = guide_many_later.build
    other = next(i for i, c in enumerate(build.cores) if c.archetype != build.core.archetype and c.later)
    _click_link(qapp, window, "build:open")
    _click_link(qapp, window, f"build:type:{build.cores[other].archetype}")
    _click_link(qapp, window, f"build:pick:{other}")
    core = chosen_core(build, window.build_choice)
    assert core is build.cores[other]
    detail = window._detail.text()
    for option in core.later:
        assert f"<td>{option.names[0]}" in detail
    assert "千变者贾修" not in detail and "展开全部" not in detail
    first = core.later[0]
    assert f"{(first.win_rate - core.items.win_rate) * 100:+.1f}%" in detail


def _link_point(label, href):
    """链接在 QLabel 里的位置：在标签上逐点“移动鼠标”，看哪里报告悬停在这个链接上。"""
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    hovered = []
    label.linkHovered.connect(hovered.append)
    try:
        for y in range(2, label.height(), 3):
            for x in range(2, label.width(), 3):
                hovered.clear()
                pos = QPointF(x, y)
                QtWidgets.QApplication.sendEvent(label, QMouseEvent(
                    QEvent.Type.MouseMove, pos, label.mapToGlobal(pos),
                    Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
                if href in hovered:
                    return QPoint(x + 2, y + 2)
    finally:
        label.linkHovered.disconnect(hovered.append)
    raise AssertionError(f"小窗里没有链接 {href}：{label.text()}")


def _click_link(qapp, window, href):
    """像玩家一样用鼠标左键点小窗里的链接。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    qapp.processEvents()
    QTest.mouseClick(window._detail, Qt.MouseButton.LeftButton, pos=_link_point(window._detail, href))
    qapp.processEvents()


def test_in_game_more_builds_lets_player_pick_another_one(qapp, window, guide):
    window.show_snapshot(in_game_with(guide))
    window.move(400, 100)
    window.show()
    detail = window._detail.text()
    assert "更多出装（共 3 套）" in detail and "流派" not in detail      # 默认收起，只显示最优那套
    closed = window.height()

    _click_link(qapp, window, "build:open")
    detail = plain(window._detail.text())
    assert window.build_choice.listing == "crit" and "收起" in detail
    assert "流派：" in detail and "整个流派 · 胜率 62.1% · 选取 51.4%" in detail
    assert "育恩塔尔荒野箭 → 毁坏仪式 → 无尽之刃" in detail and "胜率 63.6% · 选取 15.9%" in detail
    assert "破败王者之刃" not in detail                                 # 战士那一类的在另一个分页
    opened = window.height()
    assert opened > closed

    _click_link(qapp, window, "build:pick:1")
    detail = plain(window._detail.text())
    assert window.build_choice.listing == "" and "收起" not in detail     # 选好就收起
    assert "育恩塔尔荒野箭<br>毁坏仪式<br>无尽之刃" in detail and "暴击 第 2 套 · 胜率 63.6%" in detail
    # 出门装、鞋子、之后常补都换成这一套的
    assert "增幅典籍<br>以太精魂" in detail and "狂战士胫甲" in detail and "幻影之舞" in detail
    assert "灵巧披风" not in detail and "暴食胫甲" not in detail
    assert window.height() < opened

    _click_link(qapp, window, "build:open")
    _click_link(qapp, window, "build:type:bruiser")
    detail = plain(window._detail.text())
    assert window.build_choice.listing == "bruiser" and "整个流派 · 胜率 61.6% · 选取 6.8%" in detail
    assert "毁坏仪式 → 破败王者之刃 → 死亡之舞" in detail
    _click_link(qapp, window, "build:pick:2")
    assert "战士 第 1 套" in plain(window._detail.text())


def test_picked_build_stays_for_this_game_only(qapp, window, guide):
    import dataclasses

    window.show_snapshot(in_game_with(guide))
    window.show()
    _click_link(qapp, window, "build:open")
    _click_link(qapp, window, "build:pick:1")
    window.show_snapshot(dataclasses.replace(in_game_with(guide), status="对局进行中 · 第 2 次选择"))
    assert "暴击 第 2 套" in plain(window._detail.text())             # 每秒的刷新不会把选择冲掉

    other = dataclasses.replace(guide, champion_id=84, name="阿卡丽")
    window.show_snapshot(in_game_with(other))
    assert "暴击 第 2 套" not in plain(window._detail.text())         # 换了英雄就用最优那套

    window.show_snapshot(in_game_with(guide))
    assert "暴击 第 2 套" in plain(window._detail.text())
    window.show_snapshot(CHAMP_SELECT)                                 # 下一局
    window.show_snapshot(in_game_with(guide))
    assert "暴击 · 胜率 66.0%" in window._detail.text()


def test_build_list_is_not_offered_with_a_single_build(window, guide):
    import dataclasses

    single = dataclasses.replace(guide.build, cores=guide.build.cores[:1])
    window.show_snapshot(in_game_with(dataclasses.replace(guide, build=single)))
    assert "更多出装" not in window._detail.text()
    window._on_detail_link("build:open")                               # 就算收到也不展开
    assert "流派" not in window._detail.text()


def test_open_build_list_stays_on_screen(qapp, window, guide):
    from PySide6.QtGui import QGuiApplication

    window.show_snapshot(in_game_with(guide))
    area = QGuiApplication.primaryScreen().availableGeometry()
    window.show()
    window.move(area.left() + 50, area.bottom() - window.height() + 1)    # 小窗贴着屏幕下边
    qapp.processEvents()
    _click_link(qapp, window, "build:open")
    assert window.geometry().bottom() <= area.bottom()
    for label in window.findChildren(QtWidgets.QLabel):
        if label.isVisible() and label.wordWrap():
            assert label.height() >= label.heightForWidth(label.width()), label.text()


def test_in_game_without_build_data(window, guide):
    import dataclasses

    window.show_snapshot(in_game_with(dataclasses.replace(guide, build=None, error="404")))
    assert "没加载出来" in window._detail.text()


def test_window_height_fits_wrapped_text(qapp, window, fake, guide):
    def check():
        for label in window.findChildren(QtWidgets.QLabel):
            if label.isVisible() and label.wordWrap():   # 换行的文字没有被截掉
                assert label.height() >= label.heightForWidth(label.width()), label.text()

    window.show_snapshot(champ_select_with_rows(fake, guide))
    before = window.height()
    window.show()
    qapp.processEvents()
    assert window.height() == before                     # 显示之前就算对了高度
    check()
    window.show_snapshot(in_game_with(guide))
    qapp.processEvents()
    check()
    window.show_snapshot(Snapshot(True, "ChampSelect", "选人中"))
    qapp.processEvents()
    assert window.height() < before                      # 内容少了，窗口跟着变矮


def test_small_window_in_game_can_be_dismissed_for_this_game(helper, guide):
    helper.on_snapshot(in_game_with(guide))
    assert helper.tier.isVisible() and helper.tier.mode == "in_game"
    helper.tier.hide_requested.emit()
    helper.on_snapshot(in_game_with(guide))
    assert not helper.tier.isVisible()
    helper.on_snapshot(LOBBY)
    helper.on_snapshot(in_game_with(guide))               # 下一局
    assert helper.tier.isVisible()


def test_dismissed_in_champ_select_still_shows_build_in_game(helper, guide):
    helper.on_snapshot(CHAMP_SELECT)
    helper.tier.hide_requested.emit()
    helper.on_snapshot(in_game_with(guide))
    assert helper.tier.isVisible()


def test_build_option_off(helper, guide):
    helper.main.build_option_changed.emit(False)
    helper.on_snapshot(in_game_with(guide))
    assert not helper.tier.isVisible() and not helper.show_build
    helper.on_snapshot(CHAMP_SELECT)                      # 选人小窗不受影响
    assert helper.tier.isVisible()
    helper.on_snapshot(in_game_with(guide))
    assert not helper.tier.isVisible()
    helper.set_show_build(True)
    assert helper.tier.isVisible()


def test_main_window_shows_pick_number_and_champion(helper, fake, guide):
    client = fake.client()
    cards = tuple(CardView(r, Rect(0, 0, 10, 10)) for r in client.rate_augments(157, [3048, 1095]))
    helper.on_snapshot(in_game_with(guide))
    helper.on_augments(AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), cards=cards, stage=2))
    text = helper.main.diagnostics_text()
    assert "第 2 次选择" in text and "亚索" in text


def test_overlay_adds_a_row_for_this_pick(helper, fake):
    from aram_helper.ui.augment_overlay import label_height

    client = fake.client()
    ids = [3048, 1095]
    rects = (Rect(500, 420, 90, 22), Rect(900, 420, 90, 22))
    overall = client.rate_augments(157, ids)
    staged = client.rate_augments(157, ids, stage=2)
    one_row = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080),
                              cards=tuple(CardView(r, rect) for r, rect in zip(overall, rects)))
    two_rows = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), stage=2,
                               cards=tuple(CardView(r, rect, (), s) for r, rect, s in zip(overall, rects, staged)))
    assert label_height(two_rows) > label_height(one_row)
    helper.on_snapshot(IN_GAME)
    helper.on_augments(two_rows)
    g = helper.overlay.geometry()
    assert g.height() < 90 and g.bottom() < 420           # 两行也还在卡片标题上方
    assert not helper.overlay.grab().isNull()             # 画得出来


def synergy_snapshot(client, chosen=()):
    ids = [3048, 1095, 1322]
    rects = (Rect(500, 420, 90, 22), Rect(900, 420, 90, 22), Rect(1300, 420, 90, 22))
    overall = client.rate_augments(157, ids)
    staged = client.rate_augments(157, ids, stage=2)
    synergy = client.synergies(157, ids, owned_items=[123430, 3153, 3006], chosen=[1058], stage=2)
    cards = tuple(CardView(r, rect, (), st, sy) for r, rect, st, sy in zip(overall, rects, staged, synergy))
    return AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), stage=2, cards=cards, chosen=chosen)


def test_overlay_shows_synergy_rows_under_the_ratings(helper, fake):
    from aram_helper.ui.augment_overlay import label_height, label_rects, synergy_rows

    snap = synergy_snapshot(fake.client())
    bees, wind, thrill = snap.cards
    assert [tag for tag, _ in synergy_rows(bees.synergy)] == ["已有", "装备", "海克斯"]
    assert [tag for tag, _ in synergy_rows(wind.synergy)] == ["已有", "海克斯"]     # 风语者：和亚索的装备冲突
    assert label_height(snap, bees, True) > label_height(snap, wind, True) > label_height(snap, bees, False)
    rects = label_rects(snap, 1.0, True)
    assert len({round(r.bottom()) for r in rects}) == 1                            # 底边对齐，往上长
    helper.on_snapshot(IN_GAME)
    helper.on_augments(snap)
    tall = helper.overlay.geometry()
    assert tall.bottom() < 420 and tall.height() < 160                            # 还在卡片标题上方，不会太高
    assert not helper.overlay.grab().isNull()
    # 关掉联动：标签变回只有评级
    helper.set_show_synergy(False)
    assert not helper.main._synergy_check.isChecked()
    short = helper.overlay.geometry()
    assert short.height() < tall.height() and short.bottom() == tall.bottom()
    helper.set_show_synergy(True)
    assert helper.overlay.geometry().height() == tall.height()


def test_overlay_without_synergy_data_stays_compact(helper, fake):
    from aram_helper.ui.augment_overlay import label_height

    snap = synergy_snapshot(fake.client())
    plain = AugmentSnapshot(champion_id=157, game_rect=snap.game_rect, stage=2,
                            cards=tuple(CardView(c.rating, c.title_rect, (), c.stage_rating) for c in snap.cards))
    assert label_height(plain, plain.cards[0], True) == label_height(plain)


def test_overlay_rows_show_win_pick_and_gain(fake):
    from dataclasses import replace

    from aram_helper.ui.augment_overlay import BAD, GOOD, GREY, row_cells

    client = fake.client()
    bee, wind, thrill = client.rate_augments(157, [3048, 1095, 1322])
    # 弹跳蜜蜂：亚索专属数据，胜率 70.1%、选取率 4.6%、收益率 = 70.07% − 亚索平均 58.85%
    assert [text for text, _, _ in row_cells(bee)] == ["70.1%", "4.6%", "+11.2%"]
    assert row_cells(bee)[2][1] == GOOD
    assert row_cells(thrill)[2][:2] == ("-2.8%", BAD)                 # 低于亚索平均胜率是红色
    (staged,) = client.rate_augments(157, [3048], stage=2)
    assert [text for text, _, _ in row_cells(staged)] == ["67.4%", "2.2%", "+8.6%"]   # 分阶段也和整体平均比
    # 通用数据：全英雄的胜率和选取率照样显示（灰色），收益率那一列写“通用数据”
    assert [text for text, _, _ in row_cells(wind)] == ["57.9%", "0.2%", "通用数据"]
    assert {color for _, color, _ in row_cells(wind)} == {GREY}
    # 样本太少：数字灰色，收益率那一列写“样本少”
    few = replace(bee, low_sample=True)
    assert [text for text, _, _ in row_cells(few)] == ["70.1%", "4.6%", "样本少"]
    assert {color for _, color, _ in row_cells(few)} == {GREY}


def test_overlay_columns_fit_between_tier_badge_and_stage_tag(qapp):
    from PySide6.QtGui import QFont, QFontInfo

    from aram_helper.ui.augment_overlay import (
        COLUMNS, FONT, LABEL_W, NUM_LEFT, NUM_RIGHT_PAD, NUMBER_SIZES, TAG_W, number_layout,
    )

    if not QFontInfo(QFont(FONT, 11)).family():
        # 没有字体时 Qt 把每个字都画成一样宽的方块，量出来的字宽没有意义
        pytest.skip("Qt 在这台机器上找不到可用的字体")
    left, right = NUM_LEFT, LABEL_W - 8 - TAG_W - NUM_RIGHT_PAD
    font, edges = number_layout(left, right)
    assert len(edges) == len(COLUMNS) and edges == sorted(edges)
    assert left < edges[0] and edges[-1] <= right       # 不压到左边的 tier 方块和右边的“全阶段”小字
    # 放不下时换小一号的字，最小到 NUMBER_SIZES 的最后一个
    narrow_font, _ = number_layout(left, left + 60)
    assert narrow_font.pointSize() == NUMBER_SIZES[-1]


# 在子进程里用 Windows 自己的字体引擎（和玩家电脑上一样，不是测试用的 offscreen）量三列数字
_NATIVE_FONT_PROBE = """
import json, sys
from PySide6.QtGui import QFont, QFontInfo, QFontMetrics, QGuiApplication
app = QGuiApplication(sys.argv[:1])
from aram_helper import i18n
from aram_helper.ui.augment_overlay import COLUMNS, FONT, NUM_LEFT, NUM_RIGHT_PAD, label_width, number_layout, tag_width
result = {
    "platform": app.platformName(),
    "family": QFontInfo(QFont(FONT, 11)).family(),
    "dpr": app.devicePixelRatio(),
}
metrics = QFontMetrics(QFont(FONT, 11))
for lang in (i18n.ZH, i18n.EN):   # 英文界面的标签宽一些，右边的小字（All stages）也宽
    i18n.set_language(lang)
    left, right = NUM_LEFT, label_width() - 8 - tag_width() - NUM_RIGHT_PAD
    font, edges = number_layout(left, right)
    result[lang] = {
        "size": font.pointSize(),
        "last_edge": edges[-1],
        "right": right,
        "tag_width": tag_width(),
        "widths_11pt": [metrics.horizontalAdvance(sample) for _, sample in COLUMNS],
    }
print(json.dumps(result))
"""


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="只在 Windows 上量")
def test_overlay_numbers_keep_full_size_with_windows_font_engine():
    import json
    import subprocess

    from aram_helper.ui.augment_overlay import NUMBER_SIZES

    env = dict(os.environ, QT_QPA_PLATFORM="windows")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(Path(__file__).parents[1] / "src"), env.get("PYTHONPATH")]))
    proc = subprocess.run([sys.executable, "-c", _NATIVE_FONT_PROBE], env=env, capture_output=True, text=True,
                          timeout=120)
    if proc.returncode != 0:
        pytest.skip(f"Windows 的界面起不来：{proc.stderr.strip()[-300:]}")
    probe = json.loads(proc.stdout.strip().splitlines()[-1])
    if "yahei" not in probe["family"].lower():
        pytest.skip(f"这台机器没有微软雅黑：{probe}")
    # 玩家电脑上三列数字用正常大小的字就放得下，不压到右边的“全阶段”（英文界面也一样）
    for lang in ("zh-CN", "en-US"):
        layout = probe[lang]
        assert layout["size"] == NUMBER_SIZES[0] and layout["last_edge"] <= layout["right"], probe


def test_overlay_draws_column_names_and_numbers(helper, fake):
    from PySide6.QtGui import QImage

    helper.on_snapshot(IN_GAME)
    helper.on_augments(synergy_snapshot(fake.client()))
    image = helper.overlay.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert not image.isNull()
    # 列名那一行在 tier 方块那一行上面：标签最上面一条（列名）里有字，不是空的底色
    first = helper.overlay._labels[0]
    y = round(first.top() + 6 + 8)
    row = {image.pixel(x, y) for x in range(round(first.left()) + 60, round(first.right()) - 10)}
    assert len(row) > 2


def test_main_window_shows_chosen_augments(helper, fake, guide):
    helper.on_snapshot(in_game_with(guide))
    helper.on_augments(synergy_snapshot(fake.client(), chosen=("秘术冲拳",)))
    text = helper.main.diagnostics_text()
    assert "这局已选：秘术冲拳（按鼠标位置推测）" in text


# ---- 后台轮询的节奏 ---------------------------------------------------------


class FakeWatcher:
    last_my_champion_id = 157
    locale = "en_US"

    def __init__(self, snap, guide=None):
        self.snap = snap
        self.calls = 0
        self.guide = guide
        self.guides_asked = []

    def poll(self):
        self.calls += 1
        return self.snap

    def guide_for(self, champion_id):
        self.guides_asked.append(champion_id)
        return self.guide

    def close(self):
        pass


class FakeAugments:
    live_champion_id = 0

    def __init__(self):
        self.calls = 0
        self.resets = 0
        self.standbys = 0
        self.synergy = []
        self.result = AugmentSnapshot(note="还没看到海克斯")

    def poll(self, champion, locale, *, synergy=True):
        self.calls += 1
        self.synergy.append(synergy)
        return self.result

    def standby(self, champion):
        self.standbys += 1
        return AugmentSnapshot(champion_id=champion, note="已关闭")

    def reset(self):
        self.resets += 1

    def close(self):
        pass


def test_worker_asks_client_once_a_second_and_only_reports_changes(qapp):
    from aram_helper.ui.app import PollWorker

    now = [0.0]
    watcher, augments = FakeWatcher(IN_GAME), FakeAugments()
    worker = PollWorker(watcher, augments, clock=lambda: now[0])
    snaps, augs = [], []
    worker.snapshot.connect(snaps.append)
    worker.augments.connect(augs.append)
    for _ in range(8):                    # 2 秒
        worker.tick()
        now[0] += 0.25
    assert watcher.calls == 2             # 客户端每秒问一次
    assert augments.calls == 8            # 海克斯卡片每次都看
    assert snaps == [IN_GAME] and augs == [augments.result]   # 结果没变，界面只收到一次
    augments.result = AugmentSnapshot(note="游戏不在前台，暂停识别")
    worker.tick()
    assert augs[-1] is augments.result


def test_worker_resets_augments_outside_game(qapp):
    from aram_helper.ui.app import IDLE_TICK_MS, PollWorker

    watcher, augments = FakeWatcher(LOBBY), FakeAugments()
    worker = PollWorker(watcher, augments, clock=lambda: 0.0)
    augs = []
    worker.augments.connect(augs.append)
    worker.tick()
    worker.tick()
    assert augments.calls == 0 and augments.resets == 2 and augs == []
    assert worker.interval_ms == IDLE_TICK_MS          # 不在对局中：每秒醒一次就够了


def test_worker_wakes_up_often_only_in_game(qapp):
    from aram_helper.ui.app import IDLE_TICK_MS, TICK_MS, PollWorker

    now = [0.0]
    watcher = FakeWatcher(LOBBY)
    worker = PollWorker(watcher, FakeAugments(), clock=lambda: now[0])
    worker.tick()
    assert worker.interval_ms == IDLE_TICK_MS
    for _ in range(3):                                 # 定时器早到几十毫秒，也照样每次都问客户端
        now[0] += IDLE_TICK_MS / 1000 - 0.05
        worker.tick()
    assert watcher.calls == 4
    watcher.snap = IN_GAME
    now[0] += 1.0
    worker.tick()
    assert worker.interval_ms == TICK_MS               # 对局中：0.25 秒看一眼海克斯卡片


def test_worker_does_not_recognize_when_ratings_are_off(qapp):
    from aram_helper.ui.app import IDLE_TICK_MS, TICK_MS, PollWorker

    augments = FakeAugments()
    worker = PollWorker(FakeWatcher(IN_GAME), augments, clock=lambda: 0.0)
    augs = []
    worker.augments.connect(augs.append)
    worker.recognize = False
    worker.tick()
    assert augments.calls == 0 and augments.standbys == 1 and augs[-1].note == "已关闭"
    assert worker.interval_ms == IDLE_TICK_MS
    worker.recognize, worker.synergy = True, False
    worker.tick()
    assert augments.calls == 1 and augments.synergy == [False]   # 关掉联动：告诉识别那边不用算
    assert worker.interval_ms == TICK_MS


def test_main_window_switches_reach_the_worker(helper):
    from aram_helper.ui.app import PollWorker

    helper._worker = PollWorker(FakeWatcher(IN_GAME), FakeAugments(), clock=lambda: 0.0)
    helper.set_show_overlay(False)
    helper.set_show_synergy(False)
    assert helper._worker.recognize is False and helper._worker.synergy is False
    helper.set_show_overlay(True)
    helper.set_show_synergy(True)
    assert helper._worker.recognize is True and helper._worker.synergy is True
    helper._worker = None


def test_worker_survives_errors_and_logs_them_once(qapp, caplog):
    from aram_helper.ui.app import PollWorker

    class Broken(FakeAugments):
        def poll(self, champion, locale, *, synergy=True):
            raise RuntimeError("坏了")

    worker = PollWorker(FakeWatcher(IN_GAME), Broken(), clock=lambda: 0.0)
    augs = []
    worker.augments.connect(augs.append)
    with caplog.at_level("ERROR"):
        for _ in range(3):
            worker.tick()
    assert len([r for r in caplog.records if "海克斯识别出错" in r.getMessage()]) == 1
    assert "坏了" in augs[0].note


def test_worker_adds_my_build_in_game(qapp):
    from aram_helper.ui.app import PollWorker

    watcher = FakeWatcher(IN_GAME, guide="亚索的出装")
    worker = PollWorker(watcher, FakeAugments(), clock=lambda: 0.0)
    snaps = []
    worker.snapshot.connect(snaps.append)
    worker.tick()
    assert snaps[0].guide == "亚索的出装" and watcher.guides_asked == [157]


def test_worker_asks_the_game_for_my_champion_if_champ_select_was_missed(qapp):
    from aram_helper.ui.app import PollWorker

    watcher = FakeWatcher(IN_GAME, guide="阿卡丽的出装")
    watcher.last_my_champion_id = 0          # 程序是对局中途才打开的
    augments = FakeAugments()
    augments.live_champion_id = 84
    worker = PollWorker(watcher, augments, clock=lambda: 0.0)
    worker.tick()
    assert watcher.guides_asked == [84]


def test_worker_does_not_look_up_builds_outside_the_game(qapp):
    from aram_helper.ui.app import PollWorker

    watcher = FakeWatcher(LOBBY, guide="不该用到")
    PollWorker(watcher, FakeAugments(), clock=lambda: 0.0).tick()
    assert watcher.guides_asked == []


# ---- 导出诊断文件 ----------------------------------------------------------------


@pytest.fixture
def save_dialog(helper, monkeypatch):
    """替换“另存为”窗口：记下默认路径，返回 answer[0]（空字符串表示点了取消）。"""
    from aram_helper.ui import main_window

    calls, answer = [], [""]

    def fake(parent, title, default, file_filter):
        calls.append((default, file_filter))
        return answer[0], file_filter

    monkeypatch.setattr(main_window.QFileDialog, "getSaveFileName", fake)
    return calls, answer


def test_export_asks_where_to_save_txt(helper, tmp_path, save_dialog):
    calls, answer = save_dialog
    revealed = []
    helper.main.reveal = revealed.append
    helper.on_snapshot(IN_GAME)
    answer[0] = str(tmp_path / "给朋友")          # 用户删掉了扩展名
    path = helper.main.export_diagnostics()
    assert path == tmp_path / "给朋友.txt" and revealed == [path]
    assert calls[0][0].endswith(".txt") and "txt" in calls[0][1]
    text = path.read_bytes().decode("utf-8-sig")
    assert "游戏语言：英文（en_US）" in text and "运行记录" in text
    # 下次打开默认在刚才选的文件夹
    answer[0] = ""
    assert helper.main.export_diagnostics() is None   # 点了取消：什么都不写
    assert calls[1][0].startswith(str(tmp_path))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["给朋友.txt"]


def test_export_zip_with_capture(helper, tmp_path, save_dialog):
    import zipfile

    from PIL import Image

    from aram_helper.ui.diagnostics import CAPTURE_NAME, TEXT_NAME

    calls, answer = save_dialog
    helper.main.reveal = lambda path: None
    helper.on_snapshot(IN_GAME)
    helper.on_augments(AugmentSnapshot(note="", ocr_lines=("Quest",), capture=Image.new("RGB", (40, 10), "red")))
    answer[0] = str(tmp_path / "诊断.zip")
    path = helper.main.export_diagnostics()
    assert path == tmp_path / "诊断.zip" and calls[0][0].endswith(".zip")
    with zipfile.ZipFile(path) as zf:
        assert set(zf.namelist()) == {TEXT_NAME, CAPTURE_NAME}
        assert "识别到的文字" in zf.read(TEXT_NAME).decode("utf-8-sig")
        assert Image.open(zf.open(CAPTURE_NAME)).size == (40, 10)


def test_export_diagnostics_failure_does_not_crash(helper, tmp_path, monkeypatch):
    from aram_helper.ui import main_window

    warnings = []
    monkeypatch.setattr(main_window.QMessageBox, "warning", lambda *a: warnings.append(a))
    assert helper.main.export_diagnostics(tmp_path / "missing" / "x.txt") is None
    assert warnings


def test_export_without_dialog_never_overwrites(tmp_path):
    from aram_helper.ui.diagnostics import export_diagnostics

    first = export_diagnostics("a", folder=tmp_path, now=0)
    second = export_diagnostics("b", folder=tmp_path, now=0)
    assert first != second and first.read_bytes() != second.read_bytes()


# ---- 小窗最小化：缩成小按钮，点一下展开 -------------------------------------------


def _header_button(window, text):
    return next(b for b in window.findChildren(QtWidgets.QPushButton, "headerButton") if b.text() == text)


def test_minimize_button_shrinks_to_a_small_chip_and_one_click_restores(qapp, window, guide):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    window.show_snapshot(in_game_with(guide))
    window.move(400, 100)
    window.show()
    qapp.processEvents()
    full = window.geometry()

    QTest.mouseClick(_header_button(window, "–"), Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert window.collapsed and window.isVisible()
    assert not window._panel.isVisible() and window._chip.isVisible()
    small = window.geometry()
    assert small.width() < 100 and small.height() < 40
    assert small.right() == full.right() and small.top() == full.top()   # 右上角不动

    window.show_snapshot(CHAMP_SELECT)
    window.show_snapshot(in_game_with(guide))                            # 内容变了也还是小按钮
    qapp.processEvents()
    assert window.geometry() == small

    QTest.mouseClick(window._chip, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    qapp.processEvents()
    assert not window.collapsed and window._panel.isVisible() and not window._chip.isVisible()
    assert window.geometry() == full


def test_dragging_the_chip_moves_it_without_expanding(qapp, window, guide):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    window.show_snapshot(in_game_with(guide))
    window.move(400, 100)
    window.show()
    window.collapse()
    qapp.processEvents()
    start = window.pos()
    chip = window._chip
    QTest.mousePress(chip, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    QTest.mouseMove(chip, QPoint(5, 45))
    QTest.mouseRelease(chip, Qt.MouseButton.LeftButton, pos=QPoint(5, 45))
    qapp.processEvents()
    assert window.collapsed
    assert window.pos() == start + QPoint(0, 40)


def test_right_click_on_small_window_does_nothing(qapp, window, guide):
    """游戏里右键是走路，误点到小窗上不能弹出菜单，也不能把它缩小、展开或挪走。"""
    from PySide6.QtCore import QPoint, Qt, QTimer
    from PySide6.QtGui import QContextMenuEvent
    from PySide6.QtTest import QTest

    # 有菜单弹出来就记下并马上关掉（菜单的 exec 会一直等着，不关测试就卡住了）
    menus = []

    def close_popups():
        popup = QtWidgets.QApplication.activePopupWidget()
        if popup is not None:
            menus.append(popup)
            popup.close()

    watcher = QTimer()
    watcher.timeout.connect(close_popups)
    watcher.start(20)

    def right_click_everywhere():
        targets = [window, window._panel, window._chip, window._title, window._detail,
                   *window.findChildren(QtWidgets.QPushButton, "headerButton")]
        for target in targets:
            if not target.isVisible():
                continue
            pos = QPoint(3, 3)
            QTest.mouseClick(target, Qt.MouseButton.RightButton, pos=pos)
            event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, target.mapToGlobal(pos))
            QtWidgets.QApplication.sendEvent(target, event)
        QTest.qWait(60)
        close_popups()

    window.show_snapshot(in_game_with(guide))
    window.move(400, 100)
    window.show()
    qapp.processEvents()
    full = window.geometry()
    right_click_everywhere()
    assert not menus and QtWidgets.QApplication.activePopupWidget() is None
    assert window.isVisible() and not window.collapsed and window.geometry() == full

    window.collapse()
    qapp.processEvents()
    small = window.geometry()
    right_click_everywhere()                       # 缩成小按钮时也一样，右键不会展开
    watcher.stop()
    assert not menus and window.collapsed and window.geometry() == small


def test_expanded_window_stays_on_screen(qapp, window, guide):
    window.show_snapshot(in_game_with(guide))
    window.show()
    window.collapse()
    area = QtWidgets.QApplication.primaryScreen().availableGeometry()
    window.move(area.left(), area.top() + 20)          # 小按钮被拖到了屏幕左边
    window.expand()
    assert window.x() >= area.left() and window.geometry().right() <= area.right()


def test_minimized_window_stays_small_this_game_and_expands_next_time(helper, guide):
    helper.on_snapshot(in_game_with(guide))
    helper.tier.collapse()
    helper.on_snapshot(in_game_with(guide))
    assert helper.tier.isVisible() and helper.tier.collapsed   # 这一局一直是小按钮
    helper.on_snapshot(LOBBY)
    helper.on_snapshot(CHAMP_SELECT)                           # 下次选人自动展开
    assert helper.tier.isVisible() and not helper.tier.collapsed
    helper.tier.collapse()
    helper.on_snapshot(in_game_with(guide))                    # 进游戏也展开，先看一眼出装
    assert helper.tier.isVisible() and not helper.tier.collapsed


def test_tray_show_small_window_brings_back_minimized_or_closed(helper, guide):
    helper.on_snapshot(in_game_with(guide))
    helper.tier.collapse()
    helper.restore_small_window()
    assert helper.tier.isVisible() and not helper.tier.collapsed
    helper.tier.hide_requested.emit()                          # 点了 ×
    assert not helper.tier.isVisible()
    helper.restore_small_window()                              # 这局里也能马上找回来
    assert helper.tier.isVisible()
    helper.on_snapshot(in_game_with(guide))
    assert helper.tier.isVisible()


# ---- 卸载 -----------------------------------------------------------------


def test_tray_and_main_window_offer_uninstall(helper):
    assert helper.main._uninstall.text().startswith("卸载")
    if helper.tray is not None:
        texts = [a.text() for a in helper.tray.contextMenu().actions()]
        assert "卸载…" in texts and texts.index("卸载…") < texts.index("退出")


def test_uninstall_from_source_only_explains(helper):
    messages, launched, quits = [], [], []
    helper.app_folder = lambda: None
    helper.inform = lambda title, text: messages.append(text)
    helper.launch_uninstaller = lambda folder, pid: launched.append(folder)
    helper.quit = lambda: quits.append(True)
    assert helper.uninstall() is False
    assert messages and "源码" in messages[0]
    assert not launched and not quits


def test_uninstall_cancelled_does_nothing(helper, tmp_path):
    launched, quits = [], []
    helper.app_folder = lambda: tmp_path
    helper.confirm = lambda title, text: False
    helper.launch_uninstaller = lambda folder, pid: launched.append(folder)
    helper.quit = lambda: quits.append(True)
    assert helper.uninstall() is False
    assert not launched and not quits


def test_uninstall_confirmed_starts_script_then_quits(helper, tmp_path):
    asked, launched, quits = [], [], []
    helper.app_folder = lambda: tmp_path
    helper.confirm = lambda title, text: asked.append(text) or True
    helper.launch_uninstaller = lambda folder, pid: launched.append((folder, pid))
    helper.quit = lambda: quits.append(True)
    assert helper.uninstall() is True
    assert str(tmp_path) in asked[0] and "诊断文件也不会删" in asked[0]
    assert launched == [(tmp_path, os.getpid())]
    assert quits == [True]


def test_uninstall_launch_failure_keeps_running(helper, tmp_path):
    messages, quits = [], []
    helper.app_folder = lambda: tmp_path
    helper.confirm = lambda title, text: True
    helper.inform = lambda title, text: messages.append(text)

    def boom(folder, pid):
        raise OSError("找不到 powershell")

    helper.launch_uninstaller = boom
    helper.quit = lambda: quits.append(True)
    assert helper.uninstall() is False
    assert "卸载.bat" in messages[0]
    assert not quits


# ---- 快捷方式 -------------------------------------------------------------


@pytest.fixture
def links(helper, tmp_path):
    """让程序以为自己是 tmp_path 里的 exe，桌面和开始菜单也在 tmp_path 里。"""
    from aram_helper.shortcuts import DESKTOP, START_MENU, Shortcuts

    exe = tmp_path / "app" / "AramHexHelper.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    folders = {DESKTOP: tmp_path / "Desktop", START_MENU: tmp_path / "Programs"}
    helper.shortcuts = Shortcuts(exe, folders, from_shortcut=False)
    messages = []
    helper.inform = lambda title, text: messages.append(text)
    return folders, messages


def test_source_run_hides_shortcut_options(helper):
    helper.refresh_shortcuts()   # 从源码运行：没有 exe
    assert helper.main.links_box.isHidden() and helper.main.hint.isHidden()


def test_first_run_offers_a_desktop_shortcut_and_one_click_creates_it(helper, links):
    from aram_helper.shortcuts import DESKTOP, LINK_NAME, OURS

    folders, messages = links
    helper.main.show()   # 打开主窗口时自己看一下有没有快捷方式
    assert not helper.main.hint.isHidden()
    assert "桌面" in helper.main.hint_text.text()
    assert not helper.main.links_box.isHidden()
    assert not helper.main.desktop_check.isChecked()

    helper.main.hint_button.click()
    assert (folders[DESKTOP] / LINK_NAME).exists() or os.path.lexists(folders[DESKTOP] / LINK_NAME)
    assert helper.shortcuts.state(DESKTOP) == OURS
    assert helper.main.desktop_check.isChecked()
    assert not helper.main.start_menu_check.isChecked()
    # 提示条变成“已创建”，按钮收起
    assert "已在桌面创建" in helper.main.hint_text.text()
    assert helper.main.hint_button.isHidden()
    assert messages == []
    helper.main._hide_done_hint()   # 过一会儿自己收起来
    assert helper.main.hint.isHidden()
    helper.main.hide()


def test_no_offer_when_opened_from_a_shortcut(helper, links):
    helper.shortcuts.from_shortcut = True
    helper.refresh_shortcuts()
    assert helper.main.hint.isHidden()
    assert not helper.main.links_box.isHidden()


def test_closing_the_hint_keeps_it_closed_this_time(helper, links):
    helper.refresh_shortcuts()
    assert not helper.main.hint.isHidden()
    helper.main.close_hint()
    helper.refresh_shortcuts()
    assert helper.main.hint.isHidden()


def test_checkboxes_create_and_remove(helper, links):
    from aram_helper.shortcuts import DESKTOP, MISSING, OURS, START_MENU

    folders, messages = links
    helper.refresh_shortcuts()
    helper.main.start_menu_check.click()
    assert helper.shortcuts.state(START_MENU) == OURS
    assert helper.main.start_menu_check.isChecked()
    assert helper.main.hint.isHidden()           # 已经有办法打开了，不再提示
    helper.main.start_menu_check.click()
    assert helper.shortcuts.state(START_MENU) == MISSING
    assert not helper.main.start_menu_check.isChecked()
    assert not helper.main.hint.isHidden()       # 都删了，又提示
    assert helper.shortcuts.state(DESKTOP) == MISSING
    assert messages == []


def test_link_to_old_version_offers_to_switch(helper, links, tmp_path):
    from aram_helper.shortcuts import DESKTOP, OURS, Shortcuts

    folders, _ = links
    old = tmp_path / "old" / "AramHexHelper.exe"
    old.parent.mkdir()
    old.write_bytes(b"MZ")
    Shortcuts(old, folders, from_shortcut=False).create(DESKTOP)
    helper.refresh_shortcuts()
    assert "另一个文件夹" in helper.main.hint_text.text()
    assert helper.main.hint_button.text() == "改成这一个"
    helper.main.hint_button.click()
    assert helper.shortcuts.state(DESKTOP) == OURS


def test_shortcut_failure_explains_and_keeps_running(helper, links):
    from aram_helper.shortcuts import DESKTOP, START_MENU, Shortcuts

    _, messages = links
    helper.shortcuts = Shortcuts(helper.shortcuts.exe, {DESKTOP: None, START_MENU: None}, from_shortcut=False)
    assert helper.set_shortcut(DESKTOP, True) is False
    assert messages and "找不到桌面" in messages[0] and "发送到" in messages[0]
    assert not helper.main.desktop_check.isChecked()


def test_tray_menu_has_shortcut_options(qapp, tmp_path, monkeypatch):
    from aram_helper.shortcuts import DESKTOP, OURS, START_MENU, Shortcuts
    from aram_helper.ui import app as app_module

    # offscreen 下没有系统托盘，假装有，把托盘菜单也建出来
    monkeypatch.setattr(app_module.QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    h = app_module.HelperApp(qapp, start_worker=False)
    try:
        assert h.tray is not None
        texts = [a.text() for a in h.tray.contextMenu().actions()]
        assert "快捷方式" in texts and texts.index("快捷方式") < texts.index("卸载…")
        h.refresh_shortcuts()   # 从源码运行：菜单里不显示
        assert not h._links_menu_action.isVisible()

        exe = tmp_path / "AramHexHelper.exe"
        exe.write_bytes(b"MZ")
        h.shortcuts = Shortcuts(exe, {DESKTOP: tmp_path / "Desktop", START_MENU: tmp_path / "Programs"},
                                from_shortcut=False)
        h.tray.contextMenu().aboutToShow.emit()   # 打开托盘菜单时看一下
        assert h._links_menu_action.isVisible()
        action = h._link_actions[DESKTOP]
        assert not action.isChecked()
        action.trigger()
        assert h.shortcuts.state(DESKTOP) == OURS and action.isChecked()
        assert h.main.desktop_check.isChecked()
        action.trigger()
        assert h.shortcuts.state(DESKTOP) != OURS and not action.isChecked()
    finally:
        h.tray.hide()
        for w in (h.main, h.tier, h.overlay):
            w.deleteLater()


def test_tray_menu_opens_the_tft_helper_download_page(qapp, monkeypatch):
    # 云顶之弈助手现在是单独的软件（HHCreator/tft-helper），托盘菜单里只留一个打开它下载页的入口
    from aram_helper.ui import app as app_module

    monkeypatch.setattr(app_module.QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    h = app_module.HelperApp(qapp, start_worker=False)
    try:
        opened, launched = [], []
        h.open_url = opened.append
        h.launch_process = lambda command, env: launched.append(command)
        actions = h.tray.contextMenu().actions()
        texts = [a.text() for a in actions]
        assert "打开云顶之弈助手" not in texts
        assert texts.index("下载云顶之弈助手…") < texts.index("快捷方式")
        actions[texts.index("下载云顶之弈助手…")].trigger()
        assert opened == ["https://github.com/HHCreator/tft-helper/releases/latest"] and launched == []
    finally:
        h.tray.hide()
        for w in (h.main, h.tier, h.overlay):
            w.deleteLater()


def test_overlay_marks_card_that_was_not_recognized(helper, fake):
    from aram_helper.ui.augment_overlay import missing_rects

    client = fake.client()
    rects = (Rect(300, 420, 90, 22), Rect(700, 420, 90, 22), Rect(1100, 420, 90, 22))
    cards = tuple(CardView(r, rect) for r, rect in zip(client.rate_augments(157, [3048, 1095, 1322]), rects))
    aug = AugmentSnapshot(champion_id=157, game_rect=Rect(0, 0, 1920, 1080), cards=cards,
                          missing=(Rect(1383, 410, 307, 44),))
    (gap,) = missing_rects(aug, 1.0)
    assert gap.bottom() < 410 and abs(gap.center().x() - 1536.5) < 1   # 在那张卡标题的上方
    helper.on_snapshot(IN_GAME)
    helper.on_augments(aug)
    assert helper.overlay.geometry().right() >= gap.right()           # 悬浮层把提示也包进去了
    assert not helper.overlay.grab().isNull()
    assert "还有 1 张没认出" in helper.main.diagnostics_text()
