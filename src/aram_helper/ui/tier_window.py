"""置顶小窗。

- 选人时：这局能拿到的英雄（头像、名字）和各自的 tier、大乱斗平衡调整；自己英雄的技能改动、召唤师技能和加点。
- 对局中：自己英雄的技能加点和出装（每件装备前面有小图标）；点“更多出装”列出其他几套（按流派分），点一套就换成它；
  补充装备默认列前几件，点「展开全部」看 ARAMKit 给的全部。
- 头像和图标从 ARAMKit 的数据服务器下载，只放在内存里（见 ui/icons.py）；没下载好之前头像是名字的第一个字，
  装备只显示名字，下载好了自动换上。

独立的小窗口，不嵌入、不改动客户端和游戏；可以拖动；点它不会抢走游戏的焦点。
点 – 缩成一个小按钮（挡视线时用），点一下小按钮就展开回原样；
点 × 关掉这一次（这次选人或这局游戏）。
右键点它什么都不做（游戏里右键是走路，误点到小窗上不能弹出东西）；打开主窗口、退出都在托盘菜单里。
"""

from __future__ import annotations

import html
from collections import Counter
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication, QMouseEvent, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from aram_helper.data.models import ChampionBalance, ChampionBuild, CoreBuild, OptionStat
from aram_helper.game.champ_select import TierRow
from aram_helper.game.guide import ChampionGuide
from aram_helper.game.watcher import IN_GAME_PHASES, Snapshot
from aram_helper import i18n
from aram_helper.i18n import N_, tr
from aram_helper.ui.icon import app_icon
from aram_helper.ui.icons import IconStore, placeholder

TIER_COLORS = {
    "S": "#ff8a3d",
    "A": "#c56cf0",
    "B": "#4da3ff",
    "C": "#3ec28f",
    "D": "#8a93a6",
}
SOURCE_COLORS = {"mine": "#ffd166", "bench": "#9ad1ff", "teammate": "#c7c7d1"}
BUFF_COLOR = "#3ec28f"
NERF_COLOR = "#ff6b6b"
DIM_COLOR = "#9aa3b5"
# “样本少”标记的颜色，和 ARAMKit 网站上低样本警告的琥珀色一样
SAMPLE_COLOR = "#d7a349"
LINK_COLOR = "#7fb8ff"
WIDTH = 312
# 选人小窗里英雄头像的大小；出装、召唤师技能文字里小图标的大小（和 12px 的字差不多高，加上图标行高不变）
PORTRAIT = 24
ITEM_ICON = 16
# 英文界面宽一些：英文的装备名（Lord Dominik's Regards）比中文长很多，窄了补充装备表里一半的名字都要换行
WIDTH_EN = 340
# 英雄列表每行下面那一小行用简称，一行放得下
SHORT_LABEL = {
    "damageDealt": N_("输出"),
    "damageTaken": N_("承伤"),
    "abilityHaste": N_("急速"),
    "attackSpeed": N_("攻速"),
    "energyRegen": N_("回能"),
    "healing": N_("治疗"),
    "shielding": N_("护盾"),
    "tenacity": N_("韧性"),
}
NO_DATA = N_("数据没加载出来，稍后自动重试")


def window_width() -> int:
    return WIDTH_EN if i18n.is_english() else WIDTH


def _e(text: str) -> str:
    return html.escape(text, quote=False)


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def _keep(text: str) -> str:
    """换行时不拆开这段字（中文默认每个字之间都能换行）。"""
    return "\u2060".join("&nbsp;" if ch == " " else _e(ch) for ch in text)


def _dim(text: str, size: int = 0) -> str:
    font = f"; font-size:{size}px" if size else ""
    return f'<span style="color:{DIM_COLOR}{font}">{text}</span>'


def modifiers_html(balance: ChampionBalance, *, short: bool = False) -> str:
    """整体数值调整，加强是绿色、削弱是红色，例如「造成伤害 +10% · 承受伤害 -10%」。
    太长要换行时只在两项之间换。"""
    parts = []
    for m in balance.modifiers:
        label = tr(SHORT_LABEL[m.key]) if short and m.key in SHORT_LABEL else m.label
        color = BUFF_COLOR if m.is_buff else NERF_COLOR
        parts.append(f'{_keep(label)}&nbsp;<span style="color:{color}">{_keep(m.value_text)}</span>')
    return " · ".join(parts)


def row_balance_html(balance: ChampionBalance) -> str:
    """英雄列表里每行下面的一小行：整体调整（简称），加上哪些技能有改动。"""
    parts = [modifiers_html(balance, short=True)] if balance.modifiers else []
    if balance.ability_changes:
        keys = " ".join(dict.fromkeys(c.key for c in balance.ability_changes if c.key))
        parts.append(_keep(tr("技能改动 {keys}", keys=keys) if keys else tr("有技能改动")))
    return " · ".join(parts)


