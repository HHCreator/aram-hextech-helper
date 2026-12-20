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

## 查 MetaTFT（云顶之弈）数据：用 tools/mtft.py

云顶之弈助手原型（`src/tft_helper`，说明 [docs/TFT-HELPER.md](docs/TFT-HELPER.md)）的数据来自 MetaTFT。查数据同样用工具，
不要直接读原始 JSON（阵容 300 KB、名字说明 1.3 MB），也不要去浏览器里翻网页：

```bash
pip install httpx                                   # 新容器里第一次
python3 tools/mtft.py comps --top 15                # 阵容榜（档位、平均名次、前四、升级节奏、最终阵容）
python3 tools/mtft.py comps -q 锤石 烬               # 含这些英雄 / 羁绊的阵容
python3 tools/mtft.py comp 锤石 --detail             # 一个阵容：出装、海克斯、升级节奏、每级搜牌、前期过渡、各等级阵容、站位、阵容代码、装备优先级、优先给谁带装备
python3 tools/mtft.py comps --rank 大师以上          # 换段位（默认 铂金+，和网页一样；只影响阵容统计）
python3 tools/mtft.py unit 烬 / item 无尽之刃 / aug 闪若金鳞 / augs --tier S / craft 暴风大剑 拳套
python3 tools/mtft.py find 纹章 / raw comps_data --pick results.data.tft_set   # 其他任何数据
```

完整说明（接口、字段、连不上时怎么办）：[docs/METATFT-KIT.md](docs/METATFT-KIT.md)。云端默认环境已允许访问
api-hc.metatft.com、data.metatft.com、cdn.metatft.com。

