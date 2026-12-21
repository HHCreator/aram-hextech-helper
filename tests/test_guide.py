"""小窗里的英雄攻略：缓存、加载失败后重试。"""

from __future__ import annotations

import pytest

from aram_helper.game.guide import RETRY_S, GuideBook


def test_guide_has_everything_for_the_small_window(fake):
    guide = GuideBook(fake.client()).guide(157)
    assert guide.name == "亚索" and guide.tier == "S"
    assert guide.win_rate == pytest.approx(0.5885)
    assert guide.data_version == "16.23"
    assert [c.key for c in guide.balance.ability_changes] == ["W"]
    assert guide.build.summoners[0].names == ("闪现", "标记")
    assert guide.error == ""
    assert guide.icon == "https://data.aramkit.cn/assets/champion/157-617df344cd83.webp"


def test_guides_are_cached(fake):
    book = GuideBook(fake.client())
    first = book.guide(157)
    count = len(fake.requests)
    assert book.guide(157) is first
    assert len(fake.requests) == count


def test_no_champion():
    assert GuideBook(None).guide(0) is None


def test_missing_build_is_retried_later(fake):
    now = [0.0]
    book = GuideBook(fake.client(), clock=lambda: now[0])
    guide = book.guide(22)                    # 样本里没有艾希的详情
    assert guide.name == "艾希" and guide.tier == "D"
    assert guide.build is None and guide.error
    assert book.guide(22) is guide            # 不会每秒都去请求
    now[0] += RETRY_S
    assert book.guide(22) is not guide        # 隔一会儿再试


def test_offline(fake):
    fake.offline = True
    assert GuideBook(fake.client()).guide(157) is None


def test_guide_cache_keeps_only_recent_champions(fake, monkeypatch):
    from aram_helper.game import guide

    monkeypatch.setattr(guide, "CACHE_SIZE", 2)
    book = GuideBook(fake.client())
    first = book.guide(157)
    book.guide(1)          # 别的英雄（假数据里没有详情，也会记一条）
    book.guide(2)
    assert len(book._cache) == 2 and (157, "16.23") not in book._cache   # 最久没用的被挤掉
    assert book.guide(157) == first