def ability_changes_html(balance: ChampionBalance) -> str:
    lines = []
    for change in balance.ability_changes:
        head = f"<b>{_e(change.key)}</b> {_e(change.ability)}".strip()
        body = "".join(_e(line) for line in change.lines)
        lines.append(tr("{head}：{body}", head=head, body=body) if body else head)
    return "<br>".join(lines)


# 图标地址 -> 放在文字里的 <img>（还没下载好时是空字符串，只显示名字）
IconHtml = Callable[[str], str]


def no_icon(url: str) -> str:
    return ""


def _named_items(option: OptionStat, icon: IconHtml) -> list[str]:
    """每件（每个召唤师技能）一段：小图标 + 名字（已转义）。重复的合并成「生命药水 ×2」，保持原来的先后顺序。"""
    counts = Counter(option.names)
    urls: dict[str, str] = {}
    for name, url in zip(option.names, option.icons):
        urls.setdefault(name, url)
    parts = []
    for name in dict.fromkeys(option.names):
        text = _e(f"{name} ×{counts[name]}" if counts[name] > 1 else name)
        image = icon(urls[name]) if urls.get(name) else ""
        parts.append(f"{image}&nbsp;{text}" if image else text)   # 不换行空格：图标和名字之间留一点空
    return parts


def names_html(option: OptionStat, sep: str, icon: IconHtml = no_icon) -> str:
    """排在一行里（太长时换行）：「[图] 闪现 + [图] 标记」。

    Qt 排版时图片后面总是可以换行，排在一行里的东西多了，可能图标在上一行末尾、名字跑到下一行开头；
    所以只用在很短的地方（召唤师技能、鞋子、补充装备表里的一件）。好几件装备用 lines_html，一件一行。"""
    return _e(sep).join(_named_items(option, icon))


def lines_html(option: OptionStat, icon: IconHtml = no_icon) -> str:
    """一件一行：「[图] 毁坏仪式」「[图] 育恩塔尔荒野箭」……从上往下就是出装的先后顺序。"""
    return "<br>".join(_named_items(option, icon))


def strip_html(option: OptionStat, icon: IconHtml = no_icon) -> str:
    """一排小图标（不带名字），放在一行开头：「[图][图][图]」。一个图标都还没有时是空字符串。"""
    images = [icon(url) for url in option.icons if url]
    return "&nbsp;".join(image for image in images if image)


def sample_tag(option: OptionStat | None) -> str:
    """样本太少（少于 LOW_SAMPLE_GAMES 场）时，接在名称后面的琥珀色小字「样本少」；否则是空字符串。

    和 ARAMKit 网站一样：出门装、鞋子、补充装备、核心出装、召唤师技能、加点，样本少的都标出来，
    提醒这条数据（尤其是排得靠前的高胜率）可能只是运气，别太当真。
    """
    if option is None or not option.low_sample:
        return ""
    # 不换行空格：标记不会和前面的名称分到两行
    return f'&nbsp;<span style="color:{SAMPLE_COLOR}; font-size:10px">{_keep(tr("样本少"))}</span>'


def stat_html(option: OptionStat, champion_win_rate: float | None, *, prefix: str = "") -> str:
    """一种选择的胜率、选取率，以及比这个英雄的平均胜率高（绿）或低（红）多少；样本少时再写上只有几场。"""
    parts = [prefix] if prefix else []
    parts.append(tr("胜率 {rate}", rate=_pct(option.win_rate)))
    if option.pick_rate is not None:
        parts.append(tr("选取 {rate}", rate=_pct(option.pick_rate)))
    text = " · ".join(_e(p) for p in parts)
    gain = option.gain(champion_win_rate)
    if gain is not None:
        color = BUFF_COLOR if gain >= 0 else NERF_COLOR
        text += f' · <span style="color:{color}">{gain * 100:+.1f}%</span>'
    if option.low_sample:
        text += f' · <span style="color:{SAMPLE_COLOR}">{_keep(tr("仅 {count} 场", count=option.sample_count))}</span>'
    return _dim(text, 11)


def _choice(option: OptionStat, value: str, base: float | None, prefix: str = "") -> str:
    """加粗的推荐（样本少时后面标出来），下面一行小字是它的数据。"""
    return _choice_html(option, _e(value), base, prefix)


def _choice_html(option: OptionStat, value_html: str, base: float | None, prefix: str = "") -> str:
    """同 _choice，推荐的内容已经是 HTML（带小图标的装备名）。"""
    return f"<b>{value_html}</b>{sample_tag(option)}<br>{stat_html(option, base, prefix=prefix)}"


