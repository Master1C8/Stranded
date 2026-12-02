#!/usr/bin/env python3
"""Monitor the six text-only lanes and continue clean, checkpointed runs."""
from datetime import datetime
import fcntl
from pathlib import Path
import time

from export_game_text import export
from text_queue_preserve_empty import queue


def completed_checkpoint(lane, launch):
    started = Path(launch["brief"]).stat().st_mtime_ns
    checkpoints = [lane / "decisions.json", *(lane / "packets").glob("*.json")]
    return any(path.exists() and path.stat().st_mtime_ns >= started for path in checkpoints)


def inspect(locale):
    lane = queue.lane_path(locale)
    receipts = sorted((lane / "runs").glob("*.launch.json"))
    done, missing = queue.progress(locale)
    accepted = (lane / "decisions.json").is_file()
    if not receipts:
        return "blocked", done, "no launch receipt"
    launch = queue.read_json(receipts[-1])
    if queue.process_identity(launch["pid"]) == launch["processIdentity"]:
        return "running", done, "decisions accepted" if accepted else "preparing decisions"
    events = queue.last_event(Path(launch["log"]))
    if "turn.completed" not in events or "turn.failed" in events:
        error = events.get("error", events.get("turn.failed", {}))
        return "blocked", done, error.get("message") or "CLI exit without a completed turn"
    if not accepted:
        return "blocked", done, "no accepted scene decisions"
    done, missing = queue.progress(locale, checked=True)
    if not missing:
        return "complete", done, "exact static coverage"
    if not completed_checkpoint(lane, launch):
        return "blocked", done, "last run saved no new accepted checkpoint"
    if (lane / "AGENTS.md").read_bytes() != (queue.QUEUE / "GAME_TEXT_SCOPE.md").read_bytes():
        return "blocked", done, "lane does not contain the current game-text scope"
    queue.start(locale, "translate")
    return "running", done, "continuing from accepted checkpoint"


def watch():
    queue.pinned()
    previous = {}
    while True:
        for locale in queue.LOCALES:
            try:
                current = inspect(locale)
            except (OSError, ValueError, KeyError) as error:
                current = "blocked", 0, str(error)
            if current != previous.get(locale):
                state, done, detail = current
                if state == "complete":
                    try:
                        export(locale)
                    except (OSError, ValueError, KeyError) as error:
                        state, detail = "blocked", f"text export failed: {error}"
                        current = state, done, detail
                print(f"{datetime.now().isoformat(timespec='seconds')} {locale}: {state}, "
                      f"{done}/7536, {detail}", flush=True)
                previous[locale] = current
        if all(state != "running" for state, _, _ in previous.values()):
            return 1 if any(state == "blocked" for state, _, _ in previous.values()) else 0
        time.sleep(20)


if __name__ == "__main__":
    with (queue.QUEUE / ".watch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another queue monitor is already running")
        raise SystemExit(watch())
