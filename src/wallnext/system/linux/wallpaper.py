"""Set the desktop wallpaper, with the tool of the running desktop.

Linux has no common API for it: each desktop keeps the setting its own way.
"""

import ast
import os
import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import unquote, urlsplit

from wallnext.exceptions import WallnextError, WallpaperSetError
from wallnext.i18n import _
from wallnext.system.linux import desktop, paths
from wallnext.system.linux.run import run

SUPPORTED = "GNOME, Cinnamon, KDE Plasma, XFCE, MATE, Budgie, LXQt, LXDE, Sway"


def _state_file() -> Path:
    """Remembers the picture, for desktops that cannot be asked."""
    return paths.data_dir() / "current-wallpaper"


def _remembered() -> Path | None:
    try:
        value = _state_file().read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return Path(value) if value else None


def _from_uri(value: str) -> Path | None:
    """A path from a "file://" URI or a plain path."""
    if value.startswith("file://"):
        return Path(unquote(urlsplit(value).path))
    return Path(value) if value.startswith("/") else None


class _Backend(ABC):
    @abstractmethod
    def set(self, picture: Path) -> None: ...

    def get(self) -> Path | None:
        return _remembered()


class _GSettings(_Backend):
    """GNOME and the desktops derived from it, each under its own schema."""

    def __init__(self, schema: str, keys: list[str], uri: bool = True) -> None:
        self.schema, self.keys, self.uri = schema, keys, uri

    def set(self, picture: Path) -> None:
        value = picture.as_uri() if self.uri else str(picture)
        available = run("gsettings", "list-keys", self.schema).split()
        for key in self.keys:
            if key in available:  # picture-uri-dark needs GNOME 42
                run("gsettings", "set", self.schema, key, value)
        # "none" hides the picture behind the background color.
        if "picture-options" in available and "none" in run(
            "gsettings", "get", self.schema, "picture-options"
        ):
            run("gsettings", "set", self.schema, "picture-options", "zoom")

    def get(self) -> Path | None:
        # The output is a quoted string, e.g. 'file:///home/me/a.jpg'.
        output = run("gsettings", "get", self.schema, self.keys[0]).strip()
        return _from_uri(ast.literal_eval(output))


class _Plasma(_Backend):
    def set(self, picture: Path) -> None:
        run("plasma-apply-wallpaperimage", str(picture))

    def get(self) -> Path | None:
        config = paths.config_home() / "plasma-org.kde.plasma.desktop-appletsrc"
        if config.exists():
            wallpaper_group = False
            for line in config.read_text(encoding="utf-8").splitlines():
                if line.startswith("["):
                    wallpaper_group = line.endswith(
                        "[Wallpaper][org.kde.image][General]"
                    )
                elif wallpaper_group and line.startswith("Image="):
                    return _from_uri(line.removeprefix("Image="))
        return _remembered()


def _monitors() -> list[str]:
    """The names of the X11 monitors, e.g. "HDMI-1"."""
    lines = run("xrandr", "--listmonitors").splitlines()[1:]  # after the count
    return [line.split()[-1] for line in lines if line.strip()]


class _Xfce(_Backend):
    """XFCE keeps one picture per monitor and workspace."""

    def _properties(self) -> list[str]:
        try:
            listed = run("xfconf-query", "-c", "xfce4-desktop", "-l").split()
        except WallnextError:  # the channel does not exist yet
            return []
        return [name for name in listed if name.endswith("/last-image")]

    def set(self, picture: Path) -> None:
        if found := self._properties():
            for name in found:
                self._write(name, str(picture))
            return
        # A fresh XFCE has no setting until a picture is picked: create them.
        monitors = _monitors()
        if not monitors:
            raise WallpaperSetError(_("xrandr reports no monitor."))
        for monitor in monitors:
            name = f"/backdrop/screen0/monitor{monitor}/workspace0/last-image"
            self._write(name, str(picture), "--create", "--type", "string")

    def _write(self, name: str, value: str, *options: str) -> None:
        run("xfconf-query", "-c", "xfce4-desktop", "-p", name, "-s", value, *options)

    def get(self) -> Path | None:
        if not (found := self._properties()):
            return _remembered()
        value = run("xfconf-query", "-c", "xfce4-desktop", "-p", found[0])
        return _from_uri(value.strip())


class _Command(_Backend):
    """A desktop with a single command, and nothing to ask it back."""

    def __init__(self, *command: str) -> None:
        self.command = command  # "{}" stands for the picture

    def set(self, picture: Path) -> None:
        run(*(part.replace("{}", str(picture)) for part in self.command))


def _backend() -> _Backend:
    names = desktop.names()
    # Cinnamon and Budgie also claim to be GNOME: check them first.
    if names & {"x-cinnamon", "cinnamon"}:
        return _GSettings("org.cinnamon.desktop.background", ["picture-uri"])
    if "mate" in names:
        return _GSettings("org.mate.background", ["picture-filename"], uri=False)
    if "kde" in names:
        return _Plasma()
    if "xfce" in names:
        return _Xfce()
    if "lxqt" in names:
        return _Command("pcmanfm-qt", "--set-wallpaper={}", "--wallpaper-mode=zoom")
    if "lxde" in names:
        return _Command("pcmanfm", "--set-wallpaper={}", "--wallpaper-mode=crop")
    if "sway" in names or os.environ.get("SWAYSOCK"):
        return _Command("swaymsg", 'output * bg "{}" fill')
    if names & {"gnome", "unity", "budgie", "pantheon"}:
        return _GSettings(
            "org.gnome.desktop.background", ["picture-uri", "picture-uri-dark"]
        )
    # A bare X11 window manager (i3, Openbox…).
    if os.environ.get("DISPLAY") and shutil.which("feh"):
        return _Command("feh", "--bg-fill", "{}")
    current = os.environ.get("XDG_CURRENT_DESKTOP") or "unknown"
    raise WallpaperSetError(
        _(
            "Unsupported desktop ({desktop}). Supported: {supported}, and any X11 "
            "window manager with feh installed."
        ).format(desktop=current, supported=SUPPORTED)
    )


def set_wallpaper(path: Path) -> None:
    picture = path.resolve()
    try:
        _backend().set(picture)
    except WallpaperSetError:
        raise
    except WallnextError as e:
        raise WallpaperSetError(str(e)) from e
    state = _state_file()
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(str(picture), encoding="utf-8")


def current_wallpaper() -> Path | None:
    """The image the desktop currently shows, if it can be known."""
    try:
        found = _backend().get()
    except WallnextError, OSError, ValueError, SyntaxError:
        found = _remembered()
    return found
