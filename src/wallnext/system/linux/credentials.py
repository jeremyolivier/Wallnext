"""Secrets (API keys) kept in the system keyring, not in config.toml.

Through the Secret Service API, offered by GNOME Keyring and KWallet. Each one
is an item labelled "wallnext/<name>".
"""

from collections.abc import Generator
from contextlib import closing, contextmanager

import secretstorage
from secretstorage.exceptions import SecretStorageException

from wallnext.exceptions import WallnextError
from wallnext.i18n import _


def _attributes(name: str) -> dict[str, str]:
    return {"application": "wallnext", "name": name}


@contextmanager
def _keyring() -> Generator[secretstorage.Collection]:
    """The default keyring, unlocked."""
    try:
        with closing(secretstorage.dbus_init()) as connection:
            collection = secretstorage.get_default_collection(connection)
            if collection.is_locked() and collection.unlock():
                # unlock() returns True when the user dismissed the prompt.
                raise WallnextError(_("The system keyring is locked."))
            yield collection
    except (SecretStorageException, OSError) as e:
        raise WallnextError(
            _("The system keyring is not available: {error}").format(error=e)
        ) from e


def get(name: str) -> str:
    """The stored secret, or "" when there is none or the keyring is closed."""
    try:
        with _keyring() as collection:
            for item in collection.search_items(_attributes(name)):
                return item.get_secret().decode("utf-8")
    except WallnextError:
        return ""
    return ""


def put(name: str, secret: str) -> None:
    """Store `secret`, or delete the stored one when `secret` is empty."""
    with _keyring() as collection:
        if not secret:
            for item in collection.search_items(_attributes(name)):
                item.delete()
            return
        collection.create_item(
            f"wallnext/{name}",
            _attributes(name),
            secret.encode("utf-8"),
            replace=True,
        )
