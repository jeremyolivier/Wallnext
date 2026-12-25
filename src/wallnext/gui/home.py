"""The Home page: the current wallpaper, the schedule, and one card per screen."""

import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, SignalInstance
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from wallnext import config as cfg
from wallnext import sources
from wallnext.exceptions import WallnextError
from wallnext.gui.sources import SOURCES
from wallnext.gui.widgets import (
    SCREENS,
    BandCard,
    Card,
    Hero,
    Segmented,
    Stepper,
    Toggle,
    combo_box,
    glyph_icon,
    row_text,
    secondary,
    source_tile,
)
from wallnext.i18n import _
from wallnext.refresh import refresh
from wallnext.screensaver import cache
from wallnext.system import lockscreen, scheduler, screensaver
from wallnext.system import wallpaper as desktop

_STATUS_POLL_MS = 5000
_INTERVALS = {
    10: _("10 min"),
    30: _("30 min"),
    60: _("1 h"),
    180: _("3 h"),
    24 * 60: _("1 day"),
    "custom": _("Custom"),
}
# The preset choices, without the "custom" one.
_PRESET_MINUTES = frozenset(k for k in _INTERVALS if isinstance(k, int))
_LOCK_MODES = {"off": _("Off"), "same": _("Same as desktop"), "feed": _("Own feed")}
_DEFAULT_DELAY = 10  # minutes before the screensaver starts
# Segoe Fluent Icons code points.
_NEXT, _OPEN, _PLAY, _SYNC = "\ue893", "\ue8a7", "\ue768", "\ue895"
_SOURCES = {source.key: source for source in SOURCES}
# The key of a picture's source, from the class wallnext.sources.identify returns.
_KEY_OF = {cls: key for key, cls in sources.SOURCES.items()}


def _interval_label(minutes: int) -> str:
    return _INTERVALS.get(minutes) or _("{minutes} min").format(minutes=minutes)


def _in_background(work: Callable[[], object], done: SignalInstance) -> None:
    """Run `work` off the UI thread, then emit `done` with its result or error."""

    def run() -> None:
        try:
            done.emit(work())
        except WallnextError as e:
            done.emit(e)

    threading.Thread(target=run, daemon=True).start()


class _Jobs(QObject):
    """Signals back from background work, delivered on the UI thread."""

    fetched = Signal(object)  # a path, or the WallnextError


