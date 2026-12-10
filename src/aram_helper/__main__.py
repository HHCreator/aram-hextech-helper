"""程序入口。

    python -m aram_helper                  # 打开主窗口（默认；打包后的 exe 双击就是这个）
    python -m aram_helper lcu              # 检查能不能连上英雄联盟客户端
    python -m aram_helper data             # 分别试一下每个 ARAMKit 数据地址能不能用
    python -m aram_helper kit champ 亚索    # ARAMKit 数据查询工具（开发用，见 docs/ARAMKIT-KIT.md）
    python -m aram_helper --self-test      # 检查界面和文字识别能不能正常加载
    AramHexHelper.exe --create-shortcuts   # 在桌面和开始菜单创建快捷方式（“创建快捷方式.bat”调用的就是这个）
    python -m aram_helper tiers [--high] [--top 20]
    python -m aram_helper champ 亚索 [--stage 1] [--top 10]
    python -m aram_helper rate 亚索 泰坦的坚决 大力 属性叠属性 [--stage 2]
    python -m aram_helper rate 亚索 弹跳蜜蜂 大力 --items 毁坏仪式,狂战士胫甲 --chosen 秘术冲拳 --stage 2
                                           # 同时列出每张卡和这些装备、已选海克斯的联动

英雄可以填中文名、称号、英文 slug 或数字 id；海克斯名称允许有错字，
会像 OCR 结果一样做模糊匹配。装备填中文名或数字 id，用逗号隔开。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

# numpy 和 OpenCV 自带的数学库（OpenBLAS）一导入就按 CPU 核数各开一组线程，算完还会空转一会儿等下一个任务。
# 文字识别用的是 onnxruntime 自己的线程（见 vision/ocr.py），这些线程用不上，只留一个。
# 必须在导入 numpy 之前设置；只影响本程序自己。
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from aram_helper.data import AramKitClient, AramKitError, AugmentIndex  # noqa: E402
from aram_helper.data.aramkit import DATA_ORIGINS, host_of  # noqa: E402
from aram_helper.data.models import ChampionInfo  # noqa: E402


def _pct(value: float | None) -> str:
    return "  -   " if value is None else f"{value * 100:5.1f}%"


def _gain(value: float | None) -> str:
    """收益率：比这个英雄的平均胜率高多少。"""
    return "   -   " if value is None else f"{value * 100:+6.1f}%"


def _find_champion(client: AramKitClient, query: str) -> ChampionInfo:
    champions = client.champions()
    if query.isdigit() and int(query) in champions:
        return champions[int(query)]
    q = query.strip().lower()
    for info in champions.values():
        if q in (info.name.lower(), info.title.lower(), info.slug.lower(), info.riot_id.lower()):
            return info
    raise SystemExit(f"找不到英雄：{query}")


def cmd_tiers(client: AramKitClient, args: argparse.Namespace) -> None:
    dataset = "high" if args.high else "all"
    tiers = client.champion_tiers(dataset)
    v = client.version()
    print(f"ARAMKit {v.version}（{v.data_date}）{'高分段' if args.high else '全分段'}，共 {len(tiers)} 个英雄")
    for t in tiers[: args.top]:
        print(f"{t.rank:>4}  {t.tier:<2} {_pct(t.win_rate)}  {t.champion.title} {t.champion.name}")


def cmd_champ(client: AramKitClient, args: argparse.Namespace) -> None:
    champ = _find_champion(client, args.champion)
    catalog = client.augments()
    data = client.champion_augments(champ.id, stage=args.stage)
    stage = f"第 {data.stage} 轮" if data.stage else "全部轮次"
    print(f"{champ.title} {champ.name}  tier {data.champion_tier}  胜率 {_pct(data.champion_win_rate)}  （{stage}）")
    print("排名  评级  胜率    选取率   收益率")
    rows = sorted(data.stats.values(), key=lambda s: s.rank)[: args.top]
    base = data.champion_win_rate
    for s in rows:
        info = catalog.get(s.augment_id)
        name = info.name if info else str(s.augment_id)
        rarity = info.rarity_label if info else ""
        flag = " 样本少" if s.low_sample else ""
        gain = s.win_rate - base if s.win_rate is not None and base is not None else None
        print(f"{s.rank:>4}  {s.tier:<2} {_pct(s.win_rate)}  {_pct(s.pick_rate)}  {_gain(gain)}  [{rarity}] {name}{flag}")


def _match_augments(index: AugmentIndex, texts: list[str]) -> list[int]:
    ids = []
    for text in texts:
        match = index.match(text)
        if match is None:
            print(f"认不出海克斯：{text}")
            continue
        if match.score < 1:
            print(f"「{text}」按「{match.augment.name}」处理（相似度 {match.score:.2f}）")
        ids.append(match.augment.id)
    return ids


def _match_items(client: AramKitClient, text: str) -> list[int]:
    items = client.items()
    by_name = {info.name: item_id for item_id, info in items.items()}
    ids = []
    for part in (t.strip() for t in text.replace("，", ",").split(",")):
        if not part:
            continue
        if part.isdigit():
            ids.append(int(part))
        elif part in by_name:
            ids.append(by_name[part])
        else:
            print(f"认不出装备：{part}")
    return ids


def _synergy_line(tag: str, synergies) -> str:
    text = "、".join(f"{s.name} {s.value * 100:+.1f}%{'（英雄数据）' if s.scope == 'champion' else ''}" for s in synergies)
    return f"      {tag}：{text}"


def cmd_rate(client: AramKitClient, args: argparse.Namespace) -> None:
    champ = _find_champion(client, args.champion)
    index = AugmentIndex(client.augments().values())
    ids = _match_augments(index, args.augments)
    show_synergy = args.items is not None or args.chosen is not None
    items = _match_items(client, args.items) if args.items else []
    chosen = _match_augments(index, args.chosen.replace("，", ",").split(",")) if args.chosen else []
    synergies = client.synergies(champ.id, ids, owned_items=items, chosen=chosen, stage=args.stage) if show_synergy else []
    print("评级  胜率    选取率   收益率")
    for i, r in enumerate(client.rate_augments(champ.id, ids, stage=args.stage)):
        source = {"champion": "", "global": "  （该英雄无数据，用通用数据）", "none": "  （无数据）"}[r.source]
        flag = " 样本少" if r.low_sample else ""
        print(f"{r.tier or '?':<2} {_pct(r.win_rate)}  {_pct(r.pick_rate)}  {_gain(r.gain)}  "
              f"[{r.augment.rarity_label}] {r.augment.name}{flag}{source}")
        if not synergies:
            continue
        card = synergies[i]
        if card.empty:
            print("      （没有明显的联动）")
        for tag, entries in (("已有", card.active), ("可配装备", card.items), ("可配海克斯", card.augments)):
            if entries:
                print(_synergy_line(tag, entries))


def cmd_lcu(args: argparse.Namespace) -> int:
    from aram_helper.game.champ_select import parse_queue, parse_session
    from aram_helper.game.lcu import LcuClient, LcuError, find_credentials

    creds = find_credentials()
    if creds is None:
        print("没找到英雄联盟客户端。请确认客户端已经启动并登录。")
        print("如果装在不常见的位置，可以设置环境变量 ARAM_HELPER_LOCKFILE 指向客户端目录里的 lockfile。")
        return 1
    print(f"找到客户端：端口 {creds.port}，来源 {creds.source}")
    client = LcuClient(creds)
    try:
        print(f"客户端语言：{client.region_locale() or '未知'}")
        phase = client.gameflow_phase()
        print(f"当前阶段：{phase}")
        queue = parse_queue(client.gameflow_session())
        if queue.queue_id:
            print(f"队列：{queue.queue_id}（{queue.game_mode}）{'海克斯大乱斗' if queue.is_mayhem else ''}")
        session = client.champ_select_session()
        if session is not None:
            state = parse_session(session)
            print(f"我的英雄：{state.my_champion_id}  替补席：{list(state.bench_champion_ids)}  队友：{list(state.teammate_champion_ids)}")
    except LcuError as exc:
        print(f"连接失败：{exc}")
        return 1
    finally:
        client.close()
    return 0


def cmd_data(args: argparse.Namespace) -> int:
    """分别只用一个数据地址取一次版本和英雄 tier，看每个地址能不能用。有一个能用就返回 0。"""
    usable = 0
    for origin in DATA_ORIGINS:
        client = AramKitClient(origins=(origin,))
        started = time.monotonic()
        try:
            version = client.version()
            tiers = client.champion_tiers()
        except AramKitError as exc:
            print(f"{host_of(origin)}：不能用 —— {exc}")
        else:
            usable += 1
            print(f"{host_of(origin)}：正常，数据版本 {version.version}（{version.data_date}），"
                  f"{len(tiers)} 个英雄，用时 {time.monotonic() - started:.1f} 秒")
        finally:
            client.close()
    return 0 if usable else 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in ("stdout", "stderr"):
        if getattr(sys, stream) is None:  # 打包成窗口程序时没有控制台，第三方库 print 时不能崩
            setattr(sys, stream, open(os.devnull, "w", encoding="utf-8"))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["kit"]:
        from aram_helper.kit.cli import main as kit_main

        return kit_main(argv[1:])
    if "--self-test" in argv:
        from aram_helper.selftest import run as self_test

        return self_test()
    from aram_helper import i18n, shortcuts

    if shortcuts.CLI_FLAG in argv:
        i18n.init()   # 弹出的提示框用界面的语言（命令行查询还是中文）
        return shortcuts.command_line(argv)
    parser = argparse.ArgumentParser(prog="aram-helper", description="海克斯大乱斗助手")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("gui", help="打开主窗口（默认）")
    sub.add_parser("lcu", help="检查能不能连上英雄联盟客户端")
    sub.add_parser("data", help="分别试一下每个 ARAMKit 数据地址能不能用")

    p = sub.add_parser("tiers", help="英雄 tier 排行")
    p.add_argument("--high", action="store_true", help="用高分段数据")
    p.add_argument("--top", type=int, default=30)

    p = sub.add_parser("champ", help="某英雄的海克斯排行")
    p.add_argument("champion")
    p.add_argument("--stage", type=int, choices=[1, 2, 3, 4])
    p.add_argument("--top", type=int, default=15)

    p = sub.add_parser("rate", help="给几张海克斯打分（模拟选择界面）")
    p.add_argument("champion")
    p.add_argument("augments", nargs="+")
    p.add_argument("--stage", type=int, choices=[1, 2, 3, 4])
    p.add_argument("--items", help="身上的装备（中文名或 id，逗号隔开），列出联动")
    p.add_argument("--chosen", help="这局已选的海克斯（逗号隔开），列出联动")

    args = parser.parse_args(argv)
    if args.cmd in (None, "gui"):
        from aram_helper.ui.app import run

        return run()
    if args.cmd == "lcu":
        return cmd_lcu(args)
    if args.cmd == "data":
        return cmd_data(args)

    client = AramKitClient()
    try:
        {"tiers": cmd_tiers, "champ": cmd_champ, "rate": cmd_rate}[args.cmd](client, args)
    except AramKitError as exc:
        print(f"取数失败：{exc}", file=sys.stderr)
        return 1
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
