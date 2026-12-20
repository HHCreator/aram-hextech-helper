from __future__ import annotations

import time

import httpx
import pytest
from conftest import CN, COM

from aram_helper.data import AramKitClient, AramKitError
from aram_helper.data.aramkit import ORIGIN_RETRY_S, VERSIONS_TTL_S
from aram_helper.data.models import DataStatus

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
    assert wind.gain is None
    assert bee.source == "champion" and bee.tier == "S"
    assert bee.augment.name == "弹跳蜜蜂"
    assert bee.gain == pytest.approx(0.7007 - 0.5885)
    assert bee.pick_rate == pytest.approx(0.0462)      # 选取率
    assert wind.pick_rate == pytest.approx(0.0017)     # 通用数据也有选取率
    assert astral.source == "none" and astral.tier == ""


def test_stage_gain_compares_with_champion_overall_win_rate(fake):
    # 和 ARAMKit 网站一样：分阶段的收益率也是减英雄的整体平均胜率
    (bee,) = fake.client().rate_augments(YASUO, [3048], stage=2)
    assert bee.win_rate == pytest.approx(0.6742) and bee.pick_rate == pytest.approx(0.0218)
    assert bee.gain == pytest.approx(0.6742 - 0.5885)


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


# ---- 大乱斗平衡调整、召唤师技能、加点、出装 -----------------------------------------


def test_champion_balance(fake):
    client = fake.client()
    leblanc = client.champion_balance(7)
    assert [(m.label, m.value_text, m.is_buff) for m in leblanc.modifiers] == [
        ("技能急速", "+20", True),
        ("造成伤害", "+10%", True),
        ("承受伤害", "-10%", True),        # 少受伤害是加强
    ]
    akali = client.champion_balance(84)
    assert [(c.key, c.ability) for c in akali.ability_changes] == [("P", "我流忍法！潜龙印"), ("R", "我流秘奥义！表里杀缭乱")]
    assert akali.ability_changes[0].lines == ("法术强度系数改为 65%（原为 55%）。",)
    rell = client.champion_balance(526)
    assert [m.is_buff for m in rell.modifiers] == [False, False]
    assert client.champion_balance(22).empty   # 艾希没有调整
    assert client.champion_balance(999999).empty


def test_champion_build(fake):
    build = fake.client().champion_build(YASUO)
    assert build.champion_win_rate == pytest.approx(0.5885)
    flash_mark = build.summoners[0]
    assert flash_mark.names == ("闪现", "标记") and flash_mark.ids == (4, 32)
    assert flash_mark.win_rate == pytest.approx(0.5904) and flash_mark.pick_rate == pytest.approx(0.9316)
    skills = build.skills[0]
    assert skills.names == ("E", "Q", "W")
    assert skills.gain(build.champion_win_rate) == pytest.approx(0.6189 - 0.5885)
    core = build.core
    assert core.archetype == "crit" and core.archetype_label == "暴击"
    assert core.items.names == ("毁坏仪式", "育恩塔尔荒野箭", "死亡之舞")
    assert core.items.win_rate == pytest.approx(0.6601)
    assert core.starters.names == ("灵巧披风", "增幅典籍", "增幅典籍")
    assert core.boots.names == ("暴食胫甲",)
    assert [o.names for o in core.later] == [("振奋盔甲",), ("饮血剑",)]
    assert core.rank == 1 and core.archetype_win_rate == pytest.approx(0.6214)
    assert core.archetype_pick_rate == pytest.approx(0.5144)


def test_champion_build_has_icon_urls_for_items_and_summoner_spells(fake):
    """小窗在装备、召唤师技能名字前面画小图标：地址来自名称文件里的 icon，和数据在同一个服务器上。"""
    build = fake.client().champion_build(YASUO)
    assert build.summoners[0].icons == (
        "https://data.aramkit.cn/assets/summoner/4-ed4c4cfb61c1.webp",
        "https://data.aramkit.cn/assets/summoner/32-4a528e051c13.webp",
    )
    core = build.core
    for option in (core.items, core.starters, core.boots, *core.later):
        assert len(option.icons) == len(option.ids)
        assert all(url.startswith("https://data.aramkit.cn/assets/item/") and url.endswith(".webp")
                   for url in option.icons)
    assert core.items.icons[0].split("/")[-1].startswith(f"{core.items.ids[0]}-")
    assert build.skills[0].icons == ()      # 技能加点没有图标


