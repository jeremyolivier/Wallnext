"""Widgets Qt does not ship."""

import threading
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
    SignalInstance,
)
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QFontDatabase,
    QIcon,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from wallnext.exceptions import WallnextError
from wallnext.gui import theme
from wallnext.i18n import _
from wallnext.system import screensaver

ICONS = Path(__file__).with_name("icons")
LOGO = ICONS / "wallnext.svg"  # the app's own
# Windows 11's icon font, then Windows 10's (same code points for ours), then our
# own where both are missing (Linux), made by scripts/icon_font.py.
_ICON_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets", "WallNext Icons"]
_OWN_ICON_FONT = ICONS / "wallnext-icons.ttf"
# The screens a feed is shown on, by their settings field: name and icon
# (Segoe Fluent Icons: TVMonitor, Lock, Slideshow).
SCREENS = {
    "wallpaper_feed": (_("Desktop"), "\ue7f4"),
    "lockscreen_feed": (_("Lock screen"), "\ue72e"),
    "screensaver_feed": (_("Screensaver"), "\ue786"),
}
if not screensaver.SUPPORTED:
    del SCREENS["screensaver_feed"]


def in_background(work: Callable[[], object], done: SignalInstance) -> None:
    """Run `work` off the UI thread, then emit `done` with its result or error."""

    def run() -> None:
        try:
            done.emit(work())
        except WallnextError as e:
            done.emit(e)

    threading.Thread(target=run, daemon=True).start()


def sized_font(widget: QWidget, pixels: float, weight: QFont.Weight) -> QFont:
    font = QFont(widget.font())
    font.setPixelSize(round(pixels))
    font.setWeight(weight)
    return font


@cache
def icon_family() -> str:
    """The icon font to draw glyphs with. Needs the QApplication."""
    installed = QFontDatabase.families()
    if not any(family in installed for family in _ICON_FONTS):
        QFontDatabase.addApplicationFont(str(_OWN_ICON_FONT))
        installed = QFontDatabase.families()
    return next((family for family in _ICON_FONTS if family in installed), "")


def icon_font(pixels: int) -> QFont:
    font = QFont(icon_family()) if icon_family() else QFont()
    font.setPixelSize(pixels)
    return font


