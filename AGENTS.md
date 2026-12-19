# AGENTS.md

Instructions for AI coding agents working on WallNext. Read this before editing
anything.

## What the project is

WallNext is a **Windows-only** desktop app that changes the wallpaper on a
schedule, using pictures from six sources: Wallhaven, NASA APOD, NASA Images,
Wikimedia Commons, Bing and Windows Spotlight. It also handles the lock screen
and acts as a screensaver. Documentation for users is in `README.md`.

Key constraints that shape the design:

- **Windows only.** Uses pywin32, WinRT and the Windows Task Scheduler COM API.
  Recipes run in PowerShell (`set windows-shell := ["pwsh", ...]` in `justfile`).
- **No admin rights, no always-running process.** A hidden scheduled task runs
  the short-lived `wallnext set-random` command at logon and each interval. A
  Windows service cannot change a logged-in user's desktop.
- **Qt is lazy-loaded.** Scheduled runs must stay cheap; `main.py` and
  `history.py` import Qt only inside the functions that need it. Preserve this.
- **Python >= 3.15**, managed with **uv**; **just** for tasks; **Nuitka** to
  compile; **WiX** for the MSI.

## Layout

```
src/wallnext/
  main.py            Typer CLI + entry point (also handles .scr /s /p /c modes)
  config.py          Pydantic Settings model; config.toml load/save; feeds
  console.py         Rich consoles, forces UTF-8 on Windows streams
  credentials.py     Wallhaven API key in Windows Credential Manager
  display.py         largest screen resolution (default minimum size)
  download.py        Streaming image download via httpx2
  exceptions.py      WallnextError hierarchy — raise these, not bare exceptions
  history.py         JSONL history (max 500 entries); previews load from the source
  i18n.py            gettext helpers `_()` / `n()`; init() before any GUI import
  locales/            wallnext.pot + <lang>/LC_MESSAGES/wallnext.po|.mo (fr, es, de, zh)
  lockscreen.py      WinRT lock screen setter
  refresh.py         Core flow: pick source -> download -> apply -> record
  scheduler.py       Windows Task Scheduler COM wrapper
  wallpaper.py       Win32 SystemParametersInfoW wallpaper setter
  notices.py         Third-party license notices
  gui/               PySide6 settings window (Home, Feeds, History, Settings)
    __init__.py      app bootstrap, global QSS stylesheet, `run()`
    window.py        main window, navigation rail, page wiring
    home.py          current wallpaper, schedule, per-screen cards
    feeds.py         feed list + in-place source editor
    sources.py       source catalogue + settings forms, Wallhaven account
    settings.py      theme, account, files, About
    history.py, widgets.py, theme.py, icons/
  sources/           one package per source (client.py, models.py, source.py)
    __init__.py      SOURCES registry, create() (random pick), identify()
    base.py          Wallpaper dataclass + WallpaperSource protocol
    http.py          shared httpx2 client, errors, resolution filters
  screensaver/       Qt Quick slideshow (slideshow.qml), cache, .scr registry
scripts/             icon.py (render SVG icon), package.ps1 (zip + Scoop manifest)
installer/           WiX .wxs source
.github/workflows/   release.yml: tag push -> exe, MSI, Scoop, GitHub release
```

## Core concepts

- **Feed**: a named group of sources. Desktop, lock screen and screensaver each
  follow one feed (by id: `wallpaper_feed`, `lockscreen_feed`,
  `screensaver_feed`). Each picture comes from a random source of that feed.
  Old `preset` keys in `config.toml` are migrated by a validator.
- **Source**: implements `WallpaperSource` — a `name`, `random_wallpaper()` and
  static `page_url(path)`. The saved `filename` must stay recognizable by
  `page_url` (e.g. `wallhaven-<id>.jpg`); `sources.identify()` uses it to find a
  picture's web page and to avoid deleting unrelated files in `--dir`.
- **Refresh flow** (`refresh.refresh`): `sources.create(...)` ->
  `random_wallpaper()` -> `download()` -> `set_wallpaper()` -> optional lock
  screen update -> `history.record()`. Keep the current file on disk: Windows
  reads its path from the registry on logon, so deleting it yields a black
  desktop. Lock screen failures are logged and swallowed; the wallpaper itself
  is already set.
- **Data files** live in `%APPDATA%\wallnext` (`config.app_data_dir()`):
  `config.toml`, `history.jsonl`, `wallnext.log` (rotating),
  `wallpapers/`, `screensaver/`. The Wallhaven key is *not* in config.
- **Screensaver**: `wallnext.scr` is a copy of the exe (`just build`). It fetches
  new pictures while running, shows cached ones immediately, and exits on any
  key/click/mouse move. It uses a lock file to avoid duplicate instances and
  never touches a screensaver that is not WallNext's.

## Adding a source

Keep the moving parts in sync:

1. Add its type to `SourceType` and its settings model to `SOURCE_SETTINGS` in
   `config.py`, plus a field on `FeedSource`.
