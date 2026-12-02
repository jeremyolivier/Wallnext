#!/bin/sh
# add-libraries.sh <app folder>
#
# Copy next to the app, from its fallback/ folder, the libraries this system
# lacks, and list them in fallback/added. Desktops lack few or none.
set -eu

app=$1
fallback="$app/fallback"
command -v ldd >/dev/null 2>&1 || exit 0

missing() {
    while read -r file; do
        ldd "$app/$file" 2>/dev/null || true
    done <"$fallback/inspect" |
        while read -r name arrow found _; do
            if [ "$arrow $found" = "=> not" ] && [ ! -e "$app/$name" ]; then
                echo "$name"
            fi
        done | sort -u
}

# A copied library may need another one: repeat until nothing more helps.
progress=yes
while [ -n "$progress" ]; do
    progress=
    for name in $(missing); do
        if [ -f "$fallback/$name" ]; then
            cp "$fallback/$name" "$app/$name"
            echo "$name" >>"$fallback/added"
            progress=yes
        fi
    done
done

left=$(missing | tr '\n' ' ')
[ -z "$left" ] || echo "Warning: this system lacks libraries Wallnext needs: $left"
