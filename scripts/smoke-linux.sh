#!/bin/bash
# Install the Linux packages on a fresh CI runner and use them for real: window,
# systemd timer, wallpaper change, removal. It changes the account it runs in.
#
#   scripts/smoke-linux.sh <folder holding the packages>
set -Eeuxo pipefail
# Names the failing command in the run's summary.
trap 'echo "::error title=Smoke test::line $LINENO: $BASH_COMMAND (exit $?)"' ERR
[ "${CI:-}" = true ] || { echo "Only meant for a throwaway CI machine."; exit 1; }
dist=$(cd "$1" && pwd)

sudo apt-get update
sudo apt-get install -y xvfb gtk-update-icon-cache python3-gi gir1.2-gtk-3.0 librsvg2-common hicolor-icon-theme dbus-user-session libglib2.0-bin gsettings-desktop-schemas dconf-gsettings-backend

# A systemd user session, as after a desktop login.
sudo loginctl enable-linger "$USER"
XDG_RUNTIME_DIR=/run/user/$(id -u)
export XDG_RUNTIME_DIR
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
for _ in $(seq 30); do systemctl --user show-environment >/dev/null 2>&1 && break; sleep 1; done
export XDG_CURRENT_DESKTOP=GNOME

wallnext=$HOME/.local/bin/wallnext
(cd "$dist" && sha256sum -c wallnext-linux-x86_64.tar.gz.sha256)
# Another app left an icon cache, which does not know WallNext's icon.
icons=$HOME/.local/share/icons/hicolor
mkdir -p "$icons/scalable/apps"
cp "$(dirname "$0")/../src/wallnext/gui/icons/wallnext.svg" "$icons/scalable/apps/another-app.svg"
gtk-update-icon-cache -f -t "$icons"
WALLNEXT_ARCHIVE=$dist/wallnext-linux-x86_64.tar.gz sh "$dist/install.sh"
# The menu finds it anyway.
xvfb-run -a /usr/bin/python3 - <<'PYTHON'
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

icon = Gtk.IconTheme.get_default().lookup_icon("wallnext", 48, 0)
print("Menu icon:", icon and icon.get_filename())
raise SystemExit(icon is None)
PYTHON
test -x "$wallnext"
"$wallnext" --help

# The window opens and stays open until killed.
window_opens() { # program
    local code=0 missing
    xvfb-run -a timeout 10 "$1" >gui.log 2>&1 || code=$?
    cat gui.log
    [ "$code" = 124 ] && return
    missing=$(find "$(dirname "$(readlink -f "$1")")" -name '*.so*' -exec ldd {} \; 2>/dev/null |
        awk '/not found/ { print $1 }' | sort -u | tr '\n' ' ')
    echo "::error title=Window exited with $code::$(tail -n 8 gui.log | tr '\n' ' ') | not found: $missing"
    return 1
}
window_opens "$wallnext"

# The first run happens right away; the timer then waits a full interval.
"$wallnext" schedule install
wait_for_run() {
    for _ in $(seq 90); do
        state=$(systemctl --user show wallnext.service -p ActiveState --value)
        [ "$state" = inactive ] && [ -s "$HOME/.local/share/wallnext/history.jsonl" ] && return
        [ "$state" = failed ] && break
        sleep 2
    done
    journalctl --user -u wallnext.service --no-pager | tail -50
    log=$(tail -n 5 "$HOME/.local/share/wallnext/wallnext.log" | tr '\n' ' ') || log="no log"
    echo "::error title=First scheduled run::$log"
    return 1
}
wait_for_run
gsettings get org.gnome.desktop.background picture-uri | grep wallnext/wallpapers
sleep 3
"$wallnext" schedule status | tee status.txt
grep -q ready status.txt
grep -q success status.txt
test "$(systemctl --user show wallnext.timer -p ActiveState --value)" = active
systemctl --user list-timers wallnext.timer --no-pager | grep wallnext

# The timer fires on its own, and re-arms after each run.
sed -i 's/^OnActiveSec=.*/OnActiveSec=5s/' "$HOME/.config/systemd/user/wallnext.timer"
before=$(wc -l <"$HOME/.local/share/wallnext/history.jsonl")
systemctl --user daemon-reload
systemctl --user restart wallnext.timer
sleep 45
after=$(wc -l <"$HOME/.local/share/wallnext/history.jsonl")
test "$((after - before))" -ge 2

"$wallnext" schedule stop
# With a 5 s interval, a run may still be finishing.
for _ in $(seq 60); do
    [ "$(systemctl --user show wallnext.service -p ActiveState --value)" != activating ] && break
    sleep 2
done
"$wallnext" schedule status >status.txt
grep -q disabled status.txt || {
    echo "::error title=Status after stop::$(tr '\n' ' ' <status.txt)"
    false
}
sleep 10
test "$(systemctl --user show wallnext.timer -p ActiveState --value)" = inactive
"$wallnext" schedule start
"$wallnext" schedule stop

# A fresh XFCE, which has no wallpaper setting yet, and a bare window manager
# with feh.
sudo apt-get install -y xfconf feh x11-xserver-utils
# shellcheck disable=SC2016  # $1 is for the inner shell
XDG_CURRENT_DESKTOP=XFCE xvfb-run -a dbus-run-session -- sh -c \
    '"$1" set-random && xfconf-query -c xfce4-desktop -lv' sh "$wallnext" >xfce.txt
grep 'last-image.*wallnext/wallpapers' xfce.txt
XDG_CURRENT_DESKTOP=openbox xvfb-run -a "$wallnext" set-random
grep wallnext/wallpapers "$HOME/.fehbg"

# Removal leaves no schedule behind.
sh "$dist/install.sh" --uninstall
test ! -e "$wallnext"
test ! -e "$HOME/.config/systemd/user/wallnext.timer"

# The Debian package installs with its dependencies and runs.
sudo apt-get install -y "$dist/wallnext-linux-amd64.deb"
/usr/bin/wallnext --help
window_opens /usr/bin/wallnext
sudo apt-get remove -y wallnext
test ! -e /usr/bin/wallnext
