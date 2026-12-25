"""Settings kept on GitHub: the Settings card, and the banner offering to sync."""

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wallnext import config as cfg
from wallnext import github, sync
from wallnext.exceptions import WallnextError
from wallnext.gui.widgets import (
    Card,
    StatusIcon,
    glyph_icon,
    in_background,
    row_text,
    secondary,
    section_title,
    sized_font,
    stacked,
)
from wallnext.i18n import _
from wallnext.sync import Action, State

_SYNC, _OPEN, _COPY = "\ue895", "\ue8a7", "\ue8c8"  # Sync, OpenInNewWindow, Copy
_SETTLE_MS = 2000  # after the last change here, before offering to send it


def _open(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


def _describe(check: sync.Check) -> str:
    """The situation, in one sentence."""
    match check.state:
        case State.SAME:
            return _("Up to date with GitHub.")
        case State.PULL:
            return _("Newer settings are available on GitHub.")
        case State.PUSH if check.sha is None:
            return _("Your GitHub repository has no WallNext settings yet.")
        case State.PUSH:
            return _("Your settings changed on this computer.")
        case State.MERGE:
            return _("Your settings changed here and on GitHub.")
        case State.CONFLICT:
            return _("This computer and GitHub have different settings: pick one.")
        case State.READ_ONLY if check.sha is None:
            return _("This repository has no WallNext settings.")
        case State.READ_ONLY:
            return _("Your settings changed here. You can only read this repository.")


def _label(check: sync.Check, action: Action) -> str:
    choosing = check.state is State.CONFLICT
    match action:
        case Action.PULL:
            return _("Use GitHub's") if choosing else _("Get from GitHub")
        case Action.PUSH:
            return _("Use this computer's") if choosing else _("Send to GitHub")
        case Action.MERGE:
            return _("Combine both")


class SyncController(QObject):
    """Compares with GitHub in the background, and acts when asked to.

    `apply` saves the settings it is given and shows them in the window.
    """

    changed = Signal()  # check, error or busy
    _checked = Signal(object)
    _ran = Signal(object)

    def __init__(
        self,
        settings: Callable[[], cfg.Settings],
        apply: Callable[[cfg.Settings], None],
        parent: QObject,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._apply = apply
        self.check: sync.Check | None = None
        self.error = ""
        self.busy = False
        self._started_with = settings()  # the settings the running work reads
        self._changed_here = False  # when last compared
        self._again = False  # compare once more after the running work
        self._checked.connect(self._on_checked)
        self._ran.connect(self._on_ran)
        self._settle = QTimer(self, interval=_SETTLE_MS, singleShot=True)
        self._settle.timeout.connect(self._on_settled)

    def refresh(self) -> None:
        """Compare with GitHub."""
        settings = self._settings()
        if self.busy:
            self._again = True
        elif settings.sync_repository:
            self._start(lambda: sync.check(settings), self._checked)
        else:
            self.check, self.error = None, ""
            self.changed.emit()

    def run(self, action: Action) -> None:
        """Do what `check` offered."""
        settings, shown = self._settings(), self.check
        if self.busy or shown is None or action not in shown.actions:
            return
        self._start(lambda: sync.run(settings, action, shown), self._ran)

    def settings_changed(self) -> None:
        """The user changed something: offer to send it, once they are done."""
        if self._settings().sync_repository:
            self._settle.start()

    def _on_settled(self) -> None:
        # GitHub is only asked when the answer can differ, not at every change.
        settings = self._settings()
        if settings.sync_repository and (
            self.check is None or sync.changed_here(settings) != self._changed_here
        ):
            self.refresh()

    def _start(self, work: Callable[[], object], done) -> None:
        self.busy, self._again = True, False
        self._started_with = self._settings()
        self.changed.emit()
        in_background(work, done)

    def _finish(self, check: sync.Check | None, error: str = "") -> None:
        self.busy = False
        self.check, self.error = check, error
        settings = self._settings()
        self._changed_here = sync.changed_here(settings)
        moved = settings.sync_repository != self._started_with.sync_repository
        if self._again or moved:
            self.refresh()
        else:
            self.changed.emit()

    def _on_checked(self, result: object) -> None:
        if isinstance(result, sync.Check):
            self._finish(result)
        else:
            self._finish(None, str(result))

    def _on_ran(self, result: object) -> None:
        if not isinstance(result, sync.Outcome):
            self._finish(None, str(result))
            return
        if not result.done:
            self._finish(result.check)
            return
        if self._settings() is not self._started_with:
            # Changed here meanwhile: compare again rather than lose that.
            self._again = True
        elif result.settings is not self._started_with:
            try:
                sync.back_up()
                self._apply(result.settings)
                sync.applied(result)
            except WallnextError as e:
                self._finish(None, str(e))
                return
        self._finish(result.check)


class SyncBanner(QFrame):
    """Over the pages: offers to get, send or combine, until put off."""

    def __init__(self, controller: SyncController) -> None:
        super().__init__()
        self.setObjectName("banner")  # styled in gui/__init__.py
        self._controller = controller
        self._put_off: tuple[State, str | None] | None = None
        self._text = QLabel()
        self._actions = _Actions(controller)
        later = QPushButton(_("Later"))
        later.setFlat(True)
        later.clicked.connect(self._later)
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 8, 20, 8)
        row.setSpacing(12)
        row.addWidget(self._text, 1)
        row.addWidget(self._actions)
        row.addWidget(later)
        controller.changed.connect(self._show)
        self._show()

    def _show(self) -> None:
        check = self._controller.check
        offered = check is not None and bool(check.actions)
        if check is not None:
            self._text.setText(_describe(check))
        self.setVisible(
            offered and check is not None and self._put_off != (check.state, check.sha)
        )

    def _later(self) -> None:
        if check := self._controller.check:
            self._put_off = (check.state, check.sha)
        self._show()


class _Actions(QWidget):
    """A button for each thing the last check offers."""

    def __init__(self, controller: SyncController) -> None:
        super().__init__()
        self._controller = controller
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._buttons: dict[Action, QPushButton] = {}
        for action in Action:
            button = QPushButton()
            button.setProperty("primary", True)
            button.clicked.connect(lambda _=False, a=action: controller.run(a))
            button.hide()
            row.addWidget(button)
            self._buttons[action] = button
        controller.changed.connect(self._show)
        self._show()

    def _show(self) -> None:
        check = self._controller.check
        for action, button in self._buttons.items():
            offered = check is not None and action in check.actions
            if check is not None and offered:
                button.setText(_label(check, action))
            button.setVisible(offered)
            button.setEnabled(not self._controller.busy)


class _CodeDialog(QDialog):
    """The code to type on github.com. Closed by the caller once it was."""

    def __init__(self, code: github.DeviceCode, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Connect GitHub"))
        self._code = code
        shown = QLabel(code.user_code)
        shown.setFont(sized_font(shown, 32, QFont.Weight.DemiBold))
        shown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shown.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        go = QPushButton(_("Copy the code and open GitHub"))
        go.setProperty("primary", True)
        go.setDefault(True)
        go.clicked.connect(self._go)
        cancel = QPushButton(_("Cancel"))
        cancel.clicked.connect(self.reject)
        waiting = StatusIcon()
        waiting.busy()
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(waiting)
        buttons.addWidget(secondary(_("Waiting for GitHub…")), 1)
        buttons.addWidget(cancel)
        buttons.addWidget(go)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(section_title(_("Enter this code on GitHub")))
        layout.addWidget(shown)
        layout.addWidget(
            secondary(
                _(
                    "Only enter it on github.com. WallNext never sees your password, "
                    "and only reaches the repositories you choose."
                )
            )
        )
        layout.addLayout(buttons)
        self.setMinimumWidth(520)

    def _go(self) -> None:
        QGuiApplication.clipboard().setText(self._code.user_code)
        _open(self._code.verification_uri)


class _Account(QWidget):
    """Connect to GitHub, or disconnect. `changed` fires after either."""

    changed = Signal()
    _started = Signal(object)
    _finished = Signal(object)
    _left = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._dialog: _CodeDialog | None = None
        self._cancelled = threading.Event()
        self._choose = QPushButton(_("Choose repositories"))
        self._choose.setFlat(True)
        self._choose.setIcon(glyph_icon(_OPEN, self))
        self._choose.clicked.connect(lambda: _open(github.install_url()))
        self._button = QPushButton()
        self._button.clicked.connect(self._toggle)
        self.status = secondary("")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self._choose)
        row.addWidget(self._button)
        self._started.connect(self._on_started)
        self._finished.connect(self._on_finished)
        self._left.connect(self._on_finished)
        self.show_account()

    def show_account(self, error: str = "") -> None:
        name = github.signed_in_as()
        self._connected = name is not None
        self._choose.setVisible(self._connected)
        self._button.setEnabled(True)
        self._button.setText(_("Disconnect") if self._connected else _("Connect"))
        if error:
            self.status.setText(error)
        elif self._connected:
            self.status.setText(
                _("Connected as {name}.").format(name=name) if name else _("Connected.")
            )
        else:
            self.status.setText(
                _("Needed for a private repository, and to send your settings.")
            )

    def _toggle(self) -> None:
        self._button.setEnabled(False)
        if self._connected:
            in_background(github.sign_out, self._left)
        else:
            in_background(github.start_sign_in, self._started)

    def _on_started(self, code: object) -> None:
        if not isinstance(code, github.DeviceCode):
            self.show_account(str(code))
            return
        cancelled = self._cancelled = threading.Event()
        in_background(lambda: github.finish_sign_in(code, cancelled), self._finished)
        self._dialog = _CodeDialog(code, self)
        self._dialog.rejected.connect(cancelled.set)
        self._dialog.open()

    def _on_finished(self, result: object) -> None:
        if self._dialog:
            self._dialog.accept()
            self._dialog.deleteLater()
            self._dialog = None
        failed = isinstance(result, WallnextError)
        self.show_account(str(result) if failed else "")
        if not failed:
            self.changed.emit()


class SyncCard(Card):
    """The Settings section: the account, the repository, and the situation."""

    def __init__(
        self,
        settings: Callable[[], cfg.Settings],
        store: Callable[[cfg.Settings], None],
        controller: SyncController,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._store = store
        self._controller = controller

        self._account: _Account | None = None
        if github.can_sign_in():
            self._account = _Account()
            self._account.changed.connect(controller.refresh)
            self.add_row(
                row_text(_("GitHub account"), self._account.status), self._account
            )

        self._repository = QLineEdit(settings().sync_repository)
        self._repository.setPlaceholderText(_("owner/name"))
        self._repository.setAccessibleName(_("Repository"))
        self._repository.setClearButtonEnabled(True)
        self._repository.setMinimumWidth(260)
        self._repository.editingFinished.connect(self._on_repository)
        self._invalid = secondary("")
        self._invalid.setProperty("danger", True)
        self._invalid.hide()
        create = None
        if github.can_sign_in():
            create = QPushButton(_("Create one"))
            create.setFlat(True)
            create.setIcon(glyph_icon(_OPEN, self))
            create.clicked.connect(lambda: _open(github.new_repository_url()))
        self.add_row(
            stacked(
                QLabel(_("Repository")),
                secondary(
                    _(
                        "Your feeds and settings are kept there, in {file}. API keys "
                        "and folders stay on this computer."
                    ).format(file=sync.FILE)
                ),
                self._invalid,
            ),
            create,
            self._repository,
        )

        self._state = QLabel(wordWrap=True)
        self._note = secondary("")
        self._icon = StatusIcon()
        self._refresh = QPushButton(_("Check now"))
        self._refresh.setIcon(glyph_icon(_SYNC, self))
        self._refresh.clicked.connect(controller.refresh)
        self.add_row(
            stacked(self._state, self._note),
            self._icon,
            _Actions(controller),
            self._refresh,
        )
        controller.changed.connect(self._show)
        self._show()

    def _on_repository(self) -> None:
        text = self._repository.text().strip()
        try:
            name = github.parse_repository(text) if text else ""
        except WallnextError as e:
            self._invalid.setText(str(e))
            self._invalid.show()
            return
        self._invalid.hide()
        self._repository.setText(name)
        settings = self._settings()
        if name != settings.sync_repository:
            self._store(settings.model_copy(update={"sync_repository": name}))
            self._controller.refresh()

    def _show(self) -> None:
        controller = self._controller
        check = controller.check
        repository = self._settings().sync_repository
        self._refresh.setEnabled(bool(repository) and not controller.busy)
        notes: list[str] = []
        if not repository:
            self._icon.clear()
            self._state.setText(_("Off: enter a repository to start."))
        elif controller.busy:
            self._icon.busy()
            self._state.setText(_("Comparing with GitHub…"))
        elif controller.error:
            self._icon.error(controller.error)
            self._state.setText(controller.error)
            if self._account:  # the connection may have ended
                self._account.show_account()
        elif check:
            if check.state is State.SAME:
                self._icon.ok()
            else:
                self._icon.clear()
            self._state.setText(_describe(check))
            if check.repository.writable and not check.repository.private:
                notes.append(
                    _("This repository is public: anyone can see your searches.")
                )
            if check.state is State.CONFLICT:
                notes.append(
                    _("The settings replaced here are kept in config.backup.toml.")
                )
        self._note.setText(" ".join(notes))
        self._note.setVisible(bool(notes))
