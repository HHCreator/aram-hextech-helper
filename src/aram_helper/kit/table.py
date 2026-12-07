"""把查询结果排成紧凑的文字表格，或者原样输出成 JSON。

文字表格：百分比不带 % 号，场次写成 262k / 7.5M，名称放最后一列（不用补空格对齐），
省得每一行都浪费字数。JSON 里的胜率、选取率保持 0~1 的小数。
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence

# ---- 数字格式 -----------------------------------------------------------------


def pct(value: Any) -> str:
    """0.7006 -> 70.1；不到 1% 的保留两位：0.0018 -> 0.18。"""
    if not isinstance(value, (int, float)):
        return "-"
    p = value * 100
    return f"{p:.2f}" if abs(p) < 1 else f"{p:.1f}"


def signed(value: Any) -> str:
    """胜率差，单位是百分点：0.112 -> +11.2。"""
    if not isinstance(value, (int, float)):
        return "-"
    return f"{value * 100:+.1f}"


def count(value: Any) -> str:
    """场次：945、12.3k、262k、7.5M。"""
    if not isinstance(value, (int, float)):
        return "-"
    n = float(value)
    if n < 1000:
        return f"{n:.0f}"
    if n < 100_000:
        return f"{n / 1000:.1f}k"
    if n < 1_000_000:
        return f"{n / 1000:.0f}k"
    return f"{n / 1_000_000:.1f}M"


def number(value: Any) -> str:
    """普通数字：大于 100 取整，否则保留一位（KDA、每分钟数据之类）。"""
    if not isinstance(value, (int, float)):
        return "-"
    return f"{value:.0f}" if abs(value) >= 100 else f"{value:.1f}".rstrip("0").rstrip(".") or "0"


def text(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    return str(value)


def width(s: str) -> int:
    """终端里的显示宽度：中文字算 2。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


# ---- 表格 -----------------------------------------------------------------------


@dataclass(frozen=True)
class Col:
    key: str                                  # 字段名：--fields、--sort 和 JSON 里用
    head: str                                 # 表头
    fmt: Callable[[Any], str] = text
    numeric: bool = True                      # 数字列右对齐、可以排序


# 各种表都用到的列
RANK = Col("rank", "#")
TIER = Col("tier", "T", numeric=False)
WR = Col("wr", "wr", pct)
GAIN = Col("gain", "gain", signed)
PR = Col("pr", "pr", pct)
N = Col("n", "n", count)
NAME = Col("name", "名称", numeric=False)
ID = Col("id", "id")
BLUE = Col("blue", "蓝wr", pct)
RED = Col("red", "红wr", pct)


@dataclass
class Table:
    key: str                     # JSON 里的键
    title: str
    cols: list[Col]
    rows: list[dict[str, Any]]
    total: int                   # 截断前一共多少行
    note: str = ""


@dataclass
class Options:
    """命令行里控制表格的那几个参数。"""

    fields: list[str] | None = None   # 只要这些列（按给的顺序）
    sort: str | None = None           # 按这一列排序，默认从大到小；写成 +列名 从小到大
    top: int | None = None            # 每张表最多几行
    min_n: int = 0                    # 场次少于这个的行不要


class FieldError(ValueError):
    pass


def choose_cols(cols: Sequence[Col], default: Sequence[str], fields: Sequence[str] | None) -> list[Col]:
    by_key = {c.key: c for c in cols}
    if not fields:
        return [by_key[k] for k in default if k in by_key]
    unknown = [f for f in fields if f not in by_key]
    if unknown:
        raise FieldError(f"没有字段 {', '.join(unknown)}；这张表能用：{', '.join(by_key)}")
    return [by_key[f] for f in fields]


def arrange(rows: list[dict[str, Any]], opts: Options, default_top: int | None,
            truncate: bool = True) -> tuple[list[dict[str, Any]], int]:
    """按 --min-n 过滤、按 --sort 排序、按 --top 截断。返回（留下的行, 截断前的行数）。"""
    if opts.min_n:
        rows = [r for r in rows if (r.get("n") or 0) >= opts.min_n]
    if opts.sort:
        key = opts.sort.lstrip("+-")
        ascending = opts.sort.startswith("+")
        present = [r for r in rows if isinstance(r.get(key), (int, float))]
        missing = [r for r in rows if not isinstance(r.get(key), (int, float))]
        if present or not rows:
            rows = sorted(present, key=lambda r: r[key], reverse=not ascending) + missing
    total = len(rows)
    top = opts.top if opts.top is not None else default_top
    if truncate and top is not None and top >= 0:
        rows = rows[:top]
    return rows, total


