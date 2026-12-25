"""The Feeds page: the feeds on the left, the selected one's editor on the right.

A source's settings open in place, one at a time. Every edit is saved at once.
"""

import uuid
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wallnext import config as cfg
from wallnext.gui import theme
from wallnext.gui.sources import SOURCES, settings_row
from wallnext.gui.widgets import (
    SCREENS,
    glyph_icon,
    icon_family,
    icon_font,
    page_title,
    secondary,
    section_title,
    sized_font,
    tile_pixmap,
)
from wallnext.i18n import _, n
from wallnext.system import screensaver

_SOURCES = {source.key: source for source in SOURCES}
# Segoe Fluent Icons code points.
_ADD, _DELETE, _OPEN, _CLOSE, _COPY, _LINK = (
    "\ue710",
    "\ue74d",
    "\ue70d",
    "\ue70e",
    "\ue8c8",
    "\ue8a7",
)


def _followers(settings: cfg.Settings, feed: cfg.Feed) -> list[str]:
    """The settings fields of the screens following `feed`."""
    return [field for field in SCREENS if getattr(settings, field) == feed.id]


def _glyph(glyph: str) -> str:
    """Rich text showing an icon of the icon font, inline."""
    return f"<span style=\"font-family: '{icon_family()}'\">{glyph}</span>"


class _FeedCard(QAbstractButton):
    """A feed in the list: its sources' logos, name, and screens following it."""

    def __init__(self, feed: cfg.Feed, followers: list[str]) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFixedHeight(98)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._feed, self._followers = feed, followers
        self.setText(feed.name)

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        fill, border = QColor(colors.card), QColor(colors.border)
        if self.isChecked():
            fill, border = QColor(colors.accent), QColor(colors.accent)
            fill.setAlphaF(0.12)
            border.setAlphaF(0.45)
        elif self.underMouse():
            border = QColor(colors.secondary)
        painter.setPen(border)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 12, 12)
        if self.hasFocus():
            painter.setPen(colors.accent)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 10, 10)

        # A 2×2 mosaic of the sources' logos.
        mosaic = QRectF(11, 11, 76, 76)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colors.window)
        painter.drawRoundedRect(mosaic, 9, 9)
        kinds = list(dict.fromkeys(s.source_type for s in self._feed.sources))[:4]
        ratio = self.devicePixelRatioF()
        for i, kind in enumerate(kinds):
            tile = tile_pixmap(_SOURCES[kind].logo, 34, ratio)
            x, y = mosaic.left() + 3 + (i % 2) * 36, mosaic.top() + 3 + (i // 2) * 36
            painter.drawPixmap(QRectF(x, y, 34, 34), tile, QRectF(tile.rect()))

        text = QRectF(100, 12, rect.width() - 110, 22)
        painter.setPen(colors.text)
        painter.setFont(sized_font(self, 14.5, QFont.Weight.DemiBold))
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, self._feed.name)
        painter.setPen(colors.secondary)
        painter.setFont(sized_font(self, 12.5, QFont.Weight.Normal))
        count = len(self._feed.sources)
        painter.drawText(
            text.translated(0, 22),
            Qt.AlignmentFlag.AlignVCenter,
            f"{count} {n('source', 'sources', count)}",
        )
        # Round badges: the screens following it.
        painter.setFont(icon_font(12))
        for i, field in enumerate(self._followers):
            badge = QRectF(100 + i * 26, 62, 22, 22)
            soft = QColor(colors.accent)
            soft.setAlphaF(0.16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(soft)
            painter.drawEllipse(badge)
            painter.setPen(colors.accent)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, SCREENS[field][1])


