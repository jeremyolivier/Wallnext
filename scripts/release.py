"""Choose the next version, date its changelog, commit and tag it.

    scripts/release.py bump [auto|major|minor|patch]   final release, from main
    scripts/release.py rc   [auto|major|minor|patch]   release candidate, any branch
    scripts/release.py check     fail when a change is missing from the changelog
    scripts/release.py notes     changes of the current version, for the release page

"auto" reads the commits since the last final release: 💥 asks for a major
version, ✨ for a minor one, and the emojis of `_NOT_RELEASED` for none; anything
else is a patch. Before 1.0, 💥 gives a minor version, as semantic versioning
has it: 1.0.0 is a decision, taken with `bump major`.
"""

import argparse
import datetime
import re
import subprocess
import sys
import tomllib
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_CHANGELOG = _ROOT / "CHANGELOG.md"
_UNRELEASED = "## Unreleased"
_KINDS = ("major", "minor", "patch")

# Nothing in these changes what users install: documentation, tests, CI, tools.
_NOT_RELEASED = set("📝💡✅🧪👷💚🔨🔧🙈🎨♻🏷🚨🚚🚧🔖🔀📄👥🤡")
# Zed writes gitmoji as text.
_CODES = {
    ":boom:": "💥",
    ":sparkles:": "✨",
    ":memo:": "📝",
    ":bulb:": "💡",
    ":white_check_mark:": "✅",
    ":construction_worker:": "👷",
    ":green_heart:": "💚",
    ":hammer:": "🔨",
    ":wrench:": "🔧",
    ":see_no_evil:": "🙈",
    ":art:": "🎨",
    ":recycle:": "♻",
    ":label:": "🏷",
    ":rotating_light:": "🚨",
    ":truck:": "🚚",
    ":construction:": "🚧",
    ":bookmark:": "🔖",
}

type Version = tuple[int, int, int]


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=_ROOT,
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ).stdout.strip()


def _parse(version: str) -> tuple[Version, int]:
    """The version's numbers, and its candidate number (0 for a final release)."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:rc(\d+))?", version)
    if not match:
        sys.exit(f"Not a WallNext version: {version}")
    major, minor, patch, candidate = match.groups()
    return (int(major), int(minor), int(patch)), int(candidate or 0)


def _text(version: Version) -> str:
    return ".".join(map(str, version))


def _current() -> str:
    pyproject = tomllib.loads((_ROOT / "pyproject.toml").read_text("utf-8"))
    return pyproject["project"]["version"]


def _last_tag() -> str:
    # The nearest one, not the highest: versions once went up to 2.0.1.
    return _git("describe", "--tags", "--abbrev=0", "--match=v*", "--exclude=*rc*")


def kind_of(subject: str) -> str | None:
    """The version a commit asks for, from its emoji."""
    first = (subject.split() or [""])[0]
    emoji = _CODES.get(first, first).replace("\ufe0f", "")
    if emoji in _NOT_RELEASED:
        return None
    return {"💥": "major", "✨": "minor"}.get(emoji, "patch")


def _asked(since: str) -> str | None:
    """The largest change since a tag, or None when there is nothing to release."""
    subjects = _git("log", "--no-merges", "--format=%s", f"{since}..HEAD")
    kinds = {kind_of(subject) for subject in subjects.splitlines()}
    return next((kind for kind in _KINDS if kind in kinds), None)


def bumped(last: Version, kind: str) -> Version:
    major, minor, patch = last
    if kind == "major":
        return major + 1, 0, 0
    if kind == "minor":
        return major, minor + 1, 0
    return major, minor, patch + 1


def _next(kind: str) -> Version:
    last_tag = _last_tag()
    last, _ = _parse(last_tag.removeprefix("v"))
    if kind == "auto":
        asked = _asked(last_tag)
        if asked is None:
            sys.exit(f"Nothing to release since {last_tag}.")
        kind = "minor" if asked == "major" and last[0] == 0 else asked
    target = bumped(last, kind)
    numbers, candidate = _parse(_current())
    # Candidates already announced their version: never release a lower one.
    return max(target, numbers) if candidate else target


def section(changelog: str, heading: str) -> str:
    """What follows a "## " heading, which may carry a date."""
    pattern = rf"^{re.escape(heading)}(?: \([^)\n]*\))?\n(.*?)(?=^## |\Z)"
    match = re.search(pattern, changelog, re.MULTILINE | re.DOTALL)
    return match[1].strip() if match else ""


def _unreleased() -> str:
    return section(_CHANGELOG.read_text("utf-8"), _UNRELEASED)


def _release(kind: str, *, candidate: bool) -> None:
    if _git("status", "--porcelain"):
        sys.exit("Commit or stash your changes first.")
    if not candidate:
        # Compared by commit, so that a worktree can release too.
        _git("fetch", "--quiet", "origin", "main")
        if _git("rev-parse", "HEAD") != _git("rev-parse", "FETCH_HEAD"):
            sys.exit("Release from main, up to date with GitHub.")
    target = _next(kind)
    if not _unreleased():
        sys.exit(f'Describe the changes under "{_UNRELEASED}" in CHANGELOG.md first.')

    version = _text(target)
    if candidate:
        numbers, number = _parse(_current())
        version += f"rc{number + 1 if numbers == target else 1}"
    else:
        # A candidate leaves its changes unreleased: the final release dates them.
        changelog = _CHANGELOG.read_text("utf-8")
        heading = f"## {version} ({datetime.date.today():%Y-%m-%d})"
        _CHANGELOG.write_text(
            changelog.replace(_UNRELEASED, heading, 1), "utf-8", newline="\n"
        )
    subprocess.run(["uv", "version", version], cwd=_ROOT, check=True)
    name = f"Release {'candidate ' if candidate else ''}v{version}"
    _git("add", "pyproject.toml", "uv.lock", "CHANGELOG.md")
    _git("commit", "--quiet", "-m", f"🔖 {name}")
    # Annotated: `git push --follow-tags` leaves lightweight tags behind.
    _git("tag", "-a", f"v{version}", "-m", name)
    branch = "HEAD" if candidate else "HEAD:main"
    print(f"Tagged v{version}. Publish it: git push --follow-tags origin {branch}")


def _check() -> None:
    since = _last_tag()
    if (kind := _asked(since)) and not _unreleased():
        sys.exit(
            f"The commits since {since} ask for a {kind} version: describe them "
            f'under "{_UNRELEASED}" in CHANGELOG.md.'
        )
    print(f"Since {since}: {kind or 'nothing to release'}.")


def _notes() -> None:
    changelog = _CHANGELOG.read_text("utf-8")
    print(section(changelog, f"## {_current()}") or section(changelog, _UNRELEASED))


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("bump", "rc"):
        kinds = commands.add_parser(name)
        kinds.add_argument("kind", nargs="?", default="auto", choices=("auto", *_KINDS))
    commands.add_parser("check")
    commands.add_parser("notes")
    args = parser.parse_args()
    if args.command == "check":
        _check()
    elif args.command == "notes":
        _notes()
    else:
        _release(args.kind, candidate=args.command == "rc")


if __name__ == "__main__":
    main()
