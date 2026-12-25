"""Configuration: feeds, schedule, theme.

A feed is a named group of sources. Each screen (desktop, lock screen,
screensaver) follows one feed, and its pictures come from that feed's sources.
"""

import tomllib
import uuid
from pathlib import Path
from typing import Any, Literal, get_args

import tomli_w
from pydantic import BaseModel, Field, model_validator

from wallnext.i18n import _
from wallnext.system import display, paths


def app_data_dir() -> Path:
    """Per-user data directory, see `system.paths`."""
    return paths.data_dir()


def config_path() -> Path:
    return paths.config_dir() / "config.toml"


def log_path() -> Path:
    return app_data_dir() / "wallnext.log"


class WallhavenSettings(BaseModel):
    query: str = ""
    categories: str = "100"
    purity: str = "100"
    sorting: str = "toplist"
    toprange: str = "1M"
    atleast: str = Field(default_factory=display.largest_resolution)
    ratios: str = ""
    # Collection mode. The API key is in the system's secret store, not here.
    mode: Literal["search", "collection"] = "search"
    username: str = ""
    collection_id: int | None = None
    collection_label: str = ""

    def search_params(self) -> dict[str, Any]:
        """Map settings onto WallhavenRequester.search() keyword arguments."""
        return self.model_dump(
            exclude={"mode", "username", "collection_id", "collection_label"}
        )


class ApodSettings(BaseModel):
    atleast: str = Field(default_factory=display.largest_resolution)


class NasaImagesSettings(BaseModel):
    query: str = "galaxy"
    atleast: str = Field(default_factory=display.largest_resolution)


class WikimediaSettings(BaseModel):
    atleast: str = Field(default_factory=display.largest_resolution)


class BingSettings(BaseModel):
    pass


class SpotlightSettings(BaseModel):
    pass


SourceType = Literal[
    "wallhaven", "apod", "nasa_images", "wikimedia", "bing", "spotlight"
]
SOURCE_TYPES: tuple[SourceType, ...] = get_args(SourceType)

# The settings model of each source type, keyed like wallnext.sources.SOURCES.
SOURCE_SETTINGS: dict[str, type[BaseModel]] = {
    "wallhaven": WallhavenSettings,
    "apod": ApodSettings,
    "nasa_images": NasaImagesSettings,
    "wikimedia": WikimediaSettings,
    "bing": BingSettings,
    "spotlight": SpotlightSettings,
}

# The settings of any source, for code that handles them all.
SourceSettings = (
    WallhavenSettings
    | ApodSettings
    | NasaImagesSettings
    | WikimediaSettings
    | BingSettings
    | SpotlightSettings
)


class FeedSource(BaseModel):
    """One source inside a feed, with its own settings.

    Only the field named after `source_type` is set, e.g. `wallhaven`.
    """

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    source_type: SourceType
    label: str = ""  # optional, e.g. "Nature search"
    wallhaven: WallhavenSettings | None = None
    apod: ApodSettings | None = None
    nasa_images: NasaImagesSettings | None = None
    wikimedia: WikimediaSettings | None = None
    bing: BingSettings | None = None
    spotlight: SpotlightSettings | None = None

    @model_validator(mode="before")
    @classmethod
    def _default_settings(cls, data: Any) -> Any:
        if isinstance(data, dict):
            kind = data.get("source_type")
            if kind in SOURCE_SETTINGS and data.get(kind) is None:
                data = {**data, kind: SOURCE_SETTINGS[kind]()}
        return data

    def settings(self) -> SourceSettings:
        """The settings of this source's type (never None: see the validator)."""
        settings = getattr(self, self.source_type)
        assert settings is not None
        return settings

    def with_settings(self, settings: BaseModel) -> FeedSource:
        """A copy with `settings` as the settings of its type."""
        return self.model_copy(update={self.source_type: settings})


class Feed(BaseModel):
    """A named group of sources, one picked at random for each picture.

    The desktop, the lock screen and the screensaver each follow a feed.
    """

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str
    sources: list[FeedSource] = Field(default_factory=list)


_DEFAULT_FEED = "default"
# The screens following a feed, by their settings field.
_FOLLOWERS = ("wallpaper_feed", "lockscreen_feed", "screensaver_feed")