class _SourceRow(QFrame):
    """A source of the edited feed: a header that opens its settings below."""

    def __init__(
        self,
        source: cfg.FeedSource,
        is_open: bool,
        toggle: Callable[[], None],
        remove: Callable[[], None],
        save: Callable[[cfg.FeedSource], None],
    ) -> None:
        super().__init__()
        self.setObjectName("sourceRow")  # styled in gui/__init__.py
        self.setProperty("open", is_open)
        self._source, self._toggle, self._save = source, toggle, save
        self._gui = _SOURCES[source.source_type]

        logo = QLabel()
        logo.setPixmap(tile_pixmap(self._gui.logo, 36, logo.devicePixelRatioF()))
        self._name = QLabel()
        self._name.setFont(sized_font(self._name, 14, QFont.Weight.Medium))
        self._summary = secondary("")
        self._summary.setWordWrap(False)
        delete = QPushButton()
        delete.setFlat(True)
        delete.setIcon(glyph_icon(_DELETE, self))
        delete.setToolTip(_("Remove from this feed"))
        delete.clicked.connect(remove)
        self._url = ""
        self._view = QPushButton()
        self._view.setFlat(True)
        self._view.setIcon(glyph_icon(_LINK, self))
        self._view.setToolTip(_("View on {source}").format(source=self._gui.name))
        self._view.clicked.connect(self._on_view)
        self._view.hide()
        chevron = QLabel(_CLOSE if is_open else _OPEN)
        chevron.setFont(icon_font(12))

        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self._name)
        text.addWidget(self._summary)
        header = QHBoxLayout()
        header.setContentsMargins(14, 12, 14, 12)
        header.setSpacing(14)
        header.addWidget(logo)
        header.addLayout(text, 1)
        header.addWidget(self._view)
        header.addWidget(delete)
        header.addWidget(chevron)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(header)
        if is_open:
            layout.addWidget(self._settings())
        self._show()

    def _show(self) -> None:
        self._name.setText(self._source.label or self._gui.name)
        settings = self._source.settings()
        self._summary.setText(self._gui.summary(settings))
        self._url = (self._gui.url(settings) if self._gui.url else None) or ""
        self._view.setVisible(bool(self._url))

    def _on_view(self) -> None:
        if self._url:
            QDesktopServices.openUrl(QUrl(self._url))

    def _settings(self) -> QWidget:
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(64, 0, 18, 12)
        column.setSpacing(0)
        self._label = QLineEdit(self._source.label, placeholderText=self._gui.name)
        self._label.setClearButtonEnabled(True)
        self._label.editingFinished.connect(self._on_label)
        column.addWidget(settings_row(_("Label"), self._label, _("Optional")))
        if self._gui.form is None:
            note = _("Nothing else to set: {description}.").format(
                description=self._gui.description.lower()
            )
            column.addWidget(secondary(note))
        else:
            self._form = self._gui.form(self._source.settings())
            self._form.changed.connect(self._on_form)
            column.addWidget(self._form)
        return body

    def _on_label(self) -> None:
        label = self._label.text().strip()
        if label != self._source.label:
            self._edit(self._source.model_copy(update={"label": label}))

    def _on_form(self) -> None:
        self._edit(self._source.with_settings(self._form.settings()))

    def _edit(self, source: cfg.FeedSource) -> None:
        self._source = source
        self._show()
        self._save(source)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.position().y() < 64:  # on the header
            self._toggle()


class _SourceChoice(QAbstractButton):
    """A source to add: its logo, name and what it gives."""

    def __init__(self, key: str) -> None:
        super().__init__()
        self.key = key
        self.setFixedHeight(64)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.colors()
        gui = _SOURCES[self.key]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(
            colors.accent if self.underMouse() or self.hasFocus() else colors.border
        )
        painter.setBrush(colors.card)
        painter.drawRoundedRect(rect, 12, 12)
        tile = tile_pixmap(gui.logo, 36, self.devicePixelRatioF())
        painter.drawPixmap(QRectF(14, 14, 36, 36), tile, QRectF(tile.rect()))
        painter.setPen(colors.text)
        painter.setFont(sized_font(self, 14, QFont.Weight.Medium))
        painter.drawText(
            QRectF(62, 12, rect.width() - 70, 20),
            Qt.AlignmentFlag.AlignVCenter,
            gui.name,
        )
        painter.setPen(colors.secondary)
        painter.setFont(sized_font(self, 12.5, QFont.Weight.Normal))
        painter.drawText(
            QRectF(62, 32, rect.width() - 70, 20),
            Qt.AlignmentFlag.AlignVCenter,
            gui.description,
        )


