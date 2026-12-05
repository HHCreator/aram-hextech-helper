from __future__ import annotations

import httpx

from aram_helper.game.live_client import LiveClient, champion_id_from_key


def client(routes):
    def handler(request):
        assert request.method == "GET"
        body = routes.get(request.url.path)
        return httpx.Response(200, json=body) if body is not None else httpx.Response(404)
    return LiveClient(transport=httpx.MockTransport(handler))


PLAYERS = [
    {"riotId": "别人#123", "riotIdGameName": "别人", "rawChampionName": "game_character_displayname_Ashe", "championName": "寒冰射手"},
    {"riotId": "我自己#456", "riotIdGameName": "我自己", "rawChampionName": "game_character_displayname_Yasuo", "championName": "疾风剑豪"},
]


def test_active_champion_key():
    c = client({"/liveclientdata/activeplayername": "我自己#456", "/liveclientdata/playerlist": PLAYERS})
    assert c.active_champion_key() == "Yasuo"


def test_not_in_game():
    assert client({}).active_champion_key() is None
    assert client({}).active_level() is None


def test_active_level():
    assert client({"/liveclientdata/activeplayer": {"level": 7, "riotId": "我自己#456"}}).active_level() == 7
    assert client({"/liveclientdata/activeplayer": {"level": "7"}}).active_level() is None


def test_champion_id_from_key(fake):
    champions = fake.client().champions()
    assert champion_id_from_key("Yasuo", champions) == 157
    assert champion_id_from_key("yasuo", champions) == 157
    assert champion_id_from_key("NoSuchChampion", champions) == 0
    assert champion_id_from_key(None, champions) == 0


def test_active_items():
    me = {**PLAYERS[1], "items": [
        {"itemID": 123430, "displayName": "Rite of Ruin", "slot": 0},
        {"itemID": 3006, "displayName": "Berserker's Greaves", "slot": 1},
        {"itemID": 0},                  # 空格子
        {"displayName": "没有 id"},
        "坏数据",
    ]}
    players = [{**PLAYERS[0], "items": [{"itemID": 3031}]}, me]
    c = client({"/liveclientdata/activeplayername": "我自己#456", "/liveclientdata/playerlist": players})
    assert c.active_items() == (123430, 3006)


def test_active_items_unavailable():
    assert client({}).active_items() is None
    c = client({"/liveclientdata/activeplayername": "我自己#456", "/liveclientdata/playerlist": PLAYERS})
    assert c.active_items() is None   # 玩家列表里没有装备这一项
