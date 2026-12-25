#!/bin/sh
# Put in <build>/fallback a copy of every system library the window loads, with
# their copyright notices. At installation, installer/linux/add-libraries.sh
# takes from there only those the system lacks: users install nothing, and a
# system keeps its own libraries (graphics drivers above all).
#
# Needs patchelf and ldd: run through `just build`.
set -eu

dist=$(cd "$1" && pwd)
fallback="$dist/fallback"
rm -rf "$fallback"
mkdir -p "$fallback"

# The files to inspect, here and on the user's system. Qt skips the optional
# plugins left out (GTK theme, printing, PDF, TIFF, screens without a desktop)
# when their libraries are missing.
(cd "$dist" && find . -type f \( -name '*.so*' -o -name wallnext.bin \)) |
    sed 's|^\./||' |
    grep -vE '^fallback/|qt-plugins/(platformthemes|printsupport|egldeviceintegrations)/' |
    grep -vE 'platforms/libq(eglfs|linuxfb|vnc|vkkhrdisplay|minimalegl|minimal|offscreen)\.' |
    grep -vE 'imageformats/libq(pdf|tiff)\.' |
    sort >"$fallback/inspect"

unresolved=
while read -r file; do
    links=$(ldd "$dist/$file")
    while read -r name arrow path _; do
        [ "$arrow" = "=>" ] || continue
        case $name in
            # glibc: the one thing taken from the system (2.35 or newer).
            libc.so.* | libm.so.* | libdl.so.* | libpthread.so.* | librt.so.* | \
                libresolv.so.* | libutil.so.*) continue ;;
        esac
        # Shipped with the app, or copied already.
        [ -z "$(find "$dist" -name "$name" -print -quit)" ] || continue
        if [ "$path" = not ]; then
            echo "$name, needed by $file, is missing: install it to build." >&2
            unresolved=yes
            continue
        fi
        cp -L "$path" "$fallback/$name"
        chmod u+w "$fallback/$name"
        # Once copied next to the app, it finds the other copies there.
        patchelf --set-rpath "\$ORIGIN" "$fallback/$name"
        # Their licenses ask for the notice to travel with them.
        real=$(basename "$(readlink -f "$path")")
        package=$(dpkg -S "*/$real" 2>/dev/null | head -n1 | cut -d: -f1) || package=
        if [ -n "$package" ] && [ -f "/usr/share/doc/$package/copyright" ]; then
            echo "$package" >>"$fallback/packages"
        fi
    done <<LINKS
$links
LINKS
done <"$fallback/inspect"
[ -z "$unresolved" ] || exit 1

if [ -f "$fallback/packages" ]; then
    sort -u "$fallback/packages" | while read -r package; do
        printf '\n===============================================================================\n'
        printf 'System library package %s, unmodified but for its search path\n' "$package"
        printf '(sources: https://packages.ubuntu.com)\n'
        printf '===============================================================================\n\n'
        cat "/usr/share/doc/$package/copyright"
    done >>"$dist/THIRD-PARTY-NOTICES.txt"
    rm "$fallback/packages"
fi
echo "System libraries kept in reserve:"
ls "$fallback"
