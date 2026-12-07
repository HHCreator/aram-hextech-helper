"""看 JSON 结构、取 JSON 里的一部分（schema / raw 命令用）。"""

from __future__ import annotations

from typing import Any

# 字典的键全是数字（id）且多于这么多个时，只看第一个
ID_KEYED_MIN = 4


def shape(value: Any, *, max_depth: int = 6, max_keys: int = 40, _depth: int = 0) -> Any:
    """把 JSON 缩成结构摘要，一眼看出有哪些字段：

    - 列表写成 ["list(长度)", 第一个元素的结构]
    - 键全是 id 的字典写成 {"{173 个 id，例如 1}": 第一个值的结构}
    - 字符串截到 40 个字，数字原样
    """
    if _depth > max_depth:
        return "…"
    if isinstance(value, list):
        if not value:
            return "list(0)"
        return [f"list({len(value)})", shape(value[0], max_depth=max_depth, max_keys=max_keys, _depth=_depth + 1)]
    if isinstance(value, dict):
        keys = list(value)
        if len(keys) >= ID_KEYED_MIN and all(_is_int(k) for k in keys):
            first = keys[0]
            label = f"{{{len(keys)} 个 id，例如 {first}}}"
            return {label: shape(value[first], max_depth=max_depth, max_keys=max_keys, _depth=_depth + 1)}
        result = {k: shape(value[k], max_depth=max_depth, max_keys=max_keys, _depth=_depth + 1) for k in keys[:max_keys]}
        if len(keys) > max_keys:
            result["…"] = f"还有 {len(keys) - max_keys} 个键"
        return result
    if isinstance(value, str) and len(value) > 40:
        return value[:40] + "…"
    return value


def _is_int(text: str) -> bool:
    return text.lstrip("-").isdigit()


def _same(actual: Any, wanted: str) -> bool:
    if isinstance(actual, bool) or actual is None:
        return str(actual).lower() == wanted.lower()
    if isinstance(actual, (int, float)):
        try:
            return float(wanted) == float(actual)
        except ValueError:
            return False
    return str(actual) == wanted


class PickError(KeyError):
    def __str__(self) -> str:  # KeyError 默认会给消息加引号
        return str(self.args[0]) if self.args else ""


def _keys_hint(value: Any) -> str:
    if isinstance(value, dict):
        keys = list(value)
        more = f" 等 {len(keys)} 个" if len(keys) > 12 else ""
        return f"可用的键：{', '.join(keys[:12])}{more}"
    if isinstance(value, list):
        return f"这里是长度 {len(value)} 的列表，用下标、* 或 键=值"
    return f"这里已经是一个值：{str(value)[:40]}"


def pick(value: Any, selector: str) -> Any:
    """按 a.b.c 取 JSON 里的一部分。每一段可以是：

    - 键名：augments
    - 列表下标：0、-1
    - *：列表或字典里的每一个（后面的段对每一个分别取，结果是列表）
    - 键=值：只留列表里这个键等于这个值的元素，例如 all.id=3048（结果是列表）

    例如 augments.stages.2.id=3048、builds.filtered.archetypes.*.key。
    """
    selector = selector.strip().strip(".")
    if not selector:
        return value
    current = [value]
    many = False
    for segment in selector.split("."):
        nxt: list[Any] = []
        for node in current:
            if segment == "*":
                if isinstance(node, list):
                    nxt.extend(node)
                elif isinstance(node, dict):
                    nxt.extend(node.values())
                elif not many:
                    raise PickError(f"「*」要用在列表或字典上；{_keys_hint(node)}")
            elif "=" in segment:
                key, _, wanted = segment.partition("=")
                if isinstance(node, list):
                    nxt.extend(x for x in node if isinstance(x, dict) and _same(x.get(key), wanted))
                elif not many:
                    raise PickError(f"「{segment}」要用在列表上；{_keys_hint(node)}")
            elif isinstance(node, dict) and segment in node:
                nxt.append(node[segment])
            elif isinstance(node, list) and _is_int(segment) and -len(node) <= int(segment) < len(node):
                nxt.append(node[int(segment)])
            elif not many:
                raise PickError(f"没有「{segment}」；{_keys_hint(node)}")
        if segment == "*" or "=" in segment:
            many = True
        current = nxt
    return current if many else current[0]
