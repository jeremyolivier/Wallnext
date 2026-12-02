"""The running version of Wallnext."""

import importlib.metadata


def version() -> str:
    return importlib.metadata.version("wallnext")
