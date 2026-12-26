#!/bin/bash
# A real XFCE session on a fresh VM, with the systemd user session of a desktop
# login: Wallnext changes the wallpaper at logon, and the screen shows it. It
# changes the account it runs in. Screenshots go to $RUNNER_TEMP/screenshots.
#
#   scripts/desktop-linux.sh <folder holding the packages>
set -Eeuxo pipefail
[ "${CI:-}" = true ] || { echo "Only meant for a throwaway CI machine."; exit 1; }
dist=$(cd "$1" && pwd)
shots=${RUNNER_TEMP:-/tmp}/screenshots
mkdir -p "$shots"
data=$HOME/.local/share/wallnext

# Names the failing command in the run's summary.
failed() {
    code=$?
    import -window root "$shots/failure.png" 2>/dev/null || true
    log=$(tail -n 3 "$data/wallnext.log" 2>/dev/null | tr '\n' ' ') || log="no log"
    echo "::error title=XFCE session test::line $1: $2 (exit $code) | $log"
}
trap 'failed "$LINENO" "$BASH_COMMAND"' ERR

sudo apt-get update
sudo apt-get install -y --no-install-recommends xvfb x11-xserver-utils dbus-user-session \
    xfce4-session xfwm4 xfdesktop4 xfce4-panel xfce4-settings xfconf imagemagick xdotool x11-utils

sudo loginctl enable-linger "$USER"
XDG_RUNTIME_DIR=/run/user/$(id -u)
export XDG_RUNTIME_DIR
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
for _ in $(seq 30); do systemctl --user show-environment >/dev/null 2>&1 && break; sleep 1; done

changes() { if [ -f "$data/history.jsonl" ]; then wc -l <"$data/history.jsonl"; else echo 0; fi; }
wait_service() {
    for _ in $(seq 90); do
        case $(systemctl --user show wallnext.service -p ActiveState --value) in
            inactive | failed) return ;;
        esac
        sleep 2
    done
    return 1
}

# Set up from a terminal, with no desktop open: nothing can change yet.
WALLNEXT_ARCHIVE=$dist/wallnext-linux-x86_64.tar.gz sh "$dist/install.sh"
wallnext=$HOME/.local/bin/wallnext
"$wallnext" schedule install
sleep 3
wait_service
test "$(changes)" = 0

# Log in: XFCE starts, and runs what autostart holds.
export DISPLAY=:5
Xvfb "$DISPLAY" -screen 0 1280x800x24 -nolisten tcp >"$shots/xvfb.log" 2>&1 &
for _ in $(seq 30); do xrandr >/dev/null 2>&1 && break; sleep 1; done
XDG_CURRENT_DESKTOP=XFCE XDG_SESSION_DESKTOP=xfce DESKTOP_SESSION=xfce XDG_SESSION_TYPE=x11 \
    setsid startxfce4 >"$shots/xfce.log" 2>&1 &
export XDG_CURRENT_DESKTOP=XFCE
for _ in $(seq 90); do [ "$(changes)" -ge 1 ] && break; sleep 2; done
if [ "$(changes)" -lt 1 ]; then
    journalctl --user -u wallnext.service --no-pager | tail -30
    tail -n 30 "$shots/xfce.log"
    echo "::error title=Nothing at logon::$(journalctl --user -u wallnext.service --no-pager | tail -n 5 | tr '\n' ' ')"
    false
fi
wait_service
pgrep -x xfdesktop
xfconf-query -c xfce4-desktop -lv | grep 'last-image.*wallnext/wallpapers'

# The screen shows the picture: compare its middle with the same part of the
# picture, filling the screen.
shows_current() { # name
    local picture difference
    picture=$(cat "$data/current-wallpaper")
    sleep 15
    import -window root "$shots/$1.png"
    convert "$picture" -resize '1280x800^' -gravity center -extent 1280x800 \
        +gravity -crop 800x500+240+150 +repage /tmp/expected.png
    convert "$shots/$1.png" -crop 800x500+240+150 +repage /tmp/shown.png
    difference=$(compare -metric RMSE /tmp/expected.png /tmp/shown.png null: 2>&1 |
        sed 's/.*(\(.*\)).*/\1/') || true
    echo "::notice title=Screen $1::difference with the picture: $difference (0 is identical)"
    awk -v d="$difference" 'BEGIN { exit !(d != "" && d + 0 < 0.15) }'
}
shows_current 1-after-logon

# A change from within the session shows too.
before=$(changes)
"$wallnext" set-random
test "$(changes)" -gt "$before"
shows_current 2-next-wallpaper

# The window opens on this desktop.
"$wallnext" >"$shots/window.log" 2>&1 &
window=$!
xdotool search --sync --onlyvisible --name WallNext >/dev/null &
search=$!
for _ in $(seq 30); do kill -0 "$search" 2>/dev/null || break; sleep 1; done
if kill -0 "$search" 2>/dev/null; then
    kill "$search"
    echo "::error title=No WallNext window::$(tail -n 5 "$shots/window.log" | tr '\n' ' ')"
    false
fi
sleep 5
import -window root "$shots/3-window.png"
kill -0 "$window"
# The taskbar ties the window to the menu entry, and its icon, by this class.
class=$(sed -n 's/^StartupWMClass=//p' "$HOME/.local/share/applications/wallnext.desktop")
xprop -id "$(xdotool search --onlyvisible --name WallNext | head -n 1)" WM_CLASS | grep -F "\"$class\""
kill "$window"

sh "$dist/install.sh" --uninstall
test ! -e "$HOME/.config/autostart/wallnext-schedule.desktop"
echo "::notice title=XFCE session test::all steps passed"