def table_html(rows: list[tuple[str, str]], label_width: int = 0) -> str:
    """两列：左边灰色的小标题，右边内容（太长会在右边这一列里换行）。

    小标题为空的一行占满两列。有这种行时要给 label_width（左边一列的像素宽），
    不然 Qt 会把占满两列的那一行的宽度也分给左边一列，左边变得很宽。
    """
    width = f' width="{label_width}"' if label_width else ""
    cells = "".join(
        f'<tr><td colspan="2" style="padding-bottom:4px">{value}</td></tr>' if not label else
        f'<tr><td valign="top"{width} style="color:{DIM_COLOR}; white-space:nowrap; padding-right:8px;'
        f' padding-bottom:4px">{_e(label)}</td><td valign="top" style="padding-bottom:4px">{value}</td></tr>'
        for label, value in rows
    )
    return f'<table width="100%" cellspacing="0" cellpadding="0">{cells}</table>' if rows else ""


def _link(href: str, text: str) -> str:
    """小窗里能点的字（点了由 TierWindow._on_detail_link 处理）。"""
    return f'<a href="{_e(href)}" style="color:{LINK_COLOR}; text-decoration:none">{text}</a>'


# ---- 多套出装：玩家点开“更多出装”，选另一套 --------------------------------------

BUILD_LINK = "build:"   # 出装相关链接的前缀：build:open、build:close、build:type:crit、build:pick:3


@dataclass(frozen=True)
class BuildChoice:
    """小窗里出装的选择。玩家没选过时用 ARAMKit 排第一的那套（“最优核心出装”）。"""

    key: tuple[str, tuple[int, ...]] | None = None   # 选中的那套（CoreBuild.key）；None = 最优那套
    listing: str = ""                                  # 列表展开时列的是哪个流派；空 = 没展开


def chosen_core(build: ChampionBuild, choice: BuildChoice) -> CoreBuild | None:
    """玩家选的那套核心出装；没选过、或者数据更新后没有这一套了，就用最优那套。"""
    if choice.key is not None:
        for core in build.cores:
            if core.key == choice.key:
                return core
    return build.core


def build_toggle_html(build: ChampionBuild, choice: BuildChoice) -> str:
    """核心出装下面那个“更多出装”/“收起”。只有一套出装时没有。"""
    if len(build.cores) < 2:
        return ""
    if choice.listing:
        return _link(f"{BUILD_LINK}close", tr("收起 ▴"))
    return _link(f"{BUILD_LINK}open", tr("更多出装（共 {count} 套）▾", count=len(build.cores)))


def build_list_html(build: ChampionBuild, current: CoreBuild, listing: str, icon: IconHtml = no_icon) -> str:
    """展开后的出装列表：上面一行是流派（暴击 · 战士 · 特效），下面是这个流派的每一套，点一套就换成它。"""
    base = build.champion_win_rate
    shown = [c for c in build.cores if c.archetype == listing] or [c for c in build.cores if c is current]
    parts = []
    if len(build.archetypes) > 1:
        tabs = []
        for key in build.archetypes:
            label = _e(next(c.archetype_label for c in build.cores if c.archetype == key))
            tabs.append(f"<b>{label}</b>" if key == shown[0].archetype else _link(f"{BUILD_LINK}type:{key}", label))
        parts.append(tr("流派：{types}", types=" · ".join(tabs)))
    head = shown[0]
    parts.append(stat_html(OptionStat((), head.archetype_win_rate, head.archetype_pick_rate), base,
                           prefix=tr("整个流派")))
    rows = []
    for index, core in enumerate(build.cores):
        if core not in shown:
            continue
        # 每一套开头一排三件装备的小图标，后面是名字：图标都在行首，不会出现图标在行末、名字换到下一行
        strip = strip_html(core.items, icon)
        items = (f"{strip}&nbsp; " if strip else "") + names_html(core.items, " → ")
        mark, name = ("✓", f"<b>{items}</b>") if core is current else \
            ("", _link(f"{BUILD_LINK}pick:{index}", items))
        rows.append(f'<tr><td valign="top" width="16" style="color:{BUFF_COLOR}">{mark}</td>'
                    f'<td valign="top" style="padding-bottom:3px">{name}{sample_tag(core.items)}<br>'
                    f'{stat_html(core.items, base)}</td></tr>')
    parts.append(f'<table cellspacing="0" cellpadding="0" style="margin-top:3px">{"".join(rows)}</table>')
    return "<br>".join(parts[:-1]) + parts[-1]


