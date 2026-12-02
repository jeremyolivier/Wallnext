"""What both schedulers report about the automatic refresh."""

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum


# Values of the Windows Task Scheduler (TASK_STATE).
class State(IntEnum):
    UNKNOWN = 0
    DISABLED = 1
    QUEUED = 2
    READY = 3
    RUNNING = 4


@dataclass(frozen=True)
class Status:
    state: State
    command: str
    last_run: datetime | None
    last_result: int | None
    next_run: datetime | None
