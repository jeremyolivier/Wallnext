from pathlib import Path

import httpx2

from wallnext.exceptions import DownloadError
from wallnext.i18n import _
from wallnext.sources.http import USER_AGENT


def download(url: str, dest: Path) -> Path:
    """Stream `url` to `dest`, creating its directory as needed."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx2.stream(
            "GET",
            url,
            timeout=30,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        ) as resp:
            resp.raise_for_status()
            with open(dest, "wb") as f:
                f.writelines(resp.iter_bytes())
    except httpx2.HTTPStatusError as e:
        raise DownloadError(
            _("HTTP {code} for {url}").format(code=e.response.status_code, url=url)
        ) from e
    except httpx2.TimeoutException as e:
        raise DownloadError(_("Download timed out.")) from e
    except httpx2.RequestError as e:
        raise DownloadError(_("Network error: {error}").format(error=e)) from e
    return dest
