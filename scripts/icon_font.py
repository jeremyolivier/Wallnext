"""Build the icon font for systems without Segoe Fluent Icons (Linux).

    uv run --with fonttools python scripts/icon_font.py FluentSystemIcons-Regular.ttf

Keeps from Microsoft's Fluent UI System Icons only the glyphs the window uses,
under the code points they have in Segoe Fluent Icons. The font (MIT License, see
licenses/fluentui-system-icons.txt) and its .json name list come from
https://github.com/microsoft/fluentui-system-icons/tree/main/fonts, side by side.
"""

import json
import sys
from pathlib import Path

from fontTools import subset  # ty: ignore
from fontTools.ttLib import TTFont  # ty: ignore

ICONS = Path(__file__).resolve().parents[1] / "src" / "wallnext" / "gui" / "icons"
FAMILY = "WallNext Icons"
GLYPHS = {
    0xE70D: "chevron_down_20",
    0xE70E: "chevron_up_20",
    0xE710: "add_20",
    0xE713: "settings_20",
    0xE72E: "lock_closed_20",
    0xE74D: "delete_20",
    0xE768: "play_20",
    0xE786: "slide_multiple_20",
    0xE7F4: "desktop_20",
    0xE80F: "home_20",
    0xE81C: "history_20",
    0xE838: "folder_open_20",
    0xE893: "next_20",
    0xE895: "arrow_sync_20",
    0xE8A7: "open_20",
    0xE8C8: "copy_20",
    0xE8F1: "library_20",
}


def main(source: Path) -> None:
    names = json.loads(source.with_suffix(".json").read_text("utf-8"))
    codes = {code: names[f"ic_fluent_{icon}_regular"] for code, icon in GLYPHS.items()}

    options = subset.Options(name_IDs=[1, 2, 4, 6], notdef_outline=True)
    options.layout_features = []
    font = TTFont(source)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=codes.values())
    subsetter.subset(font)

    glyphs = font.getBestCmap()
    mapping = {code: glyphs[original] for code, original in codes.items()}
    for table in font["cmap"].tables:
        table.cmap = dict(mapping)
    for record in font["name"].names:
        record.string = {
            2: "Regular",
            6: FAMILY.replace(" ", ""),
        }.get(record.nameID, FAMILY)
    target = ICONS / "wallnext-icons.ttf"
    font.save(target)
    print(f"Wrote {target} ({target.stat().st_size} bytes)")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
