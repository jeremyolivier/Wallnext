"""The wallpapers shown so far, so a past one can be found again on the web.

Stored as JSON lines in history.jsonl, in the data directory, newest last. No
picture is kept here: the History page fetches each preview from its source
on demand, in memory only. Entries recorded by older versions may still name
a local thumbnail in history/ — those files are read as a fallback and removed
as their entries age out.
"""

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from wallnext import config

_MAX_ENTRIES = 500


class Entry(BaseModel):
    shown_at: datetime
    source: str
    url: str  # where the wallpaper lives on the web (page, or image)
    image: str = ""  # the image itself, for on-demand previews
    thumbnail: str = ""  # legacy: file name in thumbnails_dir(), if one was made

    def thumbnail_path(self) -> Path | None:
        return thumbnails_dir() / self.thumbnail if self.thumbnail else None


def history_path() -> Path:
    return config.app_data_dir() / "history.jsonl"


def thumbnails_dir() -> Path:
    return config.app_data_dir() / "history"


def entries() -> list[Entry]:
    """Past wallpapers, newest first."""
    path = history_path()
    if not path.exists():
        return []
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            result.append(Entry.model_validate_json(line))
        except ValidationError:
            continue  # a line cut short by a crash: skip it, keep the rest
    return result[::-1]


def record(source: str, url: str, image: str = "") -> None:
    """Add the wallpaper just shown, dropping the oldest past _MAX_ENTRIES."""
    entry = Entry(
        shown_at=datetime.now().astimezone(), source=source, url=url, image=image
    )
    everything = [*entries()[::-1], entry]
    kept, dropped = everything[-_MAX_ENTRIES:], everything[:-_MAX_ENTRIES]
    for old in dropped:
        if thumbnail := old.thumbnail_path():  # legacy local thumbnails
            thumbnail.unlink(missing_ok=True)
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(e.model_dump_json() + "\n" for e in kept), encoding="utf-8")


def clear() -> None:
    """Erase the whole history, including legacy local thumbnails."""
    history_path().unlink(missing_ok=True)
    if thumbnails_dir().exists():
        for old in thumbnails_dir().iterdir():
            if old.is_file():
                old.unlink(missing_ok=True)
