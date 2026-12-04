"""生成程序图标 src/aram_helper/assets/icon.png（紫色六边形 + 金色宝石）。

图标已经提交在仓库里，只有想改图标时才需要重新运行：
    py packaging/make_icon.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
SCALE = 4  # 先画大图再缩小，边缘更平滑
OUT = Path(__file__).resolve().parents[1] / "src" / "aram_helper" / "assets" / "icon.png"


def hexagon(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(60 * i - 90)), cy + r * math.sin(math.radians(60 * i - 90))) for i in range(6)]


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def main() -> None:
    n = SIZE * SCALE
    c = n / 2
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))

    gold = (255, 209, 102, 255)
    d = ImageDraw.Draw(img)
    # 金色外框：先画一个大的金色六边形，再在上面盖渐变的紫色六边形
    d.polygon(hexagon(c, c, n * 0.47), fill=gold)

    # 六边形底：从上到下由蓝紫渐变到紫色
    fill = Image.new("RGBA", (n, n))
    fd = ImageDraw.Draw(fill)
    top, bottom = (86, 98, 255), (176, 86, 236)
    for y in range(n):
        fd.line([(0, y), (n, y)], fill=lerp(top, bottom, y / n) + (255,))
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).polygon(hexagon(c, c, n * 0.405), fill=255)
    img.paste(fill, (0, 0), mask)

    d = ImageDraw.Draw(img)
    inner = hexagon(c, c, n * 0.29)
    d.line(inner + [inner[0]], fill=(255, 226, 160, 120), width=round(n * 0.014))
    # 中间的菱形宝石
    r = n * 0.17
    d.polygon([(c, c - r), (c + r * 0.72, c), (c, c + r), (c - r * 0.72, c)], fill=gold)
    d.polygon([(c, c - r), (c + r * 0.72, c), (c, c)], fill=(255, 240, 200, 255))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.resize((SIZE, SIZE), Image.LANCZOS).save(OUT)
    print(f"已生成 {OUT}")


if __name__ == "__main__":
    main()
