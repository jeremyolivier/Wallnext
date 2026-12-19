# Windows-only project: recipes run in PowerShell.
set windows-shell := ["pwsh", "-NoProfile", "-Command"]

version := `uv version --short --color never`

# build/main.build is kept and LTO is off so rebuilds only recompile what changed.
# Pygments lexers/styles are only used to colour code; keep just their _mapping index.
# The screensaver needs Qt Quick (qml) and its slideshow.qml (package data).
nuitka_flags := "--mode=standalone --assume-yes-for-downloads --windows-console-mode=attach --enable-plugin=pyside6 --lto=no '--nofollow-import-to=pygments.lexers.[!_]*' '--nofollow-import-to=pygments.styles.[!_]*' --include-qt-plugins=qml --include-package-data=wallnext --include-distribution-metadata=wallnext --windows-icon-from-ico=assets/wallnext.ico --output-dir=build --output-filename=wallnext"

# Shown in the exe's Properties > Details, and read by the About page.
version_info := "--product-name=Wallnext --file-description=Wallnext --product-version=" + version + " --file-version=" + version + " '--company-name=Jérémy Olivier' '--copyright=Copyright (c) 2026 Jérémy Olivier'"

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
build: _i18n-compile
    uv run nuitka {{ nuitka_flags }} {{ version_info }} src/wallnext/main.py
    # winrt's projection tables are data files Nuitka does not pick up: copy them.
    $winrt = uv run python -c "import importlib.util, pathlib; print(pathlib.Path(importlib.util.find_spec('winrt').submodule_search_locations[0]))"; Get-ChildItem $winrt -Recurse -Filter '_table.pywinrt' | ForEach-Object { $target = Join-Path 'build/main.dist/winrt' $_.FullName.Substring($winrt.Length + 1); New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null; Copy-Item $_.FullName $target }
    Copy-Item LICENSE build/main.dist/LICENSE.txt
    Copy-Item build/main.dist/wallnext.exe build/main.dist/wallnext.scr
    uv run python -m wallnext.notices build/main.dist/THIRD-PARTY-NOTICES.txt

# Zip the build with its Scoop manifest into build/dist (base_url: where the zip will be downloaded from)
package base_url:
    ./scripts/package.ps1 -BaseUrl '{{ base_url }}'

# Build the Windows installer into build/dist (needs WiX: scoop install wixtoolset)
msi:
    wix build installer/wallnext.wxs -arch x64 -d Version={{ version }} -b 'dist={{ justfile_directory() }}/build/main.dist' -b 'assets={{ justfile_directory() }}/assets' -o build/dist/Wallnext-{{ version }}.msi -pdbtype none -acceptEula wix7

# Build the exe and launch it, without installing it
run-build: build
    ./build/main.dist/wallnext.exe

# Remove the scheduled task and the published Scoop install
scoop-uninstall:
    -wallnext schedule uninstall
    scoop uninstall wallnext

# The tag is annotated: `git push --follow-tags` leaves lightweight tags behind.

# Bump the version (major, minor or patch), commit and tag it; then git push --follow-tags
[arg("kind", pattern="major|minor|patch")]
bump kind:
    if (git status --porcelain) { throw 'Commit or stash your changes first.' }
    if ((git branch --show-current) -ne 'main') { throw 'Release from main.' }
    uv version --bump {{ kind }}
    git add pyproject.toml uv.lock
    git commit -m "🔖 Release v$(uv version --short --color never)"
    git tag -a "v$(uv version --short --color never)" -m "Release v$(uv version --short --color never)"

# Render the app icon from src/wallnext/gui/icons/wallnext.svg
icon:
    uv run python scripts/icon.py

# Remove build artifacts
clean:
    if (Test-Path build) { Remove-Item -Recurse -Force build }
