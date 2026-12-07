"""查询工具的数据入口：取文件、按名字找英雄 / 海克斯 / 装备、把 id 换成名称。"""

from __future__ import annotations

import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from typing import Any, Callable, Iterable, Sequence

from aram_helper.data.aramkit import AramKitClient, AramKitMissing
from aram_helper.data.augment_index import normalize_name
from aram_helper.kit import catalog

# ---- 名称查找 -----------------------------------------------------------------


class NotFound(LookupError):
    def __str__(self) -> str:
        return str(self.args[0]) if self.args else ""


class Ambiguous(NotFound):
    pass


def _loose(text: str) -> str:
    """只去空白、统一全半角，保留标点（区分「罪恶快感」和「罪恶快感！」）。"""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text or "") if not ch.isspace()).lower()


def resolve_name(query: str, entries: Sequence[tuple[int, Sequence[str]]], what: str,
                 label: Callable[[int], str]) -> int:
    """按 id、名称（完全一致 → 包含 → 相似）找一个东西。找到多个时报错并列出候选。"""
    q = query.strip()
    ids = [i for i, _ in entries]
    if q.lstrip("-").isdigit() and int(q) in ids:
        return int(q)
    key = normalize_name(q)
    if not key:
        raise NotFound(f"找不到{what}：{query}")
    normed = [(i, [(n, normalize_name(n)) for n in names if n]) for i, names in entries]

    def unique(found: Iterable[int]) -> list[int]:
        return list(dict.fromkeys(found))

    def ambiguous(found: list[int]) -> Ambiguous:
        shown = "、".join(f"{label(i)}({i})" for i in found[:12])
        more = f" 等 {len(found)} 个" if len(found) > 12 else ""
        return Ambiguous(f"「{query}」对应多个{what}：{shown}{more}。写全名或者用 id")

    exact = unique(i for i, names in normed if any(k == key for _, k in names))
    if len(exact) > 1:
        loose = unique(i for i, names in normed if i in exact and any(_loose(n) == _loose(q) for n, _ in names))
        exact = loose if len(loose) == 1 else exact
    if len(exact) == 1:
        return exact[0]
    if exact:
        raise ambiguous(exact)
    contains = unique(i for i, names in normed if any(key in k for _, k in names if k))
    if len(contains) == 1:
        return contains[0]
    if contains:
        raise ambiguous(contains)
    scored = sorted(((SequenceMatcher(None, key, k).ratio(), i) for i, names in normed for _, k in names if k),
                    reverse=True)
    if scored and scored[0][0] >= 0.6:
        close = unique(i for score, i in scored if score >= scored[0][0] - 0.02)
        if len(close) == 1:
            return close[0]
        raise ambiguous(close)
    raise NotFound(f"找不到{what}：{query}")


# ---- 数据 -----------------------------------------------------------------------


