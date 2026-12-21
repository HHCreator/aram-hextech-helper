"""英雄头像、装备图标：后台下载、只放内存、换数据地址、失败后过一会儿再试；小窗里头像和装备图标的显示。

用 Qt 的 offscreen 模式跑。下载是假的（不联网）。
"""

from __future__ import annotations

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", reason="没有可用的 Qt", exc_type=ImportError)

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402

from aram_helper.game.watcher import Snapshot  # noqa: E402
from aram_helper.ui import icons as icons_module  # noqa: E402
from aram_helper.ui.icons import IconStore, candidate_urls  # noqa: E402

CN = "https://data.aramkit.cn"
COM = "https://data.aramkit.com"
YASUO_ICON = f"{CN}/assets/champion/157-617df344cd83.webp"


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def png(color: str, size: int = 64) -> bytes:
    image = QImage(size, size, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    raw = QByteArray()
    buffer = QBuffer(raw)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(raw)


def wait_until(qapp, condition, timeout=5.0):
    deadline = time.time() + timeout
    while not condition() and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()
    return condition()


class FakeFetch:
    """假下载：记下每次请求的地址；broken 里的主机连不上。"""

    def __init__(self, color: str = "#ff0000") -> None:
        self.urls: list[str] = []
        self.broken: set[str] = set()
        self.color = color
        self.lock = threading.Lock()

    def __call__(self, url: str) -> bytes:
        with self.lock:
            self.urls.append(url)
        if any(url.startswith(host) for host in self.broken):
            raise OSError("connect failed")
        return png(self.color)


def test_candidate_urls_switch_to_the_other_data_host():
    path = "/assets/item/3031-1dd45a28b705.webp"
    assert candidate_urls(CN + path) == [CN + path, COM + path]
    assert candidate_urls(COM + path) == [COM + path, CN + path]
    assert candidate_urls(CN + path, prefer=COM) == [COM + path, CN + path]
    assert candidate_urls("https://example.com/a.png") == ["https://example.com/a.png"]


def test_icons_download_in_the_background_and_stay_in_memory(qapp, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fetch = FakeFetch()
    store = IconStore(fetch)
    changed: list[bool] = []
    store.changed.connect(lambda: changed.append(True))
    assert store.pixmap(YASUO_ICON, 24) is None             # 第一次：还没有，开始下载
    assert store.img_html(YASUO_ICON, 16) == ""
    assert wait_until(qapp, lambda: store.has(YASUO_ICON) and changed)
    pixmap = store.pixmap(YASUO_ICON, 24, radius=4)
    assert pixmap is not None and pixmap.deviceIndependentSize().width() == 24
    html = store.img_html(YASUO_ICON, 16)
    assert html.startswith('<img src="data:image/png;base64,') and 'width="16" height="16"' in html
    # 再用到不会再下载；不往硬盘写任何文件
    store.pixmap(YASUO_ICON, 24)
    assert fetch.urls == [YASUO_ICON]
    assert list(tmp_path.iterdir()) == []
    store.shutdown(wait=True)


def test_icon_comes_from_the_other_host_when_one_fails(qapp):
    fetch = FakeFetch()
    fetch.broken.add(CN)
    store = IconStore(fetch)
    store.request(YASUO_ICON)
    assert wait_until(qapp, lambda: store.has(YASUO_ICON))
    assert fetch.urls == [YASUO_ICON, YASUO_ICON.replace(CN, COM)]
    # 之后先用好用的那个地址，不用每张图都先等坏的那个
    item = f"{CN}/assets/item/3031-1dd45a28b705.webp"
    store.request(item)
    assert wait_until(qapp, lambda: store.has(item))
    assert fetch.urls[-1] == item.replace(CN, COM) and len(fetch.urls) == 3
    store.shutdown(wait=True)


def test_failed_icon_is_tried_again_after_a_while(qapp):
    now = [1000.0]
    fetch = FakeFetch()
    fetch.broken.update({CN, COM})
    store = IconStore(fetch, clock=lambda: now[0])
    store.request(YASUO_ICON)
    assert wait_until(qapp, lambda: store.counts == (0, 0, 1))
    tried = len(fetch.urls)
    assert tried == 2                                        # 两个地址都试过
    store.request(YASUO_ICON)                                # 刚失败：不马上再试
    qapp.processEvents()
    assert len(fetch.urls) == tried
    fetch.broken.clear()
    now[0] += icons_module.RETRY_S
    assert store.pixmap(YASUO_ICON, 24) is None              # 歇够了，用到时再下载
    assert wait_until(qapp, lambda: store.has(YASUO_ICON))
    store.shutdown(wait=True)


def test_store_without_fetch_never_downloads(qapp):
    store = IconStore()
    assert store.pixmap(YASUO_ICON, 24) is None and store.img_html(YASUO_ICON, 16) == ""
    assert store.counts == (0, 0, 0)
    assert store.pixmap("", 24) is None


def test_only_real_images_are_kept_and_memory_is_capped(qapp, monkeypatch):
    monkeypatch.setattr(icons_module, "MAX_IMAGES", 3)
    store = IconStore()
    assert not store.put(YASUO_ICON, b"<html>blocked</html>")
    urls = [f"{CN}/assets/item/{n}.webp" for n in range(5)]
    for url in urls:
        assert store.put(url, png("#00ff00"))
        store.img_html(url, 16)
    assert [store.has(url) for url in urls] == [False, False, True, True, True]   # 最久没用的先扔
    assert all(key[0] in urls[2:] for key in store._data_urls)


def test_shutdown_stops_new_downloads(qapp):
    fetch = FakeFetch()
    store = IconStore(fetch)
    store.shutdown(wait=True)
    store.request(YASUO_ICON)
    qapp.processEvents()
    assert fetch.urls == []


# ---- 小窗 -------------------------------------------------------------------------


@pytest.fixture
def guide(fake):
    from aram_helper.game.guide import GuideBook

    return GuideBook(fake.client()).guide(157)


def champ_select_snapshot(fake, guide):
    from aram_helper.game.champ_select import ChampSelectState, build_rows

    client = fake.client()
    state = ChampSelectState(157, (84,), (7, 999999))
    rows = tuple(build_rows(state, client.champion_tier_map()))
    return Snapshot(True, "ChampSelect", "选人中", rows=rows, data_version="16.23", guide=guide)


def in_game(guide):
    return Snapshot(True, "InProgress", "对局进行中", locale="en_US", guide=guide)


@pytest.fixture
def window(qapp):
    from aram_helper.ui.tier_window import TierWindow

    store = IconStore(FakeFetch())
    w = TierWindow(store)
    w.store = store
    yield w
    w.hide()
    w.deleteLater()
    store.shutdown(wait=True)


def portrait_color(label) -> QColor:
    image = label.pixmap().toImage()
    return image.pixelColor(image.width() // 2, image.height() // 4)


def test_champ_select_rows_show_portraits_once_downloaded(qapp, window, fake, guide):
    from aram_helper.ui.tier_window import PORTRAIT

    window.show_snapshot(champ_select_snapshot(fake, guide))
    faces = [face for face, _ in window._portraits]
    assert [row.champion_id for _, row in window._portraits] == [157, 84, 7, 999999]
    assert all(face.width() == PORTRAIT for face in faces)
    assert portrait_color(faces[0]).name() != "#ff0000"        # 先是写着「亚」的占位
    assert wait_until(qapp, lambda: portrait_color(faces[0]).name() == "#ff0000")
    assert portrait_color(faces[-1]).name() != "#ff0000"       # 没有头像地址的一直是占位
    # 召唤师技能前面也有小图标
    assert window._detail.text().count("<img") == 2


def test_champ_select_prefetches_icons_for_the_game(qapp, window, fake, guide):
    from aram_helper.ui.tier_window import guide_icons

    window.show_snapshot(champ_select_snapshot(fake, guide))
    core = guide.build.core
    wanted = guide_icons(guide)
    assert guide.icon in wanted and set(core.items.icons) <= set(wanted) and core.boots.icons[0] in wanted
    assert wait_until(qapp, lambda: all(window.store.has(url) for url in wanted))


def test_in_game_build_shows_item_icons(qapp, window, guide):
    window.show_snapshot(in_game(guide))
    assert "<img" not in window._detail.text()                 # 还没下载好：只有名字
    core = guide.build.core
    assert wait_until(qapp, lambda: window._detail.text().count("<img") >= 3 + 2 + 1 + 2)
    detail = window._detail.text()
    # 出门装（2 种）、核心（3 件）、鞋子、补充装备（2 件）各一个图标；名字都还在
    assert detail.count("<img") == 2 + 3 + 1 + 2
    for name in ("灵巧披风", "增幅典籍 ×2", "毁坏仪式", "育恩塔尔荒野箭", "死亡之舞", "暴食胫甲", "振奋盔甲", "饮血剑"):
        assert name in detail
    assert len(set(core.items.icons)) == 3


def test_icons_arriving_keep_the_chosen_build_and_open_list(qapp, window, guide):
    window.show_snapshot(in_game(guide))
    window._on_detail_link("build:open")
    window._on_detail_link("build:pick:1")
    window._on_detail_link("build:open")
    assert window.build_choice.listing == "crit"
    assert wait_until(qapp, lambda: "<img" in window._detail.text())
    qapp.processEvents()
    assert window.build_choice.listing == "crit" and window.build_choice.key == guide.build.cores[1].key
    detail = window._detail.text()
    assert "收起" in detail and "暴击 第 2 套" in detail


def test_build_list_rows_start_with_an_icon_strip():
    from aram_helper.ui.tier_window import build_list_html

    from aram_helper.data.models import ChampionBuild, CoreBuild, OptionStat

    core = CoreBuild("crit", OptionStat(("A", "B", "C"), 0.6, 0.2, 500, (1, 2, 3), ("u1", "u2", "u3")))
    build = ChampionBuild(157, 0.55, cores=(core, CoreBuild("crit", OptionStat(("D",), 0.5, 0.1, 500, (4,), ("u4",)))))
    html = build_list_html(build, core, "crit", icon=lambda url: f"[{url}]")
    assert "[u1]&nbsp;[u2]&nbsp;[u3]&nbsp; A → B → C" in html        # 图标一排在前，名字在后
    assert "[u4]&nbsp; D" in html


def test_later_items_get_an_icon_column_only_when_icons_are_there(guide):
    from aram_helper.ui.tier_window import later_items_html

    core = guide.build.core
    plain = later_items_html(core)
    assert "<td>振奋盔甲</td>" in plain and "<img" not in plain and 'colspan="5"' not in plain
    with_icons = later_items_html(core, icon=lambda url: "<img>")
    assert with_icons.count('<td width="20"><img></td>') == 2 and "<td>振奋盔甲</td>" in with_icons
