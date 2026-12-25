"""Settings shared between computers through a file in a GitHub repository.

Nothing moves by itself: `check` compares this computer with GitHub and tells
what could be done, the window offers it, and `run` does it once accepted. The
version both sides last agreed on (sync.json) tells which side changed since; a
change on each side is merged when they do not touch the same thing.
"""

import json
import shutil
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import tomli_w
from pydantic import ValidationError

from wallnext import config as cfg
from wallnext import github
from wallnext.exceptions import SyncError
from wallnext.i18n import _

FILE = "wallnext.toml"
_VERSION = 1
_HEADER = "# WallNext settings, shared between computers by the app.\n\n"
_MESSAGE = "🔧 Update WallNext settings"

# What is shared. The rest belongs to one computer (folders, the repository
# itself), and must never be taken from a file someone else may have written.
SHARED = (
    "interval_seconds",
    "theme",
    "language",
    "lock_screen_mode",
    "wallpaper_feed",
    "lockscreen_feed",
    "screensaver_feed",
    "feeds",
)

# Settings as plain data, limited to SHARED.
type Shared = dict[str, Any]


class State(StrEnum):
    SAME = "same"
    PULL = "pull"  # GitHub is newer
    PUSH = "push"  # this computer is newer
    MERGE = "merge"  # both changed, not the same things
    CONFLICT = "conflict"  # both changed the same things
    READ_ONLY = "read-only"  # this computer is newer, but may not write


class Action(StrEnum):
    PULL = "pull"
    PUSH = "push"
    MERGE = "merge"


@dataclass(frozen=True)
class Check:
    """How this computer compares with GitHub."""

    state: State
    repository: github.Repository
    sha: str | None = None  # the file's version on GitHub, None without a file
    remote: Shared | None = None
    merged: Shared | None = None  # for MERGE

    @property
    def actions(self) -> tuple[Action, ...]:
        match self.state:
            case State.PULL:
                return (Action.PULL,)
            case State.PUSH:
                return (Action.PUSH,)
            case State.MERGE:
                return (Action.MERGE,)
            case State.CONFLICT if self.repository.writable:
                return (Action.PULL, Action.PUSH)
            case State.CONFLICT:
                return (Action.PULL,)
        return ()


@dataclass(frozen=True)
class Outcome:
    """After `run`: the settings to use here, and the situation now."""

    check: Check
    settings: cfg.Settings
    done: bool  # False: the situation changed meanwhile, nothing was done


def shared(settings: cfg.Settings) -> Shared:
    return settings.model_dump(mode="json", exclude_none=True, include=set(SHARED))


def with_shared(settings: cfg.Settings, values: Shared) -> cfg.Settings:
    """`settings` with the shared part replaced by `values`."""
    own = settings.model_dump(mode="json", exclude_none=True)
    values = {key: value for key, value in values.items() if key in SHARED}
    try:
        return cfg.Settings.model_validate({**own, **values})
    except ValidationError as e:
        raise SyncError(
            _(
                "The settings on GitHub cannot be read: they may come from a newer "
                "version of WallNext."
            )
        ) from e


# --- the version both sides last agreed on ----------------------------------


def _state_path() -> Path:
    return cfg.app_data_dir() / "sync.json"


def _agreed(repository: str) -> Shared | None:
    """What both sides last agreed on, None the first time with `repository`."""
    try:
        state = json.loads(_state_path().read_text("utf-8"))
    except OSError, ValueError:
        return None
    if not isinstance(state, dict) or state.get("repository") != repository.lower():
        return None
    agreed = state.get("shared")
    return agreed if isinstance(agreed, dict) else None


