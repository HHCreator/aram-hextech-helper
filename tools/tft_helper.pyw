"""双击打开云顶之弈助手小窗（原型）。不用安装本项目，只需要 PySide6 和 httpx：

    py -m pip install PySide6 httpx
    py tools\\tft_helper.pyw          # 或者直接双击这个文件（.pyw 不会弹黑色命令行窗口）

说明见 docs/TFT-HELPER.md。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tft_helper.ui.app import run  # noqa: E402

raise SystemExit(run())
