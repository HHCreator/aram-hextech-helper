"""本地数据目录：只用当前用户可写的位置，不需要管理员权限，不碰游戏目录。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "AramHextechHelper"


def app_data_dir() -> Path:
    override = os.environ.get("ARAM_HELPER_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_DIR_NAME
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / APP_DIR_NAME


def cache_dir() -> Path:
    return app_data_dir() / "cache"
