"""The last pictures the screensaver fetched, kept on disk.

The screensaver fetches its pictures while it runs; the kept ones let it start
at once, and carry on without network.
"""

from pathlib import Path

from wallnext import config, sources
from wallnext.download import download
from wallnext.exceptions import WallnextError

# Enough variety to carry on offline, without filling the disk.
MAX_PICTURES = 12
_FORMATS = {".jpg", ".jpeg", ".png"}


def folder() -> Path:
    return config.app_data_dir() / "screensaver"


def pictures() -> list[Path]:
    """The kept pictures, oldest first."""
    path = folder()
    if not path.exists():
        return []
    found = [p for p in path.iterdir() if p.suffix.lower() in _FORMATS]
    return sorted(found, key=lambda p: p.stat().st_mtime)


def fetch(settings: config.Settings) -> Path | None:
    """Download a new picture from the screensaver's feed; None if that failed."""
    try:
        wallpaper = sources.create(settings.screensaver_sources()).random_wallpaper()
        dest = folder() / wallpaper.filename
        if dest.exists():
            dest.touch()  # shown again: among the recent ones
        else:
            folder().mkdir(parents=True, exist_ok=True)
            download(wallpaper.url, dest)
    except WallnextError:
        return None
    for old in pictures()[:-MAX_PICTURES]:
        old.unlink(missing_ok=True)
    return dest
