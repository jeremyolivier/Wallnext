<img src="assets/wallnext_brand.svg" alt="WallNext logo" width="320" align="right">

# WallNext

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
remove WallNext.

On Debian, Ubuntu or Linux Mint you can instead download
[`wallnext-linux-amd64.deb`](https://github.com/jeremyolivier/wallnext/releases/latest/download/wallnext-linux-amd64.deb)
and double-click it.

Then open **WallNext** from your applications menu. It works with GNOME,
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

Open **WallNext** from the Start menu or your applications menu:

- **Home**: the current wallpaper and a link to its page, **Next wallpaper**,
  how often it changes, and one card per screen: the desktop, the lock screen
  (off, same as the desktop, or its own feed; on Linux, KDE Plasma only, as
  other desktops build their lock screen themselves) and, on Windows, the
  screensaver, a slideshow on every screen that any key or mouse move closes.
- **Feeds**: a feed is a group of sources. The desktop, the lock screen and the
  screensaver each follow one, and each picture comes from one of its sources,
  at random.
- **History**: past wallpapers by day; a click opens a picture's page.
- **Settings**: the theme (follow the system, light or dark), the sync with
  GitHub, the Wallhaven API key, what WallNext stores, and licenses.

The window does not need to stay open: the system changes the wallpaper at logon
and then at every interval, each run setting one picture and exiting. On Windows
that is a hidden scheduled task (a service could not do it: services cannot
change the desktop of the logged-in user); on Linux, a systemd user timer.

## Sync between computers

Your feeds and settings can live in a GitHub repository, public or private, and
follow you from one install to the next. In **Settings**, under **Sync with
GitHub**:

1. **Connect** your GitHub account: type the code shown on github.com, then
   choose the repositories WallNext may use. No password, no token to copy.
2. Enter the repository, or create an empty private one. Reading a public
   repository, such as someone else's collection, needs no account.

WallNext compares both sides when its window opens and after you change
something, and offers to get the newer settings, to send yours, or to combine
them. When the same thing changed on both sides, you choose. Nothing is replaced
without asking, and the previous settings are kept in `config.backup.toml`.

The repository holds one file, `wallnext.toml`: feeds, theme, language, interval
and lock screen mode. API keys and folders never leave the computer. In a public
repository, anyone can read your searches and your Wallhaven user name.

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

On Windows everything lives in `%APPDATA%\wallnext`. On Linux, `config.toml` and
its backup are in `~/.config/wallnext` and the rest in `~/.local/share/wallnext`.

| File | Content |
|---|---|
| `config.toml` | Settings and feeds |
| `config.backup.toml` | The settings before the last ones taken from GitHub |
| `sync.json` | The settings last synced with GitHub |
| `history.jsonl` | Past wallpapers, with their web address |
| `wallnext.log` | Log of the scheduled changes |
| `wallpapers` | The current wallpaper only: the desktop needs it on disk |
| `screensaver` | The last pictures the screensaver fetched (Windows) |

The Wallhaven API key is kept in the Windows Credential Manager, or the Linux
keyring (GNOME Keyring, KWallet), as `wallnext/wallhaven`; not in the config
file. The connection to GitHub is kept there too, as `wallnext/github`.

The screensaver is `wallnext.scr`, a copy of `wallnext.exe` next to it: turning
it on points `HKCU\Control Panel\Desktop` at it, as the right-click "Install"
of a `.scr` does, so it needs no admin rights.

## License

WallNext is under the [MIT License](LICENSE). The exe also bundles third-party
software under its own licenses (Python, Qt and PySide6 under the LGPLv3, …),
listed in `THIRD-PARTY-NOTICES.txt` next to it and under **Settings**.
Pictures belong to their authors; WallNext is not affiliated with the sources it
shows them from.
