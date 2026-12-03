"""测试用假 ARAMKit：从 tests/fixtures/aramkit 里的真实数据片段提供响应。

这些片段于 2026-12-02 取自 data.aramkit.cn（16.23 版本），已裁剪字段。
augments_en-US / augments_zh-TW 只保留了名称。2026-12-03 补充：几个英雄的大乱斗调整（champions 的
balance）、亚索的召唤师技能/技能加点/出装（detail157）、全英雄分阶段数据（augmentRankings 的 stages）、
用到的装备和召唤师技能名称。
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from aram_helper.data import AramKitClient

FIXTURES = Path(__file__).parent / "fixtures" / "aramkit"


def load(name: str):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class FakeAramKit:
    def __init__(self) -> None:
        versions = load("versions")
        latest = next(v for v in versions["versions"] if v["version"] == versions["latest"])
        data, res = latest["dataPath"], latest["resourcePath"]
        self.routes = {
            "/data/versions.json": versions,
            f"/{data}/stats/all/champion-rankings.json": load("rankings"),
            f"/{data}/stats/all/champion-details/157.json": load("detail157"),
            f"/{data}/stats/all/augment-rankings.json": load("augmentRankings"),
            f"/{res}/zh-CN/resources/champions.json": load("champions"),
            f"/{res}/zh-CN/resources/augments.json": load("augments"),
            f"/{res}/zh-CN/resources/items.json": load("items"),
            f"/{res}/zh-CN/resources/summoner-spells.json": load("summonerSpells"),
            f"/{res}/en-US/resources/augments.json": load("augments_en-US"),
            f"/{res}/zh-TW/resources/augments.json": load("augments_zh-TW"),
        }
        self.requests: list[str] = []
        self.offline = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.url.path)
        if self.offline:
            raise httpx.ConnectError("offline", request=request)
        body = self.routes.get(request.url.path)
        if body is None:
            return httpx.Response(404, text="not found")
        return httpx.Response(200, json=body)

    def client(self, **kwargs) -> AramKitClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        return AramKitClient(http=http, **kwargs)


@pytest.fixture
def fake() -> FakeAramKit:
    return FakeAramKit()
