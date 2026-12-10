"""ARAMKit 查询工具（aram_helper.kit）的测试。

数据来自 conftest 里的假 ARAMKit；kit.json 是查询工具另外要用的文件，2026-12-07 取自 data.aramkit.com
（16.23）并裁剪：英文英雄名、职业、地图、亚索的 P/Q 技能、无尽之刃的装备详情、装备排行、三个趣味榜单、
海克斯品质概率、地图排行、全英雄场均数据、弹跳蜜蜂完整的海克斯详情（含最适合的英雄和各轮数据）、
亚索拿弹跳蜜蜂时的装备和出装。
"""

from __future__ import annotations

import json
import os
import time

import httpx
import pytest
from conftest import FIXTURES, FakeAramKit

from aram_helper.kit import catalog
from aram_helper.kit.cache import VERSIONS_TTL_S, DiskCacheTransport
from aram_helper.kit.cli import build_parser, main, make_client
from aram_helper.kit.names import Ambiguous, NotFound, resolve_name
from aram_helper.kit.query import PickError, pick, shape
from aram_helper.kit.table import Options, arrange, count, pct, signed

KIT = json.loads((FIXTURES / "kit.json").read_text(encoding="utf-8"))


@pytest.fixture
def kit_fake(fake: FakeAramKit) -> FakeAramKit:
    versions = fake.routes["/data/versions.json"]
    latest = next(v for v in versions["versions"] if v["version"] == versions["latest"])
    data, res = latest["dataPath"], latest["resourcePath"]
    stats = f"/{data}/stats/all"
    # 原来的片段裁掉了职业和装备说明，这里补上
    for key, roles in KIT["championRoles"].items():
        fake.routes[f"/{res}/zh-CN/resources/champions.json"][key]["roles"] = roles
    fake.routes[f"/{res}/zh-CN/resources/items.json"]["3031"].update(KIT["itemMeta3031"])
    fake.routes.update({
        f"/{res}/en-US/resources/champions.json": KIT["championsEn"],
        f"/{res}/zh-CN/resources/roles.json": KIT["roles"],
        f"/{res}/zh-CN/resources/maps.json": KIT["maps"],
        f"/{res}/zh-CN/resources/champion-skills.json": KIT["championSkills"],
        f"{stats}/item-details/3031.json": KIT["itemDetail3031"],
        f"{stats}/item-rankings.json": KIT["itemRankings"],
        f"{stats}/fun-stats.json": KIT["funStats"],
        f"{stats}/augment-rarity.json": KIT["augmentRarity"],
        f"{stats}/map-rankings.json": KIT["mapRankings"],
        f"{stats}/champion-performance-averages.json": KIT["averages"],
        f"{stats}/augment-details/3048.json": KIT["augmentDetail3048"],
        f"{stats}/champion-details/157-single-augments.json": KIT["singleAugments157"],
    })
    return fake


def run(fake: FakeAramKit, capsys, *argv: str) -> tuple[int, str, str]:
    code = main(list(argv), client=fake.client())
    out, err = capsys.readouterr()
    return code, out, err


# ---- 取 JSON 的一部分、看结构 --------------------------------------------------------


def test_pick_keys_indexes_wildcards_and_filters():
    data = {"augments": {"all": [{"id": 1, "wr": 0.5}, {"id": 2, "wr": 0.6}], "stages": {"1": [{"id": 2}]}}}
    assert pick(data, "augments.all.1.wr") == 0.6
    assert pick(data, "augments.all.-1.id") == 2
    assert pick(data, "augments.all.id=2") == [{"id": 2, "wr": 0.6}]
    assert pick(data, "augments.all.*.id") == [1, 2]
    assert pick(data, "augments.stages.*.*.id") == [2]
    assert pick(data, "") is data
    with pytest.raises(PickError, match="可用的键：all, stages"):
        pick(data, "augments.nope")
    with pytest.raises(PickError):
        pick(data, "augments.all.5")


def test_shape_summarises_lists_and_id_keyed_dicts():
    data = {str(i): {"name": "x" * 50, "rows": [{"a": 1}, {"a": 2}]} for i in range(10)}
    summary = shape(data)
    (label, inner), = summary.items()
    assert label.startswith("{10 个 id")
    assert inner["name"].endswith("…") and len(inner["name"]) == 41
    assert inner["rows"] == ["list(2)", {"a": 1}]
    assert shape([]) == "list(0)"
    assert shape({"a": {"b": {"c": 1}}}, max_depth=1) == {"a": {"b": "…"}}