def cover(picture: QPixmap, size: QSize) -> QPixmap:
    """`picture` scaled to fill `size`, then centre-cropped."""
    scaled = picture.scaled(
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    return scaled.copy(
        (scaled.width() - size.width()) // 2,
        (scaled.height() - size.height()) // 2,
        size.width(),
        size.height(),
    )


# --- text ------------------------------------------------------------------


def section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setFont(sized_font(label, 15, QFont.Weight.DemiBold))
    return label


def page_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setFont(sized_font(label, 22, QFont.Weight.DemiBold))
    return label


def secondary(text: str) -> QLabel:
    """Smaller, dimmed text under a setting's name."""
    label = QLabel(text, wordWrap=True)
    label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    label.setTextFormat(Qt.TextFormat.AutoText)  # rich text when given a link
    return label


def stacked(*widgets: QWidget, spacing: int = 6) -> QWidget:
    """Widgets stacked vertically, e.g. a name above its summary."""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for widget in widgets:
        layout.addWidget(widget)
    return box


# --- cards -----------------------------------------------------------------


class Card(QFrame):
    """A rounded panel of setting rows, divided by thin lines (Windows 11 style)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")  # styled in gui/__init__.py
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._rows = 0

    def add_row(self, main: QWidget, *controls: QWidget | None) -> None:
        """A row: `main` on the left, `controls` (None ones skipped) on the right."""
        if self._rows:
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            self._layout.addWidget(line)
        self._rows += 1
        row = QHBoxLayout()
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(12)
        row.addWidget(main, 1)
        for control in controls:
            if control:
                row.addWidget(control, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._layout.addLayout(row)


class _Band(QWidget):
    """The picture strip on top of a BandCard, with its icon and title."""

    HEIGHT = 84

    def __init__(self, glyph: str, title: str) -> None:
        super().__init__()
        self.setFixedHeight(self.HEIGHT)
        self._glyph, self._title = glyph, title
        self._pictures: list[QPixmap] = []
        self._paths: list[Path] = []
        self.corner = ""  # big light text on the right, e.g. a clock

    def set_pictures(self, paths: list[Path]) -> None:
        if paths == self._paths:
            return  # polled: loading big pictures again would be slow
        self._paths = paths
        self._pictures = [QPixmap(str(p)) for p in paths if p.exists()]
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        clip = QPainterPath()  # the card's rounded top corners
        clip.addRoundedRect(rect.adjusted(0, 0, 0, 16), 13, 13)
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor("#2A2A31"))
        # One picture fills the band; several share it side by side.
        if self._pictures:
            width = self.width() / len(self._pictures)
            ratio = self.devicePixelRatioF()
            for i, picture in enumerate(self._pictures):
                target = QRectF(i * width, 0, width, self.height())
                tile = cover(picture, (target.size() * ratio).toSize())
                painter.drawPixmap(target, tile, QRectF(tile.rect()))
        shade = QLinearGradient(0, 0, rect.width(), 0)
        shade.setColorAt(0, QColor(0, 0, 0, 178))
        shade.setColorAt(1, QColor(0, 0, 0, 25))
        painter.fillRect(rect, shade)

        painter.setPen(QColor("white"))
        painter.setFont(icon_font(22))
        painter.drawText(
            QRectF(16, 0, 24, self.height()), Qt.AlignmentFlag.AlignCenter, self._glyph
        )
        painter.setFont(sized_font(self, 15, QFont.Weight.DemiBold))
        painter.drawText(
            rect.adjusted(50, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self._title
        )
        if self.corner:
            painter.setFont(sized_font(self, 24, QFont.Weight.Light))
            painter.drawText(
                rect.adjusted(0, 0, -16, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                self.corner,
            )


class BandCard(Card):
    """A card for one screen: a picture band with its name, then setting rows."""

    def __init__(self, glyph: str, title: str, corner: QWidget | None = None) -> None:
        super().__init__()
        self.band = _Band(glyph, title)
        if corner:  # e.g. a toggle, over the band's right end
            overlay = QHBoxLayout(self.band)
            overlay.setContentsMargins(16, 0, 16, 0)
            overlay.addStretch()
            overlay.addWidget(corner)
        self._layout.addWidget(self.band)
        self._layout.addSpacing(4)


# --- source logos ----------------------------------------------------------


def _main_color(image: QImage) -> QColor:
    """The average color of a logo's visible pixels."""
    small = image.scaled(16, 16).convertToFormat(QImage.Format.Format_ARGB32)
    red = green = blue = weight = 0
    for x in range(small.width()):
        for y in range(small.height()):
            pixel = small.pixelColor(x, y)
            alpha = pixel.alphaF()
            red += pixel.red() * alpha
            green += pixel.green() * alpha
            blue += pixel.blue() * alpha
            weight += alpha
    if not weight:
        return QColor("gray")
    return QColor(round(red / weight), round(green / weight), round(blue / weight))


def _trimmed(image: QImage) -> QImage:
    """The image without its transparent margins (some logos sit in a big square)."""
    columns = [
        x
        for x in range(image.width())
        if any(image.pixelColor(x, y).alpha() for y in range(image.height()))
    ]
    rows = [
        y
        for y in range(image.height())
        if any(image.pixelColor(x, y).alpha() for x in range(image.width()))
    ]
    if not columns or not rows:
        return image
    return image.copy(
        columns[0], rows[0], columns[-1] - columns[0] + 1, rows[-1] - rows[0] + 1
    )


def tile_pixmap(logo: str, size: int, ratio: float) -> QPixmap:
    """A source's logo on a rounded tile, tinted with the logo's own color."""
    picture = _trimmed(QIcon(str(ICONS / logo)).pixmap(QSize(96, 96)).toImage())
    # Wide logos (NASA's) may use more of the tile's width than square ones.
    room = QSize(round(size * 0.78), round(size * 0.56))
    picture = QPixmap.fromImage(
        picture.scaled(
            room * ratio,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )
    width, height = picture.width() / ratio, picture.height() / ratio
    tint = _main_color(picture.toImage())
    tint.setAlphaF(0.16)

    tile = QPixmap(QSize(size, size) * ratio)
    tile.setDevicePixelRatio(ratio)
    tile.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tile)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(tint)
    painter.drawRoundedRect(QRectF(0, 0, size, size), size / 4.5, size / 4.5)
    target = QRectF((size - width) / 2, (size - height) / 2, width, height)
    painter.drawPixmap(target, picture, QRectF(picture.rect()))
    painter.end()
    return tile


def source_tile(logo: str, size: int = 36) -> QLabel:
    label = QLabel()
    label.setPixmap(tile_pixmap(logo, size, label.devicePixelRatioF()))
    label.setFixedSize(size, size)
    return label


def row_text(title: str, subtitle: str | QLabel = "", logo: str = "") -> QWidget:
    """The left side of a setting row: an optional logo, a title, a description."""
    text = QLabel(title)
    note = secondary(subtitle) if isinstance(subtitle, str) and subtitle else subtitle
    column = stacked(text, note) if isinstance(note, QLabel) else text
    if not logo:
        return column
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)
    layout.addWidget(source_tile(logo))
    layout.addWidget(column, 1)
    return box


