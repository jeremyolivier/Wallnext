"""Linux desktops offer no way to plug in a screensaver: it is Windows only."""

from pathlib import Path

from wallnext.exceptions import WallnextError
from wallnext.i18n import _

SUPPORTED = False


def scr_path() -> Path | None:
    return None


def is_enabled() -> bool:
    return False


def timeout_minutes() -> int:
    return 0


def enable(timeout: int) -> None:
    raise WallnextError(_("The screensaver is only available on Windows."))


def set_timeout(minutes: int) -> None:
    raise WallnextError(_("The screensaver is only available on Windows."))


def disable() -> None:
    pass
