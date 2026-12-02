#!/usr/bin/env python3
"""Run and validate Stranded 0.5.2 text-only Codex CLI lanes."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

from inventory_text import CONTROL

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT.parent / "SiteForMods"
QUEUE = ROOT / "localization"
INPUTS = QUEUE / "inputs"
LANES = QUEUE / "locales"
LOCALES = {"es": "European Spanish", "ja": "Japanese", "de": "German",
           "ko": "Korean", "fr": "French", "tr": "Turkish"}
MODEL = "gpt-6.2-sol"
EFFORT = "medium"
CANONICAL = "eb9da2524313a4f648657b6b4ac7a745e76101ff7bc784cca09b7ba7cbf6da3c"
SOURCE = "6fd588d487421d2dc9dcbafaed6048edba3434e668fd957e571b240e973cb94b"
TRANSLATIONS = "ff08c307f9e56113e9fe1699ccb2c7b1592505a20516cdfd47c846b2744e634b"
REFERENCES = [Path.home() / ".codex/instructions" / n for n in (
    "sitefor-mods.md", "game-localization-prompt.md", "game-localization-audit-workflow.md"
)] + [SITE / "tools/codex-skills/shared" / n for n in (
    "CHECKPOINT.md", "EXECUTION.md", "ROUTING.md", "SPECIAL-SCENES.md"
)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def jsonl(path):
    return [json.loads(line, object_pairs_hook=unique_object)
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path, value):
    data = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
        name = handle.name
    os.replace(name, path)


def checked_model():
    requested = os.environ.get("STRANDED_CODEX_MODEL", MODEL)
    require(requested == MODEL and "astra" not in requested.casefold(),
            f"Unsupported localization model: {requested}. Expected {MODEL}.")
    return requested


def prepare():
    checked_model()
    require(not INPUTS.exists(), "Inputs already exist; verify them instead of replacing a live snapshot")
    game = SITE / "data/games/stranded"
    require(sha(game / "glossary.json") == SOURCE, "Canonical glossary has changed")
    require(sha(game / "glossary-translations.json") == TRANSLATIONS, "Approved locale glossary pack has changed")
    official = read_json(SITE / "data/game-drafts/stranded.json")["officialLocales"]
    require(not set(LOCALES) & set(official), "The queue contains an official game locale")
    subprocess.run([sys.executable, "-B", "tools/inventory_text.py", "source-inventory", "--verify"],
                   cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-B", "tools/bind_text_scenes.py", "source-inventory", "--verify"],
                   cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory(prefix="prepare-", dir=QUEUE) as temporary:
        stage = Path(temporary) / "inputs"
        stage.mkdir()
        for name in ("display-text.jsonl", "preserve-exactly.jsonl", "manifest.json", "special-scenes.json"):
            shutil.copyfile(ROOT / "source-inventory" / name, stage / name)
        shutil.copyfile(game / "glossary-sources.md", stage / "glossary-sources.md")
        shutil.copyfile(game / "glossary-localization-decisions.md", stage / "glossary-localization-decisions.md")
        shutil.copyfile(QUEUE / "image-text-source.json", stage / "image-text-source.json")
        shutil.copyfile(QUEUE / "worker.md", stage / "worker.md")
        guide = stage / "references"
        guide.mkdir()
        for path in REFERENCES:
            shutil.copyfile(path, guide / path.name)
        source = read_json(game / "glossary.json")
        translations = read_json(game / "glossary-translations.json")
        for locale in LOCALES:
            target = translations[locale]
            require(list(target) == [row["id"] for row in source], f"Invalid {locale} glossary IDs")
            write_json(stage / f"glossary-{locale}.json", [
                {"id": r["id"], "source": r["term"], **target[r["id"]]} for r in source
            ])
        rows = jsonl(stage / "display-text.jsonl")
        packets = []
        ids, weight, path = [], 0, None
        for row in rows:
            size = len(row["source"].split())
            if ids and (path != row["path"] or weight + size > 680 or len(ids) >= 90):
                packets.append({"id": f"{len(packets) + 1:03}", "path": path, "ids": ids})
                ids, weight = [], 0
            path = row["path"]
            ids.append(row["id"])
            weight += size
        if ids:
            packets.append({"id": f"{len(packets) + 1:03}", "path": path, "ids": ids})
        write_json(stage / "packets.json", packets)
        files = {str(path.relative_to(stage)): sha(path) for path in stage.rglob("*") if path.is_file()}
        write_json(stage / "pins.json", {"version": "0.5.2 macOS", "sourceGlossary": CANONICAL,
                   "model": MODEL, "reasoning": EFFORT, "files": files,
                   "validator": sha(ROOT / "tools/text_queue.py"),
                   "inventoryRecipe": sha(ROOT / "tools/inventory_text.py")})
        stage.rename(INPUTS)
    print(f"Prepared {len(rows)} display rows in {len(packets)} packets for {len(LOCALES)} lanes")


def pinned():
    data = read_json(INPUTS / "pins.json")
    require(data["model"] == checked_model() and data["reasoning"] == EFFORT, "Worker selection changed")
    for name, value in data["files"].items():
        require(sha(INPUTS / name) == value, f"Input changed: {name}")
    require(sha(ROOT / "tools/text_queue.py") == data["validator"], "Validator changed since lane preparation")
    require(sha(ROOT / "tools/inventory_text.py") == data["inventoryRecipe"], "Inventory recipe changed")
    return data


def rows_by_id():
    rows = jsonl(INPUTS / "display-text.jsonl")
    result = {row["id"]: row for row in rows}
    require(len(result) == len(rows), "Duplicate source IDs")
    return result


def cases():
    db = rows_by_id()
    registry = read_json(INPUTS / "special-scenes.json")["cases"]
    return {item["id"]: [key for key in item["occurrenceIds"] if key in db] for item in registry}


def validate_records(items, expected, db):
    require(isinstance(items, list), "Targets must be a list")
    actual = [entry["id"] for entry in items]
    require(len(actual) == len(set(actual)), "Duplicate target IDs")
    require(set(actual) == set(expected), f"ID mismatch. Missing {sorted(set(expected)-set(actual))[:8]}; "
            f"extra {sorted(set(actual)-set(expected))[:8]}")
    for entry in items:
        key, target = entry["id"], entry["text"]
        row = db[key]
        require(set(entry) <= {"id", "text", "unchangedReason"}, f"{key}: unexpected target fields")
        require(isinstance(target, str) and bool(target.strip()), f"{key}: empty or invalid target")
        require(all(c in "\n\t" or unicodedata.category(c) not in {"Cc", "Cs", "Cf"}
                    for c in target), f"{key}: unexpected invisible control")
        source = row["source"]
        require(target.count("\n") == source.count("\n"), f"{key}: line break count differs")
        require(Counter(CONTROL.findall(target)) == Counter(row.get("controls", [])),
                f"{key}: controls differ from source")
        require(target != source or str(entry.get("unchangedReason", "")).strip(),
                f"{key}: identical wording needs a reason")
    ordering = {key: i for i, key in enumerate(expected)}
    return sorted(items, key=lambda entry: ordering[entry["id"]])


def lane_path(locale):
    return LANES / locale


def decisions(locale, publish=False):
    lane = lane_path(locale)
    path = lane / ("decisions-draft.json" if publish else "decisions.json")
    data = read_json(path)
    require(data.keys() == {"locale", "cases", "imageText", "review"} and data["locale"] == locale,
            "Decision fields or locale mismatch")
    db = rows_by_id()
    required = cases()
    require(set(data["cases"]) == set(required), "Special scene IDs do not match the pinned registry")
    seen = {}
    for key, ids in required.items():
        case = data["cases"][key]
        require(set(case) == {"invariant", "adaptation", "checks", "targets"}, f"{key}: decision fields")
        require(all(isinstance(case[field], str) and case[field].strip() for field in ("invariant", "adaptation"))
                and isinstance(case["checks"], list) and case["checks"]
                and all(isinstance(check, str) and check.strip() for check in case["checks"]),
                f"{key}: incomplete decision")
        case["targets"] = validate_records(case["targets"], ids, db)
        for entry in case["targets"]:
            text = entry["text"]
            require(seen.setdefault(entry["id"], text) == text, f"Conflicting scene translation for {entry['id']}")
    inventory = read_json(INPUTS / "image-text-source.json")
    require(set(data["imageText"]) == set(inventory), "Image text groups differ")
    for key, value in data["imageText"].items():
        require(set(value) == {"text", "reason"} and all(isinstance(x, str) and x.strip()
                for x in value.values()), f"{key}: incomplete image text plan")
    require(isinstance(data["review"], str) and data["review"].strip(), "Review evidence is missing")
    if publish:
        require(not (lane / "decisions.json").exists(), "Decisions are already accepted")
        write_json(lane / "decisions.json", data)
    return seen


def packet(id):
    data = next((item for item in read_json(INPUTS / "packets.json") if item["id"] == id), None)
    require(data is not None, f"Unknown packet {id}")
    return data


def accept(locale, packet_id):
    pinned()
    chosen = decisions(locale)
    lane = lane_path(locale)
    data = packet(packet_id)
    authored = read_json(lane / "draft.json")
    require(authored.keys() == {"packet", "review", "targets"} and authored["packet"] == packet_id
            and isinstance(authored["review"], str) and authored["review"].strip(), "Invalid packet receipt")
    rows = validate_records(authored["targets"], data["ids"], rows_by_id())
    for row in rows:
        require(chosen.get(row["id"], row["text"]) == row["text"], f"Decision drift: {row['id']}")
    out = lane / "packets" / (packet_id + ".json")
    require(not out.exists(), f"Packet {packet_id} already exists")
    receipt = {"packet": packet_id, "targets": rows, "review": authored["review"],
               "pins": sha(INPUTS / "pins.json"), "decisions": sha(lane / "decisions.json")}
    write_json(out, receipt)
    require(read_json(out) == receipt, f"Packet {packet_id} failed read-back")
    print(f"{locale} accepted {packet_id}: {len(rows)} rows")


def process_identity(pid):
    result = subprocess.run(["ps", "-p", str(pid), "-o", "lstart=", "-o", "state="],
                            text=True, capture_output=True)
    if result.returncode:
        return None
    line = result.stdout.strip().split()
    return " ".join(line[:-1]) if line and not line[-1].startswith("Z") else None


def last_event(path):
    result = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as events:
            for line in events:
                if not line.lstrip().startswith("{"):
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("type") in {"thread.started", "turn.completed", "turn.failed", "error"}:
                    result[event["type"]] = event
    return result


def progress(locale, checked=False):
    lane = lane_path(locale)
    expected = read_json(INPUTS / "packets.json")
    known = {item["id"]: item for item in expected}
    outputs = {p.stem: p for p in (lane / "packets").glob("*.json")}
    require(not set(outputs) - set(known), f"{locale}: extra packet")
    if checked:
        db, chosen = rows_by_id(), decisions(locale)
        for packet_id, path in outputs.items():
            payload = read_json(path)
            require(payload["packet"] == packet_id and payload["pins"] == sha(INPUTS / "pins.json")
                    and payload["decisions"] == sha(lane / "decisions.json"), f"{locale}: packet pins changed")
            rows = validate_records(payload["targets"], known[packet_id]["ids"], db)
            for row in rows:
                require(chosen.get(row["id"], row["text"]) == row["text"], f"Decision drift: {row['id']}")
    return sum(len(known[key]["ids"]) for key in outputs), [p["id"] for p in expected if p["id"] not in outputs]


def status():
    pinned()
    for locale in LOCALES:
        lane = lane_path(locale)
        done, missing = progress(locale)
        leases = sorted((lane / "runs").glob("*.launch.json"))
        launch = read_json(leases[-1]) if leases else None
        events = last_event(Path(launch["log"])) if launch else {}
        live = launch and process_identity(launch["pid"]) == launch["processIdentity"]
        state = ("running " + launch["phase"] if live else "exited " + launch["phase"] if launch else "ready")
        error = events.get("error", events.get("turn.failed"))
        notice = (error.get("message") or str(error.get("error", "")))[:200] if error else ""
        print(f"{locale} | {state} | {done}/{done + sum(len(p['ids']) for p in read_json(INPUTS / 'packets.json') if p['id'] in missing)}"
              f" | decisions={'accepted' if (lane / 'decisions.json').is_file() else 'draft' if (lane / 'decisions-draft.json').is_file() else 'pending'}"
              f" | session={events.get('thread.started', {}).get('thread_id', '-')} {notice}")


def start(locale, phase):
    pins = pinned()
    model = checked_model()
    lane = lane_path(locale)
    lane.mkdir(parents=True, exist_ok=True)
    (lane / "runs").mkdir(exist_ok=True)
    (lane / "packets").mkdir(exist_ok=True)
    with (lane / ".launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        leases = sorted((lane / "runs").glob("*.launch.json"))
        for path in leases:
            receipt = read_json(path)
            require(process_identity(receipt["pid"]) != receipt["processIdentity"],
                    f"{locale}: still running as PID {receipt['pid']}")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%f")
        base = lane / "runs" / stamp
        log = base.with_suffix(base.suffix + ".jsonl")
        brief = base.with_suffix(base.suffix + ".md")
        require(phase != "prepare" or not any(read_json(p)["phase"] == "prepare" for p in leases),
                "Preparation already submitted; reconcile its log and draft")
        if phase == "translate" and (lane / "decisions.json").is_file():
            _, pending = progress(locale, checked=True)
            require(pending, f"{locale}: all packets are already present")
        cli = shutil.which("codex")
        require(cli is not None, "Codex CLI is missing")
        prompt = (INPUTS / "worker.md").read_text().format(
            game=ROOT, inputs=INPUTS, lane=lane, locale=locale, language=LOCALES[locale],
            phase=phase, model=model, validator=ROOT / "tools/text_queue.py", pin=sha(INPUTS / "pins.json"))
        brief.write_text(prompt, encoding="utf-8")
        command = [cli, "-a", "never", "exec", "--ignore-user-config", "--skip-git-repo-check",
                   "-s", "workspace-write", "-C", str(lane), "-m", model,
                   "-c", f'model_reasoning_effort="{pins["reasoning"]}"', "--json", "-"]
        environment = {k: v for k, v in os.environ.items()
                       if k not in {"CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX_NETWORK_DISABLED"}}
        with brief.open("rb") as stdin, log.open("xb") as stdout:
            process = subprocess.Popen(command, stdin=stdin, stdout=stdout, stderr=subprocess.STDOUT,
                                       cwd=lane, env=environment, start_new_session=True)
        identity = process_identity(process.pid)
        require(identity is not None, f"CLI exited before receipt; reconcile {log}")
        write_json(lane / "runs" / f"{stamp}.launch.json",
                   {"locale": locale, "phase": phase, "pid": process.pid, "processIdentity": identity,
                    "log": str(log), "brief": str(brief), "model": model, "reasoning": EFFORT,
                    "pins": sha(INPUTS / "pins.json")})
        print(f"{locale} {phase} submitted as PID {process.pid}, log {log}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "status"):
        sub.add_parser(name)
    scenes = sub.add_parser("cases")
    scenes.add_argument("ids", nargs="*")
    start_cmd = sub.add_parser("start")
    start_cmd.add_argument("phase", choices=("prepare", "translate"))
    start_cmd.add_argument("locales", nargs="+", choices=tuple(LOCALES))
    show = sub.add_parser("packet")
    show.add_argument("id")
    validate = sub.add_parser("decisions")
    validate.add_argument("locale", choices=LOCALES)
    validate.add_argument("--apply", action="store_true")
    batch = sub.add_parser("accept")
    batch.add_argument("locale", choices=LOCALES)
    batch.add_argument("id")
    verify = sub.add_parser("verify")
    verify.add_argument("locale", choices=LOCALES)
    pending = sub.add_parser("pending")
    pending.add_argument("locale", choices=LOCALES)
    args = parser.parse_args()
    checked_model()
    if args.command == "prepare":
        prepare()
    elif args.command == "start":
        for locale in dict.fromkeys(args.locales):
            start(locale, args.phase)
    elif args.command == "status":
        status()
    elif args.command == "decisions":
        pinned()
        result = decisions(args.locale, args.apply)
        print(f"{args.locale} decisions verified: {len(result)} unique text IDs")
    elif args.command == "accept":
        accept(args.locale, args.id)
    elif args.command == "verify":
        pinned()
        done, pending = progress(args.locale, checked=True)
        print(f"{args.locale}: {done} checked units; {len(pending)} packets pending")
    elif args.command == "pending":
        done, missing = progress(args.locale)
        print(f"{args.locale}: {done} accepted units; {len(missing)} packets pending")
        print(" ".join(missing))
    else:
        db = rows_by_id()
        if args.command == "packet":
            data = packet(args.id)
            print(json.dumps(data, ensure_ascii=False))
            for key in data["ids"]:
                print(json.dumps(db[key], ensure_ascii=False))
        else:
            metadata = read_json(INPUTS / "special-scenes.json")["cases"]
            required = cases()
            require(set(args.ids) <= required.keys(), "Unknown scene ID")
            for case in metadata:
                if args.ids and case["id"] not in args.ids:
                    continue
                print(json.dumps({**case, "occurrenceIds": required[case["id"]]}, ensure_ascii=False))
                for key in required[case["id"]]:
                    print(json.dumps(db[key], ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
