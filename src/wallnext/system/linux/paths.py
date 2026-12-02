"""Where Wallnext keeps its files on Linux (XDG base directories)."""

import os
from pathlib import Path

DATA_LABEL = "~/.local/share/wallnext and ~/.config/wallnext"


def xdg(variable: str, default: str) -> Path:
    """An XDG base directory: `variable` when set to an absolute path."""
    value = os.environ.get(variable, "")
    return Path(value) if os.path.isabs(value) else Path.home() / default


def config_home() -> Path:
    return xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return xdg("XDG_DATA_HOME", ".local/share") / "wallnext"


def config_dir() -> Path:
    return config_home() / "wallnext"
