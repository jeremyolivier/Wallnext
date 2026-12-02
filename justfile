# Recipes run in PowerShell on Windows, in sh on Linux.
set windows-shell := ["pwsh", "-NoProfile", "-Command"]

version := `uv version --short --color never`

# build/main.build is kept and LTO is off so rebuilds only recompile what changed.
# Pygments lexers/styles are only used to colour code; keep just their _mapping index.
common_flags := "--mode=standalone --assume-yes-for-downloads --enable-plugin=pyside6 --lto=no '--nofollow-import-to=pygments.lexers.[!_]*' '--nofollow-import-to=pygments.styles.[!_]*' --include-package-data=wallnext --include-distribution-metadata=wallnext --output-dir=build"

# The screensaver needs Qt Quick (qml) and its slideshow.qml (package data).
nuitka_flags := common_flags + " --output-filename=wallnext --windows-console-mode=attach --include-qt-plugins=qml --windows-icon-from-ico=assets/wallnext.ico"

# Linux has no screensaver, but needs the Wayland plugins next to the X11 ones. The
# program cannot be named "wallnext": its package data takes that folder name.
linux_flags := common_flags + " --output-filename=wallnext.bin --noinclude-data-files=wallnext/screensaver/slideshow.qml --include-qt-plugins=platforms,wayland-shell-integration,wayland-decoration-client,wayland-graphics-integration-client"

# Shown in the exe's Properties > Details, and read by the About page.
version_info := "--product-name=Wallnext --file-description=Wallnext --product-version=" + version + " --file-version=" + version + " '--company-name=Jérémy Olivier' '--copyright=Copyright (c) 2026 Jérémy Olivier'"

# List the recipes
default:
    @just --list

# wallnext.scr is the screensaver: Windows runs .scr files, so the same exe, renamed.

# Compile wallnext into a standalone .exe (and .scr) with Nuitka, with its licenses
[windows]
build:
    uv run nuitka {{ nuitka_flags }} {{ version_info }} src/wallnext/main.py
    Copy-Item LICENSE build/main.dist/LICENSE.txt
    Copy-Item build/main.dist/wallnext.exe build/main.dist/wallnext.scr
    uv run python -m wallnext.notices build/main.dist/THIRD-PARTY-NOTICES.txt

# Compile wallnext into a standalone program with Nuitka, with its licenses
[linux]
build:
    uv run nuitka {{ linux_flags }} src/wallnext/main.py
    cp LICENSE build/main.dist/LICENSE.txt
    uv run python -m wallnext.notices build/main.dist/THIRD-PARTY-NOTICES.txt
    uv run ./scripts/bundle-libs.sh build/main.dist

# Zip the build with its Scoop manifest into build/dist (base_url: where the zip will be downloaded from)
[windows]
package base_url:
    ./scripts/package.ps1 -BaseUrl '{{ base_url }}'

# Pack the build into build/dist: tarball, .deb and install.sh
[linux]
package:
    ./scripts/package.sh '{{ version }}'

# Install the packed build for the current user, as the release installer does
[linux]
install-build:
    WALLNEXT_ARCHIVE=build/dist/wallnext-linux-x86_64.tar.gz sh build/dist/install.sh

# Build the Windows installer into build/dist (needs WiX: scoop install wixtoolset)
[windows]
msi:
    wix build installer/wallnext.wxs -arch x64 -d Version={{ version }} -b 'dist={{ justfile_directory() }}/build/main.dist' -b 'assets={{ justfile_directory() }}/assets' -o build/dist/Wallnext-{{ version }}.msi -pdbtype none -acceptEula wix7

# Build the exe and launch it, without installing it
[windows]
run-build: build
    ./build/main.dist/wallnext.exe

# Build the program and launch it, without installing it
[linux]
run-build: build
    ./build/main.dist/wallnext.bin

# Remove the scheduled task and the published Scoop install
[windows]
scoop-uninstall:
    -wallnext schedule uninstall
    scoop uninstall wallnext

# The tag is annotated: `git push --follow-tags` leaves lightweight tags behind.

# Bump the version (major, minor or patch), commit and tag it; then git push --follow-tags
[arg("kind", pattern="major|minor|patch")]
[windows]
bump kind:
    if (git status --porcelain) { throw 'Commit or stash your changes first.' }
    if ((git branch --show-current) -ne 'main') { throw 'Release from main.' }
    uv version --bump {{ kind }}
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release v$(uv version --short --color never)"

# Bump the version (major, minor or patch), commit and tag it; then git push --follow-tags
[arg("kind", pattern="major|minor|patch")]
[linux]
bump kind:
    test -z "$(git status --porcelain)" || { echo 'Commit or stash your changes first.'; exit 1; }
    test "$(git branch --show-current)" = main || { echo 'Release from main.'; exit 1; }
    uv version --bump {{ kind }}
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release v$(uv version --short --color never)"

# Render the app icon (assets/wallnext.ico, .png) from src/wallnext/gui/icons/wallnext.svg
icon:
    uv run python scripts/icon.py

# Remove build artifacts
[windows]
clean:
    if (Test-Path build) { Remove-Item -Recurse -Force build }

# Remove build artifacts
[linux]
clean:
    rm -rf build
