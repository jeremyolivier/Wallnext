"""Settings window, opened when wallnext is launched without a command."""

import sys

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from wallnext import config as cfg
from wallnext import i18n

# Before the gui modules: their module-level labels translate at import time.
i18n.init(cfg.load().language)

from wallnext.gui import theme
from wallnext.gui.widgets import ICONS, LOGO
from wallnext.gui.window import SettingsWindow

# Windows 11's own typeface, then Windows 10's.
_FONTS = ["Segoe UI Variable Text", "Segoe UI"]
_FONT_SIZE = 10

# The colors come from the palette, set by theme.apply_palette: palette(base)
# is behind the pages, alternate-base behind cards, button behind controls,
# highlight the accent, bright-text the danger color.
# Qt reads no data: URL in a stylesheet: its images are files, under @ICONS@.
_STYLE = """
    /* --- The pages, beside the navigation rail --- */
    #content {
        background: palette(base);
        border-top: 1px solid palette(mid);
        border-left: 1px solid palette(mid);
        border-top-left-radius: 12px;
    }
    #content QScrollArea, #content QScrollArea > QWidget > QWidget {
        background: transparent;
    }

    /* --- Buttons --- */
    QPushButton {
        background: palette(button);
        border: 1px solid palette(mid);
        border-radius: 10px;
        padding: 6px 14px;
        min-height: 20px;
    }
    QPushButton:hover {
        border-color: palette(highlight);
    }
    QPushButton:disabled {
        color: palette(placeholder-text);
        border-color: palette(mid);
    }
    QPushButton:flat {
        background: transparent;
        border: none;
    }
    QPushButton:flat:hover {
        background: palette(mid);
    }
    QPushButton[primary="true"] {
        background: palette(highlight);
        color: palette(highlighted-text);
        border: none;
        font-weight: 600;
    }
    QPushButton[danger="true"]:enabled {
        color: palette(bright-text);
    }
    QPushButton[danger="true"]:hover {
        border-color: palette(bright-text);
    }
    /* Toggle chips, e.g. Wallhaven's categories */
    QPushButton[chip="true"] {
        border-radius: 14px;
        padding: 4px 12px;
        background: transparent;
    }
    QPushButton[chip="true"]:checked {
        border-color: palette(highlight);
        color: palette(highlight);
    }

    /* --- Cards --- */
    #card {
        background: palette(alternate-base);
        border: 1px solid palette(mid);
        border-radius: 14px;
    }
    QFrame[frameShape="4"] {  /* separators */
        color: palette(mid);
        max-height: 1px;
    }
    QFrame#card QFrame[frameShape="4"] {
        margin: 0 16px;
    }
    /* A source of the edited feed (gui/feeds.py), its settings open or not */
    #sourceRow {
        background: palette(alternate-base);
        border: 1px solid palette(mid);
        border-radius: 14px;
    }
    #sourceRow[open="true"] {
        border-color: palette(highlight);
    }
    /* The offer to sync with GitHub (gui/sync.py), above the pages */
    #banner {
        background: palette(alternate-base);
        border-bottom: 1px solid palette(highlight);
    }
    #emptyFeed {
        border: 1px dashed palette(mid);
        border-radius: 14px;
    }

    /* --- Fields --- */
    QComboBox, QLineEdit, QSpinBox {
        background: palette(button);
        border: 1px solid palette(mid);
        border-radius: 8px;
        padding: 6px 10px;
        min-height: 20px;
    }
    QComboBox:hover, QLineEdit:hover, QLineEdit:focus,
    QSpinBox:hover, QSpinBox:focus {
        border-color: palette(highlight);
    }
    QComboBox {
        combobox-popup: 0;  /* a list under the field, not over it */
    }
    QComboBox:on {  /* open */
        border-color: palette(highlight);
    }
    QComboBox::drop-down {
        border: none;
        padding-right: 8px;
    }
    QComboBox::down-arrow {
        image: url(@ICONS@/chevron-down.svg);
        width: 12px;
        height: 12px;
    }
    /* A spin box paints its own frame; its inner field stays bare. */
    QSpinBox QLineEdit {
        background: transparent;
        border: none;
        padding: 0;
        min-height: 0;
    }
    QSpinBox::up-button, QSpinBox::down-button {
        background: transparent;
        border: none;
        width: 18px;
    }
    /* The list a combo box opens (see widgets.combo_box) */
    QComboBox QAbstractItemView {
        background: palette(button);
        border: 1px solid palette(mid);
        border-radius: 10px;
        padding: 4px;
        margin-top: 4px;  /* a gap under the field */
        outline: none;
    }
    QComboBox QAbstractItemView::item {
        min-height: 32px;
        padding: 0 10px;
        border-radius: 6px;
        color: palette(text);
    }
    QComboBox QAbstractItemView::item:hover {
        background: palette(mid);
    }
    QComboBox QAbstractItemView::item:selected {  /* the value, or keyboard focus */
        background: palette(mid);
        color: palette(highlight);
        font-weight: 600;
    }
    /* A name edited in place: a field only on hover or focus */
    QLineEdit[inline="true"] {
        background: transparent;
        border-color: transparent;
        font-size: 24px;
        font-weight: 600;
        padding: 2px 6px;
    }
    QLineEdit[inline="true"]:hover, QLineEdit[inline="true"]:focus {
        border-color: palette(highlight);
    }

    QLabel {
        background: transparent;
    }
    QLabel[danger="true"] {
        color: palette(bright-text);
    }
    QToolTip {
        background: palette(button);
        color: palette(text);
        border: 1px solid palette(mid);
        padding: 4px 8px;
    }

    /* --- Scroll bars --- */
    QScrollBar:vertical {
        background: transparent;
        width: 8px;
    }
    QScrollBar::handle:vertical {
        background: palette(mid);
        border-radius: 4px;
        min-height: 20px;
    }
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page,
    QScrollBar::sub-page {
        border: none;
        background: none;
    }
"""


def run(page: str | None = None) -> None:
    app = QApplication(sys.argv)
    app.setApplicationDisplayName("WallNext")
    app.setDesktopFileName("wallnext")  # Linux: its menu entry, for the icon
    app.setWindowIcon(QIcon(str(LOGO)))
    # Fusion paints with the palette; the native style ignores parts of it.
    app.setStyle("Fusion")
    family = next((f for f in _FONTS if f in QFontDatabase.families()), None)
    if family:
        app.setFont(QFont(family, _FONT_SIZE))
    app.setStyleSheet(_STYLE.replace("@ICONS@", ICONS.as_posix()))
    theme.apply(cfg.load().theme)
    window = SettingsWindow(page)
    window.showMaximized()
    app.exec()