def render(table: Table) -> list[str]:
    shown = f"{len(table.rows)}/{table.total}" if table.total > len(table.rows) else f"{table.total}"
    head = f"【{table.title}】{shown} 行"
    if table.note:
        head += f"  {table.note}"
    lines = [head]
    if not table.rows:
        return lines
    cells = [[c.fmt(r.get(c.key)) for c in table.cols] for r in table.rows]
    widths = [max(width(c.head), *(width(row[i]) for row in cells)) for i, c in enumerate(table.cols)]
    last = len(table.cols) - 1

    def line(values: Sequence[str]) -> str:
        parts = []
        for i, (value, col) in enumerate(zip(values, table.cols)):
            pad = " " * (widths[i] - width(value))
            if i == last:
                parts.append(value)
            elif col.numeric:
                parts.append(pad + value)
            else:
                parts.append(value + pad)
        return " ".join(parts).rstrip()

    lines.append(line([c.head for c in table.cols]))
    lines.extend(line(row) for row in cells)
    return lines


# ---- 一次命令的全部输出 ---------------------------------------------------------


def legend(tables: Iterable[Table]) -> str:
    """表里出现了哪些列，就说明哪些列的单位。"""
    cols = [c for t in tables for c in t.cols]
    parts = []
    if any(c.fmt in (pct, signed) for c in cols):
        parts.append("胜率、选取率、概率都是百分比（不写 %），差值是百分点")
    if any(c.key == "gain" for c in cols):
        parts.append("gain=比这个英雄的平均胜率高几个百分点（ARAMKit 的收益率）")
    if any(c.key == "n" for c in cols):
        parts.append("n=场次")
    return "单位：" + "；".join(parts) if parts else ""


@dataclass
class Report:
    opts: Options
    as_json: bool = False
    blocks: list[Any] = field(default_factory=list)       # 字符串（一行说明）或 Table
    data: dict[str, Any] = field(default_factory=dict)    # JSON 输出
    _fields_used: bool = False
    _sort_used: bool = False
    _seen_keys: list[str] = field(default_factory=list)

    def line(self, text_line: str = "", **data: Any) -> None:
        self.blocks.append(text_line)
        self.data.update(data)

    def table(
        self,
        key: str,
        title: str,
        cols: Sequence[Col],
        rows: Iterable[dict[str, Any]],
        *,
        default: Sequence[str],
        top: int | None = None,
        note: str = "",
        truncate: bool = True,
    ) -> Table:
        fields_apply = self._fields_apply(cols)
        self._fields_used |= fields_apply
        keys = [c.key for c in cols]
        self._seen_keys.extend(k for k in keys if k not in self._seen_keys)
        if self.opts.sort and self.opts.sort.lstrip("+-") in keys:
            self._sort_used = True
        chosen = choose_cols(cols, default, self.opts.fields if fields_apply else None)
        shown, total = arrange(list(rows), self.opts, top, truncate)
        table = Table(key, title, chosen, shown, total, note)
        self.blocks.append(table)
        json_cols = chosen if self.opts.fields else _with_id(chosen, cols)
        self.data[key] = [{c.key: r.get(c.key) for c in json_cols} for r in shown]
        return table

    def _fields_apply(self, cols: Sequence[Col]) -> bool:
        """--fields 只用在有这些列的表上（一个命令输出好几张表时，别的表照常显示）。"""
        if not self.opts.fields:
            return False
        keys = {c.key for c in cols}
        return all(f in keys for f in self.opts.fields)

    def check(self) -> None:
        """--fields / --sort 写的字段在哪张表里都没有时报错（而不是悄悄不生效）。"""
        if not self._seen_keys:
            return
        available = f"这次输出的表里能用的字段：{', '.join(self._seen_keys)}"
        if self.opts.fields and not self._fields_used:
            raise FieldError(f"--fields {','.join(self.opts.fields)} 对不上任何一张表。{available}")
        if self.opts.sort and not self._sort_used:
            raise FieldError(f"--sort {self.opts.sort} 对不上任何一张表。{available}")

    def render(self) -> str:
        if self.as_json:
            return json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
        lines: list[str] = []
        units = legend(b for b in self.blocks if isinstance(b, Table))
        for block in self.blocks:
            if isinstance(block, Table):
                if units:   # 第一张表前面写一次单位
                    lines.append(units)
                    units = ""
                lines.extend(render(block))
            else:
                lines.append(block)
        return "\n".join(lines)


def _with_id(chosen: Sequence[Col], cols: Sequence[Col]) -> list[Col]:
    """JSON 里总带上 id（有的话），方便接着查。"""
    keys = {c.key for c in chosen}
    extra = [c for c in cols if c.key in ("id", "ids") and c.key not in keys]
    return [*chosen, *extra]
