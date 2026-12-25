"""Refresh the wallpaper with a systemd user timer.

The counterpart of the Windows scheduled task, without admin rights:

- wallnext.service runs `wallnext set-random` once;
- wallnext.timer starts it one interval from now. Every run re-arms the timer,
  so the next change is always a full interval after the last one;
- an autostart entry changes the wallpaper at logon, and hands the desktop's
  environment (display, desktop name) to systemd.
"""

import math
import os
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from wallnext.exceptions import WallnextError
from wallnext.i18n import _
from wallnext.system.linux import paths
from wallnext.system.linux.run import run
from wallnext.system.schedule import State, Status

SERVICE = "wallnext.service"
TIMER = "wallnext.timer"
_DESCRIPTION = "Wallnext wallpaper refresh"
_ARGUMENTS = "set-random"
# What the desktop tools need, and not every desktop gives to systemd.
_SESSION_VARIABLES = (
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XAUTHORITY",
    "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_TYPE",
    "SWAYSOCK",
)


def _unit(name: str) -> Path:
    return paths.config_home() / "systemd" / "user" / name


def _autostart() -> Path:
    return paths.config_home() / "autostart" / "wallnext-schedule.desktop"


def _systemctl(*arguments: str) -> str:
    return run("systemctl", "--user", *arguments)


def _command() -> list[str]:
    """The command line starting this Wallnext.

    An installed build gives ~/.local/lib/wallnext/wallnext.bin (or its place
    under /opt), which updates keep.
    """
    program = sys.argv[0]
    if program.endswith(".py"):  # `python -m wallnext.main`
        return [sys.executable, "-m", "wallnext.main"]
    return [str(Path(shutil.which(program) or program).absolute())]


def _quoted(argument: str, dollar: str) -> str:
    """Quote an argument for ExecStart= or a desktop entry's Exec=."""
    escaped = argument.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("%", "%%").replace("$", dollar) + '"'


def _service_text(command: list[str]) -> str:
    # systemd expands variables in the arguments, not in the program's path.
    program, *rest = command
    quoted = [_quoted(program, "$"), *(_quoted(part, "$$") for part in rest)]
    start = " ".join([*quoted, _ARGUMENTS])
    return f"""[Unit]
Description={_DESCRIPTION}
# Silently skipped once Wallnext is removed.
ConditionPathExists={command[0].replace("%", "%%")}

[Service]
Type=oneshot
ExecStart={start}
# Count the interval from the end of this run; does nothing while paused.
ExecStopPost=-systemctl --user --no-block try-restart {TIMER}
TimeoutStartSec=5min
"""


def _timer_text(interval_seconds: int) -> str:
    # Whole minutes, as on Windows.
    seconds = max(1, math.ceil(interval_seconds / 60)) * 60
    return f"""[Unit]
Description={_DESCRIPTION}

[Timer]
OnActiveSec={seconds}s
AccuracySec=1s

[Install]
WantedBy=timers.target
"""


def _autostart_text(command: list[str]) -> str:
    # `$` takes a double backslash in a desktop entry.
    start = " ".join(_quoted(part, "\\\\$") for part in command)
    return f"""[Desktop Entry]
Type=Application
Name=Wallnext schedule
Comment=Change the wallpaper at logon
Exec={start} schedule logon
NoDisplay=true
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _require_installed() -> None:
    if not is_installed():
        raise WallnextError(
            _("Schedule not installed — run `wallnext schedule install`.")
        )


def _service_command() -> str:
    """The ExecStart= line of the installed service."""
    for line in _unit(SERVICE).read_text(encoding="utf-8").splitlines():
        if line.startswith("ExecStart="):
            return line.removeprefix("ExecStart=")
    return ""


def _import_environment() -> None:
    if present := [name for name in _SESSION_VARIABLES if os.environ.get(name)]:
        _systemctl("import-environment", *present)


def _resume(command: list[str]) -> None:
    """Enable the timer and change the wallpaper right away."""
    _write(_autostart(), _autostart_text(command))
    _import_environment()
    _systemctl("enable", TIMER)
    _systemctl("restart", TIMER)
    _systemctl("start", "--no-block", SERVICE)


def is_installed() -> bool:
    return _unit(TIMER).exists() and _unit(SERVICE).exists()


def install(interval_seconds: int) -> Path:
    """Create (or replace) the units. Returns the executable they will run."""
    command = _command()
    # Fail before writing anything where there is no systemd user session.
    _systemctl("show-environment")
    _write(_unit(SERVICE), _service_text(command))
    _write(_unit(TIMER), _timer_text(interval_seconds))
    _systemctl("daemon-reload")
    _resume(command)
    return Path(command[0])


def set_interval(interval_seconds: int) -> None:
    """Update the interval in place, keeping the executable the service runs."""
    _require_installed()
    _write(_unit(TIMER), _timer_text(interval_seconds))
    _systemctl("daemon-reload")
    _systemctl("try-restart", TIMER)  # leaves a paused timer paused


def restart_countdown(interval_seconds: int) -> None:
    """Push the next scheduled refresh a full interval from now."""
    set_interval(interval_seconds)


def uninstall() -> None:
    _require_installed()
    _systemctl("disable", "--now", TIMER)
    for path in (_unit(TIMER), _unit(SERVICE), _autostart()):
        path.unlink(missing_ok=True)
    _systemctl("daemon-reload")


def start() -> None:
    """Resume scheduled refreshes and change the wallpaper right away."""
    _require_installed()
    _resume(_command())


def stop() -> None:
    """Pause scheduled refreshes until `start` is called again."""
    _require_installed()
    _systemctl("disable", "--now", TIMER)
    _autostart().unlink(missing_ok=True)


def logon() -> None:
    """Called by the autostart entry when the desktop session opens."""
    if is_installed():
        _import_environment()
        _systemctl("start", "--no-block", SERVICE)


def _show(unit: str, *properties: str) -> dict[str, str]:
    output = _systemctl("show", unit, f"--property={','.join(properties)}")
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def _moment(monotonic_microseconds: str) -> datetime | None:
    """A systemd monotonic timestamp as local time; None when it never happened."""
    value = int(monotonic_microseconds or 0)
    if not value:
        return None
    ago = time.clock_gettime(time.CLOCK_MONOTONIC) - value / 1_000_000
    return datetime.now() - timedelta(seconds=ago)


def _interval_seconds() -> int:
    for line in _unit(TIMER).read_text(encoding="utf-8").splitlines():
        if line.startswith("OnActiveSec="):
            return int(line.removeprefix("OnActiveSec=").removesuffix("s"))
    return 0


def status() -> Status:
    _require_installed()
    timer = _show(TIMER, "ActiveState", "ActiveEnterTimestampMonotonic")
    service = _show(
        SERVICE,
        "ActiveState",
        "Result",
        "ExecMainStatus",
        "ExecMainStartTimestampMonotonic",
    )
    active = timer.get("ActiveState") == "active"
    if service.get("ActiveState") in ("activating", "active"):
        state = State.RUNNING
    else:
        state = State.READY if active else State.DISABLED
    last_run = _moment(service.get("ExecMainStartTimestampMonotonic", ""))
    last_result = None
    if last_run and state != State.RUNNING:
        succeeded = service.get("Result") == "success"
        last_result = 0 if succeeded else int(service.get("ExecMainStatus") or 0) or 1
    armed = _moment(timer.get("ActiveEnterTimestampMonotonic", "")) if active else None
    return Status(
        state=state,
        command=_service_command().replace("%%", "%"),
        last_run=last_run,
        last_result=last_result,
        next_run=armed + timedelta(seconds=_interval_seconds()) if armed else None,
    )
