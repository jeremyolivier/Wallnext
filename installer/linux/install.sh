#!/bin/sh
# Install, update or remove Wallnext on Linux, for the current user (no sudo).
#
#   wget -qO- https://github.com/jeremyolivier/wallnext/releases/latest/download/install.sh | sh
#   wget -qO- https://github.com/jeremyolivier/wallnext/releases/latest/download/install.sh | sh -s -- --uninstall
#
# or with `curl -fsSL` instead of `wget -qO-`.
#
# WALLNEXT_ARCHIVE=<file> installs a local tarball instead of downloading one.
set -eu

RELEASE=https://github.com/jeremyolivier/wallnext/releases/latest/download
ARCHIVE=wallnext-linux-x86_64.tar.gz

# Everything runs from main(), called on the last line: a download cut short
# runs nothing.
main() {
    lib="$HOME/.local/lib/wallnext"
    bin="$HOME/.local/bin/wallnext"
    data="${XDG_DATA_HOME:-$HOME/.local/share}"
    desktop="$data/applications/wallnext.desktop"
    icon="$data/icons/hicolor/scalable/apps/wallnext.svg"

    [ "$(id -u)" != 0 ] || fail "Run it as your own user, without sudo."
    case "${1:-}" in
        "") install_wallnext ;;
        --uninstall) uninstall_wallnext ;;
        *) fail "Unknown option: $1 (only --uninstall)" ;;
    esac
}

fail() {
    echo "wallnext: $1" >&2
    exit 1
}

fetch() { # url file
    if command -v curl >/dev/null 2>&1; then
        curl -fL --progress-bar -o "$2" "$1"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1"
    else
        fail "curl or wget is needed."
    fi
}

refresh_menu() {
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q "$data/applications" || true
    fi
    # A cache left there by another app hides the icons added since, unless the
    # folder is newer than it.
    icons="$data/icons/hicolor"
    [ -d "$icons" ] || return 0
    touch "$icons"
    if [ -f "$icons/icon-theme.cache" ] && command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -f -t "$icons" || true
    fi
}

install_wallnext() {
    [ "$(uname -s)" = Linux ] || fail "This installer is for Linux."
    [ "$(uname -m)" = x86_64 ] || fail "Only x86_64 computers are supported for now."

    work=$(mktemp -d)
    trap 'rm -rf "$work" "$lib.new"' EXIT
    if [ -n "${WALLNEXT_ARCHIVE:-}" ]; then
        cp "$WALLNEXT_ARCHIVE" "$work/$ARCHIVE"
    else
        echo "Downloading WallNext…"
        fetch "$RELEASE/$ARCHIVE" "$work/$ARCHIVE"
        fetch "$RELEASE/$ARCHIVE.sha256" "$work/$ARCHIVE.sha256"
        (cd "$work" && sha256sum -c --quiet "$ARCHIVE.sha256") ||
            fail "The download is damaged: try again."
    fi
    tar -xzf "$work/$ARCHIVE" -C "$work"
    [ -x "$work/wallnext/wallnext.bin" ] || fail "The archive holds no WallNext."

    # Copy next to the destination first, then swap: an update never leaves a
    # half-installed app.
    mkdir -p "${lib%/*}" "${bin%/*}" "${desktop%/*}" "${icon%/*}"
    rm -rf "$lib.new"
    cp -R "$work/wallnext" "$lib.new"
    sh "$lib.new/fallback/add-libraries.sh" "$lib.new"
    rm -rf "$lib"
    mv "$lib.new" "$lib"
    ln -sfn "$lib/wallnext.bin" "$bin"
    cp "$lib/wallnext.svg" "$icon"
    # Quoted: the home directory may hold spaces.
    sed "s|^Exec=.*|Exec=\"$bin\"|" "$lib/wallnext.desktop" >"$desktop"
    refresh_menu

    echo
    echo "WallNext is installed. Open it from your applications menu, or run: $bin"
    case ":$PATH:" in
        *":${bin%/*}:"*) ;;
        *) echo "(Log out and back in to run it by name: ${bin%/*} is not in PATH yet.)" ;;
    esac
}

uninstall_wallnext() {
    if [ -x "$lib/wallnext.bin" ]; then
        # Fails harmlessly when no schedule was set up.
        "$bin" schedule uninstall >/dev/null 2>&1 || true
    fi
    rm -rf "$lib"
    rm -f "$bin" "$desktop" "$icon"
    refresh_menu
    echo "WallNext is removed. Your settings stay in ~/.config/wallnext and $data/wallnext."
}

main "$@"