# ---- 名称查找 ------------------------------------------------------------------------


def test_resolve_name_exact_substring_fuzzy_and_ambiguous():
    entries = [(1322, ["罪恶快感", "Get Excited!"]), (3004, ["罪恶快感！", "Get Jinxed"]),
               (3048, ["弹跳蜜蜂", "Bouncing Bees"]), (3086, ["小蜜蜂！！！", "BEES!!!"])]
    label = {i: names[0] for i, names in entries}.get
    assert resolve_name("3048", entries, "海克斯", label) == 3048
    assert resolve_name("弹跳蜜蜂", entries, "海克斯", label) == 3048
    assert resolve_name("bouncing bees", entries, "海克斯", label) == 3048
    assert resolve_name("弹跳", entries, "海克斯", label) == 3048            # 名称的一部分
    assert resolve_name("弹跳密蜂", entries, "海克斯", label) == 3048         # 错字
    # 只差一个感叹号的两张卡：按写法区分
    assert resolve_name("罪恶快感", entries, "海克斯", label) == 1322
    assert resolve_name("罪恶快感！", entries, "海克斯", label) == 3004
    with pytest.raises(Ambiguous, match="弹跳蜜蜂\\(3048\\)、小蜜蜂！！！\\(3086\\)"):
        resolve_name("蜜蜂", entries, "海克斯", label)
    with pytest.raises(NotFound, match="找不到海克斯：完全不像"):
        resolve_name("完全不像", entries, "海克斯", label)


# ---- 表格 ------------------------------------------------------------------------------


def test_number_formats():
    assert pct(0.7006) == "70.1" and pct(0.0018) == "0.18" and pct(None) == "-"
    assert signed(0.1116) == "+11.2" and signed(-0.005) == "-0.5"
    assert [count(x) for x in (945, 12345, 261871, 7527282)] == ["945", "12.3k", "262k", "7.5M"]


def test_arrange_filters_sorts_and_truncates():
    rows = [{"n": 100, "gain": 0.01}, {"n": 5000, "gain": 0.03}, {"n": 9000, "gain": None}, {"n": 2000, "gain": 0.02}]
    shown, total = arrange(rows, Options(min_n=1000, sort="gain", top=2), default_top=10)
    assert total == 3 and [r["gain"] for r in shown] == [0.03, 0.02]
    shown, _ = arrange(rows, Options(sort="+gain"), default_top=None)
    assert [r["gain"] for r in shown] == [0.01, 0.02, 0.03, None]   # 没有值的放最后


# ---- 命令 ------------------------------------------------------------------------------


def test_champ_overview(kit_fake, capsys):
    code, out, err = run(kit_fake, capsys, "champ", "亚索")
    assert code == 0, err
    lines = out.splitlines()
    assert lines[0] == "ARAMKit 16.23（数据日期 2026-11-29，全分段）"
    assert lines[1].startswith("亚索 Yasuo（疾风剑豪）id 157 战士/刺客  T S #1/18  wr 58.9")
    assert "技能调整 W 风之障壁：冷却时间改为 27 / 25 / 23 / 21 / 19（原为 25 / 23 / 21 / 19 / 17）。" in lines
    assert "【海克斯·全部轮次】10/128 行" in out
    bee = next(line for line in lines if line.endswith("弹跳蜜蜂"))
    assert bee.split() == ["1", "S", "70.1", "+11.2", "4.6", "128k", "1,2", "棱", "弹跳蜜蜂"]
    assert "1 59.0 +0.2 93.2 3.5M 闪现+标记" in out          # 召唤师技能
    assert "E>Q>W" in out                                     # 加点
    assert "【出装·暴击】" in out and "毁坏仪式+育恩塔尔荒野箭+死亡之舞" in out
    assert "灵巧披风+增幅典籍×2" in out                       # 出门装里重复的装备
    assert "秘术冲拳 + 弹跳蜜蜂" in out                        # 海克斯组合
    assert out.count("单位：") == 1


