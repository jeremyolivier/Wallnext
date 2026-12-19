"""The main window: the navigation rail and its pages."""

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication, QShowEvent
from PySide6.QtWidgets import QVBoxLayout, QWidget

from wallnext import config as cfg
from wallnext.gui import theme
from wallnext.gui.feeds import FeedsPage
from wallnext.gui.history import HistoryPage
from wallnext.gui.home import HomePage
from wallnext.gui.settings import SettingsPage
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
        navigation.add_page(
            _("Settings"),
            _SETTINGS,
            SettingsPage(lambda: self._settings, self._store),
            width=780,
        )
        navigation.add_footer(chip)
        if page:
            navigation.select(page)
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            lambda _: QTimer.singleShot(0, self._on_scheme_changed)
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(navigation)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        theme.style_title_bar(self)

    def _on_scheme_changed(self) -> None:
        """Windows, or the Theme setting, switched between light and dark."""
        theme.apply_palette()
        restyle(self)
        theme.style_title_bar(self)

    def _store(self, settings: cfg.Settings) -> None:
        cfg.save(settings)
        self._settings = settings

    def _feeds_changed(self, settings: cfg.Settings) -> None:
        self._store(settings)
        self._home.refresh_feeds()
