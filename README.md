<img src="assets/wallnext.png" alt="" width="96" align="right">

# Wallnext

![ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![ty](https://img.shields.io/badge/typed-ty-blue)

A Windows and Linux app that changes your desktop wallpaper on a schedule, with
pictures from Wallhaven, NASA, Wikimedia Commons, Bing or Windows Spotlight.

## Install

### Linux

On any distribution (x86_64), for your user only, without sudo and with nothing
to install first:

```sh
wget -qO- https://github.com/jeremyolivier/wallnext/releases/latest/download/install.sh | sh
```

(On a system with `curl` but no `wget`, start with `curl -fsSL` instead of
`wget -qO-`.) Run it again to update; add `-s -- --uninstall` after `sh` to
remove Wallnext.

On Debian, Ubuntu or Linux Mint you can instead download
[`wallnext-linux-amd64.deb`](https://github.com/jeremyolivier/wallnext/releases/latest/download/wallnext-linux-amd64.deb)
and double-click it.

Then open **Wallnext** from your applications menu. It works with GNOME,
Cinnamon, KDE Plasma, XFCE, MATE, Budgie, LXQt, LXDE and Sway, and with any X11
window manager that has `feh`. It needs glibc 2.35 or newer (Ubuntu 22.04, Mint
21, Debian 12, Fedora 36…); the other libraries come with it, and are only used
where the system lacks them. Automatic changes need systemd.

### Windows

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

Open **Wallnext** from the Start menu or your applications menu:

- **Sources**: tick the sources to use and **Configure…** them. Each new
  wallpaper comes from one of the ticked sources, at random.
- **Wallpaper**: the current wallpaper and a link to its page, **Next
  wallpaper**, the **History** of past ones, how often to change it, and
  whether the lock screen follows (on Linux, KDE Plasma only: other desktops
  build their lock screen themselves).
- **Screensaver** (Windows only): make Wallnext the screensaver, a slideshow of
  pictures from your sources on every screen. Any key or mouse move closes it.
- **About**: version, licenses, and what Wallnext stores.

The **Theme** button, under the pages, switches between following the system,
light and dark.

The window does not need to stay open: the system changes the wallpaper at logon
and then at every interval, each run setting one picture and exiting. On Windows
that is a hidden scheduled task (a service could not do it: services cannot
change the desktop of the logged-in user); on Linux, a systemd user timer.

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

On Windows everything lives in `%APPDATA%\wallnext`. On Linux, `config.toml` is
in `~/.config/wallnext` and the rest in `~/.local/share/wallnext`.

| File | Content |
|---|---|
| `config.toml` | Settings |
| `history.jsonl` | Past wallpapers, with their web address |
| `wallnext.log` | Log of the scheduled changes |
| `wallpapers\` | The current wallpaper only: the desktop needs it on disk |
| `screensaver\` | Up to 40 pictures for the screensaver (Windows) |

The Wallhaven API key is kept in the Windows Credential Manager, or the Linux
keyring (GNOME Keyring, KWallet), as `wallnext/wallhaven`; not in the config
file.

The screensaver is `wallnext.scr`, a copy of `wallnext.exe` next to it: turning
it on points `HKCU\Control Panel\Desktop` at it, as the right-click "Install"
of a `.scr` does, so it needs no admin rights.

## Development

Requires [uv](https://docs.astral.sh/uv/) and [just](https://just.systems).

```bash
uv sync
uv run wallnext       # open the window from source
just                  # list the tasks
just build            # compile the program with Nuitka into build/main.dist
just run-build        # build it and launch it, without installing it
just msi              # Windows: build the installer (needs WiX: scoop install wixtoolset)
just package          # Linux: tarball, .deb and install.sh into build/dist
just install-build    # Linux: install that package for your user
```

`wallnext set-random` sets one wallpaper and `wallnext schedule …` manages the
automatic changes: that is what the schedule and the window call. The packaged
Windows exe is a windowed app, so these commands print nothing in a terminal;
use `uv run wallnext …` to see their output.

CI also uses the packaged app on fresh VMs: on Windows, the MSI, the window,
the wallpaper, the scheduled task and the screensaver
(`scripts/smoke-windows.ps1`), and the Scoop install, update and removal
(`scripts/smoke-scoop.ps1`); on Ubuntu, the install, the systemd timer
(`scripts/smoke-linux.sh`) and an XFCE session from its logon
(`scripts/desktop-linux.sh`). Each run keeps screenshots as artifacts.

What differs between the two systems lives in `src/wallnext/system`: `windows`
and `linux` offer the same modules. Type-check each with its own libraries
(`uv run ty check --exclude src/wallnext/system/windows` on Linux), as CI does.

### Release

The version lives in `pyproject.toml`. `just bump` raises it, commits and tags
it; pushing the tag starts the release workflow, which builds and publishes the
Windows exe with its MSI and Scoop manifest, and the Linux tarball, `.deb` and
`install.sh`.

```bash
just bump minor       # or major, patch, from main
git push --follow-tags
```

#### Release candidates

To have a version tried before everyone gets it, tag a release candidate, from
any branch. It is published as a GitHub pre-release: the latest release, and the
install commands above, skip it.

```bash
just rc minor         # starts 2.1.0rc1 (or major, patch)
just rc               # the next one: 2.1.0rc2
git push --follow-tags

just bump stable      # later, from main: releases 2.1.0
```

Testers take the files from the candidate's page under
[Releases](https://github.com/jeremyolivier/wallnext/releases), or run the
commands written there, such as:

```sh
wget -qO- https://github.com/jeremyolivier/wallnext/releases/download/v2.1.0rc1/install.sh | sh
```

The final release installs over its candidates. Going back from a candidate to an
older release means uninstalling it first on Windows. With Scoop, uninstall
before switching between a candidate and a release.

## License

Wallnext is under the [MIT License](LICENSE). The exe also bundles third-party
software under its own licenses (Python, Qt and PySide6 under the LGPLv3, …),
listed in `THIRD-PARTY-NOTICES.txt` next to it and in the **About** page.
Pictures belong to their authors; Wallnext is not affiliated with the sources it
shows them from.