def test_champ_options_go_before_or_after_the_command(kit_fake, capsys):
    for argv in (("--json", "champ", "157", "-s", "aug", "--top", "1"), ("champ", "157", "-s", "aug", "--top", "1", "--json")):
        code, out, _ = run(kit_fake, capsys, *argv)
        data = json.loads(out)
        assert code == 0 and data["augments"][0]["id"] == 3048
        assert data["augments"][0]["wr"] == pytest.approx(0.7007)
        assert data["augments"][0]["gain"] == pytest.approx(0.7007 - 0.5885)


def test_champ_compare_cards_with_stage_and_fallback(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "champ", "Yasuo", "-s", "aug", "--stage", "2", "--only", "弹跳蜜蜂，风语者的祝福")
    assert code == 0
    assert "【海克斯·第2轮】2 行" in out
    bee, wind = out.splitlines()[-2:]
    # 第 2 轮的胜率 67.4%，收益率仍然和英雄的整体胜率比（ARAMKit 网站也是这样）
    assert bee.split()[:4] == ["1", "S", "67.4", "+8.6"] and bee.endswith("弹跳蜜蜂")
    assert wind.split()[:2] == ["-", "S"] and wind.endswith("风语者的祝福（该英雄没数据，这是全英雄数据）")


def test_champ_sort_min_n_and_fields(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "champ", "亚索", "-s", "aug", "--sort", "+gain", "--min-n", "100000",
                       "--top", "2", "--fields", "name,gain")
    assert code == 0
    rows = out.splitlines()[-3:]
    assert rows[0].split() == ["名称", "gain"]
    gains = [float(r.split()[-1]) for r in rows[1:]]
    assert gains == sorted(gains) and all(g < 0 for g in gains)


def test_champ_stats_and_abilities(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "champ", "亚索", "-s", "abilities,stats")
    assert code == 0
    assert "Q 斩钢闪  冷却 4  范围 475：亚索进行戳刺" in out
    assert "【场均数据】" in out


def test_aug_with_champion_and_build(kit_fake, capsys):
    code, out, err = run(kit_fake, capsys, "aug", "Bouncing Bees", "--champ", "亚索", "-s",
                         "info,stages,champs,combos,items,champ,build")
    assert code == 0, err
    assert "弹跳蜜蜂 / Bouncing Bees  id 3048 [棱彩]  全英雄 T S #9/49" in out
    assert "【各轮全英雄数据】2 行" in out
    assert "【最适合的英雄】3 行" in out and "亚索" in out
    assert "【最搭的海克斯】" in out and "强力护盾" in out
    assert "【亚索拿它】3 行" in out
    assert "全部 S 1 70.1 +11.2" in " ".join(out.split())
    assert "【亚索拿它时的装备】" in out and "【亚索拿它时的出装·暴击】" in out


def test_aug_without_details_file(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "aug", "1001")   # 泰坦的坚决：没有详情文件
    assert code == 0
    assert "泰坦的坚决" in out and "没有这个海克斯的详情文件" in out


def test_item(kit_fake, capsys):
    code, out, err = run(kit_fake, capsys, "item", "无尽之刃")
    assert code == 0, err
    # 测试数据里有英文装备名称（英文界面用的 items_en-US）时，名字后面跟着英文名
    assert out.splitlines()[1].startswith("无尽之刃 / Infinity Edge  id 3031  3500 金  CriticalStrike,Damage  全局 T B #56")
    assert "说明：75攻击力 / 25%暴击几率 / 30%暴击伤害" in out
    assert "由 1038+1037+灵巧披风 合成" in out          # 片段里没有前两件的名称，就写 id
    assert "【作为第几件装备】2 行" in out and "【最适合的英雄】" in out and "【最搭的海克斯】" in out


def test_rankings(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "tiers", "--top", "3")
    assert code == 0 and "【英雄排行】3/18 行" in out and out.splitlines()[-3].endswith("亚索")
    code, out, _ = run(kit_fake, capsys, "tiers", "--role", "Fighter")
    assert code == 0 and "亚索" in out and "寒冰射手" not in out
    code, out, _ = run(kit_fake, capsys, "augs", "--stage", "1", "--rarity", "棱彩")
    assert code == 0 and "【海克斯排行（全英雄）·第1轮】" in out and " 金 " not in out
    code, out, _ = run(kit_fake, capsys, "items", "--role", "法师")
    assert code == 0 and "【装备排行·法师】3 行" in out
    code, out, _ = run(kit_fake, capsys, "augs", "--rarity", "钻石")
    assert code == 2


