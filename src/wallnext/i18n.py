"""Internationalization: gettext, Python's standard translation system.

User-facing strings are wrapped in `_()` (and `n()` for plurals). Translations
live in .po files under locales/<lang>/LC_MESSAGES/wallnext.po, compiled to
.mo by `just i18n` (pybabel, from the Babel package). The source strings are
English: a missing translation falls back to them.
"""

import ctypes
import gettext
import locale
import os
from contextlib import suppress
from pathlib import Path

LOCALES = Path(__file__).with_name("locales")
LANGUAGES = {
    "en": "English",
    "fr": "Français",
    "es": "Español",
    "de": "Deutsch",
    "zh": "中文",
}

# Windows primary language ids (winnt.h) for the languages we ship.
_WINDOWS_LANGUAGES = {0x09: "en", 0x0C: "fr", 0x0A: "es", 0x07: "de", 0x04: "zh"}
# Windows locale names, for localized day and month names (%A, %B).
_TIME_LOCALES = {
    "en": "English_United States.1252",
    "fr": "French_France.1252",
    "es": "Spanish_Spain.1252",
    "de": "German_Germany.1252",
    "zh": "zh-CN",
}

_translation = gettext.NullTranslations()


def _(message: str) -> str:
    """Translate `message` with the active language (English by default)."""
    return _translation.gettext(message)


def n(singular: str, plural: str, count: int) -> str:
    """Translate a plural: `n("source", "sources", count)`."""
    return _translation.ngettext(singular, plural, count)


def system_language() -> str:
    """The Windows display language, mapped to one of ours ("en" if unknown)."""
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except AttributeError, OSError:
        return "en"
    return _WINDOWS_LANGUAGES.get(lang_id & 0xFF, "en")


def init(language: str) -> None:
    """Activate `language`: "system" follows Windows, else a code of LANGUAGES.

    WALLNEXT_LANGUAGE overrides the setting (handy for tests). Must run before
    the modules holding user-facing labels are imported: module-level strings
    are translated at import time, so a language change needs a restart.
    """
    global _translation
    language = os.environ.get("WALLNEXT_LANGUAGE") or language
    if language == "system":
        language = system_language()
    if language not in LANGUAGES:
        language = "en"
    _translation = gettext.translation(
        "wallnext", localedir=LOCALES, languages=[language], fallback=True
    )
    name = _TIME_LOCALES.get(language)
    if name:
        with suppress(locale.Error):  # not installed: dates stay in English
            locale.setlocale(locale.LC_TIME, name)
