# 给 Claude 线程的说明

## 查 ARAMKit 数据：先用 tools/kit.py

需要 ARAMKit（海克斯大乱斗统计）的数据时，用仓库里的查询工具，不要直接下载、阅读原始 JSON
（一个英雄的详情文件就有 400 KB），也不要去浏览器里翻网页。工具只需要 httpx：

```bash
pip install httpx                                   # 新容器里第一次
python3 tools/kit.py champ 亚索                     # 英雄概览（tier、调整、海克斯、技能、加点、出装、组合）
python3 tools/kit.py champ 亚索 -s aug --stage 2 --only 弹跳蜜蜂,大力   # 比较几张卡
python3 tools/kit.py aug 弹跳蜜蜂 --champ 亚索        # 海克斯详情 + 这个英雄拿它
python3 tools/kit.py item 无尽之刃 / tiers / augs --stage 1 / items / find 蜜蜂
python3 tools/kit.py files / schema <文件> / raw <文件> --pick a.b.0     # 其他任何数据
```

加 `--json`、`--fields`、`--sort`、`--top`、`--min-n`、`--high` 控制输出。完整说明（输出怎么读、缓存、连不上时怎么办）：
[docs/ARAMKIT-KIT.md](docs/ARAMKIT-KIT.md)。云端默认环境已允许访问 data.aramkit.cn 和 data.aramkit.com。

## 云顶之弈助手在另一个仓库

云顶之弈助手（以前的 `src/tft_helper`）和 MetaTFT 查询工具 `tools/mtft.py` 已经搬到
[HHCreator/tft-helper](https://github.com/HHCreator/tft-helper)，那边单独发布。这个仓库里只剩 `TftHelper.exe`
这个提示程序（`src/aram_helper/tft_moved.py`）：v0.5.1 一起打包过云顶之弈助手，那一版的在线更新只替换同名文件，
所以打包时还要留一个同名的 exe 把旧的换掉。

