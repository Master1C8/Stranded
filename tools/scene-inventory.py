"""Record source-bound findings discovered during the static asset pass."""
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
text = root / "text"
cases = [
    {
        "id": "ch1-player-name",
        "category": "player text input and reserved names",
        "selectors": [("chapter1.rpy", "label nameselect:", 81)],
        "invariant": "Keep the input length, spelling tests, label, default-name behavior, save keys and return to the prompt when a reserved name matches.",
        "adaptation": "Translate the prompt and feedback while preserving matchup logic. Any locale-specific name aliases need a planned input mapping.",
        "checks": ["Blank input takes the configured fallback.", "Reserved names return to the prompt, including the listed Russian aliases.", "An ordinary name persists and interpolates unchanged."],
    },
    {
        "id": "timed-choices",
        "category": "time-sensitive choices",
        "selectors": [("chapter1.rpy", '$ timer_jump = "cant_decide"', 30),
                      ("chapter3.rpy", '$ timer_jump = "terrycutchance"', 22),
                      ("chapter4.rpy", '$ timer_jump = "chapter4_beru_qte_fail"', 27),
                      ("system.rpy", "screen countdown():", 25)],
        "invariant": "Keep timer destinations, menu branches and timeout behavior while keeping translated options short enough to read under the time limit.",
        "adaptation": "Review choice labels, hints and branch consequences together.",
        "checks": ["Wait for each timeout and verify its destination.", "Select each accessible option before expiry and verify its branch."],
    },
    {
        "id": "ch2-sos-visual",
        "category": "diegetic writing",
        "selectors": [("chapter2.rpy", "#SOSSIGNAL", 13), ("Background.rpy", 'image sos =', 1),
                      ("gallery.rpy", 'g.button("SOS Signal")', 3)],
        "texture": "images/CGI/02/SOS Signal.webp",
        "invariant": "The narration and drawn distress signal must refer to the same internationally recognizable signal.",
        "adaptation": "Preserve the SOS artwork and localize its surrounding narration and gallery label.",
        "checks": ["Verify the same SOS raster appears in the scene and gallery.", "Verify localized narration still describes the visible signal."],
    },
]
for case in cases:
    bindings = []
    for name, marker, count in case.pop("selectors"):
        data = (text / name).read_bytes()
        lines = data.decode("utf-8-sig").splitlines()
        start, = [i for i, line in enumerate(lines) if line.strip().startswith(marker)]
        bindings.append({"path": f"text/{name}", "fileSHA256": hashlib.sha256(data).hexdigest(),
                         "startLine": start + 1, "endLine": start + count})
    asset = case.pop("texture", None)
    if asset:
        data = (root / "textures" / asset).read_bytes()
        bindings.append({"path": f"textures/{asset}", "fileSHA256": hashlib.sha256(data).hexdigest()})
    case["bindings"] = bindings
    case["status"] = {"source": "observed-statically", "runtime": "unrun", "localeDecisions": "pending"}
registry = {"schemaVersion": 1, "build": "Stranded 0.5.2 macOS",
            "sourceManifestSHA256": hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest(),
            "coverage": "Static findings from player name input, timer dispatch, and SOS art. A complete semantic pass and per-field localization classification are pending.",
            "cases": cases}
(root / "special-scenes.json").write_text(json.dumps(registry, indent=2) + "\n")
