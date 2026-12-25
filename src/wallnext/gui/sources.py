"""Wallpaper sources offered in feeds, with their settings forms.

To add a source to the window: append it to SOURCES, with a form editing its
settings model (config.SOURCE_SETTINGS) if it has any.
"""

import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlencode

from pydantic import BaseModel
from PySide6.QtCore import QObject, QRegularExpression, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wallnext import config as cfg
from wallnext import sources
from wallnext.exceptions import SourceAPIError, WallnextError
from wallnext.gui.widgets import (
    Segmented,
    StatusIcon,
    combo_box,
    secondary,
    stacked,
)
from wallnext.i18n import _
from wallnext.sources.wallhaven.client import WallhavenRequester
from wallnext.system import credentials


@dataclass(frozen=True)
class Source:
    key: str  # as in wallnext.sources.SOURCES and config.SOURCE_TYPES
    description: str  # what pictures it gives
    summary: Callable[[Any], str]  # one line describing its settings
    url: Callable[[Any], str | None] | None = None  # the page of what it loads
    form: type[SettingsForm] | None = None
    logo: str = ""  # file in gui/icons

    @property
    def name(self) -> str:
        return sources.SOURCES[self.key].name


# --- settings rows ---------------------------------------------------------

_LABEL_WIDTH = 170


def settings_row(label: str, control: QWidget, hint: str | QLabel = "") -> QWidget:
    """A setting: its name (and hint) in a fixed column, its control after."""
    note = (secondary(hint) if hint else None) if isinstance(hint, str) else hint
    text = (
        stacked(QLabel(label), note, spacing=2) if note is not None else QLabel(label)
    )
    text.setFixedWidth(_LABEL_WIDTH)
    control.setMaximumWidth(360)
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 10, 0, 10)
    layout.setSpacing(16)
    layout.addWidget(text)
    layout.addWidget(control, 1)
    return row


class SettingsForm(QWidget):
    """A source's settings, one row each; `changed` fires on each edit."""

    changed = Signal()

    def __init__(self, settings: BaseModel) -> None:
        super().__init__()
        self._base = settings
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._lines: dict[QWidget, QFrame] = {}  # the separator above each row

    def add_row(self, label: str, control: QWidget, hint: str | QLabel = "") -> QWidget:
        """Add a row editing `control`; returns it, e.g. to hide it."""
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        self._layout.addWidget(line)
        row = settings_row(label, control, hint)
        self._lines[row] = line
        self._layout.addWidget(row)
        self.watch(control)
        return row

    def show_row(self, row: QWidget, visible: bool) -> None:
        row.setVisible(visible)
        self._lines[row].setVisible(visible)

    def watch(self, control: QWidget) -> None:
        """Fire `changed` when `control` is edited."""
        if isinstance(control, QLineEdit):
            control.editingFinished.connect(self._on_edit)
        elif isinstance(control, QComboBox):
            control.currentIndexChanged.connect(self._on_edit)
        elif isinstance(control, (_Flags, Segmented)):
            control.changed.connect(self._on_edit)

    def _on_edit(self) -> None:
        # editingFinished also fires when the focus leaves an unchanged field.
        if self.settings() != self._base:
            self._base = self.settings()
            self.changed.emit()

    def settings(self) -> BaseModel:
        raise NotImplementedError