def test_champion_build_without_icons_in_the_names_file(fake):
    """名称文件里没有 icon（ARAMKit 改版之类）时照常有出装，只是没有图标。"""
    path = next(p for p in fake.routes if p.endswith("/zh-CN/resources/items.json"))
    fake.routes[path] = {key: {"name": row["name"]} for key, row in fake.routes[path].items()}
    core = fake.client().champion_build(YASUO).core
    assert core.items.names == ("毁坏仪式", "育恩塔尔荒野箭", "死亡之舞")
    assert core.items.icons == ("", "", "")


def test_champion_build_lists_every_core_build(fake):
    """“更多出装”用：每个流派的每一套核心出装都有，按流派排名、再按这一套的排名；每套带自己的出门装、鞋和后续装备。"""
    build = fake.client().champion_build(YASUO)
    assert [(c.archetype, c.rank) for c in build.cores] == [("crit", 1), ("crit", 2), ("bruiser", 1)]
    assert build.core is build.cores[0]
    assert build.archetypes == ("crit", "bruiser")
    second = build.cores[1]
    assert second.items.names == ("育恩塔尔荒野箭", "毁坏仪式", "无尽之刃")
    assert second.items.win_rate == pytest.approx(0.6361) and second.items.pick_rate == pytest.approx(0.1587)
    assert second.starters.names == ("增幅典籍", "以太精魂") and second.boots.names == ("狂战士胫甲",)
    assert [o.names for o in second.later] == [("幻影之舞",), ("饮血剑",)]
    assert second.key == ("crit", (3032, 123430, 3031))
    bruiser = build.cores[2]
    assert bruiser.archetype_label == "战士" and bruiser.archetype_pick_rate == pytest.approx(0.0678)
    assert bruiser.items.names == ("毁坏仪式", "破败王者之刃", "死亡之舞")


def test_champion_build_keeps_every_later_item(fake):
    """补充装备：ARAMKit 给多少件就留多少件（以前只留前 3 件），顺序按 ARAMKit 的排名。"""
    fake.add_later_items()
    core = fake.client().champion_build(YASUO).core
    assert len(core.later) == 18
    assert [o.names[0] for o in core.later[:4]] == ["振奋盔甲", "饮血剑", "无尽之刃", "无穷饥渴"]
    trinity = core.later[13]
    assert trinity.names == ("三相之力",) and trinity.ids == (3078,)
    assert trinity.win_rate == pytest.approx(0.7193) and trinity.pick_rate == pytest.approx(0.0004)
    assert trinity.sample_count == 57


def test_stage_ratings_fall_back_to_that_stages_global_data(fake):
    client = fake.client()
    # 风语者的祝福：亚索没有这张卡的数据，用全英雄的；分阶段时用全英雄这一阶段的
    assert client.rate_augments(YASUO, [1095])[0].win_rate == pytest.approx(0.5792)
    stage2 = client.rate_augments(YASUO, [1095], stage=2)[0]
    assert stage2.source == "global" and stage2.win_rate == pytest.approx(0.5909)
    bee = client.rate_augments(YASUO, [3048], stage=2)[0]
    assert bee.source == "champion" and bee.win_rate == pytest.approx(0.6742)


# ---- 两个数据地址（中文站 data.aramkit.cn、英文站 data.aramkit.com）互相顶替 ----------

CN_HOST, COM_HOST = "data.aramkit.cn", "data.aramkit.com"


def test_default_client_knows_both_data_servers():
    client = AramKitClient()
    try:
        assert client.endpoint_report().count("还没用过") == 2
        assert CN_HOST in client.endpoint_report() and COM_HOST in client.endpoint_report()
    finally:
        client.close()


