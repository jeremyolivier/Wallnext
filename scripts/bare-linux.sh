#!/bin/sh
# Run inside a bare distribution container (as root), with the packages in /dist
# and an X server on $DISPLAY: install Wallnext with nothing added to the system,
# then open its window.
#
#   bare-linux.sh script|deb
set -eu

# Names the exit status and the last errors in the run's summary.
exec 2>"/tmp/errors.$1"
report() {
    code=$?
    cat "/tmp/errors.$1" >&1
    [ "$code" = 0 ] ||
        echo "::error title=$1 stopped with $code::$(tail -n 6 "/tmp/errors.$1" | tr '\n' ' ')"
}
trap 'report "$MODE"' EXIT
MODE=$1

window_opens() { # program
    code=0
    timeout 20 "$1" >/tmp/gui.log 2>&1 || code=$?
    cat /tmp/gui.log
    if [ "$code" != 124 ]; then
        echo "::error title=Window exited with $code::$(tail -n 8 /tmp/gui.log | tr '\n' ' ')"
        return 1
    fi
}

added_libraries() { # app folder
    echo "Libraries taken from the reserve:"
    cat "$1/fallback/added" 2>/dev/null || echo "(none)"
    if grep -q '^Warning:' /tmp/install.log; then
        echo "::error title=Libraries still missing::$(grep '^Warning:' /tmp/install.log)"
        return 1
    fi
}

case $1 in
    script)
        # Every desktop has them; some container images do not.
        if ! command -v tar >/dev/null || ! command -v gzip >/dev/null; then
            zypper --non-interactive install tar gzip
        fi
        # The installer refuses root: run it as an ordinary user, with
        # chroot as every image has it (Fedora's has no setpriv).
        mkdir -p /tmp/home
        chown 1000:1000 /tmp/home
        chroot --userspec=1000:1000 / env HOME=/tmp/home sh "$0" user
        ;;
    user)
        WALLNEXT_ARCHIVE=/dist/wallnext-linux-x86_64.tar.gz sh /dist/install.sh >/tmp/install.log
        cat /tmp/install.log
        added_libraries "$HOME/.local/lib/wallnext"
        "$HOME/.local/bin/wallnext" --help >/dev/null
        window_opens "$HOME/.local/bin/wallnext"
        sh /dist/install.sh --uninstall
        test ! -e "$HOME/.local/lib/wallnext"
        ;;
    deb)
        # dpkg alone, without a package index: nothing can be pulled in.
        dpkg -i /dist/wallnext-linux-amd64.deb >/tmp/install.log
        cat /tmp/install.log
        added_libraries /opt/wallnext
        wallnext --help >/dev/null
        window_opens /usr/bin/wallnext
        dpkg -r wallnext
        test ! -e /opt/wallnext
        ;;
    *)
        echo "usage: $0 script|deb" >&2
        exit 2
        ;;
esac
