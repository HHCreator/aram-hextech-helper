# 海克斯大乱斗助手

给《英雄联盟》海克斯大乱斗（ARAM: Mayhem）用的 Windows 小工具：

- **选人阶段**：显示可选英雄在海克斯大乱斗里的强度 tier；
- **海克斯选择界面**：认出当前英雄和屏幕上的几张海克斯，显示这个英雄拿每张卡的评级和胜率。

数据来自 [ARAMKit](https://aramkit.cn/zh-CN)。本项目不是 Riot Games、腾讯或 ARAMKit 的官方产品。

## 安全原则

只读、不改文件、不碰游戏内存、不需要管理员权限。详见 [docs/SAFETY.md](docs/SAFETY.md)。

## 进度

| 步骤 | 内容 | 状态 |
|---|---|---|
| 1 | 数据层：读取 ARAMKit 的英雄 tier、英雄×海克斯数据，海克斯名称模糊匹配 | 完成 |
| 2 | 选人界面：通过 LCU 只读接口拿可选英雄，置顶小窗显示 tier | 完成 |
| 3 | 局内：Live Client API 拿当前英雄，截屏 OCR 识别海克斯，叠加显示评级 | 进行中 |
| 4 | 打包成 exe，写使用说明，发给朋友试用 | 未开始 |

## 开发

需要 Python 3.11+。

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
python -m pytest
```

打开选人 tier 小窗（先启动英雄联盟客户端并登录）：

```powershell
py -m aram_helper
```

小窗可以拖动，右键或点 × 退出。进入选人后会列出你的英雄、替补席和队友的英雄，按胜率排序：

![选人小窗预览](docs/images/champ-select-preview.png)

进入对局后，出现海克斯选择界面时，每张卡的标题上方会显示：评级、你这个英雄拿这张卡的胜率、和你这个英雄平均胜率的差距（绿色高于平均，红色低于平均）。★ 是三张里胜率最高的。该英雄没有这张卡的数据时显示通用数据。

![海克斯评级预览](docs/images/augment-overlay-preview.png)

注意：

- 游戏要设置成 **无边框** 或 **窗口** 模式，评级才能盖在游戏上面（全屏模式下看不到）。
- 文字识别默认用 RapidOCR；想改用 Windows 自带的 OCR，先 `py -m pip install -e ".[winrt]"`，再设置环境变量 `ARAM_HELPER_OCR=winrt`。
- 切出游戏时会暂停识别。

连不上客户端时，先用这条命令看看问题在哪：

```powershell
py -m aram_helper lcu
```

如果客户端装在不常见的位置，可以设置环境变量 `ARAM_HELPER_LOCKFILE` 指向客户端目录里的 `lockfile`。

命令行查数据：

```powershell
py -m aram_helper tiers --top 20          # 英雄 tier 排行（--high 用高分段）
py -m aram_helper champ 亚索 --stage 1    # 亚索第一轮海克斯排行
py -m aram_helper rate 亚索 弹跳蜜蜂 风语者的祝福 泰坦的坚夬   # 模拟三选一（允许错字）
```

数据只放在内存里，不往硬盘写文件；每次启动从 ARAMKit 重新下载，需要联网。

## 参考

见 [docs/REFERENCES.md](docs/REFERENCES.md)。
