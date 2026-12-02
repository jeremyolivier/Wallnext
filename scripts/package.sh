#!/bin/sh
# Pack build/main.dist into build/dist: a tarball for install.sh, a .deb for
# Debian, Ubuntu and Mint, and install.sh itself. The names carry no version, so
# that releases/latest/download/<name> always works.
set -eu

version=$1
root=$(cd "$(dirname "$0")/.." && pwd)
build="$root/build"
dist="$build/dist"
stage="$build/package"

rm -rf "$stage" "$dist"
mkdir -p "$stage/tar" "$dist"

app="$stage/tar/wallnext"
cp -R "$build/main.dist" "$app"
cp "$root/installer/linux/wallnext.desktop" "$app/"
cp "$root/src/wallnext/gui/icons/wallnext.svg" "$app/"
chmod -R u+rwX,go+rX,go-w "$app"

tarball=wallnext-linux-x86_64.tar.gz
tar -czf "$dist/$tarball" -C "$stage/tar" --owner=0 --group=0 wallnext
(cd "$dist" && sha256sum "$tarball" >"$tarball.sha256")
cp "$root/installer/linux/install.sh" "$dist/"

if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "dpkg-deb not found: no .deb built."
    exit 0
fi
deb="$stage/deb"
mkdir -p "$deb/DEBIAN" "$deb/opt" "$deb/usr/bin" "$deb/usr/share/applications" \
    "$deb/usr/share/icons/hicolor/scalable/apps"
cp -R "$app" "$deb/opt/wallnext"
ln -s /opt/wallnext/wallnext.bin "$deb/usr/bin/wallnext"
cp "$app/wallnext.desktop" "$deb/usr/share/applications/"
cp "$app/wallnext.svg" "$deb/usr/share/icons/hicolor/scalable/apps/"
chmod -R u+rwX,go+rX,go-w "$deb"
cat >"$deb/DEBIAN/control" <<CONTROL
Package: wallnext
Version: $version
Architecture: amd64
Maintainer: Jérémy Olivier <noreply@github.com>
Installed-Size: $(du -sk "$deb/opt" | cut -f1)
Depends: libc6 (>= 2.35), libgl1, libegl1, libfontconfig1, libdbus-1-3, libxkbcommon0, libxcb-cursor0, libxcb-shape0, libxcb-xkb1, libx11-xcb1, libwayland-client0, libwayland-cursor0, libwayland-egl1
Recommends: gnome-keyring | kwalletmanager
Section: graphics
Priority: optional
Homepage: https://github.com/jeremyolivier/wallnext
Description: Change your desktop wallpaper on a schedule
 Pictures from Wallhaven, NASA, Wikimedia Commons, Bing or Windows Spotlight.
CONTROL
dpkg-deb --root-owner-group --build "$deb" "$dist/wallnext-linux-amd64.deb" >/dev/null
ls -lh "$dist"
