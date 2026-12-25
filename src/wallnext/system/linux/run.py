"""Run the desktop's command line tools."""

import os
import subprocess
import sys
from pathlib import Path

from wallnext.exceptions import WallnextError
from wallnext.i18n import _

# Set by Qt for our own process: they would break the desktop's Qt tools.
_QT_PATHS = (
    "QT_PLUGIN_PATH",
    "QT_QPA_PLATFORM_PLUGIN_PATH",
    "QML_IMPORT_PATH",
    "QML2_IMPORT_PATH",
)


def _environment() -> dict[str, str]:
    ours = str(Path(sys.executable).parent)
    return {
        key: value
        for key, value in os.environ.items()
        if not (key in _QT_PATHS and value.startswith(ours))
    }


def run(*command: str) -> str:
    """The output of `command`; raises WallnextError when it fails."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
            env=_environment(),
        )
    except FileNotFoundError as e:
        raise WallnextError(
            _("{program} is not installed.").format(program=command[0])
        ) from e
    except subprocess.TimeoutExpired as e:
        raise WallnextError(
            _("{program} did not answer.").format(program=command[0])
        ) from e
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise WallnextError(
            _("{program} failed: {error}").format(
                program=command[0], error=detail or result.returncode
            )
        )
    return result.stdout