def _combo(items: dict[str, str], current: str) -> QComboBox:
    combo = combo_box()
    for value, text in items.items():
        combo.addItem(text, value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def _resolution(value: str) -> QLineEdit:
    field = QLineEdit(value, placeholderText=_("Any, e.g. 2560x1440"))
    field.setValidator(
        QRegularExpressionValidator(QRegularExpression(r"(\d{1,5}x\d{1,5})?"))
    )
    return field


_RESOLUTION_HINT = _("Your largest screen by default")


# --- Wallhaven -------------------------------------------------------------

MODES = {"search": _("A search"), "collection": _("Your collection")}
SORTINGS = {
    "toplist": _("Top"),
    "random": _("Random"),
    "date_added": _("Latest"),
    "views": _("Most viewed"),
    "favorites": _("Most favorited"),
}
TOPRANGES = {
    "1d": _("Last day"),
    "3d": _("Last 3 days"),
    "1w": _("Last week"),
    "1M": _("Last month"),
    "3M": _("Last 3 months"),
    "6M": _("Last 6 months"),
    "1y": _("Last year"),
}
# Wallhaven bitmasks: one flag per chip, in this order.
CATEGORIES = [_("General"), _("Anime"), _("People")]
PURITIES = [_("SFW"), _("Sketchy"), _("NSFW")]


def wallhaven_summary(s: cfg.WallhavenSettings) -> str:
    if s.mode == "collection":
        return _("Collection “{label}” · {user}").format(
            label=s.collection_label, user=s.username
        )
    parts = [
        _("“{query}”").format(query=s.query) if s.query else _("Any keyword"),
        SORTINGS.get(s.sorting, s.sorting),
    ]
    if s.sorting == "toplist":
        parts.append(TOPRANGES.get(s.toprange, s.toprange).lower())
    if s.atleast:
        parts.append(f"≥ {s.atleast}")
    if s.ratios:
        parts.append(s.ratios)
    return " · ".join(parts)


def wallhaven_url(s: cfg.WallhavenSettings) -> str | None:
    """The wallhaven.cc page listing what this source loads."""
    if s.mode == "collection" and s.collection_id is not None and s.username:
        return f"https://wallhaven.cc/user/{s.username}/favorites/{s.collection_id}"
    # A search, with the parameters the API call sends. Of several
    # comma-separated keywords the source picks one per picture: the
    # first is shown, a comma would read as a phrase on the site.
    query = s.query.split(",", 1)[0].strip()
    params = {
        k: v
        for k, v in {
            "q": query,
            "categories": s.categories,
            "purity": s.purity,
            "sorting": s.sorting,
            "topRange": s.toprange if s.sorting == "toplist" else None,
            "atleast": s.atleast or None,
            "ratios": s.ratios or None,
        }.items()
        if v
    }
    return "https://wallhaven.cc/search?" + urlencode(params)


class _Flags(QWidget):
    """A row of toggle chips edited as a Wallhaven bitmask such as "110"."""

    changed = Signal()

    def __init__(self, labels: list[str], value: str) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._chips = []
        for label, bit in zip(labels, value, strict=False):
            chip = QPushButton()
            chip.setCheckable(True)
            chip.setChecked(bit == "1")
            chip.setProperty("chip", True)  # styled in gui/__init__.py
            chip.setText(label)
            chip.toggled.connect(self.changed)
            self._chips.append(chip)
            layout.addWidget(chip)
        layout.addStretch()

    def bitmask(self) -> str:
        return "".join("1" if chip.isChecked() else "0" for chip in self._chips)


class WallhavenForm(SettingsForm):
    def __init__(self, settings: cfg.WallhavenSettings) -> None:
        super().__init__(settings)
        self._mode = Segmented(MODES)
        self._mode.set_value(settings.mode)
        self._mode.changed.connect(self._sync)
        self.add_row(_("Pick from"), self._mode)

        # A search.
        self._query = QLineEdit(settings.query, placeholderText=_("Any, e.g. nature"))
        self._query.setClearButtonEnabled(True)
        self._sorting = _combo(SORTINGS, settings.sorting)
        self._sorting.currentIndexChanged.connect(self._sync)
        self._toprange = _combo(TOPRANGES, settings.toprange)
        sort = QWidget()
        pair = QHBoxLayout(sort)
        pair.setContentsMargins(0, 0, 0, 0)
        pair.addWidget(self._sorting)
        pair.addWidget(self._toprange)
        self.watch(self._sorting)
        self.watch(self._toprange)
        self._categories = _Flags(CATEGORIES, settings.categories)
        self._atleast = _resolution(settings.atleast)
        self._ratios = QLineEdit(settings.ratios, placeholderText=_("Any, e.g. 16:9"))
        self._ratios.setClearButtonEnabled(True)
        self._ratios.setValidator(
            QRegularExpressionValidator(
                QRegularExpression(r"(\d{1,2}:\d{1,2})(,\d{1,2}:\d{1,2})*?")
            )
        )
        self._search_rows = [
            self.add_row(
                _("Keywords"), self._query, _("Comma-separated: one per picture")
            ),
            self.add_row(_("Sort by"), sort),
            self.add_row(_("Categories"), self._categories),
            self.add_row(_("Minimum resolution"), self._atleast, _RESOLUTION_HINT),
            self.add_row(_("Ratios"), self._ratios),
        ]

        # A collection.
        self._username = QLineEdit(
            settings.username, placeholderText=_("Your username")
        )
        self._username.textChanged.connect(self._sync)
        self._collection = combo_box()
        if settings.collection_id is not None:
            self._collection.addItem(settings.collection_label, settings.collection_id)
        self._collection.currentIndexChanged.connect(self._sync)
        load = QPushButton(_("Load"))
        load.clicked.connect(self._load_collections)
        collection = QWidget()
        pair = QHBoxLayout(collection)
        pair.setContentsMargins(0, 0, 0, 0)
        pair.addWidget(self._collection, 1)
        pair.addWidget(load)
        self.watch(self._collection)
        self._missing = secondary(_("Until you pick one, the search is used."))
        self._collection_rows = [
            self.add_row(_("Username"), self._username),
            self.add_row(
                _("Collection"),
                collection,
                _("Private ones too, with your API key set in Settings."),
            ),
        ]
        self._layout.addWidget(self._missing)

        self._purity = _Flags(PURITIES, settings.purity)
        self.add_row(_("Purity"), self._purity, _("Also applies to your collection"))
        self._sync()

    def _sync(self) -> None:
        """Show the rows of the chosen mode."""
        search = self._mode.value() == "search"
        for row in self._search_rows:
            self.show_row(row, search)
        for row in self._collection_rows:
            self.show_row(row, not search)
        self._toprange.setVisible(self._sorting.currentData() == "toplist")
        self._missing.setVisible(
            not search
            and (
                not self._username.text().strip()
                or self._collection.currentData() is None
            )
        )

    def _load_collections(self) -> None:
        username = self._username.text().strip()
        key = credentials.get("wallhaven")
        if not username:
            QMessageBox.warning(self, "Wallhaven", _("Enter your username first."))
            return
        try:
            # With a key: all your collections; without: only the public ones.
            found = WallhavenRequester(key).collections("" if key else username)
        except WallnextError as e:
            QMessageBox.warning(self, "Wallhaven", str(e))
            return
        self._collection.clear()
        for item in found:
            self._collection.addItem(f"{item.label} ({item.count})", item.id)
        if not found:
            QMessageBox.information(self, "Wallhaven", _("No collection found."))

    def settings(self) -> cfg.WallhavenSettings:
        return cast(
            cfg.WallhavenSettings,
            self._base.model_copy(
                update={
                    "mode": self._mode.value(),
                    "query": self._query.text().strip(),
                    "sorting": self._sorting.currentData(),
                    "toprange": self._toprange.currentData(),
                    "atleast": self._atleast.text().strip(),
                    "ratios": self._ratios.text().strip(),
                    "categories": self._categories.bitmask(),
                    "purity": self._purity.bitmask(),
                    "username": self._username.text().strip(),
                    "collection_id": self._collection.currentData(),
                    # Without its "(count)": the count changes as the collection grows.
                    "collection_label": self._collection.currentText().rsplit(" (", 1)[
                        0
                    ],
                }
            ),
        )


# --- Sources filtered by resolution only ------------------------------------


def _with_resolution(text: str, atleast: str) -> str:
    return (
        _("{text} · ≥ {resolution}").format(text=text, resolution=atleast)
        if atleast
        else text
    )


class _ResolutionForm(SettingsForm):
    """Settings of a source filtered by a minimum resolution."""

    HINT: str = _RESOLUTION_HINT

    def __init__(
        self,
        settings: cfg.ApodSettings | cfg.NasaImagesSettings | cfg.WikimediaSettings,
    ) -> None:
        super().__init__(settings)
        self._atleast = _resolution(settings.atleast)
        self._add_rows()

    def _add_rows(self) -> None:
        self.add_row(_("Minimum resolution"), self._atleast, self.HINT)

    def settings(self) -> BaseModel:
        return self._base.model_copy(update={"atleast": self._atleast.text().strip()})


class ApodForm(_ResolutionForm):
    HINT = _("Many older pictures are small: a high minimum skips them.")


class WikimediaForm(_ResolutionForm):
    pass


# --- NASA Images -----------------------------------------------------------


def nasa_images_summary(s: cfg.NasaImagesSettings) -> str:
    return _with_resolution(_("“{query}”").format(query=s.query), s.atleast)


class NasaImagesForm(_ResolutionForm):
    def _add_rows(self) -> None:
        base = cast(cfg.NasaImagesSettings, self._base)
        self._query = QLineEdit(base.query)
        self._query.setClearButtonEnabled(True)
        self.add_row(_("Keywords"), self._query)
        super()._add_rows()

    def settings(self) -> BaseModel:
        base = cast(cfg.NasaImagesSettings, self._base)
        query = self._query.text().strip() or base.query
        return super().settings().model_copy(update={"query": query})


SOURCES = [
    Source(
        key="wallhaven",
        description=_("Community wallpapers"),
        summary=wallhaven_summary,
        url=wallhaven_url,
        form=WallhavenForm,
        logo="wallhaven.ico",
    ),
    Source(
        key="apod",
        description=_("Astronomy Picture of the Day, since 1995"),
        summary=lambda s: _with_resolution(
            _("Astronomy Picture of the Day"), s.atleast
        ),
        form=ApodForm,
        logo="nasa.svg",
    ),
    Source(
        key="nasa_images",
        description=_("NASA's image library"),
        summary=nasa_images_summary,
        form=NasaImagesForm,
        logo="nasa.svg",
    ),
    Source(
        key="wikimedia",
        description=_("Pictures of the day, since 2007"),
        summary=lambda s: _with_resolution(_("Picture of the day"), s.atleast),
        form=WikimediaForm,
        logo="wikimedia.svg",
    ),
    Source(
        key="bing",
        description=_("Picture of the day, last 8 days"),
        summary=lambda _s: _("Picture of the day · last 8 days · 4K"),
        logo="bing.png",
    ),
    Source(
        key="spotlight",
        description=_("Windows lock screen pictures"),
        summary=lambda _s: _("Windows lock screen pictures · 4K"),
        logo="windows.svg",
    ),
]


# --- Wallhaven account -----------------------------------------------------


class _KeyTester(QObject):
    """Tries a Wallhaven API key off the UI thread."""

    done = Signal(str)  # the error, or "" when the key works

    def start(self, key: str) -> None:
        threading.Thread(target=self._run, args=(key,), daemon=True).start()

    def _run(self, key: str) -> None:
        try:
            WallhavenRequester(key).check_key()
        except SourceAPIError as e:
            # 401 without a key, 404 with a wrong one.
            refused = e.status_code in (401, 404)
            self.done.emit(_("Wallhaven refused this key.") if refused else str(e))
        except WallnextError as e:
            self.done.emit(str(e))
        else:
            self.done.emit("")


class WallhavenAccount(QWidget):
    """Connect a Wallhaven account: the API key, in three guided steps."""

    def __init__(self) -> None:
        super().__init__()
        self._stored_key = credentials.get("wallhaven")
        self._key = QLineEdit(self._stored_key)
        self._key.setEchoMode(QLineEdit.EchoMode.Password)
        self._key.setClearButtonEnabled(True)
        self._key.setPlaceholderText(_("Paste the API key here"))
        self._key.setMinimumWidth(260)
        self._key.editingFinished.connect(self._save_and_test)
        self._key.textEdited.connect(lambda _: self._status.clear())
        self._test_button = QPushButton(_("Test"))
        self._test_button.clicked.connect(self._test)
        self._status = StatusIcon()
        self._tester = _KeyTester(self)
        self._tester.done.connect(self._on_tested)

        open_settings = QPushButton(_("Open wallhaven.cc"))
        open_settings.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl("https://wallhaven.cc/settings/account")
            )
        )

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        column.addWidget(
            self._step(
                _("1. Open your Wallhaven account settings"),
                _("On wallhaven.cc: Settings → Account, section « API key »."),
                open_settings,
            )
        )
        column.addWidget(
            self._step(
                _("2. Create an API key and copy it"),
                _("Generate a new one if you don't have one yet."),
            )
        )
        column.addWidget(
            self._step(
                _("3. Paste it here, then test it"),
                _("Kept in the Windows Credential Manager, never in the config file.")
                if sys.platform == "win32"
                else _("Kept in the system keyring, never in the config file."),
            )
        )
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(8)
        key_row.addWidget(self._key, 1)
        key_row.addWidget(self._test_button)
        key_row.addWidget(self._status)
        column.addLayout(key_row)

    @staticmethod
    def _step(title: str, hint: str, button: QWidget | None = None) -> QWidget:
        """A numbered step: its title and hint, and an optional button."""
        box = QWidget()
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(stacked(QLabel(title), secondary(hint), spacing=2), 1)
        if button is not None:
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignVCenter)
        return box

    def _save(self) -> bool:
        """Store the key; False when the secret store refused it."""
        key = self._key.text().strip()
        # Only write a changed key: an unreadable store reads as empty, and
        # writing that back would erase the key.
        if key != self._stored_key:
            try:
                credentials.put("wallhaven", key)
            except WallnextError as e:
                self._status.error(str(e))
                return False
            self._stored_key = key
        return True

    def _save_and_test(self) -> None:
        if self._save() and self._key.text().strip():
            self._test()  # leaving the field with a key: check it right away

    def _test(self) -> None:
        if not self._save():
            return
        key = self._key.text().strip()
        if not key:
            self._status.error(_("Paste your API key first."))
            return
        self._test_button.setEnabled(False)
        self._status.busy()
        self._tester.start(key)

    def _on_tested(self, error: str) -> None:
        self._test_button.setEnabled(True)
        if error:
            self._status.error(error)
        else:
            self._status.ok(_("Connected: the key works."))
