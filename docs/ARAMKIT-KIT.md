# ARAMKit 数据查询工具（kit）

给开发者和 Claude 线程查 ARAMKit 的海克斯大乱斗数据用。它把几百 KB 的原始 JSON 整理成几十行的紧凑表格
（或 JSON）：查一个英雄的概览大约 1400 个字，而这个英雄的原始详情文件有 400 KB。主程序不用它。

```
$ python tools/kit.py champ 亚索 -s aug --top 3
ARAMKit 16.23（数据日期 2026-12-07，全分段）
单位：胜率、选取率、概率都是百分比（不写 %），差值是百分点；gain=比这个英雄的平均胜率高几个百分点（ARAMKit 的收益率）；n=场次
【海克斯·全部轮次】3/128 行
# T   wr  gain   pr    n 轮次    品质 名称
1 S 70.1 +11.2  4.8 262k 1,2,3   棱   弹跳蜜蜂
2 S 65.3  +6.4 20.8 1.1M 1,2,3,4 金   鼓声暴起 低音轰鸣
3 S 64.8  +5.9 17.9 985k 1,2,3,4 棱   秘术冲拳
```

## 在哪里运行

只需要 Python 3.11+ 和 `httpx`，不用安装本项目。

**云端线程（Claude Code 云环境）**：默认环境从 2026-12-07 起允许访问 `data.aramkit.cn` 和 `data.aramkit.com`。

```bash
pip install httpx                 # 新容器里第一次运行前
python3 tools/kit.py champ 亚索
```

**Hao 的电脑**（Windows，仓库在 `G:\Apps\Aramkit_Hex_Helper`，Python 用 `py` 启动器）：

```powershell
py tools\kit.py champ 亚索
py -m aram_helper kit champ 亚索     # 装过 pip install -e . 时也可以这样
```

**连不上时**（云端被代理拒绝，返回 403）：先用 `get_environment` 看默认环境的白名单里还有没有这两个地址。
实在不行，可以通过 Remote Control 在 Hao 的电脑上、在上面的目录里跑同样的命令（需要他批准）；
或者在他电脑上的内置浏览器里打开 `https://data.aramkit.com/data/versions.json`，用页面里的 JavaScript
`fetch` 同一网站上的文件，只把算好的小结果返回，不要把整份 JSON 读进对话。

## 命令

名称可以写中文、英文、id，或者名称的一部分（`蜜蜂`、`yasuo`）；对上多个时会列出候选让你写清楚。

| 命令 | 内容 |
| --- | --- |
| `champ 亚索` | 英雄概览：tier、排名、胜率、大乱斗调整，海克斯前 10，召唤师技能，加点，排第一的流派的出装，海克斯组合 |
| `champ 亚索 -s aug --stage 2 --top 30` | 只看海克斯，第 2 轮（第 2 次选择）的数据 |
| `champ 亚索 -s aug --only 弹跳蜜蜂,大力,属性叠属性` | 只比较这几张卡（这个英雄没有数据的卡用全英雄数据，会注明） |
| `champ 亚索 -s build` | 各流派的核心三件（前 3 套）、出门装、鞋、后续装备 |
| `champ 亚索 -s items --slot 1` | 单件装备，只看第 1 件 |
| `champ 亚索 -s stats` / `-s abilities` | 场均数据和全英雄平均对比 / 技能说明、冷却、消耗（下载 1.3 MB） |
| `aug 弹跳蜜蜂` | 海克斯：品质、全英雄排名、说明、各轮数据、最适合的英雄、最搭的海克斯和装备 |
| `aug 弹跳蜜蜂 --champ 亚索` | 再加上亚索拿它的数据（全部和各轮） |
| `aug 弹跳蜜蜂 --champ 亚索 -s build` | 亚索拿它时的装备和出装（要下载 7.6 MB） |
| `item 无尽之刃` | 装备：价格、属性、合成、作为第几件的数据、最适合的英雄、最搭的海克斯 |
| `tiers [--role 法师]` | 英雄排行 |
| `augs [--stage 1] [--rarity 棱彩]` | 全英雄海克斯排行 |
| `items [--slot 1] [--role 坦克]` | 装备排行 |
| `find 蜜蜂 [--type champ/aug/item/spell]` | 按名字找，列出 id 和中英文名 |
| `fun [bestDuos]` | ARAMKit 的趣味榜单（冷门强势英雄、最佳队友、最强克制……） |
| `maps` / `rarity` | 三张地图的数据 / 每轮出棱彩、黄金、白银的概率 |
| `version` | 数据版本、日期、对局数，以及以前的版本 |
| `files` | ARAMKit 全部数据文件和各自的字段 |
| `schema champion-details/亚索` | 看一个文件的结构（字段、列表长度、示例值），不输出整份数据 |
| `raw champion-details/157 --pick augments.all.id=3048` | 取文件里的任意一部分，输出原始 JSON |

