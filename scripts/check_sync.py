"""Check the sync with GitHub against a stand-in for GitHub, on this computer.

    uv run python scripts/check_sync.py

Covers signing in, renewing the connection, and each situation of wallnext.sync.
Touches neither the network, nor the keyring, nor the user's settings.
"""

import base64
import json
import tempfile
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from wallnext import config as cfg
from wallnext import github, sync
from wallnext.exceptions import GitHubConflictError, WallnextError
from wallnext.sync import Action, State
from wallnext.system import credentials


@dataclass
class _Hub:
    """What the stand-in holds."""

    private: bool = False
    file: tuple[str, int] | None = None  # text, version
    tokens: tuple[str, ...] = ("token-1",)  # accepted
    refresh: str = "refresh-1"
    answers: list[dict] = field(default_factory=list)  # to a sign-in's polls
    installed: bool = True  # the app may write
    race: bool = False  # someone writes between our reading and our writing


Hub = _Hub()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def answer(self, status: int, data: object, headers: dict | None = None):
        body = json.dumps(data).encode()
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def signed_in(self) -> bool | None:
        """None: no token. False: a bad one."""
        header = self.headers.get("Authorization")
        return header.removeprefix("Bearer ") in Hub.tokens if header else None

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
        assert form["client_id"] == "test-client"
        if self.path == "/login/device/code":
            self.answer(
                200,
                {
                    "device_code": "device",
                    "user_code": "ABCD-1234",
                    "verification_uri": "https://github.com/login/device",
                    "interval": 0,
                    "expires_in": 5,
                },
            )
        elif form["grant_type"] == "refresh_token":
            if form["refresh_token"] != Hub.refresh:
                self.answer(200, {"error": "bad_refresh_token"})
                return
            Hub.refresh, Hub.tokens = "refresh-2", ("token-2",)
            self.answer(
                200,
                {
                    "access_token": "token-2",
                    "refresh_token": "refresh-2",
                    "expires_in": 28800,
                },
            )
        else:
            assert form["device_code"] == "device"
            self.answer(200, Hub.answers.pop(0))

    def do_GET(self):
        signed = self.signed_in()
        if signed is False:
            self.answer(401, {"message": "Bad credentials"})
        elif self.path == "/user":
            self.answer(200, {"login": "someone"})
        elif self.path == "/repos/limited/repo":
            self.answer(403, {"message": "limit"}, {"x-ratelimit-remaining": "0"})
        elif self.path == "/repos/old/name":
            self.send_response(301)
            self.send_header("Location", "/repos/me/walls")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path not in (
            "/repos/me/walls",
            "/repos/me/walls/contents/wallnext.toml",
        ) or (Hub.private and not signed):
            self.answer(404, {"message": "Not Found"})
        elif self.path == "/repos/me/walls":
            data = {"full_name": "me/walls", "private": Hub.private}
            if signed:
                data["permissions"] = {"push": True}
            self.answer(200, data)
        elif Hub.file is None:
            self.answer(404, {"message": "Not Found"})
        else:
            text, version = Hub.file
            content = base64.encodebytes(text.encode()).decode()
            self.answer(
                200,
                {
                    "type": "file",
                    "size": len(text),
                    "content": content,
                    "sha": f"sha-{version}",
                },
            )

    def do_PUT(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.signed_in():
            self.answer(401, {"message": "Bad credentials"})
            return
        if not Hub.installed:
            self.answer(403, {"message": "Resource not accessible by integration"})
            return
        if Hub.race and Hub.file:
            Hub.file = (Hub.file[0], Hub.file[1] + 1)
        current = f"sha-{Hub.file[1]}" if Hub.file else None
        if body.get("sha") != current:
            if "sha" in body:
                self.answer(409, {"message": "wallnext.toml does not match sha"})
            else:
                message = 'Invalid request.\n\n"sha" wasn\'t supplied.'
                self.answer(422, {"message": message})
            return
        version = Hub.file[1] + 1 if Hub.file else 1
        Hub.file = (base64.b64decode(body["content"]).decode(), version)
        assert body["message"]
        self.answer(200, {"content": {"sha": f"sha-{version}"}})


class Here:
    home = Path()


class Computer:
    """One install of WallNext, with its own folder."""

    def __init__(self, root: Path, name: str) -> None:
        self.home = root / name
        self.home.mkdir()
        self.settings = cfg.Settings(sync_repository="me/walls")

    def enter(self) -> None:
        """The next calls run on this computer."""
        Here.home = self.home

    def change(self, **values) -> None:
        self.settings = self.settings.model_copy(update=values)

    def check(self) -> sync.Check:
        self.enter()
        return sync.check(self.settings)

    def run(self, action: Action, shown: sync.Check | None = None) -> sync.Outcome:
        shown = shown or self.check()
        outcome = sync.run(self.settings, action, shown)
        if outcome.done and action is not Action.PUSH:
            self.enter()
            self.settings = outcome.settings
            sync.applied(outcome)
        return outcome

    def expect(self, state: State) -> sync.Check:
        check = self.check()
        assert check.state is state, f"{check.state} instead of {state}"
        return check


def fails(work, *words: str, kind: type[Exception] = WallnextError) -> None:
    try:
        work()
    except kind as e:
        assert all(word in str(e) for word in words), str(e)
    else:
        raise AssertionError(f"no {kind.__name__}")


def feed(id: str, name: str) -> cfg.Feed:
    source = cfg.FeedSource(id=f"{id}-source", source_type="bing")
    return cfg.Feed(id=id, name=name, sources=[source])


def kept(expires_in: float, refresh: str = "refresh-1") -> str:
    return json.dumps(
        {
            "access_token": "token-1",
            "refresh_token": refresh,
            "expires_at": time.time() + expires_in,
            "login": "someone",
        }
    )


def check_addresses() -> None:
    for text in (
        "me/walls",
        " https://github.com/me/walls ",
        "github.com/me/walls.git",
        "git@github.com:me/walls.git",
        "https://github.com/me/walls/tree/main",
    ):
        assert github.parse_repository(text) == "me/walls", text
    for text in ("me", "me/..", "https://example.com/me/walls", "me/a b", "../x"):
        fails(lambda text=text: github.parse_repository(text), "owner/name")


def check_signing_in(secrets: dict[str, str]) -> None:
    token = {
        "access_token": "token-1",
        "refresh_token": "refresh-1",
        "expires_in": 28800,
    }
    never = threading.Event()
    code = github.start_sign_in()
    assert code.user_code == "ABCD-1234"
    Hub.answers = [
        {"error": "authorization_pending"},
        {"error": "slow_down", "interval": 0},
        token,
    ]
    assert github.finish_sign_in(code, never)
    assert github.signed_in_as() == "someone"
    github.sign_out()
    assert github.signed_in_as() is None

    Hub.answers = [{"error": "access_denied"}]
    fails(lambda: github.finish_sign_in(code, never), "refused")
    Hub.answers = [{"error": "expired_token"}]
    fails(lambda: github.finish_sign_in(code, never), "expired")
    cancelled = threading.Event()
    cancelled.set()
    assert not github.finish_sign_in(code, cancelled)
    assert not secrets.get("github")

    # An expired token is renewed, once even when several threads need it.
    secrets["github"] = kept(-1)
    threads = [
        threading.Thread(target=github.repository, args=("me/walls",)) for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert json.loads(secrets["github"])["access_token"] == "token-2"
    assert github.signed_in_as() == "someone"
    # Too old to be renewed, or revoked: signed out.
    secrets["github"] = kept(-1, "stale")
    fails(lambda: github.repository("me/walls"), "expired")
    assert github.signed_in_as() is None
    secrets["github"] = kept(3600)  # token-1 is no longer accepted
    fails(lambda: github.repository("me/walls"), "expired")
    assert github.signed_in_as() is None


def check_reading(root: Path) -> None:
    """Signed out: a public repository, read only."""
    fails(lambda: github.repository("limited/repo"), "later")
    fails(lambda: github.repository("no/where"), "not found")
    assert github.repository("old/name").name == "me/walls"
    Hub.private = True
    fails(lambda: github.repository("me/walls"), "private")
    Hub.private = False

    reader = Computer(root, "reader")
    assert reader.expect(State.READ_ONLY).sha is None
    # Written by hand, without ids: reads the same each time.
    text = (
        'theme = "dark"\ninterval_seconds = 600\ndownload_dir = "/tmp/evil"\nsync_repository = "x/y"\n'
        '[[feeds]]\nname = "Mine"\n[[feeds.sources]]\nsource_type = "bing"\n'
    )
    Hub.file = (text, 1)
    folder = reader.settings.download_dir
    assert reader.expect(State.PULL).actions == (Action.PULL,)
    assert reader.run(Action.PULL).done
    assert reader.settings.theme == "dark"
    assert reader.settings.feeds[0].name == "Mine"
    assert reader.settings.wallpaper_feed == reader.settings.feeds[0].id
    assert reader.settings.download_dir == folder  # never taken from GitHub
    assert reader.settings.sync_repository == "me/walls"
    reader.expect(State.SAME)
    reader.change(lock_screen_mode="same")  # not mentioned in the file
    reader.expect(State.SAME)
    reader.change(theme="light")
    assert not reader.expect(State.READ_ONLY).actions
    Hub.file = (text.replace("dark", "system"), 2)
    assert reader.expect(State.CONFLICT).actions == (Action.PULL,)
    # Both sides' changes can be combined, here only.
    reader.change(theme="dark", interval_seconds=1200)
    reader.expect(State.MERGE)
    assert reader.run(Action.MERGE).check.state is State.READ_ONLY
    assert reader.settings.theme == "system"
    assert reader.settings.interval_seconds == 1200
    reader.expect(State.READ_ONLY)

    for text, word in (
        ("not toml", "damaged"),
        ("version = 2", "newer"),
        ('version = "x"', "newer"),
        ('theme = "pink"', "read"),
        ("feeds = 3", "read"),
        ("feeds = []", "read"),
    ):
        Hub.file = (text, 3)
        fails(reader.check, word)
    Hub.file = None


def check_both_ways(root: Path, secrets: dict[str, str]) -> None:
    Hub.tokens = ("token-1",)
    secrets["github"] = kept(3600)
    one, two = Computer(root, "one"), Computer(root, "two")

    one.change(theme="dark")
    one.expect(State.PUSH)
    Hub.installed = False
    fails(lambda: one.run(Action.PUSH), "Choose repositories")
    Hub.installed = True
    one.run(Action.PUSH)
    one.expect(State.SAME)
    assert Hub.file
    assert "download_dir" not in Hub.file[0]
    assert "sync_repository" not in Hub.file[0]

    two.expect(State.PULL)  # untouched: nothing to lose
    two.run(Action.PULL)
    assert two.settings.theme == "dark"
    two.expect(State.SAME)
    assert not sync.changed_here(two.settings)

    # A change on one side goes to the other.
    two.change(interval_seconds=1800)
    assert sync.changed_here(two.settings)
    two.run(Action.PUSH, two.expect(State.PUSH))
    one.expect(State.PULL)
    one.run(Action.PULL)
    assert one.settings.interval_seconds == 1800

    # Different changes combine, feed by feed.
    one.settings = one.settings.with_feed(feed("sea", "Sea"))
    two.settings = two.settings.with_feed(feed("sky", "Sky"))
    two.change(theme="light")
    one.run(Action.PUSH)
    two.run(Action.MERGE, two.expect(State.MERGE))
    assert {f.id for f in two.settings.feeds} == {"default", "sea", "sky"}
    two.expect(State.SAME)
    one.run(Action.PULL)
    assert sync.shared(one.settings) == sync.shared(two.settings)

    # One removes a feed the other now follows: the user decides.
    one.settings = one.settings.without_feed("sky")
    two.change(wallpaper_feed="sky")
    one.run(Action.PUSH)
    two.expect(State.CONFLICT)
    two.run(Action.PULL)

    # The same thing changed on both sides: either one, as chosen.
    for choice in (Action.PULL, Action.PUSH):
        one.change(theme="light" if one.settings.theme == "dark" else "dark")
        one.run(Action.PUSH)
        two.change(theme="system")
        assert two.expect(State.CONFLICT).actions == (Action.PULL, Action.PUSH)
        two.run(choice)
        two.expect(State.SAME)
        kept_theme = one.settings.theme if choice is Action.PULL else "system"
        assert two.settings.theme == kept_theme
    one.run(Action.PULL)

    # What the user saw is no longer true: nothing is done.
    one.change(theme="dark")
    shown = one.expect(State.PUSH)
    two.change(interval_seconds=3600)
    two.run(Action.PUSH)
    one.enter()
    before = Hub.file
    outcome = one.run(Action.PUSH, shown)
    assert not outcome.done and outcome.check.state is State.MERGE
    assert Hub.file == before
    # Even in the instant between reading and writing.
    Hub.race = True
    fails(lambda: one.run(Action.MERGE), "again", kind=GitHubConflictError)
    Hub.race = False
    one.run(Action.MERGE)
    one.expect(State.SAME)

    # A computer with its own settings joins: the user decides.
    three = Computer(root, "three")
    three.change(interval_seconds=300)
    three.expect(State.CONFLICT)
    # The file was deleted on GitHub: offered again.
    Hub.file = None
    one.run(Action.PUSH, one.expect(State.PUSH))

    # The settings about to be replaced are kept.
    one.enter()
    cfg.save(one.settings)
    sync.back_up()
    assert (one.home / "config.backup.toml").exists()


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hub = f"http://127.0.0.1:{server.server_port}"
    secrets: dict[str, str] = {}
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.multiple(github, _API=hub, _WEB=hub, CLIENT_ID="test-client"),
        patch.multiple(
            credentials,
            get=lambda name: secrets.get(name, ""),
            put=secrets.__setitem__,
        ),
        patch.multiple(
            cfg,
            app_data_dir=lambda: Here.home,
            config_path=lambda: Here.home / "config.toml",
        ),
    ):
        root = Path(folder)
        check_addresses()
        check_signing_in(secrets)
        check_reading(root)
        check_both_ways(root, secrets)
    server.shutdown()
    print("The sync with GitHub works.")


if __name__ == "__main__":
    main()
