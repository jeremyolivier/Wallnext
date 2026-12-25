"""The History page: past wallpapers by day, as tiles that open their page.

Previews are fetched from their source on demand, when a tile first shows,
and kept in memory only: nothing is written to disk.
"""

import re
import threading
from datetime import date, datetime, timedelta

import httpx2
from PySide6.QtCore import QObject, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from wallnext import history, sources
from wallnext.gui.sources import SOURCES
from wallnext.gui.widgets import (
    combo_box,
    cover,
    secondary,
    section_title,
    sized_font,
    tile_pixmap,
)
from wallnext.i18n import _
from wallnext.sources.http import USER_AGENT

# Enough to look back a few days, without loading hundreds of pictures.
_SHOWN = 48
# Small tiles: a day's wallpapers stay discreet, eight to a row.
_COLUMNS = 8
# A source's logo, by the name history records (the source class's name).
_LOGOS = {sources.SOURCES[s.key].name: s.logo for s in SOURCES}


def _preview_url(entry: history.Entry) -> str:
    """The URL to fetch the entry's preview from.

    New entries record their image URL. Older ones only have their page: for
    Wallhaven, the API answers the small preview URL (one JSON hop, followed
    in _Previews._fetch).
    """
    if entry.image:
        return entry.image
    match = re.fullmatch(r"https://wallhaven\.cc/w/(\w+)", entry.url)
    if entry.source == "Wallhaven" and match:
        return f"https://wallhaven.cc/api/v1/w/{match[1]}"
    return ""


def _get(url: str) -> httpx2.Response:
    resp = httpx2.get(
        url, timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT}
    )
    resp.raise_for_status()
    return resp


class _Previews(QObject):
    """Preview pictures downloaded from their source, cached in memory only."""

    ready = Signal(str, QImage)  # the requested URL, the picture (null on failure)

    def __init__(self) -> None:
        super().__init__()
        self._cache: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self.ready.connect(self._store)

    def get(self, url: str) -> QPixmap | None:
        """The cached picture for `url`, starting its download if needed."""
        if url in self._cache:
            return self._cache[url]
        if url and url not in self._pending and url not in self._failed:
            self._pending.add(url)
            threading.Thread(target=self._fetch, args=(url,), daemon=True).start()
        return None

    def _fetch(self, key: str) -> None:
        try:
            resp = _get(key)
            if "json" in resp.headers.get("content-type", ""):
                # A source API answer: Wallhaven's gives data.thumbs.small.
                resp = _get(resp.json()["data"]["thumbs"]["small"])
            image = QImage.fromData(resp.content)
        except httpx2.HTTPError, KeyError, ValueError:  # no preview available
            image = QImage()
        self.ready.emit(key, image)

    def _store(self, url: str, image: QImage) -> None:
        """Cache a fetched picture; a null one marks the URL as failed."""
        self._pending.discard(url)
        if image.isNull():
            self._failed.add(url)
            return
        self._cache[url] = QPixmap.fromImage(image)


_previews = _Previews()


def _day(day: date) -> str:
    today = datetime.now().astimezone().date()
    if day == today:
        return _("Today")
    if day == today - timedelta(days=1):
        return _("Yesterday")
    return f"{day:%A %d %B}"


