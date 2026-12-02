"""The running version of Wallnext."""

import importlib.metadata
import sys

import pywintypes
import win32api


def version() -> str:
    if "__compiled__" in globals():
        # Packaged by Nuitka: read the version `just build` put in the exe.
        try:
            info = win32api.GetFileVersionInfo(sys.executable, "\\")
        except pywintypes.error:
            # Some standalone builds do not expose the PE version resource
            # through sys.executable.
            return importlib.metadata.version("wallnext")
        major_minor, patch = info["FileVersionMS"], info["FileVersionLS"]
        return f"{major_minor >> 16}.{major_minor & 0xFFFF}.{patch >> 16}"
    return importlib.metadata.version("wallnext")