def _default_feeds() -> list[Feed]:
    return [
        Feed(
            id=_DEFAULT_FEED,
            name="Default",
            sources=[FeedSource(source_type="wallhaven")],
        )
    ]


class Settings(BaseModel):
    """User-tunable settings for scheduled refreshes and one-shot commands."""

    interval_seconds: int = Field(default=600, ge=60)
    download_dir: Path = Field(default_factory=lambda: app_data_dir() / "wallpapers")
    # The lock screen picture: left alone, each new wallpaper, or its own feed.
    lock_screen_mode: Literal["off", "same", "feed"] = "off"
    theme: Literal["system", "light", "dark"] = "system"
    language: Literal["system", "en", "fr", "es", "de", "zh"] = "system"
    feeds: list[Feed] = Field(default_factory=_default_feeds, min_length=1)
    # The feed each screen follows, by id.
    wallpaper_feed: str = _DEFAULT_FEED
    lockscreen_feed: str = _DEFAULT_FEED
    screensaver_feed: str = _DEFAULT_FEED
    # "owner/name" of the GitHub repository sharing these settings between
    # computers, or "" (see wallnext.sync).
    sync_repository: str = ""

    def feed(self, feed_id: str) -> Feed | None:
        """The feed identified by `feed_id`, or None."""
        return next((f for f in self.feeds if f.id == feed_id), None)

    def wallpaper_sources(self) -> list[FeedSource]:
        return self._sources(self.wallpaper_feed)

    def lockscreen_sources(self) -> list[FeedSource]:
        return self._sources(self.lockscreen_feed)

    def screensaver_sources(self) -> list[FeedSource]:
        return self._sources(self.screensaver_feed)

    def _sources(self, feed_id: str) -> list[FeedSource]:
        feed = self.feed(feed_id)
        return feed.sources if feed else []

    def with_feed(self, feed: Feed) -> Settings:
        """A copy with `feed` replacing the one of the same id, or added."""
        feeds = [feed if f.id == feed.id else f for f in self.feeds]
        if self.feed(feed.id) is None:
            feeds.append(feed)
        return self.model_copy(update={"feeds": feeds})

    def without_feed(self, feed_id: str) -> Settings:
        """A copy without that feed: the screens following it go to the first."""
        feeds = [f for f in self.feeds if f.id != feed_id]
        if not feeds:
            raise ValueError(_("The last feed cannot be removed."))
        update: dict[str, Any] = {"feeds": feeds}
        for follower in _FOLLOWERS:
            if getattr(self, follower) == feed_id:
                update[follower] = feeds[0].id
        return self.model_copy(update=update)

    @model_validator(mode="before")
    @classmethod
    def _from_presets(cls, data: Any) -> Any:
        # Feeds were called presets: read the config.toml files of that time.
        if not isinstance(data, dict):
            return data
        renames = {
            "presets": "feeds",
            "wallpaper_preset": "wallpaper_feed",
            "lockscreen_preset": "lockscreen_feed",
            "screensaver_preset": "screensaver_feed",
        }
        data = dict(data)
        for old, new in renames.items():
            if old in data:
                data.setdefault(new, data.pop(old))  # a new key wins
        if data.get("lock_screen_mode") == "preset":
            data["lock_screen_mode"] = "feed"
        return data

    @model_validator(mode="after")
    def _known_feeds(self) -> Settings:
        # A hand-edited config may name a feed that does not exist.
        for follower in _FOLLOWERS:
            if self.feed(getattr(self, follower)) is None:
                setattr(self, follower, self.feeds[0].id)
        return self


def load() -> Settings:
    """Read settings from disk, falling back to defaults when no config exists."""
    path = config_path()
    if not path.exists():
        return Settings()
    with path.open("rb") as f:
        data = tomllib.load(f)
    return Settings.model_validate(data)


def save(settings: Settings) -> Path:
    """Persist settings to the config file, creating parent dirs as needed."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # mode="json" turns Path into str; TOML has no null, so unset values are
    # left out and come back as their default on load.
    text = tomli_w.dumps(settings.model_dump(mode="json", exclude_none=True))
    # Write a temporary file and swap it in: a failure never leaves the
    # config half written.
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return path