def test_find_in_both_languages(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "find", "罪恶快感")
    assert code == 0 and "1322 罪恶快感" in out and "3004 罪恶快感！" in out
    code, out, _ = run(kit_fake, capsys, "find", "yasuo", "--type", "champ")
    assert code == 0 and "157 亚索 Yasuo" in out
    code, out, _ = run(kit_fake, capsys, "find", "没有这种东西")
    assert code == 0 and "没找到" in out


def test_fun_maps_rarity(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "fun")
    assert code == 0 and "bestDuos：最佳队友组合" in out
    code, out, _ = run(kit_fake, capsys, "fun", "strongestCounters")
    assert code == 0 and " 克 " in out
    code, out, _ = run(kit_fake, capsys, "maps")
    assert code == 0 and "嚎哭深渊" in out and "17:37" in out
    code, out, _ = run(kit_fake, capsys, "rarity")
    assert code == 0 and "【每轮出哪种品质】4 行" in out and "【四轮品质组合】3 行" in out


def test_files_schema_raw(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "files")
    assert code == 0 and "champion-details/{id}-single-augments" in out
    code, out, _ = run(kit_fake, capsys, "schema", "champion-details/亚索", "--pick", "augments")
    assert code == 0
    path, summary = out.splitlines()
    assert path.endswith("/stats/all/champion-details/157.json  （--pick augments）")
    assert json.loads(summary)["all"][0] == "list(128)"
    code, out, _ = run(kit_fake, capsys, "raw", "champion-details/157", "--pick", "augments.all.id=3048", "--json")
    data = json.loads(out)
    assert code == 0 and data["value"][0]["winRate"] == 0.7007
    code, out, _ = run(kit_fake, capsys, "raw", "augment-rankings", "--pick", "all", "--fields", "id,tier", "--top", "2")
    assert code == 0 and out.splitlines()[-1] == '[{"id":1095,"tier":"S"},{"id":1134,"tier":"S"}]'
    code, out, _ = run(kit_fake, capsys, "raw", "items", "--max-chars", "50")
    assert code == 0 and "只显示前 50 字" in out


def test_version(kit_fake, capsys):
    code, out, _ = run(kit_fake, capsys, "version")
    assert code == 0 and out.startswith("最新 16.23") and "2026-11-29" in out


def test_errors_exit_codes(kit_fake, capsys):
    code, _, err = run(kit_fake, capsys, "champ", "天使")
    assert code == 2 and "对应多个英雄：凯尔(10)、莫甘娜(25)" in err
    code, _, err = run(kit_fake, capsys, "champ", "亚索", "-s", "nope")
    assert code == 2 and "没有这个部分：nope" in err
    code, _, err = run(kit_fake, capsys, "champ", "亚索", "-s", "aug", "--fields", "foo")
    assert code == 2 and "--fields foo 对不上任何一张表" in err
    code, _, err = run(kit_fake, capsys, "tiers", "--sort", "foo")
    assert code == 2 and "--sort foo" in err
    code, _, err = run(kit_fake, capsys, "raw", "champion-details/157", "--pick", "nope")
    assert code == 2 and "没有「nope」" in err
    code, _, err = run(kit_fake, capsys, "raw", "champion-details/22")
    assert code == 1 and "HTTP 404" in err
    with pytest.raises(SystemExit):
        main(["--offline", "version"])   # --offline 要配 --cache


def test_catalog_resolves_short_names():
    kw = {"data_path": "data/X", "resource_path": "resources/Y", "dataset": "high", "locale": "en-US"}
    assert catalog.resolve("versions", **kw) == "data/versions.json"
    assert catalog.resolve("augments", **kw) == "resources/Y/en-US/resources/augments.json"
    assert catalog.resolve("champion-details/157.json", **kw) == "data/X/stats/high/champion-details/157.json"
    assert catalog.resolve("something-new", **kw) == "data/X/stats/high/something-new.json"
    assert catalog.resolve("/data/X/stats/all/a.json", **kw) == "data/X/stats/all/a.json"
    assert catalog.kind_of("champion-details/157-single-augments").key == "champion-single-augments"


# ---- 硬盘缓存 ----------------------------------------------------------------------------


