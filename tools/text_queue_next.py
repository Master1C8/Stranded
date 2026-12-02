#!/usr/bin/env python3
"""Run the next twelve Stranded text localizations on their own pinned snapshot."""
import fcntl
from pathlib import Path
import re
import shutil
import sys

from text_queue_preserve_empty import queue
from watch_text_queue import watch

WORKSPACE = queue.ROOT / "localization"
queue.QUEUE = WORKSPACE / "batches" / "02"
queue.INPUTS = queue.QUEUE / "inputs"
queue.LANES = queue.QUEUE / "locales"
queue.LOCALES = {
    "pl": "Polish", "it": "Italian", "th": "Thai", "vi": "Vietnamese",
    "id": "Indonesian", "uk": "Ukrainian", "ar": "Arabic", "cs": "Czech",
    "hu": "Hungarian", "nl": "Dutch", "fa": "Persian", "ro": "Romanian",
}
TOOLS = ("text_queue_next.py", "text_queue_preserve_empty.py", "watch_text_queue.py", "export_game_text.py")
QUEUE_COMMAND = "tools/text_queue_next.py"
IMAGE_REASON = "Original artwork, outside localization scope."
ZWNJ = "\u200c"
ARABIC_WORD_BOUNDARY = re.compile(r"[\u0620-\u064a\u066e-\u06d3][\u064b-\u065f]*\u200c(?=[\u0620-\u064a\u066e-\u06d3])")
prepare_queue = queue.prepare
pinned_queue = queue.pinned
validate_queue = queue.validate_records
decisions_queue = queue.decisions


def prepare():
    queue.checked_model()
    queue.require(not queue.INPUTS.exists(), "The second batch is already prepared")
    queue.QUEUE.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORKSPACE / "image-text-source.json", queue.QUEUE / "image-text-source.json")
    for name in ("worker.md", "GAME_TEXT_SCOPE.md"):
        original = (WORKSPACE / name).read_text(encoding="utf-8")
        brief = original.replace("tools/text_queue_preserve_empty.py", QUEUE_COMMAND)
        if name == "worker.md":
            brief += (
                "\nThis is batch 02. All tools above use the batch-specific entry point. Read extracted files "
                "as source text only. Keep the Arabic and Persian text in logical Unicode order without "
                "bidirectional formatting controls. Persian orthographic ZWNJ between Arabic-script letters "
                "is supported. Write Thai, Arabic and Persian words in their natural script without "
                "adding invisible layout characters. Preserve Ren’Py tokens and all original artwork.\n"
            )
        (queue.QUEUE / name).write_text(brief, encoding="utf-8")
    prepare_queue()
    pins_path = queue.INPUTS / "pins.json"
    pins = queue.read_json(pins_path)
    pins["runtimeTools"] = {name: queue.sha(queue.ROOT / "tools" / name) for name in TOOLS}
    pins["scope"] = queue.sha(queue.QUEUE / "GAME_TEXT_SCOPE.md")
    queue.write_json(pins_path, pins)


def pinned():
    pins = pinned_queue()
    queue.require(pins["runtimeTools"].keys() == set(TOOLS), "Batch tool pins are incomplete")
    for name, expected in pins["runtimeTools"].items():
        queue.require(queue.sha(queue.ROOT / "tools" / name) == expected, f"Batch tool changed: {name}")
    queue.require(queue.sha(queue.QUEUE / "GAME_TEXT_SCOPE.md") == pins["scope"], "Batch scope changed")
    return pins


def validate_records(items, expected, db):
    projections = []
    originals = {}
    for row in items:
        key, target = row["id"], row["text"]
        originals[key] = row
        if isinstance(target, str) and ZWNJ in target:
            queue.require(len(ARABIC_WORD_BOUNDARY.findall(target)) == target.count(ZWNJ),
                          f"{key}: ZWNJ requires Arabic-script letters on both sides")
            cleaned = target.replace(ZWNJ, "")
            queue.require(queue.CONTROL.findall(cleaned) == queue.CONTROL.findall(target)
                          and all(ZWNJ not in token for token in queue.CONTROL.findall(target)),
                          f"{key}: ZWNJ changed a control token")
            row = {**row, "text": cleaned}
        projections.append(row)
    return [originals[row["id"]] for row in validate_queue(projections, expected, db)]


def decisions(locale, publish=False):
    draft = "decisions-draft.json" if publish else "decisions.json"
    receipt = queue.read_json(queue.lane_path(locale) / draft)
    original = queue.read_json(queue.INPUTS / "image-text-source.json")
    unchanged = {key: {"text": group["source"], "reason": IMAGE_REASON} for key, group in original.items()}
    queue.require(receipt["imageText"] == unchanged, "Embedded image lettering must retain the exact source values")
    return decisions_queue(locale, publish)


def run_monitor():
    with (queue.QUEUE / ".watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return watch()


queue.prepare = prepare
queue.pinned = pinned
queue.validate_records = validate_records
queue.decisions = decisions


if __name__ == "__main__":
    try:
        queue.checked_model()
        if sys.argv[1:] == ["watch"]:
            raise SystemExit(run_monitor())
        queue.main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