# 补充装备：ARAMKit 每套核心出装给最多 20 件。小窗默认列前几件，点「展开全部」才全列出来
LATER_SHOWN = 6
# 胜率 / 选取率 / 收益率 三列的列名（海克斯评级悬浮层也用这三个）
STAT_COLUMNS = (N_("胜率"), N_("选取率"), N_("收益率"))
LATER_MORE = "later:more"    # 小窗里链接的地址，点了由 TierWindow 处理
LATER_LESS = "later:less"


def later_items_html(core: CoreBuild, *, expanded: bool = False, icon: IconHtml = no_icon) -> str:
    """补充装备的小表格（放在「补充装备」右边那一格）：第一行是列名 胜率 / 选取率 / 收益率，
    下面每件一行，按 ARAMKit 的排名。装备名太长（8 个字以上的少数几件）会在名字那一列里换行。

    收益率和 ARAMKit 网页一样，是和这套核心出装的胜率比（不是和英雄的平均胜率比）。
    样本少的装备名后面有「样本少」（sample_tag），排得靠前也别太当真。
    多于 LATER_SHOWN 件时，没展开只列前 LATER_SHOWN 件，最后一行是「展开全部 N 件」，展开后是「收起」。
    """
    options = [o for o in core.later if o.names]
    if not options:
        return ""
    foldable = len(options) > LATER_SHOWN
    shown = options if expanded or not foldable else options[:LATER_SHOWN]
    base = core.items.win_rate
    num = 'align="right" style="padding-left:5px; font-size:11px; white-space:nowrap"'
    head = "".join(f'<td {num}>{_dim(_e(tr(t)))}</td>' for t in STAT_COLUMNS)
    # 图标单独一列（和名字的第一行对齐）：名字太长换行时，第二行和名字对齐。一个图标都还没下载好时不留这一列
    images = [icon(o.icons[0]) if o.icons and o.icons[0] else "" for o in shown]
    icon_column = any(images)
    rows = [f"<tr>{'<td></td>' if icon_column else ''}<td></td>{head}</tr>"]
    for option, image in zip(shown, images):
        gain = option.gain(base)
        points = None if gain is None else round(gain * 100, 1) or 0.0   # 不要显示成红色的 -0.0%
        gain_text = "-" if points is None else (
            f'<span style="color:{BUFF_COLOR if points >= 0 else NERF_COLOR}">{points:+.1f}%</span>')
        icon_cell = f'<td width="{ITEM_ICON + 4}">{image}</td>' if icon_column else ""
        rows.append(
            f"<tr>{icon_cell}<td>{_e(option.names[0])}{sample_tag(option)}</td><td {num}>{_pct(option.win_rate)}</td>"
            f"<td {num}>{_pct(option.pick_rate)}</td><td {num}>{gain_text}</td></tr>"
        )
    if foldable:
        link = _link(LATER_LESS, tr("收起 ▴")) if expanded else \
            _link(LATER_MORE, tr("展开全部 {count} 件 ▾", count=len(options)))
        span = 5 if icon_column else 4
        rows.append(f'<tr><td colspan="{span}" style="padding-top:2px; font-size:11px">{link}</td></tr>')
    return f'<table width="100%" cellspacing="0" cellpadding="0">{"".join(rows)}</table>'


def champ_select_rows(guide: ChampionGuide, icon: IconHtml = no_icon) -> list[tuple[str, str]]:
    """选人时自己英雄的详情：技能改动、召唤师技能（带小图标）、技能加点。"""
    rows = []
    if guide.balance.ability_changes:
        rows.append((tr("技能改动"), ability_changes_html(guide.balance)))
    build = guide.build
    if build is not None:
        base = build.champion_win_rate
        if build.summoners:
            best = build.summoners[0]
            rows.append((tr("召唤师技能"), _choice_html(best, names_html(best, " + ", icon), base)))
        if build.skills:
            best = build.skills[0]
            rows.append((tr("技能加点"), _choice(best, " > ".join(best.names), base)))
    elif guide.error:
        rows.append((tr("召唤师技能"), _dim(tr(NO_DATA))))
    return rows


