"""PyInstaller 的入口：TftHelper.exe 只提示云顶之弈助手已经单独发布（见 src/aram_helper/tft_moved.py）。"""

import sys

from aram_helper.tft_moved import main

if __name__ == "__main__":
    sys.exit(main())
