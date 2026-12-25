# Recipes run in PowerShell on Windows, in sh on Linux.
set windows-shell := ["pwsh", "-NoProfile", "-Command"]

version := `uv version --short --color never`

# Windows only takes numbers: 2.1.0rc1 is numbered 2.1.0 in the exe and the MSI.
numeric_version := replace_regex(version, 'rc[0-9]+$', '')

# build/main.build is kept and LTO is off so rebuilds only recompile what changed.
# Pygments lexers/styles are only used to colour code; keep just their _mapping index.
common_flags := "--mode=standalone --assume-yes-for-downloads --enable-plugin=pyside6 --lto=no '--nofollow-import-to=pygments.lexers.[!_]*' '--nofollow-import-to=pygments.styles.[!_]*' --include-package-data=wallnext --include-distribution-metadata=wallnext --output-dir=build"

# The screensaver needs Qt Quick (qml) and its slideshow.qml (package data).
nuitka_flags := common_flags + " --output-filename=wallnext --windows-console-mode=attach --include-qt-plugins=qml --windows-icon-from-ico=assets/wallnext.ico"

# Linux has no screensaver, but needs the Wayland plugins next to the X11 ones. The
# program cannot be named "wallnext": its package data takes that folder name.
linux_flags := common_flags + " --output-filename=wallnext.bin --noinclude-data-files=wallnext/screensaver/slideshow.qml --include-qt-plugins=platforms,wayland-shell-integration,wayland-decoration-client,wayland-graphics-integration-client"

# Shown in the exe's Properties > Details.
version_info := "--product-name=Wallnext --file-description=Wallnext --product-version=" + numeric_version + " --file-version=" + numeric_version + " '--company-name=Jérémy Olivier' '--copyright=Copyright (c) 2026 Jérémy Olivier'"

# List the recipes
default:
    @just --list

# Extract translatable strings and compile the catalogs (fr, es, de, zh)
i18n:
    uv run pybabel extract -k _ -k n:1,2 -o src/wallnext/locales/wallnext.pot src/wallnext
    uv run pybabel compile -D wallnext -d src/wallnext/locales

# Compile the catalogs so builds ship fresh .mo files
_i18n-compile:
    uv run pybabel compile -D wallnext -d src/wallnext/locales

# wallnext.scr is the screensaver: Windows runs .scr files, so the same exe, renamed.

# Compile wallnext into a standalone .exe (and .scr) with Nuitka, with its licenses
[windows]
build: _i18n-compile
    uv run nuitka {{ nuitka_flags }} {{ version_info }} src/wallnext/main.py
    # winrt's projection tables are data files Nuitka does not pick up: copy them.
    $winrt = uv run python -c "import importlib.util, pathlib; print(pathlib.Path(importlib.util.find_spec('winrt').submodule_search_locations[0]))"; Get-ChildItem $winrt -Recurse -Filter '_table.pywinrt' | ForEach-Object { $target = Join-Path 'build/main.dist/winrt' $_.FullName.Substring($winrt.Length + 1); New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null; Copy-Item $_.FullName $target }
    Copy-Item LICENSE build/main.dist/LICENSE.txt
    Copy-Item build/main.dist/wallnext.exe build/main.dist/wallnext.scr
    uv run python -m wallnext.notices build/main.dist/THIRD-PARTY-NOTICES.txt

# Compile wallnext into a standalone program with Nuitka, with its licenses
[linux]
build: _i18n-compile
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
    wix build installer/wallnext.wxs -arch x64 -d Version={{ numeric_version }} -b 'dist={{ justfile_directory() }}/build/main.dist' -b 'assets={{ justfile_directory() }}/assets' -o build/dist/Wallnext-{{ version }}.msi -pdbtype none -acceptEula wix7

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

# Bump to a final release (major, minor, patch, or stable to end a candidate), commit and tag it; then git push --follow-tags
[arg("kind", pattern="major|minor|patch|stable")]
[windows]
bump kind:
    if (git status --porcelain) { throw 'Commit or stash your changes first.' }
    if ((git branch --show-current) -ne 'main') { throw 'Release from main.' }
    uv version --bump {{ kind }}
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release v$(uv version --short --color never)"

# Bump to a final release (major, minor, patch, or stable to end a candidate), commit and tag it; then git push --follow-tags
[arg("kind", pattern="major|minor|patch|stable")]
[linux]
bump kind:
    test -z "$(git status --porcelain)" || { echo 'Commit or stash your changes first.'; exit 1; }
    test "$(git branch --show-current)" = main || { echo 'Release from main.'; exit 1; }
    uv version --bump {{ kind }}
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release v$(uv version --short --color never)"

# Commit and tag a release candidate on any branch (`just rc minor` starts one, `just rc` makes the next); then git push --follow-tags
[arg("kind", pattern="next|major|minor|patch")]
[windows]
rc kind="next":
    if (git status --porcelain) { throw 'Commit or stash your changes first.' }
    uv version {{ if kind == "next" { "" } else { "--bump " + kind } }} --bump rc
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release candidate v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release candidate v$(uv version --short --color never)"

# Commit and tag a release candidate on any branch (`just rc minor` starts one, `just rc` makes the next); then git push --follow-tags
[arg("kind", pattern="next|major|minor|patch")]
[linux]
rc kind="next":
    test -z "$(git status --porcelain)" || { echo 'Commit or stash your changes first.'; exit 1; }
    uv version {{ if kind == "next" { "" } else { "--bump " + kind } }} --bump rc
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release candidate v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release candidate v$(uv version --short --color never)"

# Render the app icon from src/wallnext/gui/icons/wallnext.svg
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
