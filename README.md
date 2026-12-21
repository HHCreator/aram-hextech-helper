# 海克斯大乱斗助手

[English](#english) · 中文

给《英雄联盟》海克斯大乱斗（ARAM: Mayhem）用的 Windows 小工具：

- **选人阶段**：显示可选英雄在海克斯大乱斗里的强度 tier 和大乱斗平衡调整；你自己的英雄还会显示技能改动、推荐的召唤师技能和技能加点；
- **对局中**：小窗换成你这个英雄推荐的技能加点和出装；
- **海克斯选择界面**：认出屏幕上的几张海克斯，显示这个英雄拿每张卡的评级、胜率、选取率和收益率，全阶段数据和这一次选择（开局、7 级、11 级、15 级各一次）的数据各一行，方便对比；下面再列出每张卡和装备、海克斯的联动：和你身上的装备、这局已选的海克斯配不配，以及还可以去配哪些装备和海克斯；
- **云顶之弈助手（原型）**：同一个压缩包里的 `TftHelper.exe`，帮新手上手云顶之弈的置顶小窗（阵容榜、出装、每个等级的阵容和站位、海克斯强度），数据来自 [MetaTFT](https://www.metatft.com/comps)，暂时只有中文界面，见 [docs/TFT-HELPER.md](docs/TFT-HELPER.md)。

数据来自 [ARAMKit](https://aramkit.cn/zh-CN)（英文站 [aramkit.com](https://aramkit.com/en-US) 是同一份数据）。本项目不是 Riot Games、腾讯或 ARAMKit 的官方产品。

**下载页：<https://hhcreator.github.io/aram-hextech-helper/>**（下载最新版本、看安装说明、[反馈 Bug](https://hhcreator.github.io/aram-hextech-helper/#feedback)）

## 安全原则

只读、不改文件、不碰游戏内存、不需要管理员权限。详见 [docs/SAFETY.md](docs/SAFETY.md)。

## 下载使用

1. 到 [下载页](https://hhcreator.github.io/aram-hextech-helper/) 或 [Releases](https://github.com/HHCreator/aram-hextech-helper/releases/latest) 下载最新的 `AramHexHelper-版本号-win64.zip`
   （想试还没发布的最新改动，可以在 [Actions](https://github.com/HHCreator/aram-hextech-helper/actions/workflows/build.yml) 里点开最新一次成功的构建，下载 `AramHexHelper-win64`，需要登录 GitHub）。
2. 解压到任意文件夹，双击里面的 `AramHexHelper.exe`。不需要安装 Python，也不需要管理员权限。同一个文件夹里还有云顶之弈助手 `TftHelper.exe`、`使用说明.txt`、`创建快捷方式.bat` 和 `卸载.bat`。
   想以后不用再打开这个文件夹：第一次打开时主窗口顶上会提示“创建桌面快捷方式”，点一下就行；也可以双击 `创建快捷方式.bat`，在桌面和开始菜单各放一个“海克斯大乱斗助手”。
   （不要把 exe 本身拖到桌面：它离开旁边的 `_internal` 文件夹就打不开了。）
3. 第一次打开时 Windows 可能提示“Windows 已保护你的电脑”：这是 Windows 对没有数字签名、或者下载的人还不多的新程序的提示，不是病毒。点“更多信息”→“仍要运行”即可。签名的情况见下面的[代码签名政策](#代码签名政策code-signing-policy)。
4. 游戏设置里把显示模式改成 **无边框**（全屏窗口化），海克斯评级才能盖在游戏上面。

打开后：

- **主窗口**在任务栏里，显示客户端连接、游戏语言、当前英雄、海克斯识别等状态。最小化或点关闭会收进右下角托盘，程序继续在后台运行；单击托盘图标重新打开，右键托盘图标可以退出。再次双击 exe 也只会把已经在运行的那个叫出来。
- **选人时**自动弹出英雄强度小窗，列出你的英雄、替补席和队友的英雄（带头像），按胜率排序。每个英雄下面一行小字是它的大乱斗平衡调整（输出、承伤、急速等，绿色是加强，红色是削弱）。下面是你自己英雄的技能改动、最常用的召唤师技能和技能加点，后面是它们的胜率、选取率和比这个英雄平均胜率高多少。
- **对局中**小窗换成你这个英雄的出装和加点：技能加点顺序、出门装、ARAMKit 排第一的核心三件（标明是暴击、坦克等哪一路）、鞋子和补充装备，每件装备前面有小图标（召唤师技能也有）。补充装备默认列 ARAMKit 排名前 6 件，每件带胜率、选取率、收益率（和网页一样，是和这套核心出装的胜率比）；点 **展开全部 N 件** 列出 ARAMKit 给的全部（每套最多 20 件），点 **收起** 恢复。展开后下一局也保持展开。
- 想换一套出装时，点核心出装下面的 **更多出装（共 N 套）**：按流派（暴击、战士、AP……）列出 ARAMKit 的每一套核心三件和它们的胜率、选取率（这一流派里出这一套的比例）、收益率，最上面一行点流派名切换。点一套就换成它，出门装、鞋子和补充装备也跟着换成这一套的。选的出装这一局一直有效，下一局恢复成排第一的那套。
- **检查更新**：主窗口标题旁边的 **检查更新**（托盘菜单里也有“检查更新…”）。有新版本时显示发布说明，点 **立即更新** 就自动下载、核对、替换，几秒后新版本自己打开，快捷方式不用重建。只在你点的时候联网，见下面的[更新](#更新)。
- **快捷方式**：主窗口的“快捷方式”一栏（或托盘菜单“快捷方式”）可以勾选在桌面、开始菜单放一个“海克斯大乱斗助手”，取消勾选就删掉。只有你点了才会建，卸载时一起删掉。放进开始菜单后按 Win 键搜“海克斯”就能打开；想固定到任务栏，打开后右键任务栏上的图标选“固定到任务栏”。换了新版本的文件夹后，在新版本里再勾一次，快捷方式就会改成打开新版本。
- 小窗可以拖动，点它不会抢走游戏或客户端的焦点。右键点它什么都不会弹出来（游戏里右键走路误点到也没关系），最小化和关掉都用右上角的 **–** 和 **×**；打开主窗口、退出在托盘菜单里。
- 小窗挡视线时点右上角的 **–** 最小化：缩成一个写着“展开”的小按钮，留在原来的位置；游戏中点一下它就展开回来（按住可以拖到别处）。每次选人、每局开始时会自动展开一次，方便先看一眼出装。
- 点 × 是这一次（这次选人或这一局）不再显示；想马上找回来，在托盘菜单点“显示小窗”。两种小窗都可以在主窗口或托盘菜单里彻底关掉。
- **对局中**出现海克斯选择界面时，每张卡的标题上方会显示两行：上面是全阶段数据，下面是这一次选择的数据（开局是第 1 次，之后 7、11、15 级各一次，主窗口里会显示这是第几次）。每行有评级和三列数字（标签最上面一行小字是列名）：
  - **胜率**：你这个英雄拿这张卡的胜率。
  - **选取率**：全阶段那行是你这个英雄的对局里有多少局拿了这张卡（一局能拿 4 张，所以各张加起来不止 100%）；阶段那行是这一次选择里选它的比例。和 ARAMKit 网站上的一样。
  - **收益率**：这张卡的胜率比你这个英雄的平均胜率高多少（绿色高于平均，红色低于平均），和 ARAMKit 网站上的“收益率”一样；阶段那行也是和英雄的整体平均胜率比。

  ★ 是几张里全阶段胜率最高的。该英雄没有这张卡的数据时显示全英雄的通用数据（灰色），收益率那一列写“通用数据”；某张卡这个英雄拿的局数太少（不到 200 局）时数字变灰，收益率那一列写“样本少”。“音乐大师”场地一次给四张卡，也一样识别；某张卡实在认不出时，它上方会显示灰色的“这张没认出来”，而不是悄悄少一张。
- 评级下面是**联动**（没有就不显示，也可以在主窗口或托盘菜单里关掉）：
  - **已有**：和你身上的装备、这局已经选了的海克斯的联动。绿色是配合得好，红色是互相拖后腿（比如 AD 英雄拿了辅助海克斯）。
  - **装备**：还没出、出了会配合得好的装备。只推荐你这个英雄常出的，已经有鞋了不推荐鞋。
  - **海克斯**：之后几次选择可以去配的海克斯（之后还能刷到的才算，最后一次选择不显示）。
  - 数字是**联动值**：两样一起时的胜率，比各自单独时多出来多少。ARAMKit 网站上的“胜率提升”里混着海克斯本身的强弱（本身强的海克斯和什么装备都“提升”），这里减掉了，只看配不配。一起出现不到 1000 局的不算；英雄自己的海克斯组合数据够多时用英雄的。
  - 身上的装备从游戏的只读接口取。游戏不告诉别人你选了哪张海克斯，所以程序按**选择界面关掉前鼠标停在哪张卡上**来推测（主窗口“这局已选”一行能看到推测结果）；程序在对局中途才打开时，前面几次选了什么不知道。
- 游戏语言支持 **简体中文、繁体中文、英文**（程序会自动读取客户端的语言）。
- **界面语言**：主窗口右上角可以选“中文”或“English”（托盘菜单“语言 / Language”也行），换了会自动重启助手。第一次打开时按 Windows 的显示语言：中文 Windows 用中文，其他用英文。英文界面里英雄、海克斯、装备的名称和大乱斗调整说明都用 ARAMKit 英文站的英文；快捷方式叫“ARAM Mayhem Helper”。程序文件夹里的 `卸载.bat`、`创建快捷方式.bat`、`使用说明.txt` 还是中文名字（使用说明里有英文）。选的语言记在注册表 `HKCU\Software\AramHexHelper` 的 `Language`，只在你换语言时写，卸载时删掉。
- **不和游戏抢性能**：程序以“低于正常”优先级和 Windows 效率模式运行（任务管理器里有绿叶图标）。对局中只有可能出现海克斯选择界面时（开局、刚升到 7/11/15 级还没选）才每秒识别一次画面，其余时间每 5 秒看一次；海克斯选择界面打开后，每 0.25 秒只对比一下卡片标题，刷新了才重新识别，所以刷新后一般不到一秒就会显示新卡的数据。主窗口里关掉“海克斯评级”就完全不截图、不识别，关掉“联动”就不下载联动数据。
- **长时间开着也不越占越多**：离开对局就放掉文字识别模型（下一局载入时再加载），下载的数据每类只留最近用过的几份，ARAMKit 出新数据后旧的从内存里清掉；运行记录只留最近 500 行，不写日志文件、不留临时文件。

![主窗口预览](docs/images/main-window-preview.png)

![选人小窗预览](docs/images/champ-select-preview.png) ![局内小窗预览](docs/images/in-game-preview.png)

![更多出装预览](docs/images/more-builds-preview.png)

![海克斯评级预览](docs/images/augment-overlay-preview.png)

识别不出来时，主窗口的“海克斯识别”和“识别到的文字”两行会说明原因（比如游戏不在前台、截到黑屏、语言不支持）。点“导出诊断文件”会弹出“另存为”窗口让你选保存位置（默认桌面），保存后自动打开所在文件夹，直接把它发给开发者就行：有海克斯截图时是 zip（诊断信息.txt + 最近一次识别的截图），没有截图就是一个 txt。这个文件只在你点按钮并选好位置后才会生成。旁边的“复制”按钮只复制文字版。

数据只放在内存里，不往硬盘写文件（例外只有你点了才会发生的几件事：“创建快捷方式”建的快捷方式，“检查更新”→“立即更新”下载的新版本程序文件，以及换界面语言时在注册表里记下的语言）；每次启动从 ARAMKit 重新下载，需要联网。英雄头像和装备图标也从同一个数据地址下载，同样只放在内存里（没下载完时先显示名字的第一个字）。云顶之弈助手例外：它会在 `%LOCALAPPDATA%\tft-helper` 存选的段位和英雄头像、装备图标的缓存，见 [docs/TFT-HELPER.md](docs/TFT-HELPER.md#数据)。ARAMKit 有两个数据地址：中文站用的 data.aramkit.cn 和英文站用的 data.aramkit.com，内容完全一样。程序一启动两个一起试，用先连上的那个；正在用的出错就马上换另一个。所以 aramkit.cn 和 aramkit.com 能打开其中一个就能用。两个都连不上时程序照常运行，主窗口“数据”一行会写明每个地址错在哪，每 30 秒自动重试，网络好了不用重启。主窗口“数据”一行也会显示正在用哪个地址，诊断文件里有每个地址的成败记录。

## 代码签名政策（Code signing policy）

Windows 版的 `AramHexHelper.exe`（和一起打包的 `TftHelper.exe`）正在申请 [SignPath Foundation](https://signpath.org/) 给开源项目的免费代码签名，通过后发布的版本会签名：
Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

只签 GitHub Actions 从这个仓库源码打包出来的 exe，每次签名都由维护者手动批准。签什么、谁负责、隐私政策（程序只从 ARAMKit、MetaTFT 下载公开数据，不上传任何个人信息）见 [代码签名政策 / Code signing policy](docs/CODE_SIGNING_POLICY.md)。

## 更新

点主窗口标题旁边的 **检查更新**（或者托盘菜单“检查更新…”）。程序只在你点的时候问一下 GitHub 上最新发布的版本，从不自己联网检查：

- 已经是最新版本：告诉你一声；
- 有新版本：显示新版本的发布说明，可以点 **立即更新**，也可以点 **打开下载页** 自己下载。

点 **立即更新** 后：

1. 把新版本的 zip 下载到程序文件夹里的 `_update` 文件夹，核对 SHA256：GitHub 在发布时给每个文件算的校验值，以及发布时附带的 `.sha256` 文件，对不上就删掉、不安装；
2. 解压，先让新版本在后台跑一遍自检（和 `AramHexHelper.exe --self-test` 一样），确认它在你的电脑上能正常打开；以后 exe 有了数字签名，还会检查新版本也是同一个发布者签的名；
3. 都通过后助手关掉，把旧文件换成新文件（同一个文件夹里改名，一两秒），新版本自动打开，主窗口版本号旁边写着“已从 v… 更新”；
4. 换文件时出了任何问题，都会恢复成原来的版本并弹窗说明原因。

不需要管理员权限；快捷方式、固定到任务栏的图标都还能用；程序文件夹里你自己放的文件不会动。程序放在 `Program Files` 这类需要管理员权限的位置时不能自动更新，会提示你把文件夹挪到别处或者手动下载。
下载慢或者连不上 GitHub 时，可以点 **打开下载页**，用浏览器下载 zip，解压到新的文件夹（或者先运行旧版本的 `卸载.bat`）。
按住 Shift 点“检查更新”，就算已经是最新版本，也可以重新下载安装一遍（程序文件坏了时修复用）。

![检查更新预览](docs/images/update-preview.png)

## 卸载

双击程序文件夹里的 `卸载.bat`，或者在主窗口 / 托盘菜单里点“卸载…”。它会：

1. 关掉正在运行的助手（包括从这个文件夹打开的云顶之弈助手）；
2. 删除程序文件（`AramHexHelper.exe`、`TftHelper.exe`、`_internal`、`创建快捷方式.bat`、`卸载.bat`、`使用说明.txt`，还有更新没弄完时留下的 `_update`），文件夹空了再删文件夹（用 Windows“全部解压缩”多出来的那层 `AramHexHelper-版本号-win64` 空文件夹也会删）。文件夹里你自己放的文件不删；
3. 删掉指向这个程序的桌面、开始菜单快捷方式（程序里或 `创建快捷方式.bat` 建的，还有你自己建的）；
4. 清理 Windows 自动记下的、只和本程序有关的记录：托盘图标设置、通知设置、程序名称缓存、兼容性和运行次数记录，以及指向已删除程序的开机启动项（程序自己从不加开机启动，这里只是以防你手动加过）；
5. 删掉云顶之弈助手存的段位和头像、装备图标缓存（`%LOCALAPPDATA%\tft-helper` 里的 `settings.json` 和 `icons`，文件夹空了再删文件夹）。

只动当前用户自己的东西，不需要管理员权限；不碰英雄联盟的任何文件，也不删你导出的诊断文件。下载的 zip 压缩包可以自己删掉；固定到任务栏的图标右键“取消固定”。

## 反馈问题

在[下载页的“反馈 Bug”](https://hhcreator.github.io/aram-hextech-helper/#feedback)写几句话，点“去 GitHub 提交”，会打开一个填好的 GitHub Issue；把主窗口“导出诊断文件”保存的文件拖进“诊断文件和截图”一栏，再点 Create 提交就行（需要 GitHub 账号，反馈是公开的）。也可以直接在 [Issues](https://github.com/HHCreator/aram-hextech-helper/issues/new/choose) 里选“反馈 Bug”或“功能建议”。

## English

ARAM Mayhem Helper is a small Windows tool for League of Legends ARAM: Mayhem, using data from [ARAMKit](https://aramkit.com/en-US). It is not an official product of Riot Games, Tencent or ARAMKit.

- **Champ select**: tiers and ARAM balance changes of the champions you can pick (with portraits); for your own champion, ability changes, the best summoner spells and skill order.
- **In game**: a small window with your champion's skill order and build (starter items, core items, boots, later items with win / pick / lift, each with its icon), and more builds to choose from.
- **Augment pick screen**: reads the cards on screen and shows, above each card, the rating, win rate, pick rate and lift for your champion (all stages and this pick), plus synergies with your items and augments.
- **TFT Helper (prototype)**: `TftHelper.exe` in the same zip, an always-on-top Teamfight Tactics overlay with team comps, builds, item priority, per-level boards and augment tiers from [MetaTFT](https://www.metatft.com/comps). Chinese interface only for now. Unlike the ARAM helper, it keeps your rank filter and a cache of champion and item pictures in `%LOCALAPPDATA%\tft-helper` (removed on uninstall).

Download the latest `AramHexHelper-<version>-win64.zip` from the [website](https://hhcreator.github.io/aram-hextech-helper/?lang=en) or [Releases](https://github.com/HHCreator/aram-hextech-helper/releases/latest), unzip it anywhere and double-click `AramHexHelper.exe`. No installation and no administrator rights needed. If Windows says "Windows protected your PC", click "More info" and then "Run anyway". Set the game's window mode to **Borderless** so the ratings can show on top of the game.

- **Language**: pick "中文" or "English" in the top-right corner of the main window (or the tray menu "语言 / Language"); the helper restarts in that language. The first time, it follows the Windows display language. Champion, augment and item names come from ARAMKit's English data. The files next to the exe keep their Chinese names: `创建快捷方式.bat` creates desktop / Start menu shortcuts, `卸载.bat` uninstalls, and `使用说明.txt` is the read me (with an English part).
- **Updates**: "Check for updates" next to the main window title; "Update now" downloads, verifies (SHA256) and test-runs the new version before swapping it in, and restores the old one if anything fails. GitHub is only contacted when you click.
- **Bugs**: use "Report a bug" on the [website](https://hhcreator.github.io/aram-hextech-helper/?lang=en#feedback); it opens a pre-filled GitHub issue, where you drop the file from "Export diagnostics" (needs a GitHub account; issues are public).
- **Safety**: read-only. It only uses the client's local interfaces and screenshots of the game (kept in memory), never changes game files, never touches game memory and needs no administrator rights. It writes nothing to disk unless you ask (shortcuts, an update, and one registry value with your language choice, `HKCU\Software\AramHexHelper`, removed on uninstall). Details (in Chinese): [docs/SAFETY.md](docs/SAFETY.md).

![Main window (English)](docs/images/main-window-preview-en.png)

![Small windows (English)](docs/images/small-windows-preview-en.png)

![Augment ratings (English)](docs/images/augment-overlay-preview-en.png)

## 进度

| 步骤 | 内容 | 状态 |
|---|---|---|
| 1 | 数据层：读取 ARAMKit 的英雄 tier、英雄×海克斯数据，海克斯名称模糊匹配 | 完成 |
| 2 | 选人界面：通过 LCU 只读接口拿可选英雄，置顶小窗显示 tier | 完成 |
| 3 | 局内：Live Client API 拿当前英雄，截屏 OCR 识别海克斯，叠加显示评级 | 完成 |
| 4 | 打包成 exe：主窗口 + 托盘，按阶段自动弹小窗；支持英文和繁体游戏；卸载脚本；发布到 Releases | 完成 |
| 5 | 选人小窗加平衡调整、召唤师技能、加点；局内小窗显示出装和加点；海克斯分阶段数据 | 完成 |
| 6 | 海克斯选择界面显示装备、海克斯联动（已有的 / 可以去配的） | 完成 |
| 7 | 在线更新；中文 / English 界面 | 完成 |
| 8 | 云顶之弈助手原型：阵容 / 装备 / 海克斯 / 目标阵容小窗，MetaTFT 数据；英雄头像、段位切换、各等级阵容和站位、每级搜牌次数、复制阵容代码、标出要解锁的英雄、装备优先级和优先给谁带装备、装备图标（[docs/TFT-HELPER.md](docs/TFT-HELPER.md)） | 原型，v0.5.1 起打包成 `TftHelper.exe` |
| 9 | 选人小窗加英雄头像；局内出装加装备和召唤师技能小图标 | 完成 |

## 开发

需要 Python 3.11+。

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
python -m pytest
```

从源码运行（和双击 exe 一样）：

```powershell
py -m aram_helper
```

连不上客户端时，先用这条命令看看问题在哪：

```powershell
py -m aram_helper lcu
```

如果客户端装在不常见的位置，可以设置环境变量 `ARAM_HELPER_LOCKFILE` 指向客户端目录里的 `lockfile`。

文字识别默认用 RapidOCR；想改用 Windows 自带的 OCR，先 `py -m pip install -e ".[winrt]"`，再设置环境变量 `ARAM_HELPER_OCR=winrt`。

命令行查数据：

```powershell
py -m aram_helper data                    # 分别试一下两个 ARAMKit 数据地址能不能用
py -m aram_helper tiers --top 20          # 英雄 tier 排行（--high 用高分段）
py -m aram_helper champ 亚索 --stage 1    # 亚索第一轮海克斯排行
py -m aram_helper rate 亚索 弹跳蜜蜂 风语者的祝福 泰坦的坚夬   # 模拟三选一（允许错字）
py -m aram_helper rate 亚索 弹跳蜜蜂 风语者的祝福 --items 毁坏仪式,狂战士胫甲 --chosen 秘术冲拳 --stage 2   # 再列出联动
```

更完整的数据查询（英雄、海克斯、装备的详情和排行，任意数据文件）用开发工具 `py tools\kit.py`，
例如 `py tools\kit.py champ 亚索`、`py tools\kit.py aug 弹跳蜜蜂 --champ 亚索`，见 [docs/ARAMKIT-KIT.md](docs/ARAMKIT-KIT.md)。

### 云顶之弈助手（原型）

同一个仓库里还有一个帮新手上手云顶之弈的小窗原型（`src/tft_helper`，和大乱斗助手互不依赖），数据来自 MetaTFT：

```powershell
py tools\tft_helper.pyw              # 打开小窗（需要 PySide6、httpx）
py tools\mtft.py comps               # 命令行查 MetaTFT 阵容 / 装备 / 海克斯数据
```

说明见 [docs/TFT-HELPER.md](docs/TFT-HELPER.md)，数据工具见 [docs/METATFT-KIT.md](docs/METATFT-KIT.md)。
打包时它是同一个 zip 里的第二个 exe `TftHelper.exe`（入口 [packaging/tft_launcher.py](packaging/tft_launcher.py)，和 `AramHexHelper.exe` 共用 `_internal`）。

### 打包

```powershell
py -m pip install -e ".[build]"
py -m PyInstaller packaging/AramHexHelper.spec --noconfirm
dist\AramHexHelper\AramHexHelper.exe --self-test   # 检查界面和文字识别模型都打包进去了
dist\AramHexHelper\TftHelper.exe --self-test       # 云顶之弈助手：图标、小窗、图片解码
```

GitHub Actions 会在每次推送时自动打包，并在 Windows 上跑自检、一遍真实的在线更新换文件（成功、文件被占用时恢复旧版本）和一遍真实的卸载（[build.yml](.github/workflows/build.yml)、[test_update.ps1](packaging/test_update.ps1)、[test_uninstall.ps1](packaging/test_uninstall.ps1)）。
Actions 打包时用 [packaging/build-constraints.txt](packaging/build-constraints.txt) 固定依赖版本，同一份源码每次打出来的 exe 用的库都一样；本地打包不受影响。

发布新版本：先把 `src/aram_helper/__init__.py` 和 `pyproject.toml` 里的版本号改好，写好 `docs/releases/v版本号.md`（发布说明），合并到 main 后推送同名标签（例如 `v0.2.0`），就会自动打包 zip 并发布到 Releases（旁边附一个 `.sha256` 校验文件，发布说明末尾也写着 SHA256；程序里的“检查更新”会核对它）。标签和程序版本号不一致时不会发布。发布完成后下载页会自动换成新版本。
设置好 SignPath 以后，推送标签时 exe 会先交给 SignPath 签名，要在 SignPath 网页上批准后才发布，见 [docs/SIGNPATH-SETUP.md](docs/SIGNPATH-SETUP.md)。

### 下载页

下载页 <https://hhcreator.github.io/aram-hextech-helper/> 的源文件在 [site/](site/)：纯 HTML / CSS / JS，不用任何外部库或字体，每段文字都有中文和英文两份（`data-lang="zh"` / `data-lang="en"`）。[tools/build_site.py](tools/build_site.py) 把它和 `docs/images` 里用到的截图、程序图标放进 `_site/`，并把最新发布的版本号、下载地址、大小、SHA256 和发布说明写进网页；网页打开后还会再问一次 GitHub，以防没来得及重新生成。本地预览：

```powershell
py tools\build_site.py --offline      # 不联网；去掉 --offline 会问 GitHub 最新版本
py -m http.server 8000 -d _site       # 打开 http://localhost:8000
```

[pages.yml](.github/workflows/pages.yml) 在 main 上网页有改动、以及推送版本标签的构建跑完（新版本发布）后自动发布到 GitHub Pages，也可以在 Actions 里手动运行。第一次用之前要在仓库 Settings → Pages 里把 Source 选成“GitHub Actions”；还没设时只生成网页、不发布，运行结果里会提示怎么设，设好后在 Actions 里重新运行 Website。
“反馈 Bug”表单拼成 GitHub 新建 Issue 的链接，字段名就是 [.github/ISSUE_TEMPLATE/bug_report.yml](.github/ISSUE_TEMPLATE/bug_report.yml) 里的 id，改一边要改另一边（[tests/test_site.py](tests/test_site.py) 会检查）。

## 参考

见 [docs/REFERENCES.md](docs/REFERENCES.md)。