`-s` 可以选的部分：每个命令后面加 `-h` 会列出来。

### 通用参数

放在命令前后都行（`kit --json champ 亚索` 和 `kit champ 亚索 --json` 一样）。

| 参数 | 作用 |
| --- | --- |
| `--json` | 输出 JSON。胜率、选取率是 0~1 的小数；每行带 id |
| `--fields name,wr,gain` | 只要这些列（JSON 也只要这些） |
| `--sort gain` | 按这一列从大到小排；`--sort +rank` 从小到大。默认按 ARAMKit 的排名 |
| `--top 20` | 每张表最多几行（出装里是每个流派几套核心三件） |
| `--min-n 1000` | 场次少于这个数的行不要（样本太少的数据波动很大） |
| `--high` | 高分段数据（默认全分段） |
| `--lang en-US` | 名称用英文（还有 zh-TW、ja-JP、ko-KR、pt-BR） |
| `--host com` / `cn` | 只用一个数据地址（默认先用 .com，出错再换 .cn） |
| `--cache 目录` | 打开硬盘缓存，见下面 |
| `--offline` | 只读缓存目录，不联网 |

`raw` 的 `--pick` 写法：`a.b.0`（键名、列表下标）、`*`（列表或字典里的每一个）、`键=值`（只留列表里这个键等于这个值的），
例如 `builds.filtered.archetypes.*.key`、`augments.stages.2.id=3048`。`raw` 默认最多输出 6000 字，用 `--max-chars` 放宽。

### 输出怎么读

- **wr / pr**：胜率 / 选取率，百分比，不写 % 号。
- **gain**：这个选项的胜率减去这个英雄的平均胜率，单位是百分点，就是 ARAMKit 网站上的“收益率”。
  分轮（`--stage`）的数据也是和英雄的整体胜率比，和网站一致。
- **syn**（联动值）：两样一起时的胜率 − 各自单独的胜率 + 50%，和悬浮窗里“联动”的算法一样（`data/synergy.py`）。
  大于 0 说明这两样配在一起比各自加起来还好。`aug` 的装备表里另有 **lift** = 一起时胜率 − 装备自己的胜率（ARAMKit 网站上的写法）。
- **n**：场次，`262k` = 26.2 万场，`7.5M` = 750 万场。
- **T / #**：ARAMKit 的 tier 和排名；`轮次` 是这个海克斯在第几次选择里会出现。
- 退出码：0 成功；1 取数失败或 ARAMKit 没有这个文件（例如有的海克斯没有详情）；2 写法问题（名字对上多个或找不到、`-s` / `--fields` / `--pick` 写错），stderr 里会说明。

## 缓存

默认只在内存里：每次运行重新下载需要的文件（从云端或 Hao 的电脑一般 1 秒内），程序结束就没了。

一个线程里要连着查很多次时，可以打开硬盘缓存：`--cache .aramkit-cache`（或者设环境变量 `ARAMKIT_CACHE`）。
ARAMKit 的数据路径里带内容哈希，同一路径的内容不会变，所以缓存一直有效；只有 `data/versions.json` 超过一小时才重新下载。
`.aramkit-cache/` 已经写进 `.gitignore`。这个缓存只给查询工具用，主程序仍然不往硬盘写任何数据。

## ARAMKit 的数据在哪

两个数据地址内容完全一样：`https://data.aramkit.cn`（中文站）和 `https://data.aramkit.com`（英文站，通常快很多）。

- `data/versions.json`：最新版本，以及这个版本的 `dataPath`、`resourcePath`（路径里带内容哈希，换版本时会变）。
- `{resourcePath}/{语言}/resources/*.json`：名称和说明（英雄、海克斯、装备、召唤师技能、技能、职业、地图、出装流派），各语言 id 相同。
  注意简体中文的 `champions.json` 里 `title` 是英雄名（亚索）、`name` 是称号（疾风剑豪），别的语言反过来。
- `{dataPath}/stats/{all|high}/...`：统计数据（英雄 / 海克斯 / 装备 / 地图的排行和详情、趣味榜单、海克斯品质概率、全英雄场均数据）。

每个文件的字段：`python tools/kit.py files`；看任何一个文件的实际结构：`python tools/kit.py schema 文件简称`。
发现新的数据文件时，加到 `src/aram_helper/kit/catalog.py`。