def glyph_icon(glyph: str, widget: QWidget, color: str | None = None) -> QIcon:
    """An icon drawn from the icon font, in `color` or the text color."""
    ratio = widget.devicePixelRatioF()
    pixmap = QPixmap(QSize(20, 20) * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setFont(icon_font(16))
    painter.setPen(
        QColor(color)
        if color
        else widget.palette().color(QPalette.ColorRole.WindowText)
    )
    painter.drawText(QRectF(0, 0, 20, 20), Qt.AlignmentFlag.AlignCenter, glyph)
    painter.end()
    return QIcon(pixmap)


def combo_box() -> QComboBox:
    """A combo box whose list follows the stylesheet, with rounded corners.

    Qt's own combo delegate ignores the stylesheet's ::item rules, and the
    list's window is square behind its rounded border.
    """
    combo = QComboBox()
    combo.setItemDelegate(QStyledItemDelegate(combo))
    popup = combo.view().window()
    popup.setWindowFlags(
        popup.windowFlags()
        | Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.NoDropShadowWindowHint
    )
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    return combo


# --- the hero --------------------------------------------------------------


class Hero(QWidget):
    """The current wallpaper, big, with what it is and what to do with it.

    Its buttons (`view`, `next`) are real widgets; the rest is painted.
    """

    # Wide like a screen, within bounds: a band on a laptop, big on a large one.
    _MIN_HEIGHT, _MAX_HEIGHT = 388, 680

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(self._MIN_HEIGHT)
        self._picture = QPixmap()
        self._path: Path | None = None
        self._scaled = QPixmap()  # the picture covering the current size
        self.pill = ""  # top left, e.g. "On your desktop · from feed Default"
        self.logo = ""  # the source's, in gui/icons
        self.caption = ""  # e.g. "Wallhaven · 3840 × 2160"
        self.title = ""  # the picture's own name
        self._opacity = 1.0
        self._fade = QVariantAnimation(self, duration=350)
        self._fade.valueChanged.connect(self._set_opacity)

        # Over a photo: the same colors on a light or a dark theme.
        self.view = QPushButton()
        self.view.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.14); color: white;"
            " border: none; border-radius: 10px; padding: 0 16px; min-height: 40px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.22); }"
        )
        self.next = QPushButton()
        self.next.setStyleSheet(
            "QPushButton { background: white; color: #111116; border: none;"
            " border-radius: 10px; padding: 0 18px; min-height: 40px;"
            " font-weight: 600; }"
            "QPushButton:hover { background: #D9F6EF; }"
            "QPushButton:disabled { background: rgba(255,255,255,0.7); }"
        )
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.view)
        buttons.addWidget(self.next)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch()
        layout.addLayout(buttons)

    def resizeEvent(self, event: QResizeEvent) -> None:
        # Its height follows its width (its width never follows its height).
        height = round(event.size().width() * 9 / 21)
        self.setFixedHeight(min(self._MAX_HEIGHT, max(self._MIN_HEIGHT, height)))
        super().resizeEvent(event)

    def set_picture(self, path: Path | None) -> QSize:
        """Show `path`; returns its size in pixels (empty without one)."""
        if path != self._path:
            self._path = path
            self._picture = QPixmap(str(path)) if path and path.exists() else QPixmap()
            self._scaled = QPixmap()
            self.update()
        return self._picture.size()

    def set_busy(self, busy: bool) -> None:
        """Fade the picture while a new one is fetched."""
        self._fade.setStartValue(self._opacity)
        self._fade.setEndValue(0.45 if busy else 1.0)
        self._fade.start()

    def _set_opacity(self, value: float) -> None:
        self._opacity = value
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, 16, 16)
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor("#101014"))
        if not self._picture.isNull():
            target = self.size() * self.devicePixelRatioF()
            if self._scaled.size() != target:
                self._scaled = cover(self._picture, target)
            painter.setOpacity(self._opacity)
            painter.drawPixmap(rect, self._scaled, QRectF(self._scaled.rect()))
            painter.setOpacity(1)
        shade = QLinearGradient(0, 0, 0, rect.height())
        shade.setColorAt(0, QColor(0, 0, 0, 89))
        shade.setColorAt(0.3, QColor(0, 0, 0, 0))
        shade.setColorAt(0.5, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 184))
        painter.fillRect(rect, shade)
        if self.pill:
            self._paint_pill(painter)
        self._paint_caption(painter, rect)

    def _paint_pill(self, painter: QPainter) -> None:
        painter.setFont(sized_font(self, 12.5, QFont.Weight.Normal))
        width = painter.fontMetrics().horizontalAdvance(self.pill) + 24
        pill = QRectF(16, 16, width, 28)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 115))
        painter.drawRoundedRect(pill, 14, 14)
        painter.setPen(QColor("white"))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, self.pill)

    def _paint_caption(self, painter: QPainter, rect: QRectF) -> None:
        bottom = rect.bottom() - 24
        painter.setPen(QColor("white"))
        painter.setFont(sized_font(self, 26, QFont.Weight.DemiBold))
        title_height = painter.fontMetrics().height()
        painter.drawText(
            QRectF(24, bottom - title_height, rect.width() / 2, title_height),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.title,
        )
        line = QRectF(24, bottom - title_height - 26, rect.width() / 2, 20)
        if self.logo:
            tile = tile_pixmap(self.logo, 18, self.devicePixelRatioF())
            painter.setBrush(QColor("white"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(24, line.top() + 1, 18, 18), 4, 4)
            painter.drawPixmap(
                QRectF(24, line.top() + 1, 18, 18), tile, QRectF(tile.rect())
            )
            line.adjust(26, 0, 0, 0)
        painter.setPen(QColor(255, 255, 255, 220))
        painter.setFont(sized_font(self, 13, QFont.Weight.Normal))
        painter.drawText(line, Qt.AlignmentFlag.AlignVCenter, self.caption)


# --- controls --------------------------------------------------------------


class Toggle(QAbstractButton):
    """An on/off switch, Windows 11 style."""

    def __init__(self) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(40, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._knob = 0.0  # 0 off, 1 on
        self._slide = QVariantAnimation(self, duration=200)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._move)
        self.toggled.connect(self._animate)

    def setChecked(self, checked: bool) -> None:
        super().setChecked(checked)
        self._slide.stop()
        self._move(1.0 if checked else 0.0)  # set from code: no animation

    def _animate(self, on: bool) -> None:
        self._slide.setStartValue(self._knob)
        self._slide.setEndValue(1.0 if on else 0.0)
        self._slide.start()

    def _move(self, value: float) -> None:
        self._knob = value
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.accent if self.isChecked() else colors.track)
        painter.drawRoundedRect(QRectF(0, 0, 40, 20), 10, 10)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(3 + self._knob * 20, 3, 14, 14))
        if self.hasFocus():
            painter.setPen(QPen(colors.accent, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(0.75, 0.75, 38.5, 18.5), 9.25, 9.25)


class Segmented(QWidget):
    """A row of mutually exclusive choices, the chosen one filled."""

    changed = Signal(object)  # the chosen value

    def __init__(self, choices: dict[Any, str]) -> None:
        super().__init__()
        self._choices = list(choices.items())
        self._index = -1
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def value(self) -> object:
        return self._choices[self._index][0] if self._index >= 0 else None

    def set_value(self, value: object) -> None:
        """Choose `value` (none if it is not a choice), without `changed`."""
        values = [v for v, _ in self._choices]
        self._index = values.index(value) if value in values else -1
        self.update()

    def _choose(self, index: int) -> None:
        if index != self._index and 0 <= index < len(self._choices):
            self._index = index
            self.update()
            self.changed.emit(self.value())

    def _rects(self) -> list[QRectF]:
        metrics = self.fontMetrics()
        rects, x = [], 3.0
        for _value, text in self._choices:
            width = metrics.horizontalAdvance(text) + 24
            rects.append(QRectF(x, 3, width, self.height() - 6))
            x += width
        return rects

    def sizeHint(self) -> QSize:
        metrics = self.fontMetrics()
        width = sum(metrics.horizontalAdvance(t) + 24 for _, t in self._choices)
        return QSize(width + 6, metrics.height() + 18)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        for i, rect in enumerate(self._rects()):
            if rect.contains(event.position()):
                self._choose(i)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step:
            self._choose(max(0, self._index) + step)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.colors()
        text = self.palette().color(QPalette.ColorRole.WindowText)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 64))
        # Only behind the choices, if a layout made the widget wider.
        track = QRectF(0, 0, self.sizeHint().width(), self.height())
        painter.drawRoundedRect(track, 10, 10)
        for i, (rect, (_value, label)) in enumerate(zip(self._rects(), self._choices)):
            if i == self._index:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(colors.accent)
                painter.drawRoundedRect(rect, 7, 7)
                if self.hasFocus():
                    painter.setPen(QPen(text, 1))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            painter.setPen(colors.on_accent if i == self._index else text)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)