class _AddSourceDialog(QDialog):
    """The sources to pick from; `chosen` is the key picked, if any."""

    def __init__(self, feed: cfg.Feed, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Add a source"))
        self.setFixedWidth(640)
        self.chosen: cfg.SourceType | None = None
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, key in enumerate(cfg.SOURCE_TYPES):
            choice = _SourceChoice(key)
            choice.clicked.connect(lambda _=False, k=key: self._choose(k))
            grid.addWidget(choice, i // 2, i % 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(6)
        layout.addWidget(
            section_title(_("Add a source to {feed}").format(feed=feed.name))
        )
        layout.addWidget(secondary(_("None needs an account.")))
        layout.addSpacing(12)
        layout.addLayout(grid)

    def _choose(self, key: cfg.SourceType) -> None:
        self.chosen = key
        self.accept()


class FeedsPage(QWidget):
    def __init__(
        self,
        settings: Callable[[], cfg.Settings],
        store: Callable[[cfg.Settings], None],
    ) -> None:
        super().__init__()
        self._settings = settings
        self._store = store
        self._feed_id = settings().feeds[0].id
        self._open_source = ""  # the source whose settings are shown

        # Left: the feeds.
        new = QPushButton(_("New feed"))
        new.setProperty("primary", True)
        new.setIcon(glyph_icon(_ADD, self, theme.colors().on_accent.name()))
        new.clicked.connect(self._new_feed)
        title = QHBoxLayout()
        title.addWidget(page_title(_("Feeds")))
        title.addStretch()
        title.addWidget(new)
        self._cards = QVBoxLayout()
        self._cards.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addLayout(title)
        left.addWidget(
            secondary(
                _(
                    "A feed is a group of sources. The desktop, the lock screen and the "
                    "screensaver each follow one."
                )
                if screensaver.SUPPORTED
                else _(
                    "A feed is a group of sources. The desktop and the lock screen "
                    "each follow one."
                )
            )
        )
        left.addLayout(self._cards)
        left.addStretch()
        feeds = QWidget()
        feeds.setLayout(left)
        feeds.setFixedWidth(290)

        # Right: the selected feed.
        self._name = QLineEdit()
        self._name.setProperty("inline", True)  # styled in gui/__init__.py
        self._name.editingFinished.connect(self._rename)
        self._delete = QPushButton(_("Delete"))
        self._delete.setProperty("danger", True)
        self._delete.setIcon(glyph_icon(_DELETE, self, theme.colors().danger.name()))
        self._delete.clicked.connect(self._delete_feed)
        self._duplicate = QPushButton(_("Duplicate"))
        self._duplicate.setIcon(glyph_icon(_COPY, self))
        self._duplicate.clicked.connect(self._duplicate_feed)
        name = QHBoxLayout()
        name.addWidget(self._name, 1)
        name.addWidget(self._duplicate)
        name.addWidget(self._delete)
        self._name_error = secondary("")
        self._name_error.setProperty("danger", True)
        self._followed_by = QLabel()
        add = QPushButton(_("Add source"))
        add.setIcon(glyph_icon(_ADD, self))
        add.clicked.connect(self._add_source)
        sources_title = QHBoxLayout()
        sources_heading = QVBoxLayout()
        sources_heading.setSpacing(2)
        sources_heading.addWidget(section_title(_("Sources")))
        sources_heading.addWidget(
            secondary(_("Each picture comes from one of them, picked at random."))
        )
        sources_title.addLayout(sources_heading, 1)
        sources_title.addWidget(add, 0, Qt.AlignmentFlag.AlignBottom)
        self._sources = QVBoxLayout()
        self._sources.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addLayout(name)
        right.addWidget(self._name_error)
        right.addWidget(self._followed_by)
        right.addSpacing(8)
        right.addLayout(sources_title)
        right.addLayout(self._sources)
        right.addStretch()
        editor = QWidget()
        editor.setLayout(right)
        editor.setMaximumWidth(900)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(28)
        layout.addWidget(feeds, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(editor, 1)
        layout.addStretch()  # packed to the left on wide screens
        self.refresh()

    def _feed(self) -> cfg.Feed:
        settings = self._settings()
        return settings.feed(self._feed_id) or settings.feeds[0]

    # --- showing ----------------------------------------------------------

    def refresh(self) -> None:
        """Show the feeds as saved, keeping the selection."""
        settings = self._settings()
        self._feed_id = self._feed().id
        _clear(self._cards)
        for feed in settings.feeds:
            card = _FeedCard(feed, _followers(settings, feed))
            card.setChecked(feed.id == self._feed_id)
            card.clicked.connect(lambda _=False, f=feed.id: self._select(f))
            self._cards.addWidget(card)

        feed = self._feed()
        if not self._name.hasFocus():
            self._name.setText(feed.name)
        single = len(settings.feeds) == 1
        self._delete.setEnabled(not single)
        self._delete.setToolTip(_("At least one feed is needed.") if single else "")
        self._show_followers(settings, feed)
        self._show_sources(feed)

    def _show_followers(self, settings: cfg.Settings, feed: cfg.Feed) -> None:
        followers = _followers(settings, feed)
        if not followers:
            self._followed_by.setText(_("Not followed yet: pick it on Home."))
            return
        accent = theme.colors().accent.name()
        chips = " &nbsp; ".join(
            f'<span style="color: {accent}">{_glyph(SCREENS[f][1])} {SCREENS[f][0]}</span>'
            for f in followers
        )
        self._followed_by.setText(f"{_('Followed by')} &nbsp; {chips}")

    def _show_sources(self, feed: cfg.Feed) -> None:
        _clear(self._sources)
        if not feed.sources:
            empty = QFrame()
            empty.setObjectName("emptyFeed")  # a dashed outline, in gui/__init__.py
            column = QVBoxLayout(empty)
            column.setContentsMargins(24, 28, 24, 28)
            title = QLabel(_("No source yet"))
            title.setFont(sized_font(title, 14, QFont.Weight.Medium))
            column.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(
                secondary(_("Add one: its settings open here.")),
                0,
                Qt.AlignmentFlag.AlignHCenter,
            )
            self._sources.addWidget(empty)
            return
        for source in feed.sources:
            self._sources.addWidget(
                _SourceRow(
                    source,
                    source.id == self._open_source,
                    toggle=lambda s=source.id: self._toggle(s),
                    remove=lambda s=source.id: self._remove_source(s),
                    save=self._save_source,
                )
            )

    # --- editing ----------------------------------------------------------

    def _commit(self, feed: cfg.Feed) -> None:
        self._store(self._settings().with_feed(feed))
        self.refresh()

    def _select(self, feed_id: str) -> None:
        self._feed_id = feed_id
        self._open_source = ""
        self._name_error.clear()
        self.refresh()

    def _toggle(self, source_id: str) -> None:
        self._open_source = "" if self._open_source == source_id else source_id
        self._show_sources(self._feed())

    def _new_feed(self) -> None:
        names = {f.name for f in self._settings().feeds}
        name = next(
            n_
            for n_ in (
                _("New feed"),
                *(_("New feed {i}").format(i=i) for i in range(2, 1000)),
            )
            if n_ not in names
        )
        feed = cfg.Feed(name=name)
        self._feed_id = feed.id
        self._open_source = ""
        self._commit(feed)
        self._name.setFocus()
        self._name.selectAll()

    def _delete_feed(self) -> None:
        feed = self._feed()
        answer = QMessageBox.question(
            self,
            "WallNext",
            _(
                "Delete the feed “{feed}”? Screens following it switch to another feed."
            ).format(feed=feed.name),
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._store(self._settings().without_feed(feed.id))
            self._select(self._settings().feeds[0].id)

    def _duplicate_feed(self) -> None:
        feed = self._feed()
        names = {f.name for f in self._settings().feeds}
        base = _("{name} copy").format(name=feed.name)
        name, i = base, 2
        while name in names:
            name = f"{base} {i}"
            i += 1
        duplicate = cfg.Feed(
            name=name,
            sources=[
                source.model_copy(update={"id": uuid.uuid4().hex[:8]})
                for source in feed.sources
            ],
        )
        self._feed_id = duplicate.id
        self._open_source = ""
        self._commit(duplicate)

    def _rename(self) -> None:
        feed = self._feed()
        name = self._name.text().strip()
        taken = {f.name for f in self._settings().feeds if f.id != feed.id}
        if not name or name in taken:
            self._name_error.setText(
                _("“{name}” is already taken.").format(name=name)
                if name
                else _("A name is needed.")
            )
            self._name.setText(feed.name)
            return
        self._name_error.clear()
        if name != feed.name:
            self._commit(feed.model_copy(update={"name": name}))

    def _add_source(self) -> None:
        feed = self._feed()
        dialog = _AddSourceDialog(feed, self)
        if dialog.exec() and dialog.chosen is not None:
            source = cfg.FeedSource(source_type=dialog.chosen)
            self._open_source = source.id
            self._commit(feed.model_copy(update={"sources": [*feed.sources, source]}))

    def _remove_source(self, source_id: str) -> None:
        feed = self._feed()
        sources = [s for s in feed.sources if s.id != source_id]
        self._commit(feed.model_copy(update={"sources": sources}))

    def _save_source(self, edited: cfg.FeedSource) -> None:
        feed = self._feed()
        sources = [edited if s.id == edited.id else s for s in feed.sources]
        # Saved without redrawing the sources: that would drop the focus.
        self._store(
            self._settings().with_feed(feed.model_copy(update={"sources": sources}))
        )


def _clear(layout: QVBoxLayout) -> None:
    while item := layout.takeAt(0):
        if widget := item.widget():
            widget.setParent(None)  # gone now, not at the next event loop
            widget.deleteLater()
