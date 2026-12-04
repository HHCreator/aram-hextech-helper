# 海克斯大乱斗助手

给《英雄联盟》海克斯大乱斗（ARAM: Mayhem）用的 Windows 小工具：

- **选人阶段**：显示可选英雄在海克斯大乱斗里的强度 tier 和大乱斗平衡调整；你自己的英雄还会显示技能改动、推荐的召唤师技能和技能加点；
- **对局中**：小窗换成你这个英雄推荐的技能加点和出装；
- **海克斯选择界面**：认出屏幕上的几张海克斯，显示这个英雄拿每张卡的评级和胜率，全阶段数据和这一次选择（开局、7 级、11 级、15 级各一次）的数据各一行，方便对比。

数据来自 [ARAMKit](https://aramkit.cn/zh-CN)（英文站 [aramkit.com](https://aramkit.com/en-US) 是同一份数据）。本项目不是 Riot Games、腾讯或 ARAMKit 的官方产品。

## 安全原则

只读、不改文件、不碰游戏内存、不需要管理员权限。详见 [docs/SAFETY.md](docs/SAFETY.md)。

## 下载使用

1. 到 [Releases](https://github.com/HHCreator/aram-hextech-helper/releases/latest) 下载最新的 `AramHexHelper-版本号-win64.zip`
   （想试还没发布的最新改动，可以在 [Actions](https://github.com/HHCreator/aram-hextech-helper/actions/workflows/build.yml) 里点开最新一次成功的构建，下载 `AramHexHelper-win64`，需要登录 GitHub）。
2. 解压到任意文件夹，双击里面的 `AramHexHelper.exe`。不需要安装 Python，也不需要管理员权限。同一个文件夹里还有 `使用说明.txt` 和 `卸载.bat`。
3. 第一次打开时 Windows 可能提示“Windows 已保护你的电脑”：这是因为程序没有付费签名。点“更多信息”→“仍要运行”即可。
4. 游戏设置里把显示模式改成 **无边框**（全屏窗口化），海克斯评级才能盖在游戏上面。

打开后：

- **主窗口**在任务栏里，显示客户端连接、游戏语言、当前英雄、海克斯识别等状态。最小化或点关闭会收进右下角托盘，程序继续在后台运行；单击托盘图标重新打开，右键托盘图标可以退出。再次双击 exe 也只会把已经在运行的那个叫出来。
- **选人时**自动弹出英雄强度小窗，列出你的英雄、替补席和队友的英雄，按胜率排序。每个英雄下面一行小字是它的大乱斗平衡调整（输出、承伤、急速等，绿色是加强，红色是削弱）。下面是你自己英雄的技能改动、最常用的召唤师技能和技能加点，后面是它们的胜率、选取率和比这个英雄平均胜率高多少。
- **对局中**小窗换成你这个英雄的出装和加点：技能加点顺序、出门装、ARAMKit 排第一的核心三件（标明是暴击、坦克等哪一路）、鞋子和之后常补的装备。
- 小窗可以拖动，点它不会抢走游戏或客户端的焦点。
- 小窗挡视线时点右上角的 **–** 最小化：缩成一个写着“展开”的小按钮，留在原来的位置；游戏中点一下它就展开回来（按住可以拖到别处）。每次选人、每局开始时会自动展开一次，方便先看一眼出装。
- 点 × 是这一次（这次选人或这一局）不再显示；想马上找回来，在托盘菜单点“显示小窗”。两种小窗都可以在主窗口或托盘菜单里彻底关掉。
- **对局中**出现海克斯选择界面时，每张卡的标题上方会显示两行：上面是全阶段数据，下面是这一次选择的数据（开局是第 1 次，之后 7、11、15 级各一次，主窗口里会显示这是第几次）。每行有评级、你这个英雄拿这张卡的胜率、和你这个英雄平均胜率的差距（绿色高于平均，红色低于平均）。★ 是几张里全阶段胜率最高的。该英雄没有这张卡的数据时显示通用数据。
- 游戏语言支持 **简体中文、繁体中文、英文**（程序会自动读取客户端的语言）。
- **不和游戏抢性能**：程序以“低于正常”优先级和 Windows 效率模式运行（任务管理器里有绿叶图标）。对局中平时每秒识别一次画面；海克斯选择界面打开后，每 0.25 秒只对比一下卡片标题，刷新了才重新识别，所以刷新后一般不到一秒就会显示新卡的数据。

![主窗口预览](docs/images/main-window-preview.png)

![选人小窗预览](docs/images/champ-select-preview.png) ![局内小窗预览](docs/images/in-game-preview.png)

![海克斯评级预览](docs/images/augment-overlay-preview.png)

识别不出来时，主窗口的“海克斯识别”和“识别到的文字”两行会说明原因（比如游戏不在前台、截到黑屏、语言不支持）。点“导出诊断文件”会弹出“另存为”窗口让你选保存位置（默认桌面），保存后自动打开所在文件夹，直接把它发给开发者就行：有海克斯截图时是 zip（诊断信息.txt + 最近一次识别的截图），没有截图就是一个 txt。这个文件只在你点按钮并选好位置后才会生成。旁边的“复制”按钮只复制文字版。

数据只放在内存里，不往硬盘写文件；每次启动从 ARAMKit 重新下载，需要联网。ARAMKit 有两个数据地址：中文站用的 data.aramkit.cn 和英文站用的 data.aramkit.com，内容完全一样。程序一启动两个一起试，用先连上的那个；正在用的出错就马上换另一个。所以 aramkit.cn 和 aramkit.com 能打开其中一个就能用。两个都连不上时程序照常运行，主窗口“数据”一行会写明每个地址错在哪，每 30 秒自动重试，网络好了不用重启。主窗口“数据”一行也会显示正在用哪个地址，诊断文件里有每个地址的成败记录。

## 卸载

双击程序文件夹里的 `卸载.bat`，或者在主窗口 / 托盘菜单里点“卸载…”。它会：

1. 关掉正在运行的助手；
2. 删除程序文件（`AramHexHelper.exe`、`_internal`、`卸载.bat`、`使用说明.txt`），文件夹空了再删文件夹（用 Windows“全部解压缩”多出来的那层 `AramHexHelper-版本号-win64` 空文件夹也会删）。文件夹里你自己放的文件不删；
3. 清理 Windows 自动记下的、只和本程序有关的记录：托盘图标设置、通知设置、程序名称缓存、兼容性和运行次数记录，以及指向已删除程序的快捷方式和开机启动项（程序自己从不加这些，这里只是以防你手动加过）。

只动当前用户自己的东西，不需要管理员权限；不碰英雄联盟的任何文件，也不删你导出的诊断文件。下载的 zip 压缩包可以自己删掉；固定到任务栏的图标右键“取消固定”。

## 进度

| 步骤 | 内容 | 状态 |
|---|---|---|
| 1 | 数据层：读取 ARAMKit 的英雄 tier、英雄×海克斯数据，海克斯名称模糊匹配 | 完成 |
| 2 | 选人界面：通过 LCU 只读接口拿可选英雄，置顶小窗显示 tier | 完成 |
| 3 | 局内：Live Client API 拿当前英雄，截屏 OCR 识别海克斯，叠加显示评级 | 完成 |
| 4 | 打包成 exe：主窗口 + 托盘，按阶段自动弹小窗；支持英文和繁体游戏；卸载脚本；发布到 Releases | 完成 |
| 5 | 选人小窗加平衡调整、召唤师技能、加点；局内小窗显示出装和加点；海克斯分阶段数据 | 完成 |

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
```

### 打包

```powershell
py -m pip install -e ".[build]"
py -m PyInstaller packaging/AramHexHelper.spec --noconfirm
dist\AramHexHelper\AramHexHelper.exe --self-test   # 检查界面和文字识别模型都打包进去了
```

GitHub Actions 会在每次推送时自动打包，并在 Windows 上跑自检和一遍真实的卸载（[build.yml](.github/workflows/build.yml)、[test_uninstall.ps1](packaging/test_uninstall.ps1)）。

发布新版本：先把 `src/aram_helper/__init__.py` 和 `pyproject.toml` 里的版本号改好，写好 `docs/releases/v版本号.md`（发布说明），合并到 main 后推送同名标签（例如 `v0.2.0`），就会自动打包 zip 并发布到 Releases。标签和程序版本号不一致时不会发布。

## 参考

见 [docs/REFERENCES.md](docs/REFERENCES.md)。
