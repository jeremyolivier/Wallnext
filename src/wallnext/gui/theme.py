"""Light or dark: follow the system, or force one. And the colors of each."""

import ctypes
import sys
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from wallnext.i18n import _

LABELS = {"system": _("System"), "light": _("Light"), "dark": _("Dark")}
_SCHEMES = {
    "system": Qt.ColorScheme.Unknown,
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}


@dataclass(frozen=True)
class Colors:
    """The design's colors. The stylesheet reads them through the palette."""

    window: QColor  # behind the navigation rail
    content: QColor  # behind the pages
    card: QColor
    control: QColor  # buttons, fields
    border: QColor
    text: QColor
    secondary: QColor
    disabled: QColor
    accent: QColor
    on_accent: QColor  # text on the accent
    danger: QColor
    success: QColor
    off: QColor  # the dot of something turned off
    track: QColor  # an off toggle, an empty progress bar


DARK = Colors(
    window=QColor("#16161B"),
    content=QColor("#1B1B21"),
    card=QColor("#222228"),
    control=QColor("#2A2A31"),
    border=QColor("#33333B"),
    text=QColor("#F2F2F5"),
    secondary=QColor("#A1A1AC"),
    disabled=QColor("#6C6C78"),
    accent=QColor("#35D6B7"),
    on_accent=QColor("#08243B"),
    danger=QColor("#FF9A8F"),
    success=QColor("#5FD39A"),
    off=QColor("#7C7C88"),
    track=QColor(255, 255, 255, 41),
)
# Not designed: the same roles on Windows 11's light surfaces.
LIGHT = Colors(
    window=QColor("#EEEEF2"),
    content=QColor("#F7F7F9"),
    card=QColor("#FFFFFF"),
    control=QColor("#FFFFFF"),
    border=QColor("#DEDEE4"),
    text=QColor("#1B1B1F"),
    secondary=QColor("#5F5F6B"),
    disabled=QColor("#A0A0AA"),
    accent=QColor("#087E78"),
    on_accent=QColor("#FFFFFF"),
    danger=QColor("#C42B1C"),
    success=QColor("#0F7B0F"),
    off=QColor("#8A8A94"),
    track=QColor(0, 0, 0, 46),
)


def _dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def colors() -> Colors:
    """The colors of the theme shown now."""
    return DARK if _dark() else LIGHT


def apply(theme: str) -> None:
    """Show the `theme` ("system", "light" or "dark") in the whole app."""
    QGuiApplication.styleHints().setColorScheme(_SCHEMES[theme])
    apply_palette()


def apply_palette() -> None:
    """Paint Qt's palette with the colors of the scheme shown now.

    Called again when the system switches between light and dark.
    """
    c = colors()
    roles = {
        QPalette.ColorRole.Window: c.window,
        QPalette.ColorRole.Base: c.content,
        QPalette.ColorRole.AlternateBase: c.card,
        QPalette.ColorRole.Button: c.control,
        QPalette.ColorRole.Mid: c.border,
        QPalette.ColorRole.Midlight: c.border,
        QPalette.ColorRole.Dark: c.window,
        QPalette.ColorRole.WindowText: c.text,
        QPalette.ColorRole.Text: c.text,
        QPalette.ColorRole.ButtonText: c.text,
        QPalette.ColorRole.PlaceholderText: c.secondary,
        QPalette.ColorRole.Highlight: c.accent,
        QPalette.ColorRole.HighlightedText: c.on_accent,
        QPalette.ColorRole.Link: c.accent,
        QPalette.ColorRole.BrightText: c.danger,  # read as palette(bright-text)
        QPalette.ColorRole.ToolTipBase: c.control,
        QPalette.ColorRole.ToolTipText: c.text,
    }
    palette = QPalette()
    for role, color in roles.items():
        palette.setColor(role, color)
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, c.disabled)
    QApplication.setPalette(palette)


# DwmSetWindowAttribute: Windows 11 draws the title bar in these colors.
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_CAPTION_COLOR = 35


def style_title_bar(window: QWidget) -> None:
    """Blend the native title bar into the window's own background.

    Windows only: on Linux the desktop draws the title bar in its own colors.
    """
    if sys.platform != "win32":
        return
    hwnd = int(window.winId())
    dwm = ctypes.windll.dwmapi
    dark = ctypes.c_int(1 if _dark() else 0)
    dwm.DwmSetWindowAttribute(
        hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), ctypes.sizeof(dark)
    )
    color = colors().window
    colorref = ctypes.c_uint(color.red() | color.green() << 8 | color.blue() << 16)
    dwm.DwmSetWindowAttribute(
        hwnd, _DWMWA_CAPTION_COLOR, ctypes.byref(colorref), ctypes.sizeof(colorref)
    )
