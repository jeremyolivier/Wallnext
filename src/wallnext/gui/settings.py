"""The Settings page: theme, accounts, the app's files, and about."""

import importlib.metadata
import sys
from collections.abc import Callable

import pywintypes
import win32api
from PySide6.QtCore import QSize, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wallnext import config as cfg
from wallnext import notices
from wallnext.gui import theme
from wallnext.gui.sources import SOURCES, WallhavenAccount
from wallnext.gui.widgets import (
    LOGO,
    Card,
    Segmented,
    glyph_icon,
    row_text,
    secondary,
    section_title,
)

# What %APPDATA%\wallnext holds, as the README lists it.
_FILES = {
    "config.toml": "Settings and feeds",
    "history.jsonl": "Past wallpapers, with their web address",
    "history\\": "A thumbnail of each past wallpaper",
    "wallnext.log": "Log of the scheduled changes",
    "wallpapers\\": "The current wallpaper only: Windows needs it on disk",
    "screensaver\\": "The last pictures the screensaver fetched",
}
_FOLDER = "\ue838"  # Segoe Fluent Icons: FolderOpen


def version() -> str:
    if "__compiled__" in globals():
        # Packaged by Nuitka: read the version `just build` put in the exe.
        try:
            info = win32api.GetFileVersionInfo(sys.executable, "\\")
        except pywintypes.error:
            # Some standalone builds do not expose the PE version resource
            # through sys.executable.
            return importlib.metadata.version("wallnext")
        major_minor, patch = info["FileVersionMS"], info["FileVersionLS"]
        return f"{major_minor >> 16}.{major_minor & 0xFFFF}.{patch >> 16}"
    return importlib.metadata.version("wallnext")


class _TextDialog(QDialog):
    """A long read-only text, such as a license."""

    def __init__(self, title: str, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 560)
        view = QPlainTextEdit(text, readOnly=True)
        view.setFrameShape(QFrame.Shape.NoFrame)
        view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)
        layout.addWidget(view, 1)
        layout.addWidget(buttons)


def _section(title: str, card: QWidget, action: QWidget | None = None) -> QWidget:
    """A titled card, with an optional action at the title's right."""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 8, 0, 0)
    layout.setSpacing(10)
    header = QHBoxLayout()
    header.addWidget(section_title(title))
    header.addStretch()
    if action:
        header.addWidget(action)
    layout.addLayout(header)
    layout.addWidget(card)
    return box


class SettingsPage(QWidget):
    def __init__(
        self,
        settings: Callable[[], cfg.Settings],
        store: Callable[[cfg.Settings], None],
    ) -> None:
        super().__init__()
        self._settings = settings
        self._store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(_section("Appearance", self._appearance()))
        layout.addWidget(_section("Accounts", self._accounts()))
        layout.addWidget(
            _section(
                r"Stored in %APPDATA%\wallnext", self._files(), self._open_folder()
            )
        )
        layout.addWidget(self._about())

    def _appearance(self) -> Card:
        themes = Segmented(theme.LABELS)
        themes.set_value(self._settings().theme)
        themes.changed.connect(self._set_theme)
        card = Card()
        card.add_row(
            row_text("Theme", "Follow Windows, or force light or dark."), themes
        )
        return card

    def _set_theme(self, value: str) -> None:
        self._store(self._settings().model_copy(update={"theme": value}))
        theme.apply(value)

    def _accounts(self) -> Card:
        wallhaven = next(source for source in SOURCES if source.key == "wallhaven")
        card = Card()
        card.add_row(
            row_text("Wallhaven", WallhavenAccount.hint(), wallhaven.logo),
            WallhavenAccount(),
        )
        return card

    def _open_folder(self) -> QPushButton:
        button = QPushButton("Open folder")
        button.setFlat(True)
        button.setIcon(glyph_icon(_FOLDER, self))
        button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(cfg.app_data_dir()))
            )
        )
        return button

    def _files(self) -> Card:
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        card = Card()
        for name, content in _FILES.items():
            label = QLabel(name)
            label.setFont(mono)
            label.setFixedWidth(160)
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(label)
            line.addWidget(QLabel(content), 1)
            card.add_row(row)
        return card

    def _about(self) -> Card:
        logo = QLabel()
        logo.setPixmap(QIcon(str(LOGO)).pixmap(QSize(40, 40), logo.devicePixelRatioF()))
        name = QLabel(f"Wallnext {version()}")
        bold = QFont(name.font())
        bold.setWeight(QFont.Weight.DemiBold)
        name.setFont(bold)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(name)
        text.addWidget(
            secondary(
                "MIT License. Pictures belong to their authors; Wallnext is not "
                "affiliated with the sources it shows them from."
            )
        )
        identity = QWidget()
        row = QHBoxLayout(identity)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(logo)
        row.addLayout(text, 1)
        licenses = QPushButton("Licenses")
        licenses.clicked.connect(
            lambda: _TextDialog(
                "Licenses", notices.license_text() + "\n\n" + notices.text(), self
            ).exec()
        )
        card = Card()
        card.add_row(identity, licenses)
        return card
