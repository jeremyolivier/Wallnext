#!/bin/bash
# Install the Linux packages on a fresh CI runner and use them for real: window,
# systemd timer, wallpaper change, removal. It changes the account it runs in.
#
#   scripts/smoke-linux.sh <folder holding the packages>
set -euxo pipefail
[ "${CI:-}" = true ] || { echo "Only meant for a throwaway CI machine."; exit 1; }
dist=$(cd "$1" && pwd)

sudo apt-get update
sudo apt-get install -y xvfb dbus-user-session libglib2.0-bin gsettings-desktop-schemas dconf-gsettings-backend

# A systemd user session, as after a desktop login.
sudo loginctl enable-linger "$USER"
XDG_RUNTIME_DIR=/run/user/$(id -u)
export XDG_RUNTIME_DIR
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
for _ in $(seq 30); do systemctl --user show-environment >/dev/null 2>&1 && break; sleep 1; done
export XDG_CURRENT_DESKTOP=GNOME

wallnext=$HOME/.local/bin/wallnext
(cd "$dist" && sha256sum -c wallnext-linux-x86_64.tar.gz.sha256)
WALLNEXT_ARCHIVE=$dist/wallnext-linux-x86_64.tar.gz sh "$dist/install.sh"
test -x "$wallnext"
"$wallnext" --help

# The window opens and stays open until killed.
code=0
xvfb-run -a timeout 10 "$wallnext" || code=$?
test "$code" = 124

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
    cat "$HOME/.local/share/wallnext/wallnext.log"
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
"$wallnext" schedule status | grep -q disabled
sleep 10
test "$(systemctl --user show wallnext.timer -p ActiveState --value)" = inactive
"$wallnext" schedule start

# Removal leaves no schedule behind.
sh "$dist/install.sh" --uninstall
test ! -e "$wallnext"
test ! -e "$HOME/.config/systemd/user/wallnext.timer"

# The Debian package installs with its dependencies and runs.
sudo apt-get install -y "$dist/wallnext-linux-amd64.deb"
/usr/bin/wallnext --help
code=0
xvfb-run -a timeout 10 /usr/bin/wallnext || code=$?
test "$code" = 124
sudo apt-get remove -y wallnext
test ! -e /usr/bin/wallnext
