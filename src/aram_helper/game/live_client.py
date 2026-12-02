"""Riot 官方的游戏内只读接口（Live Client Data API，https://127.0.0.1:2999）。

只在对局中可用，用来确认自己用的是哪个英雄（比如在对局中途才打开本程序）。
只发 GET，只取英雄名，不保存玩家名字。
"""

from __future__ import annotations

from typing import Any, Mapping

import httpx

from aram_helper.data.models import ChampionInfo

LIVE_CLIENT_URL = "https://127.0.0.1:2999"
_RAW_PREFIX = "game_character_displayname_"


class LiveClient:
    def __init__(self, *, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(
            base_url=LIVE_CLIENT_URL,
            verify=False,  # Riot 自签名证书，只连本机
            timeout=httpx.Timeout(2.0),
            transport=transport,
        )

    def _get(self, path: str) -> Any | None:
        try:
            response = self._http.get(path)
        except httpx.HTTPError:
            return None
        if response.status_code != 200:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    def active_champion_key(self) -> str | None:
        """返回自己英雄的英文 id（例如 Yasuo），拿不到返回 None。"""
        me = self._get("/liveclientdata/activeplayername")
        players = self._get("/liveclientdata/playerlist")
        if not isinstance(me, str) or not isinstance(players, list):
            return None
        for p in players:
            if not isinstance(p, Mapping):
                continue
            names = {p.get("riotId"), p.get("summonerName"), p.get("riotIdGameName")}
            if me in names or me.split("#")[0] in names:
                raw = str(p.get("rawChampionName") or "")
                return raw[len(_RAW_PREFIX):] if raw.startswith(_RAW_PREFIX) else (raw or None)
        return None

    def close(self) -> None:
        self._http.close()


def champion_id_from_key(key: str | None, champions: Mapping[int, ChampionInfo]) -> int:
    if not key:
        return 0
    low = key.lower()
    for info in champions.values():
        if info.riot_id.lower() == low or info.slug.lower() == low:
            return info.id
    return 0