class _Tile(QAbstractButton):
    """A past wallpaper: its picture, its source and time; a click opens its page."""

    def __init__(self, entry: history.Entry, current: bool) -> None:
        super().__init__()
        self._entry, self._current = entry, current
        # A legacy local thumbnail, kept by older versions as a fallback.
        path = entry.thumbnail_path()
        self._picture = QPixmap(str(path)) if path and path.exists() else QPixmap()
        self._remote: QPixmap | None = None
        self._preview_url = _preview_url(entry)
        self.setToolTip(entry.url)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(entry.url)))
        _previews.ready.connect(self._on_preview)

    def _on_preview(self, url: str, image: QImage) -> None:
        if url == self._preview_url and not image.isNull():
            self._remote = QPixmap.fromImage(image)
            self.update()

    def heightForWidth(self, width: int) -> int:
        return round(width * 10 / 16) + 2  # 16:10, and room to lift on hover

    def sizeHint(self) -> QSize:
        return QSize(120, self.heightForWidth(120))

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lift = 0 if self.underMouse() else 2
        rect = QRectF(0, lift, self.width(), self.height() - 2)
        # Narrow tiles drop the source name and shrink the overlays.
        compact = rect.width() < 170
        clip = QPainterPath()
        clip.addRoundedRect(rect, 10, 10)
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor("#2A2A31"))
        logo = _LOGOS.get(self._entry.source)
        ratio = self.devicePixelRatioF()
        if self._remote is None and self._preview_url:
            # First paint of a visible tile: fetch its preview from the source.
            self._remote = _previews.get(self._preview_url)
        picture = self._remote if self._remote is not None else self._picture
        if not picture.isNull():
            tile = cover(picture, (rect.size() * ratio).toSize())
            painter.drawPixmap(rect, tile, QRectF(tile.rect()))
        elif logo:  # no preview available: the source's logo
            size = 32 if compact else 56
            tile = tile_pixmap(logo, size, ratio)
            lift = 6 if compact else 12
            centre = QRectF(
                rect.center().x() - size / 2,
                rect.center().y() - size / 2 - lift,
                size,
                size,
            )
            painter.drawPixmap(centre, tile, QRectF(tile.rect()))
        shade = QLinearGradient(0, rect.top(), 0, rect.bottom())
        shade.setColorAt(0.55, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 190))
        painter.fillRect(rect, shade)

        painter.setPen(QColor("white"))
        painter.setFont(
            sized_font(self, 10 if compact else 12.5, QFont.Weight.DemiBold)
        )
        margin = 6 if compact else 10
        bar = 20 if compact else 22
        bottom = QRectF(
            rect.left() + margin,
            rect.bottom() - bar - 8,
            rect.width() - 2 * margin,
            bar,
        )
        if logo:
            size = 12 if compact else 16
            tile = tile_pixmap(logo, size, ratio)
            badge = QRectF(bottom.left(), bottom.top() + (bar - size) / 2, size, size)
            painter.setBrush(QColor("white"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(badge, 4, 4)
            painter.drawPixmap(badge, tile, QRectF(tile.rect()))
            painter.setPen(QColor("white"))
        if not compact:
            painter.drawText(
                bottom.adjusted(22, 0, 0, 0),
                Qt.AlignmentFlag.AlignVCenter,
                self._entry.source,
            )
        painter.drawText(
            bottom,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            f"{self._entry.shown_at.astimezone():%H:%M}",
        )
        if self._current:
            width, height = (46, 18) if compact else (62, 22)
            badge = QRectF(rect.left() + 8, rect.top() + 8, width, height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("white"))
            painter.drawRoundedRect(badge, height / 2, height / 2)
            painter.setPen(QColor("#111116"))
            if compact:
                painter.setFont(sized_font(self, 9, QFont.Weight.DemiBold))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, _("Current"))


class HistoryPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(12)
        self._filter_source = ""  # the source filter, "" for all
        self.reload()

    def reload(self) -> None:
        while item := self._layout.takeAt(0):
            if widget := item.widget():
                widget.setParent(None)  # gone now, not at the next event loop
                widget.deleteLater()
        everything = history.entries()
        current = everything[0] if everything else None
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        present = sorted({entry.source for entry in everything})
        combo = combo_box()
        combo.addItem(_("All sources"), "")
        for name in present:
            combo.addItem(name, name)
        combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findData(self._filter_source)))
        combo.blockSignals(False)
        self._filter_source = combo.currentData() or ""
        combo.currentIndexChanged.connect(lambda _i, c=combo: self._set_filter(c))
        combo.setVisible(len(present) > 1)  # one source: no choice to make
        row.addWidget(combo)
        row.addStretch()
        clear = QPushButton(_("Clear history"))
        clear.setProperty("danger", True)
        clear.clicked.connect(self._clear)
        row.addWidget(clear)
        bar.setVisible(bool(everything))
        self._layout.addWidget(bar)
        entries = [
            entry
            for entry in everything
            if not self._filter_source or entry.source == self._filter_source
        ][:_SHOWN]
        if not entries:
            self._layout.addWidget(secondary(_("No wallpaper shown yet.")))
            return
        days: dict[date, list[history.Entry]] = {}
        for entry in entries:
            days.setdefault(entry.shown_at.astimezone().date(), []).append(entry)
        for day, shown in days.items():
            self._layout.addWidget(section_title(_day(day)))
            grid = QGridLayout()
            grid.setSpacing(12)
            for i, entry in enumerate(shown):
                tile = _Tile(entry, current=entry is current)
                grid.addWidget(tile, i // _COLUMNS, i % _COLUMNS)
            for column in range(_COLUMNS):  # equal columns, even on a short row
                grid.setColumnStretch(column, 1)
            box = QWidget()
            box.setLayout(grid)
            self._layout.addWidget(box)

    def _set_filter(self, combo: QComboBox) -> None:
        self._filter_source = combo.currentData() or ""
        self.reload()

    def _clear(self) -> None:
        answer = QMessageBox.question(
            self,
            "WallNext",
            _("Delete the whole history? This cannot be undone."),
        )
        if answer == QMessageBox.StandardButton.Yes:
            history.clear()
            self.reload()
