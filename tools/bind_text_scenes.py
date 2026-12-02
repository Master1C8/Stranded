"""Bind the game's scene findings to the exact English source inventory."""
import argparse
import json
from pathlib import Path

from inventory_text import RAW, check, digest, json_bytes


def bind(inventory):
    manifest = (inventory / "manifest.json").read_bytes()
    rows = [json.loads(line) for line in (inventory / "all-occurrences.jsonl").read_bytes().splitlines()]
    previous = json.loads((RAW / "special-scenes.json").read_bytes())
    cases = previous["cases"]
    for case in cases:
        for link in case["bindings"]:
            check(digest((RAW / link["path"]).read_bytes()) == link["fileSHA256"],
                  f"Previous scene evidence drifted: {link['path']}")

    def bind_file(relative, first=None, last=None):
        data = (RAW / relative).read_bytes()
        result = {"path": relative, "fileSHA256": digest(data)}
        if first is not None:
            check(1 <= first <= last <= len(data.decode("utf-8-sig").splitlines()),
                  f"Invalid scene range {relative}:{first}-{last}")
            result.update(startLine=first, endLine=last)
        return result

    def case(identifier, category, bindings, invariant, adaptation, checks):
        return {"id": identifier, "category": category, "bindings": bindings,
                "invariant": invariant, "adaptation": adaptation, "checks": checks,
                "status": {"source": "observed-statically", "runtime": "unrun", "localeDecisions": "pending"}}

    cases[0]["bindings"].extend([bind_file("text/state-tl.rpy", 74, 77)])
    cases[1]["bindings"].extend([bind_file("text/chapter1.rpy", 477, 488),
                                 bind_file("text/chapter3.rpy", 3586, 3597),
                                 bind_file("text/chapter4.rpy", 2924, 2935)])
    cases[2]["bindings"].extend([bind_file("text/chapter5.rpy", 1497, 1521),
                                 bind_file("textures/gui/gallery/thumbs/sos.webp")])
    cases[2]["adaptation"] += " Keep Terry’s separate HELP anecdote distinct from the drawn S.O.S. sign."
    cases.append(case(
        "ch4-beru-imitations", "name wordplay and performance",
        [bind_file("text/characters.rpy", 18, 22), bind_file("text/chapter4.rpy", 610, 715)],
        "Beru imitates four companions. The altered names, their original identities and the matching sprites must remain distinguishable.",
        "Decide the four displayed aliases together. Preserve bk, bo, bl, bt, sprite names and the costume unlock flag.",
        ["Check each alias against its accompanying sprite and referenced companion.",
         "Check that the costume unlock is unaffected by the displayed names."]))
    cases.append(case(
        "ch2-night-comic-lettering", "layered comic lettering",
        [bind_file("text/chapter2.rpy", 4829, 4914), bind_file("text/Background.rpy", 192, 255)]
        + [bind_file(f"textures/images/CGI/02/Comic/{name}.webp")
           for name in ("Night Story 2", "Night Story 6", "Night Story 9", "Night Story 10a",
                        *(f"Night Story 10a{i}" for i in range(1, 8)))],
        "Sleep, surprise and a drawn scream unfold over panels and animation. Related frames must read consistently.",
        "Decide whether each mark reads naturally in the target script. Keep timing, alpha and animation paths when replacing art.",
        ["Review the complete scream animation and the visible narration in sequence."]))
    cases.append(case(
        "gallery-title-dispatch", "display string reused as gallery key",
        [bind_file("text/gallery.rpy", 672, 1301), bind_file("text/gallery.rpy", 1303, 1466),
         bind_file("text/gallery.rpy", 1562, 1596), bind_file("text/gallery.rpy", 2087, 2124)],
        "All 150 caption keys must still resolve to their original Gallery button registration.",
        "Localize display captions at the tile renderer while preserving registration, unlock and dispatch keys.",
        ["Exercise a locked and an unlocked tile in each gallery family.",
         "An independently localized caption opens the same artwork; a localized lookup key fails the static baseline check."]))
    cases.append(case(
        "kim-calm-mind-refrain", "repeated catchphrase",
        [bind_file(f"text/chapter{chapter}.rpy", first, last) for chapter, first, last in
         [(1, 264, 273), (1, 1612, 1615), (2, 124, 128), (2, 216, 222),
          (2, 977, 984), (3, 1805, 1817), (4, 651, 658)]],
        "The maxim is recognizable when introduced, quoted back, teased, repeated under stress and imitated.",
        "Choose one target refrain and preserve the annotations and repetition within each occurrence.",
        ["Check that the reprise is recognizable without revealing identities ahead of the source scene."]))
    cases.append(case(
        "menu-scare-spelling", "timed letter-by-letter line",
        [bind_file("text/script.rpy", 54, 107)],
        "The line draws out individual letters, then advances automatically.",
        "Plan target lettering and pacing together. Check any timing-tag changes in the locale decision.",
        ["Verify normal and repeated scare invocations, lettering order and final auto-advance."]))

    for item in cases:
        identifiers = set()
        for link in item["bindings"]:
            if "startLine" not in link:
                continue
            path = "game/" + link["path"].removeprefix("text/")
            identifiers.update(row["id"] for row in rows if row["path"] == path
                               and link["startLine"] <= row["line"] <= link["endLine"])
        check(identifiers, f"No stable IDs bind {item['id']}")
        item["occurrenceIds"] = sorted(identifiers)

    return {"schemaVersion": 2, "build": "Stranded 0.5.2 macOS",
            "sourceManifestSHA256": digest(manifest),
            "occurrenceInventorySHA256": digest((inventory / "all-occurrences.jsonl").read_bytes()),
            "coverage": {"inspected": ["native dialogue and menu structure", "name input and timed states",
                                      "gallery caption and registration paths", "comic and SOS dependencies",
                                      "targeted catchphrase and pacing inspection"],
                         "pending": ["complete semantic pass of all lines and visual in-game reachability",
                                     "per-locale adaptations and runtime"], "excluded": ["audio and video playback"]},
            "cases": cases}


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("directory", type=Path)
parser.add_argument("--verify", action="store_true")
args = parser.parse_args()
target = args.directory / "special-scenes.json"
expected = json_bytes(bind(args.directory))
if args.verify:
    check(target.read_bytes() == expected, "Special-scene inventory mismatch")
else:
    with target.open("xb") as f:
        f.write(expected)
print(f"Verified {len(json.loads(expected)['cases'])} scene bindings")
