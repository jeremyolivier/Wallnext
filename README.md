<img src="assets/wallnext_brand.svg" alt="WallNext logo" width="320" align="right">

# WallNext

![ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![ty](https://img.shields.io/badge/typed-ty-blue)

A Windows app that changes your desktop wallpaper on a schedule, with pictures
from Wallhaven, NASA, Wikimedia Commons, Bing or Windows Spotlight.

## Brand

WallNext's identity takes its shape from the app's purpose: a landscape moving
through a display, guided by an arrow toward the next view. The horizontal
lockup is the primary logo; the standalone display mark is used for the app
icon and at small sizes. Keep clear space around the mark equal to the width of
the monitor frame. Use the transparent logo on light or dark surfaces; use the
mark alone below 32 px.

| Color | Use | Value |
|---|---|---|
| Navy | Wordmark, dark details | `#10244D` |
| Teal | Gradient, interactive accent | `#20C9AE` |
| Mint | Landscape highlight | `#D9F6EF` |
| White | Screen interior | `#F4FAFC` |

Use Segoe UI (or a similar clean sans-serif) for the wordmark and interface.
The logo gradients run from navy to teal; interface accents use teal with
high-contrast text.

## Install

Download `Wallnext-<version>.msi` from the
[latest release](https://github.com/jeremyolivier/wallnext/releases/latest) and
run it: it installs for your user only, without admin rights, and new versions
install over the old one.

Or with [Scoop](https://scoop.sh):

```powershell
scoop install https://github.com/jeremyolivier/wallnext/releases/latest/download/wallnext.json
scoop update wallnext   # later, to get new versions
```

Or extract the release zip anywhere and run `wallnext.exe`.

## Usage

Open **WallNext** from the Start menu:

- **Home**: the current wallpaper and a link to its page, **Next wallpaper**,
  how often it changes, and one card per screen: the desktop, the lock screen
  (off, same as the desktop, or its own feed) and the screensaver, a slideshow
  on every screen that any key or mouse move closes.
- **Feeds**: a feed is a group of sources. The desktop, the lock screen and the
  screensaver each follow one, and each picture comes from one of its sources,
  at random.
- **History**: past wallpapers by day; a click opens a picture's page.
- **Settings**: the theme (follow Windows, light or dark), the Wallhaven API
  key, what WallNext stores, and licenses.

The window does not need to stay open: a hidden Windows scheduled task changes
the wallpaper at logon and then at every interval, each run setting one picture
and exiting. (A Windows service could not do it: services cannot change the
desktop of the logged-in user.)

## Sources

| Source | Pictures | Settings |
|---|---|---|
| [Wallhaven](https://wallhaven.cc) | Community wallpapers | Keywords, sorting, resolution… or one of your collections |
| [NASA APOD](https://apod.nasa.gov) | Astronomy Picture of the Day, since 1995 | Minimum resolution |
| [NASA Images](https://images.nasa.gov) | NASA's image library | Keywords, minimum resolution |
| [Wikimedia Commons](https://commons.wikimedia.org) | Pictures of the day, since 2007 | Minimum resolution |
| [Bing](https://www.bing.com) | Picture of the day, last 8 days | — |
| Windows Spotlight | Lock screen pictures | — |

None needs an account. Wallhaven's API key is optional: it only gives access to
your private collections. Bing and Windows Spotlight use undocumented endpoints
that may change.

## Files

Everything lives in `%APPDATA%\wallnext`:

| File | Content |
|---|---|
| `config.toml` | Settings and feeds |
| `history.jsonl` | Past wallpapers, with their web address |
| `history\` | A thumbnail of each past wallpaper |
| `wallnext.log` | Log of the scheduled changes |
| `wallpapers\` | The current wallpaper only: Windows needs it on disk |
| `screensaver\` | The last pictures the screensaver fetched |

The Wallhaven API key is kept in the Windows Credential Manager
(`wallnext/wallhaven`), not in the config file.

The screensaver is `wallnext.scr`, a copy of `wallnext.exe` next to it: turning
it on points `HKCU\Control Panel\Desktop` at it, as the right-click "Install"
of a `.scr` does, so it needs no admin rights.

## Development

Requires [uv](https://docs.astral.sh/uv/) and [just](https://just.systems).

```bash
uv sync
uv run wallnext       # open the window from source
just                  # list the tasks
just build            # compile the exe with Nuitka into build/main.dist
just run-build        # build it and launch it, without installing it
just msi              # build the installer (needs WiX: scoop install wixtoolset)
```

`wallnext set-random` sets one wallpaper and `wallnext schedule …` manages the
scheduled task: that is what the task and the window call. The packaged exe is
a windowed app, so these commands print nothing in a terminal; use `uv run
wallnext …` to see their output.

### Release

The version lives in `pyproject.toml`. `just bump` raises it, commits and tags
it; pushing the tag starts the release workflow, which builds the exe and
publishes it with its MSI and Scoop manifest.

```bash
just bump minor       # or major, patch
git push --follow-tags
```

## License

WallNext is under the [MIT License](LICENSE). The exe also bundles third-party
software under its own licenses (Python, Qt and PySide6 under the LGPLv3, …),
listed in `THIRD-PARTY-NOTICES.txt` next to it and in the **About** page.
Pictures belong to their authors; WallNext is not affiliated with the sources it
shows them from.
