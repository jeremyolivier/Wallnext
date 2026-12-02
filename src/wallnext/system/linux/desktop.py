"""Which desktop environment is running."""

import os


def names() -> set[str]:
    """XDG_CURRENT_DESKTOP, lowercased, e.g. {"ubuntu", "gnome"}."""
    value = os.environ.get("XDG_CURRENT_DESKTOP", "")
    return {name.lower() for name in value.split(":") if name}
