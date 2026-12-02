"""Monitor resolutions."""

import os
import re
from collections.abc import Iterator
from pathlib import Path

from wallnext.exceptions import WallnextError
from wallnext.system.linux.run import run

_SIZE = re.compile(r"\s*(\d+)x(\d+)")
_DRM = Path("/sys/class/drm")


def _kernel() -> Iterator[tuple[int, int]]:
    """The native mode of each connected monitor, listed first by the kernel."""
    for status in _DRM.glob("card*-*/status"):
        try:
            if status.read_text().strip() != "connected":
                continue
            modes = status.with_name("modes").read_text().splitlines()
        except OSError:
            continue
        if modes and (match := _SIZE.match(modes[0])):
            yield int(match[1]), int(match[2])


def _xrandr() -> Iterator[tuple[int, int]]:
    """The current mode of each X11 screen, marked "*" by xrandr."""
    if not os.environ.get("DISPLAY"):
        return
    try:
        output = run("xrandr", "--current")
    except WallnextError:
        return
    for line in output.splitlines():
        if "*" in line and (match := _SIZE.match(line)):
            yield int(match[1]), int(match[2])


def largest_resolution() -> str:
    """Largest monitor resolution as "WIDTHxHEIGHT", or "" if none is found."""
    # Under Wayland, xrandr reports scaled sizes: ask the kernel first.
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland"
    probes = (_kernel, _xrandr) if wayland else (_xrandr, _kernel)
    for probe in probes:
        if sizes := list(probe()):
            width, height = max(sizes, key=lambda size: size[0] * size[1])
            return f"{width}x{height}"
    return ""