def test_uses_english_site_data_when_chinese_one_is_blocked(fake):
    fake.broken[CN_HOST] = "connect"
    client = fake.client(origins=(CN, COM))
    tiers = client.champion_tiers()
    assert tiers[0].champion.title == "亚索"
    assert client.status() == DataStatus("16.23", COM_HOST, "")
    client.champion_augments(YASUO)
    # .cn 只在第一次一起试的时候请求过；之后的文件都直接从 .com 取，不再等它出错
    assert fake.requests_to(CN_HOST) == ["/data/versions.json"]
    report = client.endpoint_report()
    assert f"{CN_HOST}：成功 0 次，失败 1 次" in report and "连不上" in report
    assert f"{COM_HOST}：成功 4 次" in report and report.rstrip().endswith("← 正在用")


def test_first_load_takes_whichever_answers_first(fake):
    fake.broken[CN_HOST] = "slow"
    client = fake.client(origins=(CN, COM))
    started = time.monotonic()
    assert client.version().version == "16.23"
    assert time.monotonic() - started < 0.8   # 不等慢的那个
    assert client.status().source == COM_HOST


def test_switches_server_when_the_one_in_use_breaks(fake, caplog):
    now = [1000.0]
    fake.broken[COM_HOST] = "403"
    client = fake.client(origins=(CN, COM), clock=lambda: now[0])
    client.champion_tiers()
    assert client.status().source == CN_HOST
    # 过了一会儿 .cn 被墙、.com 好了
    now[0] += ORIGIN_RETRY_S + 1
    fake.broken = {CN_HOST: "timeout"}
    with caplog.at_level("INFO"):
        stats = client.champion_augments(YASUO)
    assert stats.stats[3048].tier == "S"
    assert client.status() == DataStatus("16.23", COM_HOST, "")
    assert any("改用 data.aramkit.com" in r.getMessage() for r in caplog.records)
    assert any("data.aramkit.cn 出错：连接超时" in r.getMessage() for r in caplog.records)


def test_both_servers_down_explains_each_and_does_not_wait_every_time(fake):
    now = [1000.0]
    fake.broken = {CN_HOST: "connect", COM_HOST: "html"}
    client = fake.client(origins=(CN, COM), clock=lambda: now[0])
    with pytest.raises(AramKitError) as first:
        client.champion_tiers()
    message = str(first.value)
    assert "数据地址都连不上" in message
    assert f"{CN_HOST}：连不上" in message and f"{COM_HOST}：返回的不是数据（可能被网络拦截了）" in message
    assert message.endswith("每 30 秒自动重试")
    status = client.status()
    assert status.version == "" and status.source == "" and CN_HOST in status.error and "重试" not in status.error

    # 歇着的这段时间里再要数据：直接报上次的原因，不发请求，不卡住轮询
    count = len(fake.hits)
    now[0] += 10
    with pytest.raises(AramKitError) as again:
        client.champion_tiers()
    assert str(again.value) == message   # 文字不变，界面不用每秒重画
    assert len(fake.hits) == count

    # 网络恢复，歇够了就自动重新连上
    fake.broken = {}
    now[0] += ORIGIN_RETRY_S
    assert client.champion_tiers()[0].champion.id == YASUO
    assert client.status().error == "" and client.status().source in (CN_HOST, COM_HOST)


def test_missing_file_on_every_server_is_not_a_network_problem(fake):
    client = fake.client(origins=(CN, COM))
    client.version()
    with pytest.raises(AramKitError, match="没有这份数据"):
        client.champion_augments(999999)
    assert client.status().error == ""
    # 地址本身没问题，接着照常用
    assert client.champion_tiers()[0].champion.id == YASUO


def test_sends_the_matching_site_as_referer(fake):
    seen = {}
    original = fake.handler

    def handler(request):
        seen[request.url.host] = request.headers.get("referer")
        return original(request)

    client = AramKitClient(http=httpx.Client(transport=httpx.MockTransport(handler)), origins=(CN, COM))
    client.version()
    deadline = time.monotonic() + 2
    while len(seen) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert seen == {CN_HOST: "https://aramkit.cn/", COM_HOST: "https://aramkit.com/"}


