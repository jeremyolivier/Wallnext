#!/bin/sh
# What a release tag publishes, as GitHub Actions outputs: a final release
# (vX.Y.Z) or a release candidate (vX.Y.ZrcN), which GitHub marks as a
# pre-release and keeps out of releases/latest. Anything else is refused, so
# that no test build reaches everyone.
#
#   scripts/release-kind.sh <tag> <owner/repository>
set -eu

tag=$1
releases=https://github.com/$2/releases
root=$(cd "$(dirname "$0")/.." && pwd)
version=$(sed -n 's/^version = "\(.*\)"$/\1/p' "$root/pyproject.toml")

fail() {
    echo "::error::$1" >&2
    exit 1
}

[ "$tag" = "v$version" ] || fail "Tag $tag does not match the version in pyproject.toml ($version)."
if printf '%s\n' "$version" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+'; then
    echo "prerelease=false"
    echo "download=$releases/latest/download"
elif printf '%s\n' "$version" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+rc[0-9]+'; then
    echo "prerelease=true"
    echo "download=$releases/download/$tag"
else
    fail "Only X.Y.Z and X.Y.ZrcN versions are released, not $version."
fi
