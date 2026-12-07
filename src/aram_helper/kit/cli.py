"""ARAMKit 数据查询工具的命令行（用法见 docs/ARAMKIT-KIT.md）。

    python tools/kit.py champ 亚索                 # 英雄概览：tier、调整、海克斯前 10、召唤师技能、加点、出装、组合
    python tools/kit.py champ 亚索 -s aug --stage 2 --top 30 --sort gain --min-n 1000
    python tools/kit.py aug 弹跳蜜蜂 --champ 亚索    # 海克斯：说明、各轮、最适合的英雄、组合、装备，以及亚索拿它的数据
    python tools/kit.py item 无尽之刃               # 装备：属性、各栏位、最适合的英雄、最搭的海克斯
    python tools/kit.py tiers / augs / items        # 排行
    python tools/kit.py find 蜜蜂                   # 按名字找英雄、海克斯、装备、召唤师技能（中英文都行）
    python tools/kit.py files / schema 名称 / raw 名称 --pick a.b.0   # 看有哪些文件、文件结构、取任意一部分

每张表都能加 --json、--fields、--sort、--top、--min-n；--high 用高分段数据。
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from typing import Sequence

import httpx

from aram_helper.data.aramkit import (
    CONNECT_TIMEOUT_S,
    NAME_LOCALES,
    READ_TIMEOUT_S,
    USER_AGENT,
    AramKitClient,
    AramKitError,
    AramKitMissing,
)
from aram_helper.kit.cache import DiskCacheTransport
from aram_helper.kit.commands import (
    AUG_SECTIONS,
    CHAMP_SECTIONS,
    COMMANDS,
    FIND_TYPES,
    ITEM_SECTIONS,
    split_list,
)
from aram_helper.kit.names import Kit, NotFound
from aram_helper.kit.query import PickError
from aram_helper.kit.table import FieldError, Options, Report


def _common(suppress: bool) -> argparse.ArgumentParser:
    """通用参数。子命令里也能写（kit champ 亚索 --json）；子命令里的默认值不能盖掉写在前面的。"""
    d = (lambda value: argparse.SUPPRESS) if suppress else (lambda value: value)
    p = argparse.ArgumentParser(add_help=False)
    g = p.add_argument_group("通用参数")
    g.add_argument("--json", action="store_true", default=d(False), help="输出 JSON（胜率、选取率是 0~1 的小数）")
    g.add_argument("--fields", default=d(None), help="只要这些列，逗号隔开，例如 name,wr,gain（JSON 也只要这些）")
    g.add_argument("--sort", default=d(None), help="按这一列排序：默认从大到小，写 +列名 从小到大，例如 gain、pr、+rank")
    g.add_argument("--top", type=int, default=d(None), help="每张表最多几行（出装里是每个流派几套核心）")
    g.add_argument("--min-n", type=int, default=d(0), help="场次（n）少于这个数的行不要")
    g.add_argument("--high", action="store_true", default=d(False), help="用高分段数据（默认全分段）")
    g.add_argument("--lang", default=d("zh-CN"), choices=NAME_LOCALES, help="名称用哪种语言（默认 zh-CN）")
    g.add_argument("--host", default=d("auto"), choices=("auto", "com", "cn"),
                   help="数据地址：auto 两个都试（默认）；com 只用 data.aramkit.com；cn 只用 data.aramkit.cn")
    g.add_argument("--cache", default=d(os.environ.get("ARAMKIT_CACHE") or None), metavar="目录",
                   help="把下载的文件存在这个目录、下次直接读（默认不存，只在内存）；也可以设环境变量 ARAMKIT_CACHE")
    g.add_argument("--offline", action="store_true", default=d(False), help="只读 --cache 目录里的文件，不联网")
    return p


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kit", parents=[_common(False)], formatter_class=argparse.RawDescriptionHelpFormatter,
        description="ARAMKit（海克斯大乱斗数据）查询工具：输出紧凑的表格或 JSON。名称可以写中文、英文、id，允许写一部分。",
        epilog="例子：\n"
               "  kit champ 亚索                       英雄概览\n"
               "  kit champ 亚索 -s aug --stage 2 --sort gain --min-n 1000\n"
               "  kit champ 亚索 -s aug --only 弹跳蜜蜂,大力,属性叠属性   比较几张卡\n"
               "  kit aug 弹跳蜜蜂 --champ 亚索          海克斯详情 + 亚索拿它\n"
               "  kit item 无尽之刃                     装备详情\n"
               "  kit tiers --role 法师 / augs --stage 1 --rarity 棱彩 / items --slot 1\n"
               "  kit find 蜜蜂                         按名字找\n"
               "  kit files / schema champion-details/157 / raw augments --pick 3048.tooltip\n"
               "每个命令后面加 -h 看它自己的参数。",
    )
    sub = parser.add_subparsers(dest="cmd", metavar="命令")
    common = [_common(True)]

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, parents=common, help=help_text, description=help_text)

    p = add("champ", "一个英雄的数据")
    p.add_argument("name", help="英雄：中文名、称号、英文名或 id")
    p.add_argument("-s", "--section", help="只看这几部分，逗号隔开：" + "、".join(CHAMP_SECTIONS))
    p.add_argument("--stage", type=int, choices=(1, 2, 3, 4), help="海克斯只看第几轮（第几次选择）")
    p.add_argument("--only", help="海克斯只看这几个（逗号隔开），用来比较选择界面上的几张卡")
    p.add_argument("--slot", type=int, choices=range(1, 7), help="装备只看第几件")
    p.add_argument("--unfiltered", action="store_true", help="出装和装备用 ARAMKit 未过滤的数据")

    p = add("aug", "一个海克斯的数据")
    p.add_argument("name", help="海克斯：中文名、英文名或 id")
    p.add_argument("-s", "--section", help="只看这几部分，逗号隔开：" + "、".join(AUG_SECTIONS))
    p.add_argument("--champ", help="再看这个英雄拿它的数据")
    p.add_argument("--stage", type=int, choices=(1, 2, 3, 4), help="最适合的英雄只看第几轮")
    p.add_argument("--slot", type=int, choices=range(1, 7), help="最搭的装备只看第几件")

    p = add("item", "一件装备的数据")
    p.add_argument("name", help="装备：中文名、英文名或 id")
    p.add_argument("-s", "--section", help="只看这几部分，逗号隔开：" + "、".join(ITEM_SECTIONS))
    p.add_argument("--slot", type=int, choices=range(1, 7), help="最适合的英雄只看第几件")

    p = add("tiers", "英雄排行")
    p.add_argument("--role", help="只看这个职业：法师/Mage、坦克/Tank……")
    p = add("augs", "海克斯排行（全英雄）")
    p.add_argument("--stage", type=int, choices=(1, 2, 3, 4), help="第几轮")
    p.add_argument("--rarity", help="只看这个品质：棱彩/黄金/白银")
    p = add("items", "装备排行")
    p.add_argument("--slot", type=int, choices=range(1, 7), help="作为第几件")
    p.add_argument("--role", help="只看这个职业的英雄出的")
    p = add("find", "按名字找英雄、海克斯、装备、召唤师技能（中英文、一部分都行）")
    p.add_argument("text")
    p.add_argument("--type", choices=(*FIND_TYPES, "all"), help="只找一种")
    p = add("fun", "ARAMKit 的趣味榜单（不写榜单名就列出全部）")
    p.add_argument("list", nargs="?", help="榜单名，例如 bestDuos、strongestCounters")
    add("maps", "三张地图的出现率、红蓝方胜率、平均时长")
    add("rarity", "每轮海克斯出棱彩/黄金/白银的概率")
    add("version", "数据版本和以前的版本")
    add("files", "ARAMKit 有哪些数据文件、各有什么字段")
    p = add("schema", "看一个文件的结构（字段名、列表长度、示例值），不输出整份数据")
    p.add_argument("file", help="文件简称（见 files）或完整路径，例如 champion-details/157、augments")
    p.add_argument("--pick", help="只看其中一部分，例如 augments.all")
    p.add_argument("--depth", type=int, default=6, help="最多看几层（默认 6）")
    p = add("raw", "输出一个文件（或其中一部分）的原始 JSON")
    p.add_argument("file", help="文件简称（见 files）或完整路径")
    p.add_argument("--pick", help="取其中一部分：a.b.0、*（每一个）、键=值（筛选），例如 augments.all.id=3048")
    p.add_argument("--max-chars", type=int, default=6000, help="文字输出最多多少字（默认 6000）")
    return parser


COM, CN = "https://data.aramkit.com", "https://data.aramkit.cn"


def make_client(args: argparse.Namespace) -> tuple[AramKitClient, DiskCacheTransport | None]:
    # auto：先用 .com（从 Hao 的电脑和云端都比 .cn 快很多），出错再换 .cn。
    # 离线时只读缓存，缓存不分地址，用一个就够了
    origins = {"auto": (COM, CN), "com": (COM,), "cn": (CN,)}[args.host]
    if args.offline:
        origins = origins[:1]
    http = transport = None
    if args.cache:
        transport = DiskCacheTransport(args.cache, offline=args.offline)
        http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            headers={"accept": "application/json", "user-agent": USER_AGENT},
            follow_redirects=True,
        )
    client = AramKitClient(http=http, locale=args.lang, origins=origins,
                           prefer=origins[0] if len(origins) > 1 else None)
    return client, transport


def main(argv: Sequence[str] | None = None, *, client: AramKitClient | None = None) -> int:
    """client：测试时传一个准备好的 AramKitClient（这时 --cache/--host 不起作用）。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")   # Windows 控制台默认不是 UTF-8
    logging.basicConfig(level=logging.WARNING, format="%(message)s")   # 数据地址出错之类的提示，写到 stderr
    parser = build_parser()
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    if not args.cmd:
        parser.print_help()
        return 0
    if args.offline and not args.cache:
        parser.error("--offline 要和 --cache 目录一起用")
    data_logger = logging.getLogger("aram_helper.data")
    old_level = data_logger.level
    if args.offline:   # 离线时“连不上”是预料之中的，不用每个地址都提示一遍
        data_logger.setLevel(logging.ERROR)
    opts = Options(fields=split_list(args.fields) or None, sort=args.sort, top=args.top, min_n=args.min_n)
    report = Report(opts, as_json=args.json)
    transport = None
    if client is None:
        client, transport = make_client(args)
    try:
        COMMANDS[args.cmd](Kit(client, "high" if args.high else "all"), args, report)
        report.check()
    except (NotFound, PickError, FieldError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except AramKitMissing as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except AramKitError as exc:
        if transport is not None and transport.misses:
            print(f"离线模式：缓存目录里没有 {transport.misses[-1]}。去掉 --offline 联网取一次就有了", file=sys.stderr)
        else:
            print("取数失败：" + re.sub(r"，每 \d+ 秒自动重试$", "", str(exc)), file=sys.stderr)
        return 1
    finally:
        client.close()
        data_logger.setLevel(old_level)
    print(report.render())
    return 0
