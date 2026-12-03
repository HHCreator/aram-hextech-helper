# 海克斯大乱斗助手

给《英雄联盟》海克斯大乱斗（ARAM: Mayhem）用的 Windows 小工具：

- **选人阶段**：显示可选英雄在海克斯大乱斗里的强度 tier；
- **海克斯选择界面**：认出当前英雄和屏幕上的几张海克斯，显示这个英雄拿每张卡的评级和胜率。

数据来自 [ARAMKit](https://aramkit.cn/zh-CN)。本项目不是 Riot Games、腾讯或 ARAMKit 的官方产品。

## 安全原则

只读、不改文件、不碰游戏内存、不需要管理员权限。详见 [docs/SAFETY.md](docs/SAFETY.md)。

## 下载使用

1. 到 [Releases](https://github.com/HHCreator/aram-hextech-helper/releases) 下载最新的 `AramHexHelper-版本号-win64.zip`
   （还没发正式版时，可以在 [Actions](https://github.com/HHCreator/aram-hextech-helper/actions/workflows/build.yml) 里点开最新一次成功的构建，下载 `AramHexHelper-win64`，需要登录 GitHub）。
2. 解压到任意文件夹，双击里面的 `AramHexHelper.exe`。不需要安装 Python，也不需要管理员权限。
3. 第一次打开时 Windows 可能提示“Windows 已保护你的电脑”：这是因为程序没有付费签名。点“更多信息”→“仍要运行”即可。
4. 游戏设置里把显示模式改成 **无边框**（全屏窗口化），海克斯评级才能盖在游戏上面。

打开后：

- **主窗口**在任务栏里，显示客户端连接、游戏语言、当前英雄、海克斯识别等状态。最小化或点关闭会收进右下角托盘，程序继续在后台运行；单击托盘图标重新打开，右键托盘图标可以退出。再次双击 exe 也只会把已经在运行的那个叫出来。
- **选人时**自动弹出英雄强度小窗，列出你的英雄、替补席和队友的英雄，按胜率排序；离开选人自动收起。小窗可以拖动，点 × 只收起这一次。
- **对局中**出现海克斯选择界面时，每张卡的标题上方会显示：评级、你这个英雄拿这张卡的胜率、和你这个英雄平均胜率的差距（绿色高于平均，红色低于平均）。★ 是几张里胜率最高的。该英雄没有这张卡的数据时显示通用数据。
- 游戏语言支持 **简体中文、繁体中文、英文**（程序会自动读取客户端的语言）。
- **不和游戏抢性能**：程序以“低于正常”优先级和 Windows 效率模式运行（任务管理器里有绿叶图标）。对局中平时每秒识别一次画面；海克斯选择界面打开后，每 0.25 秒只对比一下卡片标题，刷新了才重新识别，所以刷新后一般不到一秒就会显示新卡的数据。

![主窗口预览](docs/images/main-window-preview.png)

![选人小窗预览](docs/images/champ-select-preview.png)

![海克斯评级预览](docs/images/augment-overlay-preview.png)

识别不出来时，主窗口的“海克斯识别”和“识别到的文字”两行会说明原因（比如游戏不在前台、截到黑屏、语言不支持）。点“复制诊断信息”可以把状态和运行记录复制出来发给开发者。

数据只放在内存里，不往硬盘写文件；每次启动从 ARAMKit 重新下载，需要联网。

## 进度

| 步骤 | 内容 | 状态 |
|---|---|---|
| 1 | 数据层：读取 ARAMKit 的英雄 tier、英雄×海克斯数据，海克斯名称模糊匹配 | 完成 |
| 2 | 选人界面：通过 LCU 只读接口拿可选英雄，置顶小窗显示 tier | 完成 |
| 3 | 局内：Live Client API 拿当前英雄，截屏 OCR 识别海克斯，叠加显示评级 | 完成 |
| 4 | 打包成 exe：主窗口 + 托盘，按阶段自动弹小窗；支持英文和繁体游戏 | 进行中 |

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

GitHub Actions 会在每次推送时自动打包并在 Windows 上跑自检（[build.yml](.github/workflows/build.yml)）；
推送 `v` 开头的标签（例如 `v0.2.0`）时自动发布到 Releases。

## 参考

见 [docs/REFERENCES.md](docs/REFERENCES.md)。