# ---- 长时间开着：内存里的数据不越攒越多 ------------------------------------------


def detail_paths(client):
    return [path for path in client._memory if "/augment-details/" in path]


def test_detail_files_kept_in_memory_are_capped(fake, monkeypatch):
    from aram_helper.data import aramkit

    monkeypatch.setitem(aramkit.CACHE_LIMITS, "/augment-details/", 2)
    client = fake.client()
    for augment_id in (3048, 1095, 1322):
        assert client.augment_detail(augment_id) is not None
    assert len(detail_paths(client)) == 2                  # 只留最近用过的两个
    requests = len(fake.requests)
    client.augment_detail(1322)
    client.augment_detail(1095)
    assert len(fake.requests) == requests                  # 还在内存里：不重新下载
    assert client.augment_detail(3048) is not None         # 被挤掉的：用到时重新下载
    assert len(fake.requests) == requests + 1
    assert len(detail_paths(client)) == 2


def test_default_caps_cover_a_pick_screen():
    from aram_helper.data.aramkit import CACHE_LIMITS

    # 一次选择最多 4 张卡 + 之前选过的 3 张，还要留出刷新的余地
    assert CACHE_LIMITS["/augment-details/"] >= 16 and CACHE_LIMITS["/champion-details/"] >= 2


def test_old_version_is_dropped_from_memory_when_data_updates(fake, caplog):
    now = [1000.0]
    client = fake.client(clock=lambda: now[0])
    old = client.version()
    client.champion_tiers()
    client.augment_detail(3048)
    names = client.champions()
    assert client.champions() is names                     # 名称表只整理一次
    # ARAMKit 发布了新数据：路径换了，内容一样
    versions = fake.routes["/data/versions.json"]
    new = dict(versions["versions"][0], dataPath="data/16.24-20261213-aaaaaaaaaaaa",
               resourcePath="resources/16.24-bbbbbbbbbbbb", version="16.24")
    fake.routes["/data/versions.json"] = {"latest": "16.24", "versions": [new, *versions["versions"]]}
    for path, body in list(fake.routes.items()):
        if path.startswith((f"/{old.data_path}/", f"/{old.resource_path}/")):
            fake.routes[path.replace(old.data_path, new["dataPath"]).replace(old.resource_path, new["resourcePath"])] = body
    now[0] += VERSIONS_TTL_S + 1
    with caplog.at_level("INFO"):
        assert client.champion_tiers()[0].champion.id == YASUO
    assert client.version().version == "16.24"
    assert not any(p.startswith((old.data_path, old.resource_path)) for p in client._memory)
    assert all(not part.startswith((old.data_path, old.resource_path)) for key in client._derived for part in key[1:])
    assert client.champions() is not names
    assert any("旧版本" in r.getMessage() for r in caplog.records)


def test_cli_rate_and_champ_show_pick_rate_and_gain(fake, monkeypatch, capsys):
    import aram_helper.__main__ as cli

    monkeypatch.setattr(cli, "AramKitClient", lambda **kwargs: fake.client())
    assert cli.main(["rate", "亚索", "弹跳蜜蜂", "风语者的祝福"]) == 0
    out = capsys.readouterr().out
    assert "胜率    选取率   收益率" in out
    bee = next(line for line in out.splitlines() if "弹跳蜜蜂" in line)
    assert " 70.1%    4.6%   +11.2%" in bee
    wind = next(line for line in out.splitlines() if "风语者的祝福" in line)
    assert "   -   " in wind and "通用数据" in wind          # 通用数据没有收益率
    assert cli.main(["champ", "亚索", "--top", "3"]) == 0
    out = capsys.readouterr().out
    assert "   1  S   70.1%    4.6%   +11.2%  [棱彩] 弹跳蜜蜂" in out
