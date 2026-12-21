# 代码签名政策 / Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

> 签名从 SignPath Foundation 审核通过之后发布的版本开始。签过名的版本，发布页上会写明“AramHexHelper.exe 和 TftHelper.exe 已数字签名”；之前的版本没有签名。
>
> Signing starts with the first release published after SignPath Foundation approves this project. Signed releases say so on their release page; earlier releases are unsigned.

## 签名的是什么

- 只签我们自己的两个程序：`AramHexHelper.exe`（海克斯大乱斗助手）和 `TftHelper.exe`（云顶之弈助手，从 v0.5.1 起和它放在同一个文件夹里）。
  它们由 GitHub Actions（[build.yml](../.github/workflows/build.yml)）在 GitHub 自己的 Windows 机器上，从这个仓库的源码打包出来。不会签在别人电脑上打包的文件。
- 程序文件夹 `_internal` 里的第三方库（Python、Qt/PySide6、onnxruntime、OpenCV 等）是原样打包进去的，我们不替它们签名。
- 每一次签名都要维护者在 SignPath 上手动批准，只在推送版本标签（例如 `v0.4.0`）发布新版本时进行。
- 两个 exe 里都写有产品名称 `ARAM Hextech Helper` 和版本号（右键 exe → 属性 → 详细信息），SignPath 会核对它们。

## 团队和分工

