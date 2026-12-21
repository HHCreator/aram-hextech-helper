from __future__ import annotations

import json
from pathlib import Path

from aram_helper.game.champ_select import build_rows, parse_queue, parse_session

FIXTURES = Path(__file__).parent / "fixtures" / "lcu"


def load(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_parse_session_reads_only_champion_ids():
    state = parse_session(load("champ_select_session"))
    assert state.my_champion_id == 25           # localPlayerCellId = 2
    assert state.teammate_champion_ids == (86, 4, 157)  # cellId 3 还没有英雄，跳过
    assert state.bench_champion_ids == (22, 89, 999999)


def test_pick_intent_used_when_champion_not_locked():
    state = parse_session({"localPlayerCellId": 0, "myTeam": [{"cellId": 0, "championId": 0, "championPickIntent": 157}]})
    assert state.my_champion_id == 157


def test_empty_session():
    state = parse_session({})
    assert state.my_champion_id == 0 and state.bench_champion_ids == () and state.teammate_champion_ids == ()


def test_parse_queue_mayhem_and_other_modes():
    q = parse_queue(load("gameflow_session_mayhem"))
    assert (q.queue_id, q.game_mode, q.is_mayhem) == (2400, "KIWI", True)
    aram = parse_queue({"gameData": {"queue": {"id": 450, "gameMode": "ARAM"}}, "map": {"gameMode": "ARAM"}})
    assert aram.is_mayhem is False
    assert parse_queue({}).queue_id == 0


def test_build_rows_mine_first_then_by_win_rate(fake):
    tiers = fake.client().champion_tier_map()
    rows = build_rows(parse_session(load("champ_select_session")), tiers)
    mine = rows[0]
    assert (mine.champion_id, mine.source, mine.name, mine.title, mine.tier) == (25, "mine", "莫甘娜", "堕落天使", "S")
    rest = [r for r in rows[1:] if r.win_rate is not None]
    assert [r.win_rate for r in rest] == sorted((r.win_rate for r in rest), reverse=True)
    by_id = {r.champion_id: r for r in rows}
    assert by_id[157].source == "teammate" and by_id[157].tier == "S" and by_id[157].name == "亚索"
    assert by_id[22].source == "bench" and by_id[22].tier == "D"
    # 测试数据里没有的英雄放最后，不报错
    assert rows[-1].champion_id == 999999 and rows[-1].tier == ""


def test_build_rows_carry_the_champion_portrait(fake):
    tiers = fake.client().champion_tier_map()
    by_id = {r.champion_id: r for r in build_rows(parse_session(load("champ_select_session")), tiers)}
    assert by_id[157].icon == "https://data.aramkit.cn/assets/champion/157-617df344cd83.webp"
    assert by_id[999999].icon == ""          # 没有数据的英雄没有头像，小窗画名字的第一个字


def test_build_rows_no_duplicates_when_champion_appears_twice(fake):
    tiers = fake.client().champion_tier_map()
    state = parse_session({"localPlayerCellId": 0, "myTeam": [{"cellId": 0, "championId": 157}],
                           "benchChampions": [{"championId": 157}, {"championId": 4}]})
    rows = build_rows(state, tiers)
    assert [(r.champion_id, r.source) for r in rows] == [(157, "mine"), (4, "bench")]
