from __future__ import annotations

import pytest

from aram_helper.data import AramKitError
from aram_helper.data.aramkit import VERSIONS_TTL_S

YASUO = 157


def test_version_uses_latest(fake):
    v = fake.client().version()
    assert v.version == "16.23"
    assert v.data_path.startswith("data/16.23-")
    assert v.resource_path.startswith("resources/16.23-")


def test_champion_tiers_sorted_with_names(fake):
    tiers = fake.client().champion_tiers()
    assert [t.rank for t in tiers] == sorted(t.rank for t in tiers)
    first = tiers[0]
    assert (first.champion.id, first.champion.name, first.champion.title) == (YASUO, "疾风剑豪", "亚索")
    assert first.tier == "S"
    assert first.win_rate == pytest.approx(0.5885)
    by_id = {t.champion.id: t for t in tiers}
    assert by_id[22].tier == "D"  # 寒冰射手


def test_champion_augments_all_and_stage(fake):
    client = fake.client()
    data = client.champion_augments(YASUO)
    assert data.champion_tier == "S"
    assert data.stage is None
    top = data.stats[3048]  # 弹跳蜜蜂
    assert (top.tier, top.rank) == ("S", 1)
    assert top.win_rate == pytest.approx(0.7007)
    assert top.global_tier == "S"
    assert top.available_stages == (1, 2)

    stage2 = client.champion_augments(YASUO, stage=2)
    assert stage2.stage == 2
    assert stage2.stats[3048].win_rate == pytest.approx(0.6742)


def test_invalid_stage_falls_back_to_all(fake):
    data = fake.client().champion_augments(YASUO, stage=9)
    assert data.stage is None
    assert len(data.stats) > 100


def test_rate_augments_keeps_order_and_falls_back(fake):
    # 弹跳蜜蜂：亚索有专属数据；风语者的祝福：亚索没有，退回通用数据；星界躯体：样本里两边都没有
    ratings = fake.client().rate_augments(YASUO, [1095, 3048, 1013])
    assert [r.augment.id for r in ratings] == [1095, 3048, 1013]
    wind, bee, astral = ratings
    assert wind.source == "global" and wind.tier == "S"
    assert wind.win_rate_delta is None
    assert bee.source == "champion" and bee.tier == "S"
    assert bee.augment.name == "弹跳蜜蜂"
    assert bee.win_rate_delta == pytest.approx(0.7007 - 0.5885)
    assert astral.source == "none" and astral.tier == ""


def test_immutable_files_are_cached_in_memory(fake):
    client = fake.client()
    client.champion_tiers()
    client.champion_tiers()
    client.champion_augments(YASUO)
    client.champion_augments(YASUO, stage=1)
    paths = fake.requests
    assert len(paths) == len(set(paths)), paths


def test_keeps_current_data_when_version_check_fails(fake):
    now = [1000.0]
    client = fake.client(clock=lambda: now[0])
    client.champion_tiers()
    fake.offline = True
    now[0] += VERSIONS_TTL_S + 1
    # 检查新版本失败，但已下载的数据还在内存里，照常可用
    assert client.champion_tiers()[0].champion.id == YASUO


def test_nothing_written_to_disk(fake, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    client = fake.client()
    client.champion_tiers()
    client.champion_augments(YASUO)
    client.rate_augments(YASUO, [3048, 1095])
    assert list(tmp_path.iterdir()) == []


def test_offline_at_startup_raises(fake):
    fake.offline = True
    with pytest.raises(AramKitError):
        fake.client().champion_tiers()


def test_versions_rechecked_after_ttl(fake):
    now = [1000.0]
    client = fake.client(clock=lambda: now[0])
    client.version()
    client.version()
    assert fake.requests.count("/data/versions.json") == 1
    now[0] += VERSIONS_TTL_S + 1
    client.version()
    assert fake.requests.count("/data/versions.json") == 2


def test_missing_champion_detail_raises(fake):
    with pytest.raises(AramKitError):
        fake.client().champion_augments(999999)


def test_name_locale_mapping():
    from aram_helper.data import name_locale_for

    assert name_locale_for("en_US") == "en-US"
    assert name_locale_for("en_GB") == "en-US"
    assert name_locale_for("zh_CN") == "zh-CN"
    assert name_locale_for("zh_TW") == "zh-TW"
    assert name_locale_for("zh_MY") == "zh-CN"
    assert name_locale_for("ko_KR") == "ko-KR"
    assert name_locale_for("pt_BR") == "pt-BR"
    assert name_locale_for("de_DE") is None
    assert name_locale_for("") is None


def test_augment_names_in_other_language(fake):
    client = fake.client()
    assert client.augment_names("en-US")[1001] == "Titan's Resolve"
    assert client.augment_names("zh-TW")[1001] == "泰坦的決意"
    assert client.augment_names("zh-CN")[1001] == "泰坦的坚决"
    with pytest.raises(AramKitError):
        client.augment_names("de-DE")
