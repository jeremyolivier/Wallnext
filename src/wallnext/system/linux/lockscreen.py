"""Set the lock screen picture.

GNOME, Cinnamon and others build their lock screen from the wallpaper (or keep
no separate picture), so only KDE Plasma has something to set.
"""

import shutil
from pathlib import Path

from wallnext.exceptions import WallnextError
from wallnext.i18n import _
from wallnext.system.linux import desktop, paths
from wallnext.system.linux.run import run


def _kwriteconfig() -> str | None:
    return shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")


def supported() -> bool:
    return "kde" in desktop.names() and _kwriteconfig() is not None


def set_picture(picture: Path) -> None:
    tool = _kwriteconfig()
    if "kde" not in desktop.names() or tool is None:
        raise WallnextError(_("Setting the lock screen picture needs KDE Plasma."))
    # Plasma reads the file at each lock: keep a copy of our own, as the
    # wallpaper it comes from is deleted at the next change.
    folder = paths.data_dir() / "lockscreen"
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / picture.name
    try:
        shutil.copy2(picture, copy)
    except OSError as e:
        raise WallnextError(
            _("Could not set the lock screen picture: {error}").format(error=e)
        ) from e
    greeter = [tool, "--file", "kscreenlockerrc", "--group", "Greeter"]
    run(*greeter, "--key", "WallpaperPlugin", "org.kde.image")
    group = ["--group", "Wallpaper", "--group", "org.kde.image", "--group", "General"]
    run(*greeter, *group, "--key", "Image", copy.as_uri())
    for old in folder.iterdir():
        if old != copy:
            old.unlink(missing_ok=True)
