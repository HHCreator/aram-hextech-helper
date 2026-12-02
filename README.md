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
| 1 | 数据层：拉取并缓存 ARAMKit 的英雄 tier、英雄×海克斯数据，海克斯名称模糊匹配 | 进行中 |
| 2 | 选人界面：通过 LCU 只读接口拿可选英雄，置顶小窗显示 tier | 未开始 |
| 3 | 局内：Live Client API 拿当前英雄，截屏 OCR 识别海克斯，叠加显示评级 | 未开始 |
| 4 | 打包成 exe，写使用说明，发给朋友试用 | 未开始 |

## 开发

需要 Python 3.11+。

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
python -m pytest
```

在还没有界面之前，可以用命令行检查数据：

```powershell
python -m aram_helper tiers --top 20          # 英雄 tier 排行（--high 用高分段）
python -m aram_helper champ 亚索 --stage 1    # 亚索第一轮海克斯排行
python -m aram_helper rate 亚索 弹跳蜜蜂 风语者的祝福 泰坦的坚夬   # 模拟三选一（允许错字）
```

缓存在 `%LOCALAPPDATA%\AramHextechHelper\cache`，可以随时删除。

## 参考

见 [docs/REFERENCES.md](docs/REFERENCES.md)。
