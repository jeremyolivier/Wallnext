"""The Settings page: theme, accounts, the app's files, and about."""

import importlib.metadata
import os
from collections.abc import Callable

from PySide6.QtCore import QSize, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from wallnext import config as cfg
from wallnext import i18n, notices
from wallnext.gui import theme
from wallnext.gui.sources import SOURCES, WallhavenAccount
from wallnext.gui.sync import SyncCard, SyncController
from wallnext.gui.widgets import (
    LOGO,
    Card,
    Segmented,
    combo_box,
    glyph_icon,
    row_text,
    secondary,
    section_title,
)
from wallnext.i18n import _
from wallnext.system import paths, screensaver

# What WallNext's folders hold, as the README lists it.
_FILES = {
    "config.toml": _("Settings and feeds"),
    "sync.json": _("The settings last synced with GitHub"),
    "history.jsonl": _("Past wallpapers, with their web address"),
    "wallnext.log": _("Log of the scheduled changes"),
    f"wallpapers{os.sep}": _(
        "The current wallpaper only: the desktop needs it on disk"
    ),
}
if screensaver.SUPPORTED:
    _FILES[f"screensaver{os.sep}"] = _("The last pictures the screensaver fetched")
_FOLDER = "\ue838"  # Segoe Fluent Icons: FolderOpen


def version() -> str:
    # The builds carry the package's metadata (see the justfile).
    return importlib.metadata.version("wallnext")


class _TextDialog(QDialog):
    """A long read-only text, such as a license."""

    def __init__(
        self, title: str, text: str, parent: QWidget, *, markdown: bool = False
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 560)
        if markdown:
            view = QTextBrowser(openExternalLinks=True)
            view.setMarkdown(text)
        else:
            view = QPlainTextEdit(text, readOnly=True)
            view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        view.setFrameShape(QFrame.Shape.NoFrame)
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
        sync: SyncController,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(_section(_("Appearance"), self._appearance()))
        layout.addWidget(
            _section(_("Sync with GitHub"), SyncCard(settings, store, sync))
        )
        layout.addWidget(_section(_("Accounts"), self._accounts()))
        layout.addWidget(
            _section(
                _("Stored in {folder}").format(folder=paths.DATA_LABEL),
                self._files(),
                self._open_folder(),
            )
        )
        layout.addWidget(self._about())

    def _appearance(self) -> Card:
        themes = self._themes = Segmented(theme.LABELS)
        themes.changed.connect(self._set_theme)
        language = self._language = combo_box()
        for code, label in [("system", _("System")), *i18n.LANGUAGES.items()]:
            language.addItem(label, code)
        self.refresh()
        language.currentIndexChanged.connect(
            lambda: self._set_language(language.currentData())
        )
        card = Card()
        card.add_row(
            row_text(_("Theme"), _("Follow the system, or force light or dark.")),
            themes,
        )
        card.add_row(
            row_text(
                _("Language"),
                _("Restart WallNext after a change to apply it everywhere."),
            ),
            language,
        )
        return card

    def refresh(self) -> None:
        """Show the settings as saved, after they were replaced."""
        settings = self._settings()
        self._themes.set_value(settings.theme)
        self._language.blockSignals(True)
        self._language.setCurrentIndex(
            max(0, self._language.findData(settings.language))
        )
        self._language.blockSignals(False)

    def hint_restart(self) -> None:
        QMessageBox.information(
            self, "WallNext", _("Restart WallNext to apply the new language.")
        )

    def _set_theme(self, value: str) -> None:
        self._store(self._settings().model_copy(update={"theme": value}))
        theme.apply(value)

    def _set_language(self, code: str) -> None:
        self._store(self._settings().model_copy(update={"language": code}))
        self.hint_restart()

    def _accounts(self) -> Card:
        wallhaven = next(source for source in SOURCES if source.key == "wallhaven")
        card = Card()
        card.add_row(
            row_text(
                _("Wallhaven"),
                _("Optional: only needed for your private collections."),
                wallhaven.logo,
            ),
            WallhavenAccount(),
        )
        return card

    def _open_folder(self) -> QPushButton:
        button = QPushButton(_("Open folder"))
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
        name = QLabel(f"WallNext {version()}")
        bold = QFont(name.font())
        bold.setWeight(QFont.Weight.DemiBold)
        name.setFont(bold)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(name)
        text.addWidget(
            secondary(
                _(
                    "MIT License. Pictures belong to their authors; WallNext is not "
                    "affiliated with the sources it shows them from."
                )
            )
        )
        identity = QWidget()
        row = QHBoxLayout(identity)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(logo)
        row.addLayout(text, 1)
        licenses = QPushButton(_("Licenses"))
        licenses.clicked.connect(
            lambda: _TextDialog(
                _("Licenses"), notices.license_text() + "\n\n" + notices.text(), self
            ).exec()
        )
        changes = QPushButton(_("What's new"))
        changes.clicked.connect(
            lambda: _TextDialog(
                _("What's new"), notices.changelog(), self, markdown=True
            ).exec()
        )
        actions = QWidget()
        buttons = QHBoxLayout(actions)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addWidget(changes)
        buttons.addWidget(licenses)
        card = Card()
        card.add_row(identity, actions)
        return card
