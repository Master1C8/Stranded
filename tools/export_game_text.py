#!/usr/bin/env python3
"""Export the validated script and UI text for a finished Stranded locale."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from text_queue_preserve_empty import queue


def export(locale):
    queue.pinned()
    done, missing = queue.progress(locale, checked=True)
    queue.require(not missing, f"{locale}: {len(missing)} packets pending ({done} text units accepted)")
    ordered = queue.read_json(queue.INPUTS / "packets.json")
    lane = queue.lane_path(locale)
    dest = queue.ROOT / "localization" / "game-text"
    dest.mkdir(exist_ok=True)
    result = dest / (locale + ".jsonl")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=dest, delete=False) as handle:
        temp = Path(handle.name)
        for item in ordered:
            packet = queue.read_json(lane / "packets" / (item["id"] + ".json"))
            targets = {row["id"]: row["text"] for row in packet["targets"]}
            for key in item["ids"]:
                row = {"id": key, "text": targets[key]}
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(temp, result)
    print(f"{locale}: exported {done} script and UI text units to {result}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("locale", choices=queue.LOCALES)
    args = parser.parse_args()
    try:
        export(args.locale)
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