def in_game_rows(guide: ChampionGuide, choice: BuildChoice = BuildChoice(), *,
                 later_expanded: bool = False, icon: IconHtml = no_icon) -> list[tuple[str, str]]:
    """对局中的加点和出装（玩家选的那套，没选过就是最优那套），下面附上大乱斗调整。
    later_expanded：补充装备是不是全部列出来；icon：装备名前面的小图标。"""
    rows = []
    build = guide.build
    if build is None:
        rows.append((tr("出装加点"), _dim(tr(NO_DATA))))
    else:
        base = build.champion_win_rate
        if build.skills:
            best = build.skills[0]
            rows.append((tr("技能加点"), _choice(best, " > ".join(best.names), base)))
        core = chosen_core(build, choice)
        if core is not None:
            if core.starters is not None and core.starters.names:
                rows.append((tr("出门装"), lines_html(core.starters, icon) + sample_tag(core.starters)))
            # 不是最优那套时写上是这一类里的第几套，玩家知道自己换过
            label = core.archetype_label if core is build.core else \
                tr("{type} 第 {rank} 套", type=core.archetype_label, rank=core.rank)
            toggle = build_toggle_html(build, choice)
            rows.append((tr("核心出装"), _choice_html(core.items, lines_html(core.items, icon), base,
                                                      prefix=label) + (f"<br>{toggle}" if toggle else "")))
            if choice.listing and len(build.cores) > 1:
                rows.append(("", build_list_html(build, core, choice.listing, icon)))
            if core.boots is not None and core.boots.names:
                rows.append((tr("鞋子"), names_html(core.boots, "", icon) + sample_tag(core.boots)))
            later = later_items_html(core, expanded=later_expanded, icon=icon)
            if later:
                rows.append((tr("补充装备"), later))
    if guide.balance.modifiers:
        rows.append((tr("大乱斗调整"), modifiers_html(guide.balance)))
    if guide.balance.ability_changes:
        rows.append((tr("技能改动"), ability_changes_html(guide.balance)))
    return rows


def guide_icons(guide: ChampionGuide | None) -> list[str]:
    """选人时就先下载好的图标：自己英雄的头像、推荐的召唤师技能，和对局中一打开就要显示的那套出装
    （最优核心出装、出门装、鞋子、补充装备的前几件）。进了游戏不用再等。"""
    if guide is None:
        return []
    urls = [guide.icon]
    build = guide.build
    if build is not None:
        if build.summoners:
            urls += build.summoners[0].icons
        core = build.core
        if core is not None:
            for option in (core.items, core.starters, core.boots, *core.later[:LATER_SHOWN]):
                if option is not None:
                    urls += option.icons
    return [url for url in dict.fromkeys(urls) if url]


STYLE = f"""
#panel {{
    background: rgba(16, 20, 30, 225);
    border: 1px solid rgba(255, 255, 255, 40);
    border-radius: 10px;
}}
QLabel {{ color: #e8ebf2; font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }}
#title {{ font-size: 13px; font-weight: bold; }}
#status {{ font-size: 11px; color: {DIM_COLOR}; }}
#footer {{ font-size: 10px; color: #6c7488; }}
#detail {{ font-size: 12px; }}
#note {{ font-size: 11px; color: {DIM_COLOR}; }}
#win {{ font-size: 12px; color: #c9cfdb; }}
#line {{ background: rgba(255, 255, 255, 30); }}
#headerButton {{
    color: {DIM_COLOR}; background: transparent; border: none; border-radius: 4px;
    font-size: 15px; font-weight: bold; padding: 0;
}}
#headerButton:hover {{ color: #ffffff; background: rgba(255, 255, 255, 30); }}
#chip {{
    background: rgba(16, 20, 30, 200);
    border: 1px solid rgba(255, 255, 255, 50);
    border-radius: 8px;
}}
#chip:hover {{ background: rgba(30, 36, 50, 235); border-color: rgba(255, 255, 255, 110); }}
#chipText {{ font-size: 12px; color: #c9cfdb; }}
"""
# 最小化后剩下的小按钮上写的字
CHIP_TEXT = N_("展开")


def _source_tag_width() -> int:
    """英雄列表每行右边“我的 / 替补 / 队友”那一格的宽度：放得下最长的那个（英文比中文宽）。"""
    from aram_helper.game.champ_select import SOURCE_LABEL

    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(11)
    metrics = QFontMetrics(font)
    return max(26, *(metrics.horizontalAdvance(tr(label)) + 4 for label in SOURCE_LABEL.values()))