def _agree(repository: str, values: Shared) -> None:
    path = _state_path()
    text = json.dumps(
        {"repository": repository.lower(), "shared": values}, ensure_ascii=False
    )
    tmp = path.with_suffix(".json.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        raise SyncError(_("Cannot write {path}: {error}").format(path=path, error=e))


def changed_here(settings: cfg.Settings) -> bool:
    """Whether this computer changed since both sides agreed. Without network."""
    agreed = _agreed(settings.sync_repository)
    if agreed is None:
        return False
    return shared(with_shared(settings, agreed)) != shared(settings)


# --- comparing ---------------------------------------------------------------


def _parse(text: str) -> Shared:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise SyncError(
            _("{file} on GitHub is damaged: {error}").format(file=FILE, error=e)
        ) from e
    version = data.get("version", _VERSION)
    if not isinstance(version, int) or version > _VERSION:
        raise SyncError(
            _("The settings on GitHub come from a newer WallNext: update this one.")
        )
    # Written by hand, a feed may lack an id. A random one would differ at each
    # reading, and look like a change.
    _number(data.get("feeds"), "feed")
    return data


def _number(items: Any, prefix: str) -> None:
    """Give an id to each of `items` (feeds, sources) without one."""
    for index, item in enumerate(items if isinstance(items, list) else [], 1):
        if isinstance(item, dict):
            item.setdefault("id", f"{prefix}{index}")
            _number(item.get("sources"), "source")


def _render(values: Shared) -> str:
    return _HEADER + tomli_w.dumps({"version": _VERSION, **values})


class _Clash(Exception):
    """Both sides changed the same thing."""


def _pick(base: Any, here: Any, there: Any) -> Any:
    """The side that changed since `base`."""
    if here == there or there == base:
        return here
    if here == base:
        return there
    raise _Clash


def _merge(base: Shared, here: Shared, there: Shared) -> Shared | None:
    """Both sides' changes together, feed by feed; None when they clash."""
    old, mine, theirs = (
        {feed["id"]: feed for feed in side["feeds"]} for side in (base, here, there)
    )
    try:
        merged = {
            key: _pick(base.get(key), here.get(key), there.get(key))
            for key in SHARED
            if key != "feeds"
        }
        feeds = [
            _pick(old.get(id), mine.get(id), theirs.get(id))
            for id in dict.fromkeys([*theirs, *mine])
        ]
    except _Clash:
        return None
    merged["feeds"] = [feed for feed in feeds if feed is not None]
    ids = {feed["id"] for feed in merged["feeds"]}
    followed = {merged[key] for key in SHARED if key.endswith("_feed")}
    # One side removed a feed the other now follows.
    return merged if followed <= ids else None


def _without_source_ids(values: Shared) -> Shared:
    """Each install gives its own, random, even to the default feed's source."""
    feeds = [
        {**feed, "sources": [{**source, "id": ""} for source in feed["sources"]]}
        for feed in values["feeds"]
    ]
    return {**values, "feeds": feeds}


def check(settings: cfg.Settings) -> Check:
    """Compare this computer with the repository of `settings`."""
    name = settings.sync_repository
    repository = github.repository(name)
    here = shared(settings)
    found = github.read_file(name, FILE)
    if found is None:
        state = State.PUSH if repository.writable else State.READ_ONLY
        return Check(state, repository)
    text, sha = found
    # Through the model: a file written by hand or by another version compares
    # by what it means. What it does not mention stays as it is here.
    there = shared(with_shared(settings, _parse(text)))

    def result(state: State, merged: Shared | None = None) -> Check:
        return Check(state, repository, sha, there, merged)

    if here == there:
        _agree(name, here)
        return result(State.SAME)
    agreed = _agreed(name)
    if agreed is None:
        # The first time: nothing is lost by replacing untouched settings.
        ours = _without_source_ids(here)
        nothing_lost = ours in (
            _without_source_ids(shared(cfg.Settings())),
            _without_source_ids(there),
        )
        return result(State.PULL if nothing_lost else State.CONFLICT)
    base = shared(with_shared(settings, agreed))
    if here == base:
        return result(State.PULL)
    if there == base:
        return result(State.PUSH if repository.writable else State.READ_ONLY)
    merged = _merge(base, here, there)
    return result(State.MERGE, merged) if merged else result(State.CONFLICT)


# --- acting --------------------------------------------------------------------


def run(settings: cfg.Settings, action: Action, shown: Check) -> Outcome:
    """Do `action`, which the user accepted when seeing `shown`.

    The caller saves the returned settings, then calls `applied`. Nothing is done
    when the situation is no longer the one the user saw.
    """
    now = check(settings)
    if (now.state, now.sha) != (shown.state, shown.sha) or action not in now.actions:
        return Outcome(now, settings, done=False)
    name = settings.sync_repository
    if action is Action.PUSH:
        values = shared(settings)
    else:
        source = now.remote if action is Action.PULL else now.merged
        assert source is not None  # else the action is not offered
        settings = with_shared(settings, source)
        values = shared(settings)
    sha = now.sha
    if action is not Action.PULL and now.repository.writable:
        sha = github.write_file(name, FILE, _render(values), sha, _MESSAGE)
        there = values
    else:
        there = now.remote
        assert there is not None  # else there is nothing to pull or merge
    if action is Action.PUSH:
        _agree(name, there)  # nothing to save here first
    state = State.SAME if there == values else State.READ_ONLY
    return Outcome(Check(state, now.repository, sha, there), settings, done=True)


def back_up() -> None:
    """Keep the settings about to be replaced, as config.backup.toml."""
    path = cfg.config_path()
    if path.exists():
        try:
            shutil.copyfile(path, path.with_name("config.backup.toml"))
        except OSError as e:
            raise SyncError(
                _("Cannot write {path}: {error}").format(path=path.parent, error=e)
            )


def applied(outcome: Outcome) -> None:
    """The settings of `outcome` are saved here: both sides agree on GitHub's."""
    assert outcome.check.remote is not None
    _agree(outcome.settings.sync_repository, outcome.check.remote)
