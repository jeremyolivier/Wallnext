#!/bin/sh
# Copy into the Linux build the small X11 libraries Qt needs and many desktops
# do not ship (libxcb-cursor above all), with their copyright notices. Nuitka
# leaves system libraries out.
#
# WALLNEXT_LIB_DIR=<folder> is searched first, for a library not installed here.
set -eu

dist=$1
libraries="libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0
libxcb-keysyms.so.1 libxcb-render-util.so.0 libxcb-shape.so.0
libxcb-util.so.1 libxcb-xkb.so.1 libxkbcommon-x11.so.0"

for name in $libraries; do
    path=
    if [ -n "${WALLNEXT_LIB_DIR:-}" ] && [ -e "$WALLNEXT_LIB_DIR/$name" ]; then
        path=$WALLNEXT_LIB_DIR/$name
    else
        path=$(PATH="$PATH:/sbin:/usr/sbin" ldconfig -p |
            awk -v name="$name" '$1 == name && /x86-64/ { print $NF; exit }')
    fi
    if [ -z "$path" ]; then
        echo "$name is missing: install it to build." >&2
        exit 1
    fi
    cp -L "$path" "$dist/$name"

    # Their licenses (MIT style) ask for the notice to travel with them.
    package=$(dpkg -S "$(readlink -f "$path")" 2>/dev/null | cut -d: -f1 | head -n1) || package=
    notice=/usr/share/doc/$package/copyright
    if [ -n "$package" ] && [ -f "$notice" ]; then
        {
            printf '\n===============================================================================\n'
            printf '%s (system library of %s)\n' "$name" "$package"
            printf '===============================================================================\n\n'
            cat "$notice"
        } >>"$dist/THIRD-PARTY-NOTICES.txt"
    fi
done