def _row_widget(row: TierRow, portrait: QPixmap) -> tuple[QWidget, QLabel]:
    """英雄列表的一行：tier、头像、英雄名、胜率、来源；有平衡调整时下面再加一小行。
    返回这一行和头像那一格（头像下载好了再换上）。"""
    box = QWidget()
    lines = QVBoxLayout(box)
    lines.setContentsMargins(0, 0, 0, 0)
    lines.setSpacing(0)

    top = QHBoxLayout()
    top.setSpacing(6)
    badge = QLabel(row.tier or "?")
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setFixedSize(24, 20)
    badge.setStyleSheet(
        f"background:{TIER_COLORS.get(row.tier, '#5a6275')}; color:#10141e; border-radius:4px;"
        " font-weight:bold; font-size:12px;"
    )
    name = QLabel(row.name)
    name.setStyleSheet("font-size:13px;" + (" font-weight:bold;" if row.source == "mine" else ""))
    win = QLabel(_pct(row.win_rate))
    win.setObjectName("win")
    win.setFixedWidth(44)
    win.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    tag = QLabel(row.source_label)
    tag.setFixedWidth(_source_tag_width())
    tag.setStyleSheet(f"font-size:11px; color:{SOURCE_COLORS.get(row.source, '#c7c7d1')};")
    tag.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    face = QLabel()
    face.setFixedSize(PORTRAIT, PORTRAIT)
    face.setPixmap(portrait)
    face.setToolTip(f"{row.name} {row.title}".strip())
    top.addWidget(badge)
    top.addWidget(face)
    top.addWidget(name, 1)
    top.addWidget(win)
    top.addWidget(tag)
    lines.addLayout(top)

    balance = row_balance_html(row.balance)
    if balance:
        note = QLabel(balance)
        note.setObjectName("note")
        note.setTextFormat(Qt.TextFormat.RichText)
        note.setWordWrap(True)
        note.setContentsMargins(24 + 6 + PORTRAIT + 6, 1, 0, 0)   # 和英雄名对齐
        lines.addWidget(note)
    return box, face


