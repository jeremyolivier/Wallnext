import ctypes.wintypes
from pathlib import Path
from typing import Final

import win32con
import win32gui

from wallnext.exceptions import WallpaperSetError
from wallnext.i18n import _

SPI_SETDESKWALLPAPER: Final[int] = 0x0014
SPIF_UPDATEINIFILE: Final[int] = 0x01
SPIF_SENDCHANGE: Final[int] = 0x02

_user32 = ctypes.WinDLL("user32")
_user32.SystemParametersInfoW.argtypes = [
    ctypes.wintypes.UINT,
    ctypes.wintypes.UINT,
    ctypes.wintypes.LPCWSTR,
    ctypes.wintypes.UINT,
]
_user32.SystemParametersInfoW.restype = ctypes.wintypes.BOOL


def set_wallpaper(path: Path) -> None:
    ok = _user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER,
        0,
        str(path.resolve()),
        SPIF_UPDATEINIFILE | SPIF_SENDCHANGE,
    )
    if not ok:
        raise WallpaperSetError(
            _("SystemParametersInfoW failed for {path}").format(path=path)
        )


def current_wallpaper() -> Path | None:
    """The image Windows currently shows on the desktop, if any."""
    path = win32gui.SystemParametersInfo(win32con.SPI_GETDESKWALLPAPER)
    return Path(path) if path else None
