from wallnext.i18n import _


class WallnextError(Exception):
    """Base exception for wallnext."""


class SourceError(WallnextError):
    """A wallpaper source could not provide a wallpaper."""


class SourceAPIError(SourceError):
    """HTTP error returned by a source's API."""

    def __init__(self, source: str, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(
            _("{source} API error {code}: {message}").format(
                source=source, code=status_code, message=message
            )
        )


class SourceNetworkError(SourceError):
    """Network or timeout error reaching a source's API."""


class WallpaperSetError(WallnextError):
    """Failed to apply the wallpaper to the desktop."""


class DownloadError(WallnextError):
    """Failed to download a wallpaper image."""


class GitHubError(WallnextError):
    """GitHub could not be reached, or refused a request."""


class GitHubConflictError(GitHubError):
    """The file changed on GitHub since it was read."""


class SyncError(WallnextError):
    """The settings kept on GitHub cannot be used."""