class TierWindow(QWidget):
    hide_requested = Signal()

    def __init__(self, icons: IconStore | None = None) -> None:
        """icons：头像和装备图标从哪里取；不给时不下载（只显示名字和占位，测试用）。"""
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            # 点它、拖它都不会把焦点从游戏或客户端抢走
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # 弹出来时不抢客户端的焦点
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # 不要右键菜单：游戏里右键走路时误点到小窗，不能弹出东西挡着
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.setWindowTitle(tr("海克斯大乱斗助手"))
        self.setStyleSheet(STYLE)
        self._drag_from: QPoint | None = None
        self._press_at: QPoint | None = None
        self._dragged = False
        self._collapsed = False
        self._later_expanded = False   # 补充装备全部列出来；点过一次就一直这样，直到点「收起」
        self._icons = icons if icons is not None else IconStore()
        self._icons.changed.connect(self._on_icons_changed)
        self._portraits: list[tuple[QLabel, TierRow]] = []   # 英雄列表里的头像，下载好了换上

        panel = QFrame(self)
        panel.setObjectName("panel")
        self._panel = panel
        self._chip = self._make_chip()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)
        outer.addWidget(self._chip)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(2)
        self._title = QLabel()
        self._title.setObjectName("title")
        header.addWidget(self._title)
        header.addStretch(1)
        for text, tip, slot in (
            ("–", tr("最小化：缩成一个小按钮，点一下就展开"), self.collapse),
            ("×", tr("关掉小窗（下次选人、下局游戏还会出现；托盘菜单“显示小窗”可以马上找回）"),
             self.hide_requested.emit),
        ):
            button = QPushButton(text)
            button.setObjectName("headerButton")
            button.setFixedSize(22, 22)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            header.addWidget(button)
        layout.addLayout(header)

        self._status = QLabel()
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._rows_host = QWidget()
        self._rows = QVBoxLayout(self._rows_host)
        self._rows.setContentsMargins(0, 2, 0, 0)
        self._rows.setSpacing(4)
        layout.addWidget(self._rows_host)

        self._line = QFrame()
        self._line.setObjectName("line")
        self._line.setFixedHeight(1)
        layout.addWidget(self._line)

        self._heading = QLabel()
        self._heading.setObjectName("title")
        layout.addWidget(self._heading)

        self._detail = QLabel()
        self._detail.setObjectName("detail")
        self._detail.setWordWrap(True)
        self._detail.setTextFormat(Qt.TextFormat.RichText)
        # 里面的链接（例如“更多出装”）点了在这个窗口里处理，不打开浏览器
        self._detail.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self._detail.setOpenExternalLinks(False)
        self._detail.linkActivated.connect(self._on_detail_link)
        layout.addWidget(self._detail)

        self._footer = QLabel()
        self._footer.setObjectName("footer")
        layout.addWidget(self._footer)

        self.setFixedWidth(window_width())
        self._shown: Snapshot | None = None
        # 对局中玩家选的出装：(英雄 id, 选择)。下次选人时清掉，换了英雄也不再用
        self._build_choice: tuple[int, BuildChoice] = (0, BuildChoice())
        self.show_snapshot(Snapshot(False, "", tr("正在启动…")))

    def _make_chip(self) -> QFrame:
        """最小化后剩下的小按钮：图标加“展开”两个字。点一下展开，按住可以拖动。"""
        chip = QFrame(self)
        chip.setObjectName("chip")
        chip.setAttribute(Qt.WidgetAttribute.WA_Hover)   # 鼠标移上去变亮
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setToolTip(tr("点一下展开小窗（按住可以拖动）"))
        row = QHBoxLayout(chip)
        row.setContentsMargins(7, 4, 9, 4)
        row.setSpacing(5)
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(16, 16))
        icon.setFixedSize(16, 16)
        text = QLabel(tr(CHIP_TEXT))
        text.setObjectName("chipText")
        row.addWidget(icon)
        row.addWidget(text)
        chip.hide()
        return chip

    # ---- 显示 -----------------------------------------------------------

    @property
    def mode(self) -> str:
        """现在显示的是什么：champ_select（英雄强度）、in_game（出装和加点）或空。"""
        snap = self._shown
        if snap is None:
            return ""
        if snap.in_champ_select:
            return "champ_select"
        if snap.phase in IN_GAME_PHASES and snap.guide is not None:
            return "in_game"
        return ""

    def show_snapshot(self, snap: Snapshot) -> None:
        if snap == self._shown:
            return
        self._shown = snap
        self._icons.prefetch(guide_icons(snap.guide))
        self._render()

    def _render(self) -> None:
        snap = self._shown
        if self.mode == "in_game":
            self._show_in_game(snap.guide)
            version = snap.guide.data_version
        else:
            self._show_champ_select(snap)
            version = snap.data_version
        footer = tr("数据：ARAMKit {version}", version=version).strip() if version or snap.guide is not None else ""
        self._footer.setText(footer)
        self._footer.setVisible(bool(footer))
        self._fit()

    def _set_rows(self, rows: tuple[TierRow, ...]) -> None:
        while self._rows.count():
            widget = self._rows.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._portraits = []
        for row in rows:
            box, face = _row_widget(row, self._portrait(row))
            self._rows.addWidget(box)
            self._portraits.append((face, row))
        self._rows_host.setVisible(bool(rows))

    def _portrait(self, row: TierRow) -> QPixmap:
        return self._icons.pixmap(row.icon, PORTRAIT, radius=4) or placeholder(row.name, PORTRAIT)

    def _icon_html(self, url: str) -> str:
        return self._icons.img_html(url, ITEM_ICON)

    def _on_icons_changed(self) -> None:
        """又下载好了一批图标：换上头像，出装文字重画一遍（选的出装、展开的列表都不变）。"""
        for face, row in self._portraits:
            face.setPixmap(self._portrait(row))
        snap = self._shown
        if snap is None:
            return
        if self.mode == "in_game":
            self._show_in_game(snap.guide)
        else:
            self._set_champ_select_detail(snap)
        self._refit()

    def _set_detail(self, heading: str, rows: list[tuple[str, str]]) -> None:
        self._heading.setText(heading)
        self._heading.setVisible(bool(heading and rows))
        label_width = 0
        if any(not label for label, _ in rows):   # 有占满两列的行（展开的出装列表）：左边一列按最长的小标题定宽
            self._detail.ensurePolished()
            metrics = self._detail.fontMetrics()
            label_width = max(metrics.horizontalAdvance(label) for label, _ in rows if label) + 8
        self._detail.setText(table_html(rows, label_width))
        self._detail.setVisible(bool(rows))
        self._line.setVisible(bool(rows) and self._rows_host.isVisibleTo(self))

    def _show_in_game(self, guide: ChampionGuide) -> None:
        self._title.setText(tr("海克斯大乱斗 · {name}", name=guide.name))
        tier = tr("{tier} 级 · ", tier=guide.tier) if guide.tier else ""
        self._status.setText(tr("{tier}胜率 {rate}", tier=tier, rate=_pct(guide.win_rate)))
        self._set_rows(())
        self._set_detail("", in_game_rows(guide, self.build_choice, later_expanded=self._later_expanded,
                                          icon=self._icon_html))

    @property
    def build_choice(self) -> BuildChoice:
        """现在这个英雄的出装选择（换了英雄就是默认的）。"""
        guide = self._shown.guide if self._shown is not None else None
        champion, choice = self._build_choice
        return choice if guide is not None and guide.champion_id == champion else BuildChoice()

    def _on_detail_link(self, href: str) -> None:
        """点了小窗里的链接：展开 / 收起出装列表、切换流派、选一套出装；补充装备的展开全部 / 收起。"""
        guide = self._shown.guide if self._shown is not None else None
        if self.mode != "in_game" or guide is None or guide.build is None:
            return
        if self._dragged:   # 按住链接拖动了小窗，松手时不算点
            return
        if href in (LATER_MORE, LATER_LESS):
            self._later_expanded = href == LATER_MORE
            self._show_in_game(guide)
            self._refit()
            return
        if not href.startswith(BUILD_LINK):
            return
        build, choice = guide.build, self.build_choice
        current = chosen_core(build, choice)
        action = href[len(BUILD_LINK):]
        if action == "open":
            choice = BuildChoice(choice.key, current.archetype if current else "")
        elif action == "close":
            choice = BuildChoice(choice.key)
        elif action.startswith("type:"):
            choice = BuildChoice(choice.key, action[len("type:"):])
        elif action.startswith("pick:") and action[len("pick:"):].isdigit():
            index = int(action[len("pick:"):])
            if index < len(build.cores):
                choice = BuildChoice(build.cores[index].key)   # 选好了就收起列表
        self._build_choice = (guide.champion_id, choice)
        self._show_in_game(guide)
        self._refit()

    def _refit(self) -> None:
        """内容变了（例如展开了出装列表）：重新定高度，变高后不能超出屏幕下边。"""
        self._fit()
        if self.isVisible():
            self.move(self._on_screen(self.pos()))

    def _show_champ_select(self, snap: Snapshot) -> None:
        if snap.in_champ_select:   # 新的一局：上一局选的出装不再用
            self._build_choice = (0, BuildChoice())
        self._title.setText(tr("海克斯大乱斗 · 英雄强度"))
        self._status.setText(snap.status)
        self._set_rows(snap.rows)
        self._set_champ_select_detail(snap)

    def _set_champ_select_detail(self, snap: Snapshot) -> None:
        guide = snap.guide
        self._set_detail(guide.name if guide else "", champ_select_rows(guide, self._icon_html) if guide else [])

    # ---- 最小化 ---------------------------------------------------------

    @property
    def collapsed(self) -> bool:
        """是不是缩成了小按钮。"""
        return self._collapsed

    def collapse(self) -> None:
        self.set_collapsed(True)

    def expand(self) -> None:
        self.set_collapsed(False)

    def set_collapsed(self, collapsed: bool) -> None:
        """缩成小按钮或展开。右上角保持不动，小按钮就在原来 – 和 × 那个位置附近。"""
        if collapsed == self._collapsed:
            return
        right, top = self.x() + self.width(), self.y()
        self._collapsed = collapsed
        self._panel.setVisible(not collapsed)
        self._chip.setVisible(collapsed)
        self.setFixedWidth(self._chip.sizeHint().width() if collapsed else window_width())
        self._fit()
        self.move(self._on_screen(QPoint(right - self.width(), top)))

    def _on_screen(self, pos: QPoint) -> QPoint:
        """小按钮被拖到屏幕边上时，展开的小窗不能跑到屏幕外面去。"""
        screen = QGuiApplication.screenAt(pos + QPoint(self.width() - 1, 0)) or QGuiApplication.primaryScreen()
        if screen is None:
            return pos
        area = screen.availableGeometry()
        x = max(area.left(), min(pos.x(), area.right() + 1 - self.width()))
        y = max(area.top(), min(pos.y(), area.bottom() + 1 - self.height()))
        return QPoint(x, y)

    def _fit(self) -> None:
        """按内容定高度。会换行的文字要按窗口的实际宽度来算，adjustSize 算不准。"""
        if self._collapsed:
            self.resize(self._chip.sizeHint())
            return
        # 各层布局会缓存算过的高度，窗口没显示时 Qt 不会自动让它们作废，这里手动作废
        self._rows_host.updateGeometry()
        self._panel.updateGeometry()
        layout = self.layout()
        layout.activate()
        if layout.hasHeightForWidth():
            height = layout.totalHeightForWidth(window_width())
        else:
            height = layout.totalSizeHint().height()
        self.resize(window_width(), height)

    def move_to_default_position(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self._fit()
        self.move(area.right() - self.width() - 24, area.top() + 120)

    # ---- 拖动（只认左键，右键什么都不做） ----------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_at = event.globalPosition().toPoint()
            self._drag_from = self._press_at - self.frameGeometry().topLeft()
            self._dragged = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None and event.buttons() & Qt.MouseButton.LeftButton:
            pos = event.globalPosition().toPoint()
            # 手抖动一两个像素不算拖动，免得点小按钮展开时变成了拖动
            if self._dragged or (pos - self._press_at).manhattanLength() >= QApplication.startDragDistance():
                self._dragged = True
                self.move(pos - self._drag_from)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        clicked = event.button() == Qt.MouseButton.LeftButton and self._drag_from is not None and not self._dragged
        self._drag_from = None
        if clicked and self._collapsed:
            self.expand()
        super().mouseReleaseEvent(event)
