# AGENTS.md

Instructions for AI coding agents working on WallNext. Read this before editing
anything.

## What the project is

WallNext is a **Windows and Linux** desktop app that changes the wallpaper on a
schedule, using pictures from six sources: Wallhaven, NASA APOD, NASA Images,
Wikimedia Commons, Bing and Windows Spotlight. It also handles the lock screen
(on Linux, KDE Plasma only) and acts as a screensaver (Windows only). Documentation for users is in `README.md`.

Key constraints that shape the design:

- **Two systems, one interface.** What differs lives in `src/wallnext/system`:
  `windows` (pywin32, WinRT, the Task Scheduler COM API) and `linux` (desktop
  command-line tools, systemd, the Secret Service) offer the same modules, and
  `wallnext.system` picks one. Import from `wallnext.system`, never from one of
  the two. `screensaver.SUPPORTED` and `lockscreen.supported()` tell the window
  what to offer. Recipes run in PowerShell on Windows and in sh on Linux.
- **No admin rights, no always-running process.** The system runs the
  short-lived `wallnext set-random` command at logon and each interval: a hidden
  scheduled task on Windows (a service cannot change a logged-in user's
  desktop), a systemd user timer plus a desktop autostart entry on Linux.
- **Linux installs with no prerequisite.** `install.sh` works from a bare
  distribution, without sudo: the libraries the program needs come with it and
  are used only where the system lacks them (glibc 2.35 or newer).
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
  download.py        Streaming image download via httpx2
  exceptions.py      WallnextError hierarchy — raise these, not bare exceptions
  github.py          sign-in (GitHub App, device flow) and one file of a repository
  history.py         JSONL history (max 500 entries); previews load from the source
  i18n.py            gettext helpers `_()` / `n()`; init() before any GUI import
  locales/            wallnext.pot + <lang>/LC_MESSAGES/wallnext.po|.mo (fr, es, de, zh)
  refresh.py         Core flow: pick source -> download -> apply -> record
  sync.py            settings shared through a GitHub repository (no Qt)
  system/            what differs between systems; windows/ and linux/ both hold:
    credentials.py   Wallhaven API key, GitHub tokens (Credential Manager, Secret Service)
    display.py       largest screen resolution (default minimum size)
    lockscreen.py    lock screen picture (WinRT, KDE Plasma)
    paths.py         where settings and data live
    scheduler.py     automatic changes (Task Scheduler, systemd + autostart)
    screensaver.py   screensaver registration (Windows; a stub on Linux)
    wallpaper.py     wallpaper setter (Win32, each Linux desktop)
  notices.py         Third-party license notices, license and changelog texts
  gui/               PySide6 settings window (Home, Feeds, History, Settings)
    __init__.py      app bootstrap, global QSS stylesheet, `run()`
    window.py        main window, navigation rail, page wiring
    home.py          current wallpaper, schedule, per-screen cards
    feeds.py         feed list + in-place source editor
    sources.py       source catalogue + settings forms, Wallhaven account
    settings.py      theme, sync, account, files, About
    sync.py          GitHub account and repository, banner offering to sync
    history.py, widgets.py, theme.py, icons/
  sources/           one package per source (client.py, models.py, source.py)
    __init__.py      SOURCES registry, create() (random pick), identify()
    base.py          Wallpaper dataclass + WallpaperSource protocol
    http.py          shared httpx2 client, errors, resolution filters
  screensaver/       Qt Quick slideshow (slideshow.qml) and its cache (Windows)
scripts/             icon.py (app icon), icon_font.py (Linux icon font),
                     package.ps1 / package.sh, check_sync.py (sync tests),
                     release.py (version, changelog, tag),
                     and the CI tests (smoke-*, …)
installer/           WiX .wxs source; linux/: install.sh, menu entry
.github/workflows/   ci.yml: checks, builds, tests on fresh VMs (pull requests)
                     build-linux.yml: Linux packages and their tests
                     release.yml: tag push -> both systems, GitHub release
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
- **Data files** live in `%APPDATA%\wallnext` on Windows; on Linux,
  `config.toml` is in `~/.config/wallnext` and the rest in
  `~/.local/share/wallnext` (`system.paths`):
  `config.toml`, `history.jsonl`, `wallnext.log` (rotating),
  `wallpapers/`, `screensaver/`. The Wallhaven key is *not* in config.
- **Sync** (`sync.py`): `wallnext.toml`, at the root of the user's repository,
  holds the `SHARED` settings only. `check` compares three versions: this
  computer, GitHub, and the one both last agreed on (`sync.json`), and returns
  what may be offered; `run` acts after the user accepted, and does nothing when
  the situation changed since. Only the window syncs, never scheduled runs. A new
  setting is shared only once added to `SHARED`; raise `_VERSION` when older
  versions could no longer read the file.