class Stepper(QWidget):
    """A number between − and + buttons, e.g. "− 10 min +"."""

    changed = Signal(int)

    def __init__(self, value: int, minimum: int, maximum: int, suffix: str) -> None:
        super().__init__()
        self._value, self._min, self._max, self._suffix = (
            value,
            minimum,
            maximum,
            suffix,
        )
        minus, plus = QPushButton("−"), QPushButton("+")
        for button in (minus, plus):
            button.setFlat(True)
            button.setFixedWidth(32)
            button.setAutoRepeat(True)
        minus.clicked.connect(lambda: self._step(-1))
        plus.clicked.connect(lambda: self._step(1))
        self._label = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self._label.setMinimumWidth(56)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(minus)
        layout.addWidget(self._label)
        layout.addWidget(plus)
        self._show()

    def value(self) -> int:
        return self._value

    def _step(self, delta: int) -> None:
        value = min(self._max, max(self._min, self._value + delta))
        if value != self._value:
            self._value = value
            self._show()
            self.changed.emit(value)

    def _show(self) -> None:
        self._label.setText(f"{self._value} {self._suffix}")


class StatusIcon(QWidget):
    """A spinning circle while busy, then a green check or a red cross.

    Always takes its room, even when empty, so the row does not shift.
    """

    _SIZE = 20

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(self._SIZE, self._SIZE)
        self._state = ""  # "", "busy", "ok" or "error"
        self._angle = 0
        self._spin = QTimer(self, interval=16)
        self._spin.timeout.connect(self._turn)

    def clear(self) -> None:
        self._show("")

    def busy(self) -> None:
        self._show("busy")

    def ok(self, tooltip: str = "") -> None:
        self._show("ok", tooltip)

    def error(self, tooltip: str) -> None:
        self._show("error", tooltip)

    def _show(self, state: str, tooltip: str = "") -> None:
        self._state = state
        self.setToolTip(tooltip)
        self.setAccessibleDescription(tooltip)
        if state == "busy":
            self._spin.start()
        else:
            self._spin.stop()
        self.update()

    def _turn(self) -> None:
        self._angle = (self._angle + 8) % 360
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._state:
            return
        colors = theme.colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(2.5, 2.5, self._SIZE - 5, self._SIZE - 5)
        if self._state == "busy":
            pen = QPen(colors.accent, 2.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            # Qt angles are in 1/16 degree, counterclockwise.
            painter.drawArc(box, -self._angle * 16, 270 * 16)
            return
        ok = self._state == "ok"
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.success if ok else colors.danger)
        painter.drawEllipse(QRectF(0, 0, self._SIZE, self._SIZE))
        pen = QPen(colors.on_accent, 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        if ok:
            painter.drawPolyline(
                [QPointF(5.5, 10.5), QPointF(8.5, 13.5), QPointF(14.5, 7)]
            )
        else:
            painter.drawLine(QPointF(7, 7), QPointF(13, 13))
            painter.drawLine(QPointF(13, 7), QPointF(7, 13))


# --- navigation ------------------------------------------------------------


class _NavItem(QAbstractButton):
    """A page in the navigation rail: icon and title, a bar when current."""

    def __init__(self, title: str, glyph: str) -> None:
        super().__init__()
        self.setText(title)
        self._glyph = glyph
        self.setCheckable(True)
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ring = False  # focused by keyboard: Qt also focuses it on start

    def focusInEvent(self, event: QFocusEvent) -> None:
        self._ring = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
        )
        super().focusInEvent(event)

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.colors()
        text = self.palette().color(QPalette.ColorRole.WindowText)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        if self.isChecked() or self.underMouse():
            fill = QColor(text)
            fill.setAlphaF(0.08 if self.isChecked() else 0.06)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 8, 8)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colors.accent)
            painter.drawRoundedRect(QRectF(0, 12, 3, rect.height() - 24), 1.5, 1.5)
        if self.hasFocus() and self._ring:
            painter.setPen(QPen(colors.accent, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 7, 7)
        if not self.isChecked():
            text.setAlphaF(0.78)
        painter.setPen(text)
        painter.setFont(icon_font(18))
        painter.drawText(
            QRectF(12, 0, 20, rect.height()), Qt.AlignmentFlag.AlignCenter, self._glyph
        )
        painter.setFont(sized_font(self, 14, QFont.Weight.Normal))
        painter.drawText(
            rect.adjusted(44, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text()
        )


class StatusChip(QWidget):
    """At the bottom of the rail: whether the wallpaper changes by itself."""

    def __init__(self) -> None:
        super().__init__()
        self._on = False
        self._title = self._subtitle = ""
        self.setFixedHeight(58)

    def set_status(self, on: bool, title: str, subtitle: str) -> None:
        self._on, self._title, self._subtitle = on, title, subtitle
        self.setToolTip(f"{title}\n{subtitle}")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.colors()
        text = self.palette().color(QPalette.ColorRole.WindowText)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        fill, border = QColor(text), QColor(text)
        fill.setAlphaF(0.04)
        border.setAlphaF(0.06)
        painter.setPen(border)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.success if self._on else colors.off)
        painter.drawEllipse(QRectF(12, 15, 8, 8))
        painter.setPen(text)
        painter.setFont(sized_font(self, 12.5, QFont.Weight.Normal))
        painter.drawText(
            QRectF(28, 8, rect.width() - 36, 20),
            Qt.AlignmentFlag.AlignVCenter,
            painter.fontMetrics().elidedText(
                self._title, Qt.TextElideMode.ElideRight, int(rect.width() - 36)
            ),
        )
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.setFont(sized_font(self, 11.5, QFont.Weight.Normal))
        painter.drawText(
            QRectF(28, 28, rect.width() - 36, 20),
            Qt.AlignmentFlag.AlignVCenter,
            self._subtitle,
        )


# Settings rows wider than this are hard to scan: label and control drift apart.
_READABLE_WIDTH = 960


class Navigation(QWidget):
    """Pages listed in a rail on the left, the current one on the right."""

    def __init__(self) -> None:
        super().__init__()
        self._titles: list[str] = []
        self._items = QButtonGroup(self)
        self._pages = QStackedWidget()
        self._pages.setObjectName("content")  # styled in gui/__init__.py
        self._items.idClicked.connect(self._pages.setCurrentIndex)

        self._rail = QVBoxLayout()
        self._rail.setContentsMargins(10, 8, 10, 14)
        self._rail.setSpacing(2)
        self._rail.addStretch()
        brand = QWidget()
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(8, 8, 8, 18)
        brand_layout.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(QIcon(str(LOGO)).pixmap(QSize(32, 32), mark.devicePixelRatioF()))
        name = QLabel("WallNext")
        name.setStyleSheet("font-size: 18px; font-weight: 700; letter-spacing: 0.2px;")
        brand_layout.addWidget(mark)
        brand_layout.addWidget(name)
        brand_layout.addStretch()
        self._rail.insertWidget(0, brand)
        rail = QWidget()
        rail.setFixedWidth(232)
        rail.setLayout(self._rail)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(rail)
        layout.addWidget(self._pages, 1)

    def add_footer(self, widget: QWidget) -> None:
        """A widget at the bottom of the rail."""
        self._rail.addWidget(widget)

    def select(self, title: str) -> None:
        """Show the page titled `title`."""
        if title in self._titles:
            index = self._titles.index(title)
            self._items.button(index).setChecked(True)
            self._pages.setCurrentIndex(index)

    def select_index(self, index: int) -> None:
        """Show the page at `index`, in add_page order."""
        if 0 <= index < len(self._titles):
            self.select(self._titles[index])

    def current_index(self) -> int:
        """The visible page's index, in add_page order."""
        return self._pages.currentIndex()

    def add_page(
        self,
        title: str,
        glyph: str,
        *sections: QWidget,
        fill: bool = False,
        width: int | None = _READABLE_WIDTH,
        heading: bool = True,
    ) -> None:
        """A page titled `title`, its sections stacked from the top.

        A page may keep a readable `width`; a `fill` page gives its last section
        the height left. Without `heading`, the page shows its title itself.
        """
        index = len(self._titles)
        self._titles.append(title)
        item = _NavItem(title, glyph)
        self._items.addButton(item, index)
        self._rail.insertWidget(index + 1, item)  # below the brand, above the stretch
        if index == 0:
            item.setChecked(True)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(16)
        if heading:
            layout.addWidget(page_title(title))
        for section in sections:
            layout.addWidget(section)
        if fill:
            layout.setStretch(layout.count() - 1, 1)
        else:
            layout.addStretch()
        if width:
            page.setMaximumWidth(width)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        self._pages.addWidget(scroll)


def restyle(root: QWidget) -> None:
    """Re-apply stylesheets under `root`, after the light/dark theme changed.

    Qt resolves palette() in stylesheets once: setting them again picks up the
    new colors.
    """
    app = QApplication.instance()
    assert isinstance(app, QApplication)  # restyle is only called on a live app
    if sheet := app.styleSheet():  # the app-wide one, see gui/__init__.py
        app.setStyleSheet("")
        app.setStyleSheet(sheet)
    for widget in [root, *root.findChildren(QWidget)]:
        if sheet := widget.styleSheet():
            widget.setStyleSheet("")
            widget.setStyleSheet(sheet)