2. Add `client.py` / `models.py` / `source.py` under `sources/<name>/`.
3. Register the class in `sources.SOURCES` and handle it in `sources._build`.
4. Add a `Source` entry (key, description, summary, form, logo) to
   `gui/sources.py`, with an icon in `gui/icons/` if needed.
5. Use `sources.http.client/get` (User-Agent, timeout, error mapping) and
   `parse_resolution`/`fits` for resolution filters.
6. Document it in the README's Sources table.

## Conventions and style

- Follow existing style: no pre-commit config; `ruff` for lint/format, `ty` for
  type checking. Keep code typed (`ty` is in the dev group and CI-friendly).
- Prefer `WallnextError` subclasses from `exceptions.py` and let the CLI/GUI
  present them. Do not let raw Win32/httpx exceptions escape to the UI.
- Use `logger` in `refresh.py` for anything a scheduled run should report —
  those runs have no console.
- Wrap every user-facing string in `_()` (from `wallnext.i18n`), `n()` for
  plurals; source strings stay English. `i18n.init()` must run before any module
  holding labels is imported (labels translate at import time), so a language
  change needs a restart. After editing strings, run `just i18n` to re-extract
  the .pot and recompile the .mo; keep every catalog complete (a missing
  translation falls back to English). `WALLNEXT_LANGUAGE` overrides the setting
  for tests.
- Comments explain *why*, not *what* (see existing files). Small lazy imports to
  avoid loading Qt are an established pattern.
- Respect the Brand section below: Segoe UI, navy/teal palette, cards and the
  navigation rail.
- Git commit messages use emoji prefixes (e.g. `✨`, `🐛`, `📝`, `🔖`, `🍱`).
  Match this when committing.

## Brand

The README stays user-facing; the brand rules live here, for whoever edits the
visuals.

WallNext's identity takes its shape from the app's purpose: a landscape moving
through a display, guided by an arrow toward the next view. The horizontal
lockup (`assets/wallnext_brand.svg`) is the primary logo; the standalone
display mark (`src/wallnext/gui/icons/wallnext.svg`) serves as the app icon and
at small sizes. Keep clear space around the mark equal to the width of the
monitor frame. Use the transparent logo on light or dark surfaces; use the mark
alone below 32 px.

| Color | Use | Value |
|---|---|---|
| Navy | Wordmark, dark details | `#10244D` |
| Teal | Gradient, interactive accent | `#20C9AE` |
| Mint | Landscape highlight | `#D9F6EF` |
| White | Screen interior | `#F4FAFC` |

Use Segoe UI (or a similar clean sans-serif) for the wordmark and interface.
The logo gradients run from navy to teal; interface accents use teal with
high-contrast text. Colors come from the Qt palette via `gui/theme.py`; the
stylesheet lives in `gui/__init__.py` (with `@ICONS@` substituted at runtime).
Qt stylesheets cannot read `data:` URLs — icons are files under `gui/icons`.

## Commands

```bash
uv sync                 # install (Python >= 3.15)
uv run ty check         # type check — keep it clean, the IDE shows these
uv run wallnext         # launch the settings window from source
uv run wallnext set-random [--dir DIR]
uv run wallnext schedule install|uninstall|start|stop|status
just                    # list tasks
just build              # Nuitka standalone exe + .scr + licenses -> build/main.dist
just run-build          # build and launch without installing
just package BASE_URL   # zip + Scoop manifest into build/dist
just msi                # WiX MSI (needs `scoop install wixtoolset`)
just icon               # render the app icon from the SVG
just i18n               # re-extract the .pot and compile the .mo catalogs
just clean              # remove build artifacts
```

Packaged `wallnext.exe` is windowed: CLI output is invisible in a terminal; use
`uv run wallnext ...` to see it. `just build` keeps `build/main.build` and LTO
off so rebuilds only recompile changed modules — do not "simplify" those flags.
Nuitka needs a real CPython (CI uses `actions/setup-python`, because uv's
standalone Python segfaulted); Qt Quick (`qml` plugin + `slideshow.qml`) must be
included for the screensaver.

## Release flow

Version lives in `pyproject.toml`. `just bump <major|minor|patch>` requires a
clean tree on `main`, bumps via uv, commits and creates an annotated tag; push
with `git push --follow-tags`. The tag triggers `.github/workflows/release.yml`,
which runs `just build`, `just package`, `just msi` and publishes everything in
`build/dist` with generated release notes and the Scoop install URL.

## Things not to break

- Do not delete files in the wallpaper folder that a source cannot identify
  (`--dir` may contain unrelated images).
- Do not switch to a resident background process or a Windows service.
- Do not store the API key in `config.toml`.
- Do not block the Qt UI thread with network calls (use the `_in_background` /
  Signal pattern from `home.py`).
- Do not import PySide6 at module import time in CLI/scheduled code paths.
- Do not point the screensaver at another app's `.scr`; only enable/disable
  WallNext's own.
