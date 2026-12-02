#!/usr/bin/env python3
"""Run the final six Stranded text localizations from the approved glossaries."""
from pathlib import Path
import shutil
import sys

import text_queue_next as batch

queue = batch.queue
queue.QUEUE = batch.WORKSPACE / "batches" / "03"
queue.INPUTS = queue.QUEUE / "inputs"
queue.LANES = queue.QUEUE / "locales"
queue.LOCALES = {
    "hi": "Hindi", "fil": "Filipino", "el": "Greek",
    "sr": "Serbian (Cyrillic)", "sw": "Swahili", "he": "Hebrew",
}
batch.TOOLS = (*batch.TOOLS, Path(__file__).name)


def prepare():
    queue.checked_model()
    queue.require(not queue.INPUTS.exists(), "The final batch is already prepared")
    queue.QUEUE.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(batch.WORKSPACE / "image-text-source.json", queue.QUEUE / "image-text-source.json")
    for name in ("worker.md", "GAME_TEXT_SCOPE.md"):
        source = (batch.WORKSPACE / name).read_text(encoding="utf-8")
        brief = source.replace("tools/text_queue_preserve_empty.py", "tools/text_queue_final.py")
        if name == "worker.md":
            brief += (
                "\nThis is batch 03. Use the batch-specific CLI shown above. Use standard Devanagari for Hindi "
                "and Cyrillic spelling for Serbian. Write Hebrew in logical Unicode order and preserve inline "
                "placeholders as written. Do not add invisible directional or layout characters. Use the "
                "registered source lettering verbatim in imageText and preserve the original artwork. Read "
                "each packet once for drafting and reopen specific source context when needed. Retain complete "
                "per-packet review and checkpoint accepted work before moving forward.\n"
            )
        (queue.QUEUE / name).write_text(brief, encoding="utf-8")
    batch.prepare_queue()
    pins_path = queue.INPUTS / "pins.json"
    pins = queue.read_json(pins_path)
    pins["runtimeTools"] = {name: queue.sha(queue.ROOT / "tools" / name) for name in batch.TOOLS}
    pins["scope"] = queue.sha(queue.QUEUE / "GAME_TEXT_SCOPE.md")
    queue.write_json(pins_path, pins)


queue.prepare = prepare


if __name__ == "__main__":
    try:
        queue.checked_model()
        if sys.argv[1:] == ["watch"]:
            raise SystemExit(batch.run_monitor())
        queue.main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
