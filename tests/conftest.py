"""测试用假 ARAMKit：从 tests/fixtures/aramkit 里的真实数据片段提供响应。

这些片段于 2026-12-02 取自 data.aramkit.cn（16.23 版本），已裁剪字段。
augments_en-US / augments_zh-TW 只保留了名称。2026-12-03 补充：几个英雄的大乱斗调整（champions 的
balance）、亚索的召唤师技能/技能加点/出装（detail157）、全英雄分阶段数据（augmentRankings 的 stages）、
用到的装备和召唤师技能名称。2026-12-04 补充（data.aramkit.com，16.23）：三个海克斯的详情 augmentDetails
（装备搭配只留了一部分，海克斯组合是完整的前 10 个）、亚索的海克斯组合和常出装备（detail157 的
augmentCombinations / items）、这些组合里出现的海克斯的全英雄数据（augmentRankings，样本数是凑的整数）、
装备名称和哪些是鞋子。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx
import pytest

from aram_helper.data import AramKitClient

FIXTURES = Path(__file__).parent / "fixtures" / "aramkit"
CN = "https://data.aramkit.cn"
COM = "https://data.aramkit.com"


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
        # 海克斯详情（装备搭配、海克斯组合）：弹跳蜜蜂、风语者的祝福、罪恶快感；别的海克斯没有这个文件（404）
        for augment_id, detail in load("augmentDetails").items():
            self.routes[f"/{data}/stats/all/augment-details/{augment_id}.json"] = detail
        self.requests: list[str] = []
        self.hits: list[tuple[str, str]] = []   # (主机, 路径)
        self.offline = False
        # 某个数据地址坏了：主机 -> connect（连不上）/ timeout（连接超时）/ 403 / html（被拦截，返回网页）/ slow（1 秒后才返回）
        self.broken: dict[str, str] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.requests.append(request.url.path)
        self.hits.append((host, request.url.path))
        if self.offline:
            raise httpx.ConnectError("offline", request=request)
        failure = self.broken.get(host)
        if failure == "connect":
            raise httpx.ConnectError("[Errno 11001] getaddrinfo failed", request=request)
        if failure == "timeout":
            raise httpx.ConnectTimeout("timed out", request=request)
        if failure == "403":
            return httpx.Response(403, text="forbidden")
        if failure == "html":
            return httpx.Response(200, text="<html>blocked</html>")
        if failure == "slow":
            time.sleep(1.0)
        body = self.routes.get(request.url.path)
        if body is None:
            return httpx.Response(404, text="not found")
        return httpx.Response(200, json=body)

    def requests_to(self, host: str) -> list[str]:
        return [path for h, path in self.hits if h == host]

    def client(self, **kwargs) -> AramKitClient:
        """默认只用一个数据地址，请求顺序是确定的；测两个地址互相顶替时传 origins。"""
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        kwargs.setdefault("origins", (CN,))
        return AramKitClient(http=http, **kwargs)


@pytest.fixture
def fake() -> FakeAramKit:
    return FakeAramKit()
