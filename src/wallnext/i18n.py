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
import sys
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
# Locale names of each system, for localized day and month names (%A, %B).
if sys.platform == "win32":
    _TIME_LOCALES = {
        "en": "English_United States.1252",
        "fr": "French_France.1252",
        "es": "Spanish_Spain.1252",
        "de": "German_Germany.1252",
        "zh": "zh-CN",
    }
else:
    _TIME_LOCALES = {
        "en": "C",
        "fr": "fr_FR.UTF-8",
        "es": "es_ES.UTF-8",
        "de": "de_DE.UTF-8",
        "zh": "zh_CN.UTF-8",
    }

_translation = gettext.NullTranslations()


def _(message: str) -> str:
    """Translate `message` with the active language (English by default)."""
    return _translation.gettext(message)


def n(singular: str, plural: str, count: int) -> str:
    """Translate a plural: `n("source", "sources", count)`."""
    return _translation.ngettext(singular, plural, count)


def system_language() -> str:
    """The system's display language, mapped to one of ours ("en" if unknown)."""
    if sys.platform == "win32":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        except AttributeError, OSError:
            return "en"
        return _WINDOWS_LANGUAGES.get(lang_id & 0xFF, "en")
    # As gettext does: the first of these that is set, e.g. "fr_FR.UTF-8".
    # LANGUAGE is a list by preference, e.g. "fr_CA:fr:en".
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for name in os.environ.get(variable, "").split(":"):
            if name[:2] in LANGUAGES:
                return name[:2]
        if os.environ.get(variable):
            return "en"
    return "en"


def init(language: str) -> None:
    """Activate `language`: "system" follows the system, else a code of LANGUAGES.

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
