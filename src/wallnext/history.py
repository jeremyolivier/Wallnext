r"""The wallpapers shown so far, so a past one can be found again on the web.

Stored as JSON lines in %APPDATA%\wallnext\history.jsonl, newest last, with a
small copy of each picture in %APPDATA%\wallnext\history\: the pictures
themselves are deleted once replaced.
"""

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from wallnext import config

_MAX_ENTRIES = 500
_THUMBNAIL_WIDTH = 480


class Entry(BaseModel):
    shown_at: datetime
    source: str
    url: str  # where the wallpaper lives on the web (page, or image)
    thumbnail: str = ""  # file name in thumbnails_dir(), if one was made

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


def _thumbnail(picture: Path, name: str) -> str:
    """Save a small copy of `picture` as `name`; returns "" if that fails."""
    from PySide6.QtCore import Qt  # lazy: Qt only when a wallpaper is recorded
    from PySide6.QtGui import QImage

    image = QImage(str(picture))
    if image.isNull():
        return ""
    folder = thumbnails_dir()
    folder.mkdir(parents=True, exist_ok=True)
    small = image.scaledToWidth(
        _THUMBNAIL_WIDTH, Qt.TransformationMode.SmoothTransformation
    )
    return name if small.save(str(folder / name), quality=82) else ""


def record(source: str, url: str, picture: Path) -> None:
    """Add the wallpaper just shown, dropping the oldest past _MAX_ENTRIES."""
    shown_at = datetime.now().astimezone()
    entry = Entry(
        shown_at=shown_at,
        source=source,
        url=url,
        thumbnail=_thumbnail(picture, f"{shown_at:%Y%m%d-%H%M%S}.jpg"),
    )
    everything = [*entries()[::-1], entry]
    kept, dropped = everything[-_MAX_ENTRIES:], everything[:-_MAX_ENTRIES]
    for old in dropped:
        if thumbnail := old.thumbnail_path():
            thumbnail.unlink(missing_ok=True)
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(e.model_dump_json() + "\n" for e in kept), encoding="utf-8")
