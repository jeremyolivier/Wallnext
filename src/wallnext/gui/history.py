"""The History page: past wallpapers by day, as tiles that open their page."""

from datetime import date, datetime, timedelta

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QGridLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from wallnext import history, sources
from wallnext.gui.sources import SOURCES
from wallnext.gui.widgets import (
    cover,
    secondary,
    section_title,
    sized_font,
    tile_pixmap,
)

# Enough to look back a few days, without loading hundreds of pictures.
_SHOWN = 48
_COLUMNS = 4
# A source's logo, by the name history records (the source class's name).
_LOGOS = {sources.SOURCES[s.key].name: s.logo for s in SOURCES}


def _day(day: date) -> str:
    today = datetime.now().astimezone().date()
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return f"{day:%A %d %B}"


class _Tile(QAbstractButton):
    """A past wallpaper: its picture, its source and time; a click opens its page."""

    def __init__(self, entry: history.Entry, current: bool) -> None:
        super().__init__()
        self._entry, self._current = entry, current
        path = entry.thumbnail_path()
        self._picture = QPixmap(str(path)) if path and path.exists() else QPixmap()
        self.setToolTip(entry.url)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(entry.url)))

    def heightForWidth(self, width: int) -> int:
        return round(width * 10 / 16) + 2  # 16:10, and room to lift on hover

    def sizeHint(self) -> QSize:
        return QSize(240, self.heightForWidth(240))

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lift = 0 if self.underMouse() else 2
        rect = QRectF(0, lift, self.width(), self.height() - 2)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 10, 10)
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor("#2A2A31"))
        logo = _LOGOS.get(self._entry.source)
        ratio = self.devicePixelRatioF()
        if not self._picture.isNull():
            tile = cover(self._picture, (rect.size() * ratio).toSize())
            painter.drawPixmap(rect, tile, QRectF(tile.rect()))
        elif logo:  # recorded before thumbnails were kept: the source's logo
            tile = tile_pixmap(logo, 56, ratio)
            centre = QRectF(rect.center().x() - 28, rect.center().y() - 40, 56, 56)
            painter.drawPixmap(centre, tile, QRectF(tile.rect()))
        shade = QLinearGradient(0, rect.top(), 0, rect.bottom())
        shade.setColorAt(0.55, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 190))
        painter.fillRect(rect, shade)

        painter.setPen(QColor("white"))
        painter.setFont(sized_font(self, 12.5, QFont.Weight.DemiBold))
        bottom = QRectF(rect.left() + 10, rect.bottom() - 30, rect.width() - 20, 22)
        if logo:
            tile = tile_pixmap(logo, 16, ratio)
            badge = QRectF(bottom.left(), bottom.top() + 3, 16, 16)
            painter.setBrush(QColor("white"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(badge, 4, 4)
            painter.drawPixmap(badge, tile, QRectF(tile.rect()))
            painter.setPen(QColor("white"))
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
            badge = QRectF(rect.left() + 8, rect.top() + 8, 62, 22)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("white"))
            painter.drawRoundedRect(badge, 11, 11)
            painter.setPen(QColor("#111116"))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "Current")


class HistoryPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(12)
        self.reload()

    def reload(self) -> None:
        while item := self._layout.takeAt(0):
            widget = item.widget()
            widget.setParent(None)  # gone now, not at the next event loop
            widget.deleteLater()
        entries = history.entries()[:_SHOWN]
        if not entries:
            self._layout.addWidget(secondary("No wallpaper shown yet."))
            return
        days: dict[date, list[history.Entry]] = {}
        for entry in entries:
            days.setdefault(entry.shown_at.astimezone().date(), []).append(entry)
        for day, shown in days.items():
            self._layout.addWidget(section_title(_day(day)))
            grid = QGridLayout()
            grid.setSpacing(12)
            for i, entry in enumerate(shown):
                tile = _Tile(entry, current=entry is entries[0])
                grid.addWidget(tile, i // _COLUMNS, i % _COLUMNS)
            for column in range(_COLUMNS):  # equal columns, even on a short row
                grid.setColumnStretch(column, 1)
            box = QWidget()
            box.setLayout(grid)
            self._layout.addWidget(box)