| 角色 | 成员 |
|---|---|
| 作者（Committers）：可以直接提交代码 | [Hao (@HHCreator)](https://github.com/HHCreator) |
| 审核（Reviewers）：审核别人提交的修改 | [Hao (@HHCreator)](https://github.com/HHCreator) |
| 批准（Approvers）：批准每一次签名 | [Hao (@HHCreator)](https://github.com/HHCreator) |

所有修改都通过 Pull Request 合并（包括借助 AI 编程助手写的修改），由维护者审核后合并。维护者的 GitHub 和 SignPath 账号都开启了两步验证（MFA）。

## 隐私政策

这个程序不会把任何信息发送到其他联网的系统，下面列出的除外：

- **ARAMKit 公开数据**：启动后从 `data.aramkit.cn` 或 `data.aramkit.com` 下载公开的大乱斗统计数据（普通 HTTPS GET，只读 JSON 文件；英雄、海克斯、装备名称按界面语言下载中文或英文的），以及小窗里要显示的英雄头像、装备和召唤师技能图标（同样两个地址上的公开图片）。不上传你的游戏账号、召唤师名、截图或任何个人信息；和打开网页一样，对方服务器能看到你的 IP 地址等普通网络请求信息。这两个地址由 ARAMKit 运营，见 [ARAMKit 隐私政策](https://aramkit.cn/zh-CN/privacy)。没有这些数据程序无法工作，不想联网时不要打开程序即可。
- **云顶之弈助手的数据（只在你打开 `TftHelper.exe` 时）**：从 MetaTFT（`api-hc.metatft.com`、`data.metatft.com`，英雄头像来自 `cdn.metatft.com`）下载公开的云顶之弈阵容、装备、海克斯统计（普通 HTTPS GET），不上传任何个人信息。这几个地址由 [MetaTFT](https://www.metatft.com/) 运营。海克斯大乱斗助手本身不访问它们。
- **检查更新**：只有你点了“检查更新”，程序才会问 GitHub（`api.github.com`、`github.com`）这个项目最新发布的版本；你再点“立即更新”才会从 GitHub 下载新版本。只发普通 HTTPS GET，不上传任何信息；程序从不自动检查。GitHub 能看到普通网络请求信息（比如 IP 地址），见 [GitHub 隐私声明](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement)。
- **本机接口**：英雄联盟客户端（LCU）和游戏的 Live Client Data API 都只在本机 `127.0.0.1` 上访问，不出你的电脑。
- **诊断文件**：只有你点“导出诊断文件”并选好保存位置时才会生成，保存在你选的地方，程序不会上传它。

程序没有统计、广告或遥测，不写日志文件，不加开机启动；海克斯大乱斗助手的设置只保存一项：你在程序里换了界面语言（中文 / English）时，在当前用户的注册表里记下选的语言（`HKCU\Software\AramHexHelper`，卸载时删掉）。云顶之弈助手在 `%LOCALAPPDATA%\tft-helper` 里记下你选的段位（`settings.json`）和下载过的英雄头像（`icons`，下次打开不用再下载），卸载时一起删掉。只有你点了“创建快捷方式”才会在桌面和开始菜单建快捷方式；程序带卸载（`卸载.bat`），见 [README](../README.md#卸载)。更多细节见 [SAFETY.md](SAFETY.md)。

## 怎么确认 exe 签过名

右键 `AramHexHelper.exe`（或 `TftHelper.exe`）→ 属性 → “数字签名”，签名者应为 **SignPath Foundation**。或者在 PowerShell 里运行：

```powershell
Get-AuthenticodeSignature .\AramHexHelper.exe, .\TftHelper.exe | Format-List Path, Status, SignerCertificate
```

`Status` 应为 `Valid`。签名只说明文件来自这个项目、下载后没有被改过；数字签名不能保证 Windows SmartScreen 一定不再提示（SmartScreen 还看下载量积累的信誉）。

## 问题反馈

发现签过名的文件有问题，或者怀疑有人冒用签名，请在 [Issues](https://github.com/HHCreator/aram-hextech-helper/issues) 里反馈。

---

## English

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

**What is signed.** Only our own two programs: `AramHexHelper.exe` (the ARAM Mayhem helper) and `TftHelper.exe` (the Teamfight Tactics helper, shipped in the same folder since v0.5.1), built by GitHub Actions on GitHub-hosted Windows runners from the source code in this repository ([build.yml](../.github/workflows/build.yml)). Third-party libraries bundled in the `_internal` folder (Python, Qt/PySide6, onnxruntime, OpenCV, …) are shipped as-is and are not signed by this project. Every signing request is manually approved by the maintainer and only happens for tagged releases. Both exes carry the product name `ARAM Hextech Helper` and the release version in their version resource.

**Team roles.**

- Committers and reviewers: [Hao (@HHCreator)](https://github.com/HHCreator)
- Approvers: [Hao (@HHCreator)](https://github.com/HHCreator)

All changes, including those prepared with AI coding assistants, are merged through pull requests reviewed by the maintainer. The maintainer uses multi-factor authentication for GitHub and SignPath.

**Privacy policy.** This program will not transfer any information to other networked systems except as follows:

- It downloads public ARAM statistics from `data.aramkit.cn` or `data.aramkit.com` (plain HTTPS GET requests for public JSON files; champion, augment and item names are downloaded in the interface language, Chinese or English), plus the champion portraits and item / summoner spell icons shown in the small window (public images on the same two hosts). No account names, summoner names, screenshots or other personal data are sent. Like any web request, these servers see the client's IP address. They are operated by ARAMKit, see the [ARAMKit privacy policy](https://aramkit.cn/zh-CN/privacy). The program cannot work without this data.
- Only while the user runs `TftHelper.exe`, the Teamfight Tactics helper downloads public TFT statistics from MetaTFT (`api-hc.metatft.com`, `data.metatft.com`, champion portraits from `cdn.metatft.com`) with plain HTTPS GET requests that send no personal data. These hosts are operated by [MetaTFT](https://www.metatft.com/). The ARAM helper itself never contacts them.
- Only when the user clicks “Check for updates” (“检查更新” in the Chinese interface) does it ask GitHub (`api.github.com`, `github.com`) for this project's latest release, and only when the user then clicks “Update now” (“立即更新”) does it download the new version from GitHub Releases. These are plain HTTPS GET requests that send no personal data; the program never checks for updates on its own. GitHub sees ordinary request data such as the IP address, see the [GitHub privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
- The League client (LCU) API and the game's Live Client Data API are only accessed on `127.0.0.1` and never leave the computer.
- A diagnostics file is created only when the user clicks “Export diagnostics” (“导出诊断文件”) and picks where to save it; it is never uploaded by the program.

There is no telemetry, analytics or advertising. The programs write no log files and never add themselves to startup. The only setting the ARAM helper keeps is the interface language (Chinese / English): when the user switches languages, it is stored as one value under `HKCU\Software\AramHexHelper` in the current user's registry, which the uninstaller removes. The TFT helper keeps the rank filter the user picked (`settings.json`) and a cache of downloaded champion portraits (`icons`) in `%LOCALAPPDATA%\tft-helper`, which the uninstaller also removes. Desktop and Start-menu shortcuts are created only on user request, and an uninstaller (`卸载.bat`) is included. See [SAFETY.md](SAFETY.md) for details.

**Verifying a download.** Right-click `AramHexHelper.exe` or `TftHelper.exe` → Properties → Digital Signatures (signer: SignPath Foundation), or run `Get-AuthenticodeSignature .\AramHexHelper.exe, .\TftHelper.exe` in PowerShell and check that `Status` is `Valid`.

**Reporting.** Please report problems with signed files or suspected misuse of the signature in [Issues](https://github.com/HHCreator/aram-hextech-helper/issues).