class Upstream:
    """假的网络：记下请求了哪些路径。"""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.body: dict[str, httpx.Response] = {}
        self.offline = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.offline:
            raise httpx.ConnectError("down", request=request)
        return self.body.get(request.url.path) or httpx.Response(404, text="not found")

    def client(self, root, **kwargs) -> httpx.Client:
        inner = httpx.Client(transport=httpx.MockTransport(self.handler))
        return httpx.Client(transport=DiskCacheTransport(root, inner=inner, **kwargs))


def test_cache_keeps_immutable_files(tmp_path):
    up = Upstream()
    up.body["/data/v1/a.json"] = httpx.Response(200, json={"a": 1})
    http = up.client(tmp_path)
    assert http.get("https://data.aramkit.com/data/v1/a.json").json() == {"a": 1}
    assert http.get("https://data.aramkit.cn/data/v1/a.json").json() == {"a": 1}   # 另一个地址也读缓存
    assert up.calls == ["/data/v1/a.json"]
    assert (tmp_path / "data" / "v1" / "a.json").is_file()
    assert not list(tmp_path.rglob("*.tmp"))


def test_cache_refreshes_versions_after_ttl_and_falls_back_when_offline(tmp_path):
    now = [time.time()]
    up = Upstream()
    up.body["/data/versions.json"] = httpx.Response(200, json={"latest": "1"})
    http = up.client(tmp_path, clock=lambda: now[0])
    url = "https://data.aramkit.com/data/versions.json"
    http.get(url)
    http.get(url)
    assert len(up.calls) == 1
    now[0] += VERSIONS_TTL_S + 1
    up.body["/data/versions.json"] = httpx.Response(200, json={"latest": "2"})
    assert http.get(url).json() == {"latest": "2"}
    assert len(up.calls) == 2
    now[0] += VERSIONS_TTL_S + 1
    up.offline = True
    assert http.get(url).json() == {"latest": "2"}   # 过期了但联不上网：先用旧的


def test_cache_does_not_store_errors_or_html(tmp_path):
    up = Upstream()
    up.body["/x/html.json"] = httpx.Response(200, text="<html>blocked</html>")
    http = up.client(tmp_path)
    assert http.get("https://data.aramkit.com/x/html.json").text.startswith("<html>")
    assert http.get("https://data.aramkit.com/x/missing.json").status_code == 404
    assert not list(tmp_path.rglob("*.json"))


def test_cache_offline_reads_only_the_directory(tmp_path):
    up = Upstream()
    http = up.client(tmp_path, offline=True)
    with pytest.raises(httpx.ConnectError, match="缓存里没有 data/v1/b.json"):
        http.get("https://data.aramkit.com/data/v1/b.json")
    assert up.calls == []
    with pytest.raises(ValueError):
        DiskCacheTransport(tmp_path).path_for("data/../../etc/passwd")


def test_offline_cli_runs_from_a_prefilled_cache(fake, tmp_path, capsys):
    # 把假 ARAMKit 的文件按服务器上的路径放进缓存目录，离线也能查
    for path in ("/data/versions.json",):
        target = tmp_path / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(fake.routes[path]), encoding="utf-8")
    for path, body in fake.routes.items():
        if path.endswith(("champion-rankings.json", "/zh-CN/resources/champions.json")):
            target = tmp_path / path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(body), encoding="utf-8")
    os.utime(tmp_path / "data" / "versions.json")
    code = main(["--cache", str(tmp_path), "--offline", "tiers", "--top", "2"])
    out, err = capsys.readouterr()
    assert code == 0, err
    assert "亚索" in out
    code = main(["--cache", str(tmp_path), "--offline", "augs"])
    out, err = capsys.readouterr()
    assert code == 1 and "离线模式：缓存目录里没有" in err and "augment-rankings.json" in err


def test_make_client_options():
    parser = build_parser()
    client, transport = make_client(parser.parse_args(["version"]))
    assert transport is None and client.data_origin == "https://data.aramkit.com"
    client.close()
    client, transport = make_client(parser.parse_args(["--host", "cn", "version"]))
    assert client.data_origin == "https://data.aramkit.cn"
    client.close()


def test_main_module_dispatches_kit(monkeypatch):
    import aram_helper.__main__ as entry
    import aram_helper.kit.cli as kit_cli

    seen = []
    monkeypatch.setattr(kit_cli, "main", lambda argv: seen.append(argv) or 0)
    assert entry.main(["kit", "champ", "亚索"]) == 0
    assert seen == [["champ", "亚索"]]
