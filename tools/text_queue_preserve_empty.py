#!/usr/bin/env python3
"""Apply text-only scope and preserve exact empty defaults for the pinned queue."""
import os
from pathlib import Path
import sys
import tempfile

import text_queue as queue

validate_nonempty_records = queue.validate_records
launch_pinned = queue.start


def validate_records(items, expected, db):
    defaults = {key for key in expected if db[key]["source"] == ""}
    if not defaults:
        return validate_nonempty_records(items, expected, db)

    queue.require(isinstance(items, list), "Targets must be a list")
    regular = []
    preserved = {}
    for item in items:
        key = item["id"]
        if key not in defaults:
            regular.append(item)
            continue
        queue.require(key not in preserved, f"{key}: duplicate empty source default")
        queue.require(item.keys() == {"id", "text", "unchangedReason"} and item["text"] == ""
                      and not db[key]["controls"] and isinstance(item["unchangedReason"], str)
                      and item["unchangedReason"].strip(), f"{key}: preserve the empty source default exactly")
        preserved[key] = item

    queue.require(preserved.keys() == defaults, "Missing empty source default")
    checked = validate_nonempty_records(regular, [key for key in expected if key not in defaults], db)
    by_id = {**preserved, **{item["id"]: item for item in checked}}
    return [by_id[key] for key in expected]


def start(locale, phase):
    scope = (queue.QUEUE / "GAME_TEXT_SCOPE.md").read_bytes()
    lane = queue.lane_path(locale)
    lane.mkdir(parents=True, exist_ok=True)
    instructions = lane / "AGENTS.md"
    if not instructions.exists():
        with tempfile.TemporaryDirectory(dir=lane) as temp:
            staged = Path(temp) / "AGENTS.md"
            staged.write_bytes(scope)
            try:
                os.link(staged, instructions)
            except FileExistsError:
                pass
    queue.require(instructions.read_bytes() == scope, f"{locale}: existing lane instructions differ from current scope")
    launch_pinned(locale, phase)


# The original module and its input pins stay byte-exact for live sessions.
queue.validate_records = validate_records
queue.start = start


if __name__ == "__main__":
    try:
        queue.main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
