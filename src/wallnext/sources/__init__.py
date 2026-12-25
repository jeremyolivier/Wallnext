import random
from pathlib import Path

from wallnext.config import (
    ApodSettings,
    FeedSource,
    NasaImagesSettings,
    WallhavenSettings,
    WikimediaSettings,
)
from wallnext.exceptions import WallnextError
from wallnext.i18n import _
from wallnext.sources.apod.source import ApodSource
from wallnext.sources.base import Wallpaper, WallpaperSource
from wallnext.sources.bing.source import BingSource
from wallnext.sources.nasa_images.source import NasaImagesSource
from wallnext.sources.spotlight.source import SpotlightSource
from wallnext.sources.wallhaven.client import WallhavenRequester
from wallnext.sources.wallhaven.source import WallhavenSource
from wallnext.sources.wikimedia.source import WikimediaSource
from wallnext.system import credentials

__all__ = ["SOURCES", "Wallpaper", "WallpaperSource", "create", "identify"]

# Keyed like config.SOURCE_TYPES.
SOURCES: dict[str, type[WallpaperSource]] = {
    "wallhaven": WallhavenSource,
    "apod": ApodSource,
    "nasa_images": NasaImagesSource,
    "wikimedia": WikimediaSource,
    "bing": BingSource,
    "spotlight": SpotlightSource,
}


def _build(source: FeedSource) -> WallpaperSource:
    settings = source.settings()
    match source.source_type:
        case "wallhaven":
            assert isinstance(settings, WallhavenSettings)
            if settings.mode == "collection" and settings.collection_id is not None:
                return WallhavenSource(
                    WallhavenRequester(credentials.get("wallhaven")),
                    collection=(settings.username, settings.collection_id),
                    purity=settings.purity,
                )
            return WallhavenSource(**settings.search_params())
        case "apod":
            assert isinstance(settings, ApodSettings)
            return ApodSource(atleast=settings.atleast)
        case "nasa_images":
            assert isinstance(settings, NasaImagesSettings)
            return NasaImagesSource(query=settings.query, atleast=settings.atleast)
        case "wikimedia":
            assert isinstance(settings, WikimediaSettings)
            return WikimediaSource(atleast=settings.atleast)
        case "bing":
            return BingSource()
        case "spotlight":
            return SpotlightSource()
    raise ValueError(f"Unknown source: {source.source_type}")


def create(sources: list[FeedSource]) -> WallpaperSource:
    """One of a feed's sources, picked at random."""
    if not sources:
        raise WallnextError(
            _("This feed has no source — add one in the settings window.")
        )
    return _build(random.choice(sources))


def identify(wallpaper: Path) -> tuple[type[WallpaperSource], str] | None:
    """The source a downloaded wallpaper came from and its web page, if known."""
    for source in SOURCES.values():
        if url := source.page_url(wallpaper):
            return source, url
    return None