class Kit:
    """取文件、查名称。显示用 --lang 的语言；按名字找时也认英文名。"""

    def __init__(self, client: AramKitClient, dataset: str = "all") -> None:
        self.client = client
        self.dataset = dataset
        self.locale = client.locale
        self._names: dict[tuple[str, str], dict[int, str]] = {}

    @property
    def other_locale(self) -> str:
        return "zh-CN" if self.locale == "en-US" else "en-US"

    # 文件
    def stats(self, name: str) -> Any:
        return self.client.file(self.client.stats_path(name, self.dataset))

    def stats_or_none(self, name: str) -> Any:
        try:
            return self.stats(name)
        except AramKitMissing:
            return None

    def resource(self, name: str, locale: str | None = None) -> dict[str, Any]:
        try:
            data = self.client.file(self.client.resource_path(name, locale))
        except AramKitMissing:
            return {}
        return data if isinstance(data, dict) else {}

    def path(self, spec: str) -> str:
        v = self.client.version()
        return catalog.resolve(spec, data_path=v.data_path, resource_path=v.resource_path,
                               dataset=self.dataset, locale=self.locale)

    # 名称
    def champion_name(self, champion_id: Any, locale: str | None = None, default: str | None = None) -> str:
        """英雄名；没有这个英雄时返回 default（不给就用 id）。"""
        loc = locale or self.locale
        row = self.resource("champions", loc).get(str(champion_id)) or {}
        # 只有简体中文是 title=亚索、name=疾风剑豪，别的语言 name 才是英雄名
        name = row.get("title" if loc == "zh-CN" else "name")
        return str(name) if name else (str(champion_id) if default is None else default)

    def champion_epithet(self, champion_id: Any, locale: str | None = None) -> str:
        loc = locale or self.locale
        row = self.resource("champions", loc).get(str(champion_id)) or {}
        return str(row.get("name" if loc == "zh-CN" else "title") or "")

    def names(self, resource: str, locale: str | None = None) -> dict[int, str]:
        key = (resource, locale or self.locale)
        if key not in self._names:
            raw = self.resource(resource, locale)
            self._names[key] = {int(k): str(v.get("name", k)) for k, v in raw.items()
                                if isinstance(v, dict) and k.lstrip("-").isdigit()}
        return self._names[key]

    def augment_name(self, augment_id: Any, locale: str | None = None, default: str | None = None) -> str:
        return self.names("augments", locale).get(_int(augment_id), str(augment_id) if default is None else default)

    def rarity(self, augment_id: Any) -> str:
        row = self.resource("augments").get(str(augment_id)) or {}
        return str(row.get("rarity") or "")

    def item_name(self, item_id: Any, locale: str | None = None, default: str | None = None) -> str:
        return self.names("items", locale).get(_int(item_id), str(item_id) if default is None else default)

    def items_text(self, ids: Iterable[Any], sep: str = "+") -> str:
        """一组装备的名称；重复的写成 ×2。"""
        counts = Counter(_int(i) for i in ids)
        return sep.join(self.item_name(i) + (f"×{n}" if n > 1 else "") for i, n in counts.items())

    def spell_name(self, spell_id: Any) -> str:
        return self.names("summoner-spells").get(_int(spell_id), str(spell_id))

    def map_name(self, map_id: Any) -> str:
        return str((self.resource("maps").get(str(map_id)) or {}).get("name") or map_id)

    # 查找
    def _champion_entries(self, with_other: bool) -> list[tuple[int, list[str]]]:
        rows = self.resource("champions")
        other = self.resource("champions", self.other_locale) if with_other else {}
        entries = []
        for key, row in rows.items():
            names = [row.get("title", ""), row.get("name", ""), row.get("slug", ""), row.get("riotId", "")]
            alt = other.get(key) or {}
            names += [alt.get("title", ""), alt.get("name", "")]
            entries.append((int(key), [str(n) for n in names if n]))
        return entries

    def _entries(self, resource: str, with_other: bool) -> list[tuple[int, list[str]]]:
        primary = self.names(resource)
        other = self.names(resource, self.other_locale) if with_other else {}
        return [(i, [n, other.get(i, "")]) for i, n in primary.items()]

    def _find(self, query: str, what: str, entries: Callable[[bool], list[tuple[int, list[str]]]],
              label: Callable[[int], str]) -> int:
        try:
            return resolve_name(query, entries(False), what, label)
        except Ambiguous:
            raise
        except NotFound:
            return resolve_name(query, entries(True), what, label)   # 再加上另一种语言的名称试一次

    def find_champion(self, query: str) -> int:
        return self._find(query, "英雄", self._champion_entries, self.champion_name)

    def find_augment(self, query: str) -> int:
        return self._find(query, "海克斯", lambda other: self._entries("augments", other), self.augment_name)

    def find_item(self, query: str) -> int:
        return self._find(query, "装备", lambda other: self._entries("items", other), self.item_name)


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1
