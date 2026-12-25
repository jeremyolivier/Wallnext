"""GitHub, where settings can be kept: signing in, and one file of a repository.

Signing in uses a GitHub App and the device flow: the user types a short code on
github.com, so WallNext needs neither a password, nor a secret, nor a server. The
app may only read and write the contents of the repositories the user picks.
"""

import base64
import binascii
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx2

from wallnext.exceptions import GitHubConflictError, GitHubError
from wallnext.i18n import _
from wallnext.sources import http
from wallnext.system import credentials

# The GitHub App WallNext signs in with, and its name in web addresses. Both are
# public. Without them there is no sign-in: only public repositories are read.
CLIENT_ID = os.environ.get("WALLNEXT_GITHUB_CLIENT_ID", "")
APP_SLUG = os.environ.get("WALLNEXT_GITHUB_APP", "")

_API = "https://api.github.com"
_WEB = "https://github.com"
_CREDENTIAL = "github"
_DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
_MAX_FILE = 1_000_000  # bytes; the contents API gives no more

# A refresh token works once: two threads must not both use it.
_token_lock = threading.Lock()


def can_sign_in() -> bool:
    return bool(CLIENT_ID)


def install_url() -> str:
    """Where the user picks the repositories WallNext may use."""
    if APP_SLUG:
        return f"{_WEB}/apps/{APP_SLUG}/installations/new"
    return f"{_WEB}/settings/installations"


def new_repository_url() -> str:
    """GitHub's own form, filled in for a private repository."""
    return f"{_WEB}/new?name=wallnext-settings&visibility=private"


def parse_repository(text: str) -> str:
    """ "owner/name" from that, or from the repository's web or git address."""
    match = re.fullmatch(
        r"(?:(?:https?://)?(?:www\.)?github\.com/|git@github\.com:)?"
        r"([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9._-]+?)(?:\.git)?(?:/.*)?",
        text.strip(),
    )
    if not match or match[2] in (".", ".."):
        raise GitHubError(_("Enter a GitHub repository as owner/name."))
    return f"{match[1]}/{match[2]}"


def _send(method: str, url: str, **kwargs: Any) -> httpx2.Response:
    try:
        with http.client() as client:
            # Redirects: a renamed repository keeps answering to its old name.
            return client.request(method, url, follow_redirects=True, **kwargs)
    except httpx2.TimeoutException as e:
        raise GitHubError(_("GitHub: request timed out.")) from e
    except httpx2.RequestError as e:
        raise GitHubError(_("GitHub: network error: {error}").format(error=e)) from e