- **GitHub sign-in** (`github.py`): a GitHub App with the device flow, so there
  is no secret to ship. The app needs *Contents: read and write* and *Device
  flow* on, webhook off, installable on any account. Its client ID and slug are
  public (`CLIENT_ID`, `APP_SLUG`; `WALLNEXT_GITHUB_CLIENT_ID` and
  `WALLNEXT_GITHUB_APP` override them to try another app). Without them the
  window hides the sign-in, and only public repositories are read. Not an OAuth
  App: its `repo` scope would open every private repository.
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
  present them. Do not let raw system/httpx exceptions escape to the UI.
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
  Match this when committing: it chooses the next version (see Release flow).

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

Icons are glyphs of Windows' Segoe Fluent Icons. Linux lacks that font, so
`gui/icons/wallnext-icons.ttf` holds the same glyphs under the same code points:
after using a new one, add it to `scripts/icon_font.py` and run it.

## Commands

```bash
uv sync                 # install (Python >= 3.15)
uv run ty check --exclude src/wallnext/system/linux     # type check, on Windows
uv run ty check --exclude src/wallnext/system/windows   # type check, on Linux
uv run wallnext         # launch the settings window from source
uv run wallnext set-random [--dir DIR]
uv run wallnext schedule install|uninstall|start|stop|status
just                    # list tasks
just build              # Nuitka standalone program + licenses -> build/main.dist
just run-build          # build and launch without installing
just package BASE_URL   # Windows: zip + Scoop manifest into build/dist
just package            # Linux: tarball, .deb and install.sh into build/dist
just install-build      # Linux: install that package for your user
just msi                # Windows: WiX MSI (needs `scoop install wixtoolset`)
just icon               # render the app icon from the SVG
just i18n               # re-extract the .pot and compile the .mo catalogs
just bump               # release from main: version, changelog, tag
just rc                 # the same as a release candidate
just clean              # remove build artifacts
```

Packaged `wallnext.exe` is windowed: CLI output is invisible in a terminal; use
`uv run wallnext ...` to see it. `just build` keeps `build/main.build` and LTO
off so rebuilds only recompile changed modules — do not "simplify" those flags.
Nuitka needs a real CPython (CI uses `actions/setup-python`, because uv's
standalone Python segfaulted); Qt Quick (`qml` plugin + `slideshow.qml`) must be
included for the screensaver.

## Tests

`uv run python scripts/check_sync.py` checks the sync against a stand-in for
GitHub, in a few seconds and without network.

CI uses the packaged app on fresh VMs: on Windows, the MSI, the window, the
wallpaper, the scheduled task and the screensaver (`scripts/smoke-windows.ps1`),
and Scoop (`scripts/smoke-scoop.ps1`); on Linux, the install and the systemd
timer (`scripts/smoke-linux.sh`), an XFCE session from its logon
(`scripts/desktop-linux.sh`) and bare distributions (`scripts/bare-linux.sh`).
Runs keep screenshots as artifacts. The Windows test finds controls by their
English accessible names.

## Release flow

Every change users can notice gets its own version, chosen by whoever makes it,
without asking:

1. In the same commit, describe it under `## Unreleased` in `CHANGELOG.md` (add
   the heading when missing), in `### New`, `### Improved` or `### Fixed`. Write
   for users: what they can do now, not how the code changed. The app shows this
   file (Settings, About), and so does the release page.
2. Pick the commit's emoji with care, since it chooses the version: 💥 (breaks
   something users rely on) is major, ✨ minor, anything else a patch.
   Documentation, tests, CI and tooling (📝 ✅ 👷 💚 🔨 🎨 ♻️ …, listed in
   `scripts/release.py`) release nothing. Before 1.0, 💥 only raises the minor
   number; 1.0.0 itself is the owner's decision.
3. Once merged into `main` with CI green, run `just bump`, then the push command
   it prints.

`just bump` needs a clean tree at GitHub's `main`. It reads the commits since the
last final release, dates the changelog section, sets the version in
`pyproject.toml`, commits and creates an annotated tag; `just bump minor` forces a
kind. The tag triggers `.github/workflows/release.yml`, which builds and packages
both systems and publishes everything in `build/dist` with the changelog section
and the install commands. CI refuses a pull request whose changes are missing from
the changelog.

To have a version tried before everyone gets it, tag a release candidate, from
any branch. It is published as a GitHub pre-release: the latest release, and the
README's install commands, skip it. Its changes stay under `## Unreleased` until
the final release.

```bash
just rc               # 0.3.0rc1, then 0.3.0rc2…
just bump             # later, from main: releases 0.3.0
```

The final release installs over its candidates. On Windows, going back to an
older version means uninstalling first; with Scoop, uninstall before switching
between a candidate and a release.

## Things not to break

- Do not delete files in the wallpaper folder that a source cannot identify
  (`--dir` may contain unrelated images).
- Do not switch to a resident background process or a Windows service.
- Do not store the API key or a token in `config.toml`, nor share it through sync.
- Do not take a folder, or anything else outside `SHARED`, from GitHub: someone
  else may have written that file. Do not sync without the user's click.
- Do not block the Qt UI thread with network calls (use `in_background` from
  `gui/widgets.py` with a Signal).
- Do not import PySide6 at module import time in CLI/scheduled code paths.
- Do not point the screensaver at another app's `.scr`; only enable/disable
  WallNext's own.
