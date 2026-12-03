#!/usr/bin/env python3
"""Checkpointed source-to-target text review and independent correction audits."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata

import text_queue as q

ROOT = q.ROOT
WORK = ROOT / "localization/audit-work"
INPUTS = WORK / "inputs"
EXPORT = ROOT / "localization/game-text"
TOOL = Path(__file__).resolve()
BRIEF = ROOT / "localization/editorial-review-worker.md"
SCENE_ROLES = {"input-prompt", "speaker-label", "display-key"}
UI_REGRESSIONS = re.compile(r"\b(?:save|load|language|credits|accessibility|screenshot|game over|main menu)\b", re.I)
NAMED_SUBSTITUTION = re.compile(r"^\[[A-Za-z_]\w*\]$")
CAPACITY = 12
CHECK_NOTES = "Read as text; no game, image, or runtime checks."
SOURCE_FILES = ("display-text.jsonl", "preserve-exactly.jsonl", "special-scenes.json", "manifest.json")
VERIFY_TOOLS = (TOOL, ROOT / "tools/text_queue.py", ROOT / "tools/inventory_text.py", ROOT / "tools/bind_text_scenes.py", ROOT / "tools/rpyc_data.py")


def require(condition, message):
    q.require(condition, message)


def lane(locale):
    return WORK / locale


def pin():
    data = q.read_json(INPUTS / "pins.json")
    require((data["model"], data["effort"]) == (q.checked_model(), q.EFFORT), "Model binding changed")
    for name, digest in data["inputs"].items():
        require(q.sha(INPUTS / name) == digest, f"Input changed: {name}")
    for name, digest in data["tools"].items():
        require(q.sha(ROOT / name) == digest, f"Tool changed: {name}")
    return data


def source_db():
    return {r["id"]: r for r in q.jsonl(INPUTS / "display-text.jsonl")}


def target_db(path, source):
    rows = q.jsonl(path)
    require([r["id"] for r in rows] == list(source), f"Unexpected ID order or coverage in {path}")
    for r in rows:
        require(r.keys() == {"id", "text"}, f"Unexpected text schema in {path}")
        validate_text(source[r["id"]], r["text"])
    return {r["id"]: r["text"] for r in rows}


def validate_text(row, text):
    original = row["source"]
    require(isinstance(text, str) and (bool(text.strip()) if original else text == ""),
            f"{row['id']}: empty text/default mismatch")
    require(text.count("\n") == original.count("\n"), f"{row['id']}: line breaks changed")
    controls = q.CONTROL.findall(text)
    require(Counter(controls) == Counter(row["controls"]), f"{row['id']}: Ren’Py controls changed")
    require([s for s in controls if not NAMED_SUBSTITUTION.match(s)] ==
            [s for s in row["controls"] if not NAMED_SUBSTITUTION.match(s)],
            f"{row['id']}: markup or positional control order changed")
    for index, char in enumerate(text):
        if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cs", "Cf"}:
            continue
        if char == "\u200c" and 0 < index < len(text) - 1:
            left = text[:index].rstrip("\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d\u065e\u065f")
            # The Persian corpus uses tatweel alongside letters in interrupted speech.
            if left and all(c == "\u0640" or "ARABIC LETTER" in unicodedata.name(c, "")
                            for c in (left[-1], text[index + 1])):
                continue
        raise ValueError(f"{row['id']}: unexpected invisible format character")


def prepare():
    q.checked_model()
    require(not WORK.exists(), "An audit workspace already exists. Inspect its status rather than replacing it.")
    glossary = q.SITE / "data/games/stranded"
    require(q.sha(glossary / "glossary.json") == q.SOURCE, "Canonical glossary changed")
    require(q.sha(glossary / "glossary-translations.json") == q.TRANSLATIONS, "Approved glossaries changed")
    canon = q.read_json(glossary / "glossary.json")
    translations = q.read_json(glossary / "glossary-translations.json")
    require(len(translations) == 24 and {p.stem for p in EXPORT.glob("*.jsonl")} == translations.keys(),
            "Expected 24 official target exports")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    subprocess.run([sys.executable, "-B", "tools/inventory_text.py", "source-inventory", "--verify"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-B", "tools/bind_text_scenes.py", "source-inventory", "--verify"], cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory(prefix=".audit-prepare-", dir=WORK.parent) as temp:
        stage = Path(temp)
        inputs = stage / "inputs"
        inputs.mkdir()
        for name in SOURCE_FILES:
            shutil.copyfile(ROOT / "source-inventory" / name, inputs / name)
        shutil.copyfile(ROOT / "localization/inputs/packets.json", inputs / "packets.json")
        shutil.copyfile(BRIEF, inputs / "worker.md")
        refs = inputs / "references"
        refs.mkdir()
        for path in [*q.REFERENCES, glossary / "glossary-sources.md", glossary / "glossary-localization-decisions.md"]:
            shutil.copyfile(path, refs / path.name)
        source = {r["id"]: r for r in q.jsonl(inputs / "display-text.jsonl")}
        require(len(source) == 7536 and len(q.jsonl(inputs / "preserve-exactly.jsonl")) == 7846, "Source inventory mismatch")
        packed = [k for packet in q.read_json(inputs / "packets.json") for k in packet["ids"]]
        require(packed == list(source), "Packets differ from the canonical source order")
        cases = q.read_json(inputs / "special-scenes.json")["cases"]
        regressions = {case["id"]: [k for k in case["occurrenceIds"] if k in source] for case in cases}
        regressions["ui-controls-and-address"] = [
            r["id"] for r in source.values()
            if r["role"] in SCENE_ROLES or (r["role"] == "interface" and UI_REGRESSIONS.search(r["source"]))
        ]
        q.write_json(inputs / "regressions.json", regressions)
        metadata = {}
        for loc, glossary_rows in translations.items():
            dest = stage / loc
            dest.mkdir()
            (dest / "runs").mkdir()
            (dest / "full").mkdir()
            require(list(glossary_rows) == [r["id"] for r in canon], f"{loc}: glossary ID mismatch")
            q.write_json(dest / "glossary.json", [
                {"id": r["id"], "source": r["term"], "sourceMeaning": r["meaning"], **glossary_rows[r["id"]]}
                for r in canon
            ])
            committed = subprocess.check_output(["git", "show", f"{head}:localization/game-text/{loc}.jsonl"], cwd=ROOT)
            require(committed == (EXPORT / f"{loc}.jsonl").read_bytes(), f"{loc}: baseline differs from Git")
            baseline = dest / "baseline.jsonl"
            baseline.write_bytes(committed)
            target_db(baseline, source)
            metadata[loc] = {"baseline": q.sha(baseline), "glossary": q.sha(dest / "glossary.json")}
        q.write_json(inputs / "pins.json", {
            "version": "0.5.2 macOS", "sourceLocale": "en", "baselineCommit": head,
            "model": q.MODEL, "effort": q.EFFORT, "canonicalGlossary": q.CANONICAL,
            "inputs": {str(p.relative_to(inputs)): q.sha(p) for p in inputs.rglob("*") if p.is_file()},
            "tools": {str(p.relative_to(ROOT)): q.sha(p) for p in VERIFY_TOOLS},
            "locales": metadata, "artworkScope": "Original embedded lettering preserved. " + CHECK_NOTES,
        })
        stage.rename(WORK)
    print(f"Prepared {len(metadata)} locales, {len(source)} source rows each", flush=True)


def phase_dir(locale, phase):
    require(phase == "full" or re.fullmatch(r"delta-\d{3}", phase), f"Invalid phase {phase}")
    return lane(locale) / phase


def state(locale, phase):
    data = pin()
    base = lane(locale)
    require(locale in data["locales"], f"Unexpected locale {locale}")
    expected = data["locales"][locale]
    require(q.sha(base / "baseline.jsonl") == expected["baseline"], f"{locale}: baseline changed")
    require(q.sha(base / "glossary.json") == expected["glossary"], f"{locale}: glossary changed")
    folder = phase_dir(locale, phase)
    if phase == "full":
        return q.read_json(INPUTS / "packets.json"), base / "baseline.jsonl", None
    meta = q.read_json(folder / "cycle.json")
    artifact = folder / "candidate.jsonl"
    require(q.sha(artifact) == meta["candidate"], "Candidate changed")
    previous = lane(locale) / meta["previousPath"]
    require(q.sha(previous) == meta["previous"], "Previous candidate changed")
    return meta["packets"], artifact, previous


def completions(locale, phase, packets):
    folder = phase_dir(locale, phase)
    paths = {p.stem: p for p in folder.glob("*.receipt.json")}
    ids = {p["id"] + ".receipt" for p in packets}
    require(set(paths) <= ids, f"{locale}/{phase}: unexpected receipts")
    return [p for p in packets if p["id"] + ".receipt" not in paths]


def accept(locale, phase, ident):
    packets, artifact, _ = state(locale, phase)
    chosen = next((p for p in packets if p["id"] == ident), None)
    require(chosen is not None, f"Unknown packet {ident}")
    output = phase_dir(locale, phase) / f"{ident}.receipt.json"
    require(not output.exists(), f"{ident} is already accepted")
    draft = q.read_json(lane(locale) / "draft.json")
    require(draft.keys() == {"packet", "checked", "review", "findings", "questions"}, "Unexpected receipt schema")
    require(draft["packet"] == ident and draft["checked"] == len(chosen["ids"]), "Review coverage mismatch")
    require(isinstance(draft["review"], str) and draft["review"].strip(), "Editorial evidence is required")
    require(isinstance(draft["questions"], list) and all(isinstance(s, str) and s.strip() for s in draft["questions"]),
            "Invalid unresolved questions")
    require(isinstance(draft["findings"], list), "Invalid findings list")
    current = {r["id"]: r["text"] for r in q.jsonl(artifact)}
    source = source_db()
    seen = set()
    for finding in draft["findings"]:
        require(finding.keys() == {"id", "reason", "replacement", "context", "bindings", "selectors", "invalidates"},
                "Finding fields must match the brief")
        key = finding["id"]
        require(key in chosen["ids"] and key not in seen, f"Unexpected or duplicate finding {key}")
        seen.add(key)
        require(isinstance(finding["reason"], str) and finding["reason"].strip(), f"{key}: objective reason required")
        require(finding["replacement"] != current[key], f"{key}: unchanged replacement")
        validate_text(source[key], finding["replacement"])
        for field in ("context", "bindings", "invalidates"):
            require(isinstance(finding[field], list) and set(finding[field]) <= source.keys(), f"{key}: bad {field} IDs")
        require(isinstance(finding["selectors"], list), f"{key}: bad selectors")
        for selector in finding["selectors"]:
            require(selector.keys() == {"field", "literal"} and selector["field"] in {"source", "before", "after"}
                    and isinstance(selector["literal"], str) and selector["literal"].strip(), f"{key}: invalid selector")
    receipt = {**draft, "reviewedIds": chosen["ids"], "artifact": q.sha(artifact), "pins": q.sha(INPUTS / "pins.json")}
    q.write_json(output, receipt)
    print(f"{locale}/{phase}/{ident}: {len(chosen['ids'])} IDs, {len(draft['findings'])} findings")


def all_receipts(locale, phase, packets, artifact):
    digest, pins = q.sha(artifact), q.sha(INPUTS / "pins.json")
    values = []
    for packet in packets:
        receipt = q.read_json(phase_dir(locale, phase) / f"{packet['id']}.receipt.json")
        require(receipt["artifact"] == digest and receipt["pins"] == pins and receipt["reviewedIds"] == packet["ids"],
                f"{locale}/{phase}/{packet['id']}: evidence mismatch")
        values.append(receipt)
    return values


def closure_for(source, before, after, findings, regressions):
    groups = defaultdict(set)
    order = list(source)
    positions = {key: i for i, key in enumerate(order)}
    fields = {"source": {k: s["source"] for k, s in source.items()}, "before": before, "after": after}
    groups["regressions"].update(k for keys in regressions.values() for k in keys)
    for f in findings:
        key = f["id"]
        groups["changed"].add(key)
        groups["context"].update(f["context"])
        i = positions[key]
        groups["context"].update(k for k in order[max(0,i-1):i+2] if k != key
                                 and source[k]["path"] == source[key]["path"]
                                 and abs(source[k]["line"]-source[key]["line"]) <= 12)
        groups["bindings"].update(f["bindings"])
        groups["invalidated"].update(f["invalidates"])
        for values in fields.values():
            original = values[key]
            if original:
                groups["repetitions"].update(k for k, s in values.items() if s == original)
        for rule in f["selectors"]:
            literal = rule["literal"].casefold()
            groups["selectors"].update(k for k, s in fields[rule["field"]].items() if literal in s.casefold())
    return {name: [k for k in order if k in groups[name]] for name in
            ("changed", "context", "bindings", "invalidated", "repetitions", "selectors", "regressions")}


def jsonl_write(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def seal(locale, phase, packets, artifact):
    receipts = all_receipts(locale, phase, packets, artifact)
    findings = [f for r in receipts for f in r["findings"]]
    questions = [s for r in receipts for s in r["questions"]]
    dest = lane(locale)
    if phase != "full" and not findings:
        q.write_json(dest / "complete.json", {
            "artifactPath": str(artifact.relative_to(dest)), "artifact": q.sha(artifact),
            "lastPhase": phase, "lastReviewed": sum(len(p["ids"]) for p in packets),
            "coverage": 7536, "questions": questions,
            "pins": q.sha(INPUTS / "pins.json"), "runtime": CHECK_NOTES,
        })
        return
    number = 1 if phase == "full" else int(phase.removeprefix("delta-")) + 1
    new = dest / f"delta-{number:03}"
    require(not new.exists(), f"Cycle already exists: {new.name}")
    source = source_db()
    before = target_db(artifact, source)
    after = {**before, **{f["id"]: f["replacement"] for f in findings}}
    parts = closure_for(source, before, after, findings, q.read_json(INPUTS / "regressions.json"))
    all_ids = set().union(*map(set, parts.values()))
    closure_ids = [key for key in source if key in all_ids]
    old_ids = set() if phase == "full" else set(q.read_json(phase_dir(locale, phase) / "cycle.json")["closureIds"])
    review = set(closure_ids) if phase == "full" else set(parts["changed"]) | (
        set(closure_ids) - old_ids) | set(parts["invalidated"])
    ids = [key for key in source if key in review]
    require(ids, "The independent review set is empty")
    review_packets = [{"id": f"{i//60+1:03}", "ids": ids[i:i+60]} for i in range(0, len(ids), 60)]
    with tempfile.TemporaryDirectory(prefix=".audit-cycle-", dir=dest) as temp:
        stage = Path(temp)
        target = stage / "candidate.jsonl"
        jsonl_write(target, ({"id": key, "text": text} for key,text in after.items()))
        require(target_db(target, source) == after, "Candidate verification failed")
        rows = stage / "review-rows.jsonl"
        jsonl_write(rows, ({"id": k, "source": source[k]["source"], "previous": before[k], "text": after[k]} for k in closure_ids))
        q.write_json(stage / "cycle.json", {
            "locale": locale, "number": number, "previousPath": str(artifact.relative_to(dest)),
            "previous": q.sha(artifact), "candidate": q.sha(target), "pins": q.sha(INPUTS / "pins.json"),
            "glossary": q.sha(dest / "glossary.json"), "components": parts, "closureIds": closure_ids,
            "removedIds": [k for k in source if k in old_ids and k not in closure_ids],
            "reviewIds": ids, "packets": review_packets, "reviewRowsSha256": q.sha(rows),
            "findings": findings, "questions": questions, "newline": "LF",
        })
        stage.rename(new)
    print(f"{locale}: sealed {new.name}, {len(findings)} corrections, {len(ids)} independent review IDs", flush=True)


def show(locale, phase, ident, start, stop):
    packets, artifact, previous = state(locale, phase)
    row_ids = next((p["ids"] for p in packets if p["id"] == ident), None)
    require(row_ids is not None, f"Unknown packet {ident}")
    source = source_db()
    current = {r["id"]: r["text"] for r in q.jsonl(artifact)}
    old = {r["id"]: r["text"] for r in q.jsonl(previous)} if previous else current
    stop = len(row_ids) if stop is None else stop
    require(0 <= start < stop <= len(row_ids), "Invalid packet slice")
    print(json.dumps({"locale": locale, "phase": phase, "packet": ident, "rows": len(row_ids),
                      "slice": [start,stop], "artifact": q.sha(artifact), "pins": q.sha(INPUTS / "pins.json")}))
    for i,key in enumerate(row_ids[start:stop], start):
        row = source[key]
        info = {"n": i+1, "id": key, "at": f"{row['path']}:{row['line']}", "role": row["role"],
                "context": row["context"], "en": row["source"], "text": current[key]}
        if old[key] != current[key]:
            info["previous"] = old[key]
        print(json.dumps(info, ensure_ascii=False, separators=(",", ":")))


def current_phase(locale):
    cycles = sorted(p.name for p in lane(locale).glob("delta-*") if p.is_dir())
    return cycles[-1] if cycles else "full"


def runs(locale):
    return [q.read_json(p) for p in sorted((lane(locale) / "runs").glob("*.launch.json"))]


def live(receipt):
    return q.process_identity(receipt["pid"]) == receipt["processIdentity"]


def launch(locale, phase, missing):
    model = q.checked_model()
    require(not any(live(r) for r in runs(locale)), f"{locale}: a CLI process is still active")
    dest = lane(locale)
    ins = dest / "AGENTS.md"
    scope = (
        "This is a text-only independent editorial assignment. Follow the attached task brief, use only "
        "the approved model, write only in this locale's directory, preserve all artwork and source files, "
        "and never launch or test a game or engine. Use static text review only.\n"
    )
    if not ins.exists():
        ins.write_text(scope, encoding="utf-8")
    require(ins.read_text(encoding="utf-8") == scope, "Lane instructions changed")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    folder = dest / "runs"
    brief, log = folder / f"{stamp}.md", folder / f"{stamp}.jsonl"
    prompt = (INPUTS / "worker.md").read_text(encoding="utf-8").format(
        locale=locale, phase=phase, model=model, lane=dest, inputs=INPUTS, game=ROOT, tool=TOOL
    )
    brief.write_text(prompt, encoding="utf-8")
    cli = shutil.which("codex")
    require(cli is not None, "Codex CLI is missing")
    command = [cli, "-a", "never", "exec", "--ignore-user-config", "--skip-git-repo-check",
               "-s", "workspace-write", "-C", str(dest), "-m", model, "-c",
               f'model_reasoning_effort="{q.EFFORT}"', "--json", "-"]
    env = {k: v for k,v in os.environ.items()
           if k not in {"CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX_NETWORK_DISABLED"}}
    with brief.open("rb") as stdin, log.open("xb") as stdout:
        proc = subprocess.Popen(command, stdin=stdin, stdout=stdout, stderr=subprocess.STDOUT,
                                cwd=dest, env=env, start_new_session=True)
    identity = q.process_identity(proc.pid)
    require(identity is not None, f"CLI exited before receipt. Reconcile {log}")
    q.write_json(folder / f"{stamp}.launch.json", {
        "locale": locale, "phase": phase, "pid": proc.pid, "processIdentity": identity,
        "model": model, "effort": q.EFFORT, "log": str(log), "brief": str(brief),
        "pendingAtLaunch": len(missing), "pins": q.sha(INPUTS / "pins.json"),
    })
    print(f"{locale}: started {phase}, PID {proc.pid}, {len(missing)} packets pending", flush=True)


def metrics():
    data = pin()
    result = {}
    for locale in data["locales"]:
        dest = lane(locale)
        history = runs(locale)
        last = history[-1] if history else None
        phase = current_phase(locale)
        packets = q.read_json(INPUTS / "packets.json") if phase == "full" else q.read_json(dest / phase / "cycle.json")["packets"]
        missing = completions(locale, phase, packets)
        total = sum(len(p["ids"]) for p in packets)
        remaining = sum(len(p["ids"]) for p in missing)
        active = last is not None and live(last)
        blocked = (dest / "blocked.json").is_file()
        if (dest / "complete.json").is_file():
            label = "complete"
        elif blocked:
            label = "blocked"
        elif active:
            label = "running"
        else:
            label = "queued"
        result[locale] = {"phase": phase, "status": label, "done": total-remaining, "total": total,
                          "pending": len(missing), "active": active, "last": last,
                          "packets": packets, "missing": missing}
    return result


def save_status(states):
    data = {}
    for loc,s in states.items():
        data[loc] = {k: s[k] for k in ("phase","status","done","total","pending","active")}
    q.write_json(WORK / "status.json", data)


def watch():
    with (WORK / ".watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = {}
        while True:
            states = metrics()
            active = sum(s["active"] for s in states.values())
            save_status(states)
            for loc,s in states.items():
                summary = (s["phase"],s["status"],s["done"],s["total"])
                if previous.get(loc) != summary:
                    stamp = datetime.now().isoformat(timespec="seconds")
                    print(f"{stamp} {loc}: {summary[0]} {summary[1]} {summary[2]}/{summary[3]}", flush=True)
                    previous[loc] = summary
            if all(s["status"] in {"complete","blocked"} for s in states.values()):
                return int(any(s["status"]=="blocked" for s in states.values()))
            order = sorted(states, key=lambda loc: states[loc]["phase"] == "full")
            for loc in order:
                s = states[loc]
                if s["status"] != "queued":
                    continue
                try:
                    phase = s["phase"]
                    last = s["last"]
                    if not s["missing"]:
                        packets, artifact, _ = state(loc, phase)
                        seal(loc, phase, packets, artifact)
                    elif active < CAPACITY:
                        if last and last["phase"] == phase:
                            events = q.last_event(Path(last["log"]))
                            require(s["pending"] < last["pendingAtLaunch"],
                                    f"No newer accepted packet after exit. Reconcile {last['log']}")
                            detail = events.get("error",{}).get("message","").casefold()
                            require("turn.completed" in events or "capacity" in detail or "reconnect" in detail,
                                    f"Unresolved CLI exit. Reconcile {last['log']}")
                        launch(loc, phase, s["missing"])
                        active += 1
                except (OSError, ValueError, KeyError) as e:
                    q.write_json(lane(loc) / "blocked.json", {"phase": s["phase"],"problem": str(e)})
                    print(f"{loc}: blocked: {e}", flush=True)
            time.sleep(20)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "watch", "status"):
        sub.add_parser(name)
    for name in ("pending", "show", "accept"):
        cmd = sub.add_parser(name)
        cmd.add_argument("locale")
        cmd.add_argument("phase")
        if name != "pending":
            cmd.add_argument("packet")
        if name == "show":
            cmd.add_argument("--start",type=int,default=0)
            cmd.add_argument("--stop",type=int)
    a = parser.parse_args()
    q.checked_model()
    if a.command == "prepare":
        prepare()
    elif a.command == "watch":
        raise SystemExit(watch())
    elif a.command == "status":
        for locale,s in metrics().items():
            print(f"{locale} | {s['phase']} | {s['status']} | {s['done']}/{s['total']}")
    elif a.command == "show":
        show(a.locale,a.phase,a.packet,a.start,a.stop)
    elif a.command == "accept":
        accept(a.locale,a.phase,a.packet)
    else:
        packets,_,_ = state(a.locale,a.phase)
        ids = completions(a.locale,a.phase,packets)
        print(f"{a.locale}/{a.phase}: {len(ids)} of {len(packets)} packets pending")
        print(" ".join(p["id"] for p in ids))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