class HomePage(QWidget):
    """`followers_changed` fires when a screen follows another feed,
    `wallpaper_changed` when a new wallpaper shows (the first one included)."""

    followers_changed = Signal()
    wallpaper_changed = Signal()
    status_changed = Signal(bool, str, str)  # on, title, subtitle: the rail's chip

    def __init__(
        self,
        settings: Callable[[], cfg.Settings],
        store: Callable[[cfg.Settings], None],
    ) -> None:
        super().__init__()
        self._settings = settings
        self._store = store
        self._feed_combos: dict[str, QComboBox] = {}
        self._jobs = _Jobs(self)
        self._jobs.fetched.connect(self._on_fetched)
        self._custom_mode = False  # an interval picked freehand, not a preset

        self._hero = Hero()
        self._hero.view.setIcon(glyph_icon(_OPEN, self, "white"))
        self._hero.view.clicked.connect(self._open_page)
        self._hero.next.setIcon(glyph_icon(_NEXT, self, "#111116"))
        self._hero.next.setText(_("Next wallpaper"))
        self._hero.next.clicked.connect(self._next_wallpaper)
        self._page_url = ""

        cards = QHBoxLayout()
        cards.setSpacing(16)
        cards.addWidget(self._desktop_card(), 1)
        cards.addWidget(self._lock_screen_card(), 1)
        if screensaver.SUPPORTED:
            cards.addWidget(self._screensaver_card(), 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(self._hero)
        layout.addWidget(self._schedule_bar())
        layout.addLayout(cards)

        self._shown_sources: list[cfg.SourceType] = []
        self._shown_wallpaper: Path | None = None
        self._poll = QTimer(self, interval=_STATUS_POLL_MS)
        self._poll.timeout.connect(self.refresh)
        self._poll.start()
        self.refresh_feeds()

    # --- building ---------------------------------------------------------

    def _feed_combo(self, follower: str) -> QComboBox:
        """A combo choosing the feed a screen follows."""
        combo = combo_box()
        combo.setMinimumWidth(150)
        self._feed_combos[follower] = combo
        combo.currentIndexChanged.connect(
            lambda: self._follow(follower, combo.currentData())
        )
        return combo

    def _schedule_bar(self) -> QWidget:
        self._auto = Toggle()
        self._auto.setAccessibleName(_("Change automatically"))
        self._auto.toggled.connect(self._on_auto)
        self._interval = Segmented(_INTERVALS)
        self._interval.changed.connect(self._on_interval)
        self._custom = QSpinBox()
        self._custom.setRange(1, 7 * 24 * 60)  # a week
        self._custom.setSuffix(" " + _("min"))
        self._custom.valueChanged.connect(self._on_custom_interval)
        self._custom.hide()
        text = QWidget()
        row = QHBoxLayout(text)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(self._auto)
        row.addWidget(
            row_text(
                _("Change automatically"),
                _("It works in the background, even with this window closed."),
            ),
            1,
        )
        pickers = QWidget()
        pickers_row = QHBoxLayout(pickers)
        pickers_row.setContentsMargins(0, 0, 0, 0)
        pickers_row.setSpacing(8)
        pickers_row.addWidget(self._interval)
        pickers_row.addWidget(self._custom)
        card = Card()
        card.add_row(text, pickers)
        return card

    def _desktop_card(self) -> QWidget:
        title, glyph = SCREENS["wallpaper_feed"]
        card = BandCard(glyph, title)
        self._desktop_band = card.band
        self._changes = QLabel()
        self._sources = QHBoxLayout()
        self._sources.setSpacing(4)
        sources_row = QWidget()
        sources_row.setLayout(self._sources)
        card.add_row(QLabel(_("Feed")), self._feed_combo("wallpaper_feed"))
        card.add_row(QLabel(_("Changes")), self._changes)
        card.add_row(QLabel(_("Sources")), sources_row)
        return card

    def _lock_screen_card(self) -> QWidget:
        title, glyph = SCREENS["lockscreen_feed"]
        card = BandCard(glyph, title)
        self._lock_band = card.band
        self._lock_mode = Segmented(_LOCK_MODES)
        self._lock_mode.changed.connect(self._on_lock_mode)
        self._lock_mode.setEnabled(lockscreen.supported())
        self._lock_hint = secondary("")
        card.add_row(QLabel(_("Picture")), self._lock_mode)
        card.add_row(QLabel(_("Feed")), self._feed_combo("lockscreen_feed"))
        card.add_row(self._lock_hint)
        return card

    def _screensaver_card(self) -> QWidget:
        installed = screensaver.scr_path() is not None
        self._saver = Toggle()
        self._saver.setEnabled(installed)
        self._saver.toggled.connect(self._on_screensaver)
        title, glyph = SCREENS["screensaver_feed"]
        self._saver.setAccessibleName(title)
        card = BandCard(glyph, title, corner=self._saver)
        self._saver_band = card.band

        enabled = screensaver.is_enabled()
        self._delay = Stepper(
            screensaver.timeout_minutes() if enabled else _DEFAULT_DELAY, 1, 120, "min"
        )
        self._delay.changed.connect(self._on_delay)
        preview = QPushButton()
        preview.setIcon(glyph_icon(_PLAY, self))
        preview.clicked.connect(self._preview)

        card.add_row(QLabel(_("Feed")), self._feed_combo("screensaver_feed"))
        card.add_row(QLabel(_("Start after")), self._delay)
        card.add_row(
            row_text(_("Preview"), _("New pictures load while it runs.")), preview
        )
        if not installed:
            card.add_row(secondary(_("No wallnext.exe to run as the screensaver.")))
        return card

    # --- showing ----------------------------------------------------------

    def refresh(self) -> None:
        """Show the current state: the wallpaper, the schedule, each screen."""
        settings = self._settings()
        wallpaper = desktop.current_wallpaper()
        self._show_wallpaper(settings, wallpaper)
        next_run = self._show_schedule(settings)

        changes = _("Every {interval}").format(
            interval=_interval_label(settings.interval_seconds // 60)
        )
        self._changes.setText(
            _("{changes} · next {time}").format(
                changes=changes, time=f"{next_run:%H:%M}"
            )
            if next_run
            else _("When you ask")
        )
        self._desktop_band.set_pictures([wallpaper] if wallpaper else [])
        kinds = list(dict.fromkeys(s.source_type for s in settings.wallpaper_sources()))
        if kinds != self._shown_sources:
            self._shown_sources = kinds
            while item := self._sources.takeAt(0):
                if widget := item.widget():
                    widget.deleteLater()
            for kind in kinds:
                self._sources.addWidget(source_tile(_SOURCES[kind].logo, 20))

        self._show_lock_screen(settings, wallpaper)
        if screensaver.SUPPORTED:
            self._show_screensaver()

    def refresh_feeds(self) -> None:
        """Refill the feed combos, then show everything, after feeds changed.

        Not on each poll: refilling a combo would close its open list.
        """
        settings = self._settings()
        for follower, combo in self._feed_combos.items():
            combo.blockSignals(True)
            combo.clear()
            for feed in settings.feeds:
                combo.addItem(feed.name, feed.id)
            combo.setCurrentIndex(max(0, combo.findData(getattr(settings, follower))))
            combo.blockSignals(False)
        self.refresh()

    def _show_wallpaper(self, settings: cfg.Settings, wallpaper: Path | None) -> None:
        if wallpaper != self._shown_wallpaper:
            self._shown_wallpaper = wallpaper
            self.wallpaper_changed.emit()
        size = self._hero.set_picture(wallpaper)
        origin = sources.identify(wallpaper) if wallpaper else None
        feed = settings.feed(settings.wallpaper_feed)
        self._hero.pill = (
            _("On your desktop · from feed {feed}").format(feed=feed.name)
            if feed
            else ""
        )
        self._hero.title = wallpaper.stem if wallpaper else _("No wallpaper yet")
        self._hero.logo = _SOURCES[_KEY_OF[origin[0]]].logo if origin else ""
        caption = [origin[0].name] if origin else []
        if not size.isEmpty():
            caption.append(f"{size.width()} × {size.height()}")
        self._hero.caption = " · ".join(caption)
        self._page_url = origin[1] if origin else ""
        self._hero.view.setVisible(bool(origin))
        if origin:
            self._hero.view.setText(_("View on {source}").format(source=origin[0].name))
        self._hero.update()

    def _show_schedule(self, settings: cfg.Settings) -> datetime | None:
        """Show whether the wallpaper changes by itself; returns its next change."""
        state = None
        if scheduler.is_installed():
            try:
                state = scheduler.status()
            except WallnextError:
                pass
        on = state is not None and state.state != scheduler.State.DISABLED
        self._auto.blockSignals(True)
        self._auto.setChecked(on)
        self._auto.blockSignals(False)
        minutes = settings.interval_seconds // 60
        custom = self._custom_mode or minutes not in _PRESET_MINUTES
        self._interval.set_value("custom" if custom else minutes)
        self._interval.setEnabled(on)
        self._custom.setEnabled(on)
        self._custom.setVisible(custom)
        if custom and not self._custom.hasFocus():
            # Don't fight the user while they type a value.
            self._custom.blockSignals(True)
            self._custom.setValue(min(max(minutes, 1), self._custom.maximum()))
            self._custom.blockSignals(False)

        feed = settings.feed(settings.wallpaper_feed)
        every = _("Every {interval}").format(
            interval=_interval_label(settings.interval_seconds // 60)
        )
        next_run = state.next_run if on else None
        if on:
            when = f"{next_run:%H:%M}" if next_run else "—"
            self.status_changed.emit(
                True,
                _("Next change at {time}").format(time=when),
                _("{every} · feed {feed}").format(
                    every=every, feed=feed.name if feed else ""
                ),
            )
        else:
            self.status_changed.emit(
                False, _("Automatic change off"), _("Turn it on from Home")
            )
        return next_run

    def _show_lock_screen(self, settings: cfg.Settings, wallpaper: Path | None) -> None:
        supported = lockscreen.supported()
        mode = settings.lock_screen_mode if supported else "off"
        self._lock_mode.set_value(mode)
        self._feed_combos["lockscreen_feed"].setEnabled(mode == "feed")
        feed = settings.feed(settings.lockscreen_feed)
        self._lock_hint.setText(
            {
                "off": _("The lock screen keeps its own picture.")
                if supported
                else _("Your desktop chooses its lock screen picture itself."),
                "same": _("Follows each new desktop wallpaper."),
                "feed": _("Changes with each wallpaper, from feed {feed}").format(
                    feed=feed.name if feed else ""
                ),
            }[mode]
        )
        picture = wallpaper if supported else None
        own = settings.download_dir / "lockscreen"
        if mode == "feed" and own.exists():
            picture = max(own.iterdir(), key=lambda p: p.stat().st_mtime, default=None)
        self._lock_band.set_pictures([picture] if picture else [])
        self._lock_band.corner = f"{datetime.now().astimezone():%H:%M}"

    def _show_screensaver(self) -> None:
        self._saver.blockSignals(True)
        self._saver.setChecked(screensaver.is_enabled())
        self._saver.blockSignals(False)
        self._saver_band.set_pictures(cache.pictures()[-4:])  # the last shown

    # --- acting -----------------------------------------------------------

    def _run(self, action: Callable[[], object]) -> None:
        try:
            action()
        except WallnextError as e:
            QMessageBox.warning(self, "WallNext", str(e))
        self.refresh()

    def _follow(self, follower: str, feed_id: str) -> None:
        self._store(self._settings().model_copy(update={follower: feed_id}))
        self.followers_changed.emit()
        self.refresh()

    def _open_page(self) -> None:
        if self._page_url:
            QDesktopServices.openUrl(QUrl(self._page_url))

    def _next_wallpaper(self) -> None:
        self._hero.next.setEnabled(False)
        self._hero.next.setText(_("Fetching…"))
        self._hero.next.setIcon(glyph_icon(_SYNC, self, "#111116"))
        self._hero.set_busy(True)
        settings = self._settings()
        _in_background(
            lambda: refresh(settings, settings.download_dir), self._jobs.fetched
        )

    def _on_fetched(self, result: object) -> None:
        self._hero.next.setEnabled(True)
        self._hero.next.setText(_("Next wallpaper"))
        self._hero.next.setIcon(glyph_icon(_NEXT, self, "#111116"))
        self._hero.set_busy(False)
        if isinstance(result, WallnextError):
            self.refresh()
            QMessageBox.warning(self, "WallNext", str(result))
        elif self._auto.isChecked():  # count the interval from now
            interval = self._settings().interval_seconds
            self._run(lambda: scheduler.restart_countdown(interval))
        else:
            self.refresh()

    def _on_auto(self, on: bool) -> None:
        interval = self._settings().interval_seconds
        if not on:
            self._run(scheduler.stop)
        elif scheduler.is_installed():
            self._run(scheduler.start)
        else:
            self._run(lambda: scheduler.install(interval))

    def _on_interval(self, value: object) -> None:
        if value == "custom":
            self._custom_mode = True
            self._interval.set_value("custom")
            minutes = self._settings().interval_seconds // 60
            self._custom.blockSignals(True)
            self._custom.setValue(min(max(minutes, 1), self._custom.maximum()))
            self._custom.blockSignals(False)
            self._custom.show()
            self._custom.setFocus()
            return
        assert isinstance(value, int)  # the other keys are preset minutes
        self._custom_mode = False
        self._custom.hide()
        self._apply_interval(value * 60)

    def _on_custom_interval(self, minutes: int) -> None:
        self._custom_mode = True
        self._apply_interval(minutes * 60)

    def _apply_interval(self, seconds: int) -> None:
        settings = self._settings().model_copy(update={"interval_seconds": seconds})
        self._store(settings)
        if scheduler.is_installed():
            self._run(lambda: scheduler.set_interval(settings.interval_seconds))
        else:
            self.refresh()

    def _on_lock_mode(self, mode: str) -> None:
        self._store(self._settings().model_copy(update={"lock_screen_mode": mode}))
        wallpaper = desktop.current_wallpaper()
        if mode == "same" and wallpaper:  # don't wait for the next change
            self._run(lambda: lockscreen.set_picture(wallpaper))
        else:
            self.refresh()

    def _on_screensaver(self, on: bool) -> None:
        try:
            if on:
                screensaver.enable(self._delay.value())
            else:
                screensaver.disable()
        except WallnextError as e:
            QMessageBox.warning(self, "WallNext", str(e))
        self.refresh()

    def _on_delay(self, minutes: int) -> None:
        if screensaver.is_enabled():
            screensaver.set_timeout(minutes)

    def _preview(self) -> None:
        scr = screensaver.scr_path()
        command = (
            [str(scr), "/s"]
            if scr
            else [sys.executable, "-m", "wallnext.screensaver"]  # from source
        )
        subprocess.Popen(command)
