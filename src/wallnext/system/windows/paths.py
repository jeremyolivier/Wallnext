"""Where Wallnext keeps its files on Windows."""

import os
from pathlib import Path

DATA_LABEL = "%APPDATA%\\wallnext"


def data_dir() -> Path:
    """Per-user data directory: %APPDATA%\\wallnext."""
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "wallnext"


def config_dir() -> Path:
    return data_dir()
