"""The main window: the navigation rail and its pages."""

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut, QShowEvent
from PySide6.QtWidgets import QVBoxLayout, QWidget

from wallnext import config as cfg
from wallnext.gui import theme
from wallnext.gui.feeds import FeedsPage
from wallnext.gui.history import HistoryPage
from wallnext.gui.home import HomePage
from wallnext.gui.settings import SettingsPage
from wallnext.gui.sync import SyncBanner, SyncController
from wallnext.gui.widgets import Navigation, StatusChip, restyle, secondary
from wallnext.i18n import _

# Segoe Fluent Icons code points: Home, Library, History, Settings.
_HOME, _FEEDS, _HISTORY, _SETTINGS = "\ue80f", "\ue8f1", "\ue81c", "\ue713"


class SettingsWindow(QWidget):
    """Made to be shown maximized: the wide pages lay out side by side."""

    def __init__(self, page: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle("WallNext")
        self.setMinimumSize(1100, 700)
        self._settings = cfg.load()
        self._sync = SyncController(lambda: self._settings, self._replace, self)

        chip = StatusChip()
        self._home = HomePage(lambda: self._settings, self._store)
        self._home.status_changed.connect(chip.set_status)
        self._feeds = FeedsPage(lambda: self._settings, self._feeds_changed)
        self._home.followers_changed.connect(self._feeds.refresh)
        history = HistoryPage()
        self._home.wallpaper_changed.connect(history.reload)
        self._home.refresh()  # the chip missed the first status

        navigation = Navigation()
        navigation.add_page(_("Home"), _HOME, self._home, width=None)
        navigation.add_page(
            _("Feeds"), _FEEDS, self._feeds, fill=True, width=None, heading=False
        )
        navigation.add_page(
            _("History"),
            _HISTORY,
            secondary(_("Past wallpapers, newest first, with a link to their page.")),
            history,
            width=None,
        )
        self._preferences = SettingsPage(
            lambda: self._settings, self._store, self._sync
        )
        navigation.add_page(
            _("Settings"),
            _SETTINGS,
            self._preferences,
            width=780,
        )
        navigation.add_footer(chip)
        if page:
            navigation.select(page)
        # Keyboard: Ctrl+1..4 switch pages, F5 reloads the visible one.
        self._navigation = navigation
        self._refreshers = [
            self._home.refresh,
            self._feeds.refresh,
            history.reload,
            self._sync.refresh,
        ]
        for index in range(len(self._refreshers)):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self)
            shortcut.activated.connect(lambda i=index: navigation.select_index(i))
        QShortcut(QKeySequence("F5"), self).activated.connect(self._refresh_current)
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            lambda _: QTimer.singleShot(0, self._on_scheme_changed)
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(SyncBanner(self._sync))
        layout.addWidget(navigation, 1)
        self._sync.refresh()  # GitHub may hold newer settings

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        theme.style_title_bar(self)

    def _on_scheme_changed(self) -> None:
        """The system, or the Theme setting, switched between light and dark."""
        theme.apply_palette()
        restyle(self)
        theme.style_title_bar(self)

    def _refresh_current(self) -> None:
        """F5: reload the visible page (Settings: compare with GitHub)."""
        self._refreshers[self._navigation.current_index()]()

    def _store(self, settings: cfg.Settings) -> None:
        cfg.save(settings)
        self._settings = settings
        self._sync.settings_changed()

    def _replace(self, settings: cfg.Settings) -> None:
        """Save settings that came from GitHub, and show them everywhere."""
        old = self._settings
        self._store(settings)
        self._home.refresh_feeds()
        if settings.interval_seconds != old.interval_seconds:
            self._home.reschedule()
        self._feeds.refresh()
        self._preferences.refresh()
        if settings.theme != old.theme:
            theme.apply(settings.theme)
        if settings.language != old.language:
            # Later: the dialog would hold up the end of the sync.
            QTimer.singleShot(0, self._preferences.hint_restart)

    def _feeds_changed(self, settings: cfg.Settings) -> None:
        self._store(settings)
        self._home.refresh_feeds()
