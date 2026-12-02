"""Everything that differs between Windows and Linux.

`system.windows` and `system.linux` offer the same modules with the same
functions; import them from here and the right ones are picked.
"""

import sys

if sys.platform == "win32":
    from wallnext.system.windows import (
        credentials,
        display,
        lockscreen,
        paths,
        scheduler,
        screensaver,
        wallpaper,
    )
else:
    from wallnext.system.linux import (
        credentials,
        display,
        lockscreen,
        paths,
        scheduler,
        screensaver,
        wallpaper,
    )

__all__ = [
    "credentials",
    "display",
    "lockscreen",
    "paths",
    "scheduler",
    "screensaver",
    "wallpaper",
]
