#!/bin/sh
# Pack build/main.dist into build/dist: a tarball for install.sh, a .deb for
# Debian, Ubuntu and Mint, and install.sh itself. The names carry no version, so
# that releases/latest/download/<name> always works.
set -eu

version=$1
# Debian sorts "~" first: 2.1.0~rc1 comes before the final 2.1.0.
deb_version=$(printf %s "$version" | sed 's/rc/~rc/')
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
cp "$root/installer/linux/add-libraries.sh" "$app/fallback/"
chmod -R u+rwX,go+rX,go-w "$app"

tarball=wallnext-linux-x86_64.tar.gz
tar -czf "$dist/$tarball" -C "$stage/tar" --owner=0 --group=0 wallnext
(cd "$dist" && sha256sum "$tarball" >"$tarball.sha256")
cp "$root/installer/linux/install.sh" "$dist/"
# releases/latest skips release candidates: theirs downloads its own release.
case $version in
    *rc*)
        sed -i "s|^RELEASE=.*|RELEASE=https://github.com/jeremyolivier/wallnext/releases/download/v$version|" \
            "$dist/install.sh"
        ;;
esac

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
Version: $deb_version
Architecture: amd64
Maintainer: Jérémy Olivier <noreply@github.com>
Installed-Size: $(du -sk "$deb/opt" | cut -f1)
Depends: libc6 (>= 2.35)
Recommends: gnome-keyring | kwalletmanager
Section: graphics
Priority: optional
Homepage: https://github.com/jeremyolivier/wallnext
Description: Change your desktop wallpaper on a schedule
 Pictures from Wallhaven, NASA, Wikimedia Commons, Bing or Windows Spotlight.
CONTROL
# Libraries the system lacks come from the package itself, as with install.sh.
cat >"$deb/DEBIAN/postinst" <<'SCRIPT'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    sh /opt/wallnext/fallback/add-libraries.sh /opt/wallnext
fi
SCRIPT
cat >"$deb/DEBIAN/prerm" <<'SCRIPT'
#!/bin/sh
set -e
added=/opt/wallnext/fallback/added
if [ -f "$added" ]; then
    while read -r name; do
        rm -f "/opt/wallnext/$name"
    done <"$added"
    rm -f "$added"
fi
SCRIPT
chmod 755 "$deb/DEBIAN/postinst" "$deb/DEBIAN/prerm"
dpkg-deb --root-owner-group --build "$deb" "$dist/wallnext-linux-amd64.deb" >/dev/null
ls -lh "$dist"
