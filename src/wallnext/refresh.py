import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from wallnext import config, history, lockscreen, sources
from wallnext.download import download
from wallnext.exceptions import WallnextError
from wallnext.wallpaper import set_wallpaper

logger = logging.getLogger("wallnext")


def setup_file_logging() -> None:
    """Log to a rotating file: scheduled runs have no console to report to."""
    path = config.log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)


def _remove_others(download_dir: Path, current: Path) -> None:
    """Delete past wallpapers except the current one.

    Only files a source recognises are touched: `--dir` may hold other files.
    """
    for old in download_dir.iterdir():
        if old.is_file() and old != current and sources.identify(old):
            old.unlink(missing_ok=True)


def _new_lock_screen(settings: config.Settings, dest_dir: Path) -> None:
    """Set a picture from the lock screen's own feed."""
    wallpaper = sources.create(settings.lockscreen_sources()).random_wallpaper()
    folder = dest_dir / "lockscreen"
    folder.mkdir(parents=True, exist_ok=True)
    dest = download(wallpaper.url, folder / wallpaper.filename)
    lockscreen.set_picture(dest)
    _remove_others(folder, dest)


def refresh(settings: config.Settings, dest_dir: Path) -> Path:
    """Download a wallpaper matching `settings`, apply it, and record it."""
    source = sources.create(settings.wallpaper_sources())
    wallpaper = source.random_wallpaper()
    # Keep the image on disk: Windows reads this path from the registry on every
    # logon, so deleting it (as a temp file) leaves a black desktop after reboot.
    dest = download(wallpaper.url, dest_dir / wallpaper.filename)
    set_wallpaper(dest)
    _remove_others(dest_dir, dest)
    try:  # the wallpaper itself is set
        if settings.lock_screen_mode == "same":
            lockscreen.set_picture(dest)
        elif settings.lock_screen_mode == "feed":
            _new_lock_screen(settings, dest_dir)
    except WallnextError as e:
        logger.warning("Lock screen: %s", e)
    history.record(
        source.name,
        source.page_url(dest) or wallpaper.url,
        wallpaper.preview or wallpaper.url,
    )
    return dest
