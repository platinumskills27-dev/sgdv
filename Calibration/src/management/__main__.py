"""Show the offline operator pages and optionally inspect a stand or rebuild local pages."""

import argparse
import json

from .manual_presets import AIRPORTS, ROOT, build, directory


def describe(airport, stand=None):
    folder = directory(airport)
    db = json.loads((folder / "stand_library.json").read_text())
    if db["source"]["scene"] != AIRPORTS[airport][2] or db["unit"] != "m":
        raise ValueError("Wrong airport library")
    result = {
        "airport": airport,
        "stand_count": len(db["stands"]),
        "layout_count": len(db["layouts"]),
        "pages": {
            name: (folder / f"{name}.html").as_uri()
            for name in ("stand_library", "editor", "annotate")
        },
    }
    if stand is not None:
        key = stand.upper().strip()
        if airport == "ZBAA" and key.isdigit():
            key = "G" + key
        if key not in db["stands"]:
            raise ValueError(f"Unknown stand {airport}/{key}")
        layout = db["stands"][key]["layout_id"]
        rows = db["layouts"][layout]["stop_lines"]
        result.update(
            stand=key, layout_id=layout, stop_count=len(rows), template_stops=rows
        )
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--airport", type=str.upper, choices=tuple(AIRPORTS))
    p.add_argument("--stand", help="Look up one stand in the specified airport")
    p.add_argument(
        "--rebuild",
        action="store_true",
        help="Refresh HTML and presets from the local libraries",
    )
    a = p.parse_args(argv)
    if a.stand and not a.airport:
        p.error("Specify the airport for a stand lookup")
    try:
        listing = []
        for code in [a.airport] if a.airport else AIRPORTS:
            item = describe(code, a.stand)
            if a.rebuild:
                build(code)
            listing.append(item)
        print(
            json.dumps(
                {
                    "index": (ROOT / "management/airports/index.html").as_uri(),
                    "airports": listing,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    except (KeyError, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
