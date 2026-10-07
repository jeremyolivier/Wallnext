"""The screensaver itself: one full-screen slideshow window per screen.

New pictures are fetched from the screensaver's feed while it runs; until one
is ready, it shows pictures kept from before. Any key, click or mouse move
closes every window at once. When anything is wrong (no picture at all, the
scene fails to load, another instance runs), it exits right away instead of
leaving a black screen.
"""

import random
import sys
import tempfile
import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import QEvent, QLockFile, QObject, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QColor, QCursor, QGuiApplication
from PySide6.QtQuick import QQuickView

from wallnext import config
from wallnext.screensaver import cache
from wallnext.wallpaper import current_wallpaper

_QML = Path(__file__).with_name("slideshow.qml")
# Mouse travel (px) tolerated before quitting: mice jitter on their own.
_MOUSE_SLACK = 12


class _QuitOnInput(QObject):
    """Quit on a key, a click, or a real mouse move.

    The cursor is polled rather than read from mouse events: they do not reliably
    reach an application-wide filter for Qt Quick windows.
    """

    def __init__(self, app: QGuiApplication) -> None:
        super().__init__(app)
        self._app = app
        self._origin = QCursor.pos()
        self._poll = QTimer(self, interval=100)
        self._poll.timeout.connect(self._check_cursor)
        self._poll.start()
        app.installEventFilter(self)

    def _check_cursor(self) -> None:
        if (QCursor.pos() - self._origin).manhattanLength() > _MOUSE_SLACK:
            self._app.quit()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (
            QEvent.Type.KeyPress,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
        ):
            self._app.quit()
        return False


class _Feeder(QObject):
    """The pictures for the slideshows, each new one fetched while one shows."""

    def __init__(self, kept: list[Path], ahead: int) -> None:
        super().__init__()
        self._settings = config.load()
        self._kept = kept  # shown again while nothing new is ready
        self._ready: deque[Path] = deque()  # appended by the fetching thread
        self._ahead = ahead  # one per screen: each takes one per slide
        self._fetching = False

    @Slot(result=str)
    def take(self) -> str:
        """The next picture's URL: a new one if ready, else a kept one."""
        picture = self._ready.popleft() if self._ready else random.choice(self._kept)
        if len(self._ready) < self._ahead and not self._fetching:
            self._fetching = True
            threading.Thread(target=self._fetch, daemon=True).start()
        return QUrl.fromLocalFile(str(picture)).toString()

    def _fetch(self) -> None:
        try:
            for _ in range(3):  # a pick may fail: another source, another page
                if picture := cache.fetch(self._settings):
                    self._ready.append(picture)
                    self._kept.append(picture)
                    return
        finally:
            self._fetching = False


def run() -> None:
    """Show the screensaver until a key, a click or the mouse moves."""
    # Windows may start it again while it runs: only one instance at a time.
    lock = QLockFile(str(Path(tempfile.gettempdir()) / "wallnext-screensaver.lock"))
    if not lock.tryLock(0):
        return
    wallpaper = current_wallpaper()
    kept = cache.pictures() or ([wallpaper] if wallpaper else [])
    if not kept:
        return

    app = QGuiApplication(sys.argv)
    feeder = _Feeder(kept, ahead=len(app.screens()))
    views = []
    for screen in app.screens():
        view = QQuickView()
        view.setColor(QColor("black"))
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.setInitialProperties({"feeder": feeder})
        view.setSource(QUrl.fromLocalFile(str(_QML)))
        if view.status() != QQuickView.Status.Ready:
            print(view.errors(), file=sys.stderr)
            return
        view.setScreen(screen)
        view.setGeometry(screen.geometry())
        view.showFullScreen()
        views.append(view)

    app.setOverrideCursor(Qt.CursorShape.BlankCursor)
    _QuitOnInput(app)
    app.exec()
