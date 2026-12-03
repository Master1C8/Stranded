#!/usr/bin/env python3
"""Independently adjudicate editorial notes written outside sealed packet receipts."""
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import editorial_audit as a

NOTES = {
    "de": ("receipt-corrections.json",),
    "uk": ("full.receipt.json",),
    "fil": ("receipt-corrections.json",),
    "he": ("editorial-followups.md",),
    "sw": ("author-errata.json", "delta-001-review-errata.json", "delta-002-review-errata.json"),
}


def note_components(folder, names, source, current, regressions):
    records = []
    for name in names:
        path = folder / name
        if name.endswith(".md"):
            entries = [{"id": k} for k in re.findall(r"`([^`]+)`", path.read_text()) if k in source]
            more = []
        else:
            data = a.q.read_json(path)
            if isinstance(data, list):
                entries = [item.get("finding", item) for item in data]
                more = []
            else:
                entries = data.get("findings", data.get("notes", data.get("adjudication", [])))
                more = re.findall(r"say:[A-Za-z0-9_]+", data.get("receiptNote", ""))
        a.require(entries, f"No review items in {name}")
        records.extend({
            "id": item["id"], "context": item.get("context", []), "bindings": item.get("bindings", []),
            "invalidates": [], "selectors": item.get("selectors", []),
        } for item in [*entries, *({"id": k} for k in more if k in source)])
    a.require(all(r["id"] in source for r in records), "Errata IDs must be in source inventory")
    parts = a.closure_for(source, current, current, records, regressions)
    parts["errata"] = parts["changed"]
    parts["changed"] = []
    return parts


def review_ids_for(source, parts):
    included = set().union(*(set(ids) for name,ids in parts.items() if name != "regressions"))
    return [key for key in source if key in included]


def stage(locale, names):
    dest = a.lane(locale)
    completed = a.q.read_json(dest / "complete.json")
    previous_phase = completed["lastPhase"]
    previous = dest / completed["artifactPath"]
    a.require(a.q.sha(previous) == completed["artifact"], "Previously accepted text changed")
    a.require(not any(a.live(r) for r in a.runs(locale)), f"{locale}: a process remains active")
    phase = f"delta-{int(previous_phase.removeprefix('delta-'))+1:03}"
    new = dest / phase
    a.require(not new.exists(), f"{new} already exists")
    source = a.source_db()
    current = a.target_db(previous, source)
    regressions = a.q.read_json(a.INPUTS / "regressions.json")
    with tempfile.TemporaryDirectory(prefix=".audit-addendum-", dir=dest) as temp:
        tmp = Path(temp)
        notes = tmp / "notes"
        notes.mkdir()
        for name in names:
            shutil.copyfile(dest/name, notes/name)
        parts = note_components(notes, names, source, current, regressions)
        review = review_ids_for(source, parts)
        closure = set().union(*map(set,parts.values()))
        older = set(a.q.read_json(dest/previous_phase/"cycle.json")["closureIds"])
        packets = [{"id":f"{i//40+1:03}","ids":review[i:i+40]} for i in range(0,len(review),40)]
        candidate = tmp/"candidate.jsonl"
        shutil.copyfile(previous,candidate)
        rows = tmp/"review-rows.jsonl"
        a.jsonl_write(rows,({"id":k,"source":source[k]["source"],"previous":current[k],"text":current[k]} for k in source if k in closure))
        a.q.write_json(tmp/"cycle.json",{
            "locale":locale,"number":int(phase.removeprefix("delta-")),
            "previousPath":str(previous.relative_to(dest)),"previous":a.q.sha(previous),"candidate":a.q.sha(candidate),
            "pins":a.q.sha(a.INPUTS/"pins.json"),"glossary":a.q.sha(dest/"glossary.json"),
            "components":parts,"closureIds":[k for k in source if k in closure],
            "removedIds":[k for k in source if k in older and k not in closure],"reviewIds":review,
            "packets":packets,"reviewRowsSha256":a.q.sha(rows),"findings":[],"questions":[],"newline":"LF",
            "addendum":{name:a.q.sha(notes/name) for name in names},
        })
        tmp.rename(new)
    (dest/"complete.json").rename(dest/previous_phase/"completion-before-addendum.json")
    return phase,packets


def launch(locale,phase,packets):
    model = a.q.checked_model()
    dest = a.lane(locale)
    a.require(not any(a.live(r) for r in a.runs(locale)), f"{locale}: a process remains active")
    directory = dest/"runs"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    brief = directory/f"{stamp}.md"
    log = directory/f"{stamp}.jsonl"
    prompt = (a.INPUTS/"worker.md").read_text().format(
        locale=locale,phase=phase,model=model,lane=dest,inputs=a.INPUTS,game=a.ROOT,tool=a.TOOL)
    prompt += (
        f"\nThis is an independent addendum. Read every note in {dest/phase/'notes'} before the packets. "
        "The candidate is the most recent accepted text. These notes refer to older revisions and may be "
        "outdated. For each cited ID, compare the exact current text to the source and scene, explicitly "
        "record in your packet review whether the cited error is already resolved, objectively valid, or "
        "needs a correction. Propose a complete replacement only for an objective defect that remains. "
        "Prior approval and a proposed replacement are not proof of correctness. Keep all review evidence "
        "in the ordinary packet receipts. Do not write a new corrections sidecar or modify a receipt.\n"
    )
    brief.write_text(prompt)
    cli = shutil.which("codex")
    a.require(cli is not None, "Codex CLI is missing")
    args=[cli,"-a","never","exec","--ignore-user-config","--skip-git-repo-check","-s","workspace-write",
          "-C",str(dest),"-m",model,"-c",f'model_reasoning_effort="{a.q.EFFORT}"',"--json","-"]
    env={k:v for k,v in os.environ.items() if k not in {"CODEX_THREAD_ID","CODEX_SESSION_ID","CODEX_SANDBOX_NETWORK_DISABLED"}}
    with brief.open("rb") as stdin,log.open("xb") as out:
        p=subprocess.Popen(args,cwd=dest,env=env,stdin=stdin,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
    identity=a.q.process_identity(p.pid)
    a.require(identity is not None,f"CLI exited before receipt. Reconcile {log}")
    a.q.write_json(directory/f"{stamp}.launch.json",{
        "locale":locale,"phase":phase,"pid":p.pid,"processIdentity":identity,"model":model,"effort":a.q.EFFORT,
        "log":str(log),"brief":str(brief),"pendingAtLaunch":len(packets),"pins":a.q.sha(a.INPUTS/"pins.json"),
    })
    print(f"{locale}: started {phase} for {sum(len(p['ids']) for p in packets)} addendum review IDs",flush=True)


if __name__=="__main__":
    try:
        a.pin()
        for loc,names in NOTES.items():
            phase,packets=stage(loc,names)
            launch(loc,phase,packets)
    except (ValueError,OSError,KeyError) as error:
        sys.exit(str(error))