def _json(resp: httpx2.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError as e:
        raise GitHubError(_("GitHub sent an unexpected answer.")) from e
    if not isinstance(data, dict):
        raise GitHubError(_("GitHub sent an unexpected answer."))
    return data


# --- signing in ------------------------------------------------------------


@dataclass(frozen=True)
class DeviceCode:
    """The code to type on github.com, and what is needed to wait for it."""

    user_code: str
    verification_uri: str
    device_code: str
    interval: int  # seconds between two polls
    expires_in: int


def _oauth(path: str, **params: str) -> dict[str, Any]:
    resp = _send(
        "POST",
        f"{_WEB}/login/{path}",
        data={"client_id": CLIENT_ID, **params},
        headers={"Accept": "application/json"},
    )
    if resp.status_code >= 500:
        raise GitHubError(_("GitHub is not available, try again later."))
    return _json(resp)


def _refusal(data: dict[str, Any]) -> GitHubError:
    reason = data.get("error_description") or data.get("error") or "?"
    return GitHubError(_("GitHub refused: {reason}").format(reason=reason))


def start_sign_in() -> DeviceCode:
    data = _oauth("device/code")
    try:
        return DeviceCode(
            user_code=data["user_code"],
            verification_uri=data["verification_uri"],
            device_code=data["device_code"],
            interval=int(data.get("interval", 5)),
            expires_in=int(data.get("expires_in", 900)),
        )
    except KeyError as e:
        raise _refusal(data) from e


def finish_sign_in(code: DeviceCode, cancelled: threading.Event) -> bool:
    """Wait until the user typed the code, then keep the account.

    False when `cancelled` was set meanwhile.
    """
    interval = code.interval
    deadline = time.monotonic() + code.expires_in
    while time.monotonic() < deadline:
        if cancelled.wait(interval):
            return False
        try:
            data = _oauth(
                "oauth/access_token",
                device_code=code.device_code,
                grant_type=_DEVICE_GRANT,
            )
        except GitHubError:
            continue  # a network hiccup: the code is still good
        match data.get("error"):
            case None:
                if cancelled.is_set():
                    return False
                account = _account(data)
                resp = _api("GET", "/user", account["access_token"])
                account["login"] = (
                    _json(resp).get("login", "") if resp.is_success else ""
                )
                with _token_lock:
                    _keep(account)
                return True
            case "authorization_pending":
                pass
            case "slow_down":
                interval = int(data.get("interval", interval + 5))
            case "access_denied":
                raise GitHubError(_("The connection was refused on GitHub."))
            case "expired_token":
                break
            case _:
                raise _refusal(data)
    raise GitHubError(_("The code expired: start again."))


def _account(data: dict[str, Any]) -> dict[str, Any]:
    """What is kept of a token answer."""
    if not data.get("access_token"):
        raise _refusal(data)
    lifetime = data.get("expires_in")  # absent: the token does not expire
    return {
        "access_token": data["access_token"],
        "refresh_token": data.get("refresh_token", ""),
        "expires_at": time.time() + int(lifetime) if lifetime else 0,
    }


def _keep(account: dict[str, Any]) -> None:
    credentials.put(_CREDENTIAL, json.dumps(account, separators=(",", ":")))


def _kept() -> dict[str, Any] | None:
    try:
        account = json.loads(credentials.get(_CREDENTIAL))
    except ValueError:  # none, or damaged
        return None
    if isinstance(account, dict) and account.get("access_token"):
        return account
    return None


def signed_in_as() -> str | None:
    """The account's name ("" when unknown), or None when signed out."""
    account = _kept()
    return account.get("login", "") if account else None


def sign_out() -> None:
    """Forget the account here. The app stays listed on github.com."""
    with _token_lock:
        credentials.put(_CREDENTIAL, "")


def _token() -> str:
    """A valid access token, or "" when signed out."""
    with _token_lock:
        account = _kept()
        if account is None:
            return ""
        expires_at = account.get("expires_at", 0)
        if not expires_at or time.time() < expires_at - 60:
            return account["access_token"]
        data = _oauth(
            "oauth/access_token",
            grant_type="refresh_token",
            refresh_token=account.get("refresh_token", ""),
        )
        if data.get("error") == "bad_refresh_token":
            credentials.put(_CREDENTIAL, "")
            raise GitHubError(_("Your GitHub connection expired: connect again."))
        fresh = _account(data)
        fresh["login"] = account.get("login", "")
        _keep(fresh)
        return fresh["access_token"]


# --- repositories ----------------------------------------------------------


@dataclass(frozen=True)
class Repository:
    name: str  # "owner/name"
    private: bool
    writable: bool  # by the signed-in user


def _api(method: str, path: str, token: str, **kwargs: Any) -> httpx2.Response:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return _send(method, f"{_API}{path}", headers=headers, **kwargs)


def _call(method: str, path: str, **kwargs: Any) -> httpx2.Response:
    """An API call as the signed-in user, if any. 404 is left to the caller."""
    token = _token()
    resp = _api(method, path, token, **kwargs)
    if resp.is_success or resp.status_code == 404:
        return resp
    if resp.status_code == 401 and token:
        sign_out()  # revoked on github.com
        raise GitHubError(_("Your GitHub connection expired: connect again."))
    if resp.headers.get("x-ratelimit-remaining") == "0" or resp.status_code == 429:
        raise GitHubError(_("Too many requests to GitHub: try again later."))
    if resp.status_code == 403 and method != "GET":
        raise _no_access()
    if resp.status_code >= 500:
        raise GitHubError(_("GitHub is not available, try again later."))
    try:
        message = resp.json().get("message", "")
    except ValueError, AttributeError:
        message = ""
    if resp.status_code == 409 or (resp.status_code == 422 and "sha" in message):
        raise GitHubConflictError(
            _("The settings on GitHub changed meanwhile: check again.")
        )
    raise GitHubError(
        _("GitHub refused: {reason}").format(reason=message or resp.status_code)
    )


def _no_access() -> GitHubError:
    return GitHubError(
        _(
            "WallNext may not write to this repository: add it with "
            "« Choose repositories »."
        )
    )


def repository(name: str) -> Repository:
    resp = _call("GET", f"/repos/{name}")
    if resp.status_code == 404:
        raise GitHubError(
            _(
                "Repository not found. If it is private, connect GitHub and give "
                "WallNext access to it."
            )
        )
    data = _json(resp)
    return Repository(
        name=data.get("full_name", name),
        private=bool(data.get("private")),
        writable=bool((data.get("permissions") or {}).get("push")),
    )


def read_file(repo: str, path: str) -> tuple[str, str] | None:
    """The text and the version (sha) of a file, or None when there is none."""
    resp = _call("GET", f"/repos/{repo}/contents/{path}")
    if resp.status_code == 404:
        return None  # an empty repository answers the same
    data = _json(resp)
    if data.get("type") != "file" or data.get("size", 0) > _MAX_FILE:
        raise GitHubError(
            _("{path} is not a settings file in this repository.").format(path=path)
        )
    try:
        text = base64.b64decode(data["content"]).decode("utf-8")
        return text, data["sha"]
    except (KeyError, binascii.Error, UnicodeDecodeError) as e:
        raise GitHubError(
            _("{path} is not a settings file in this repository.").format(path=path)
        ) from e


def write_file(repo: str, path: str, text: str, sha: str | None, message: str) -> str:
    """Commit a file replacing version `sha` (None: a new file); its new version.

    Raises GitHubConflictError when `sha` is no longer the current version.
    """
    body = {
        "message": message,
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
    }
    if sha:
        body["sha"] = sha
    resp = _call("PUT", f"/repos/{repo}/contents/{path}", json=body)
    if resp.status_code == 404:
        raise _no_access()
    try:
        return _json(resp)["content"]["sha"]
    except (KeyError, TypeError) as e:
        raise GitHubError(_("GitHub sent an unexpected answer.")) from e
