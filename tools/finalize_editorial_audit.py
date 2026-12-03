#!/usr/bin/env python3
"""Reconcile all completed Stranded review cycles and install the checked text."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

import editorial_audit as a
from audit_addendum import note_components, review_ids_for

EVIDENCE = a.ROOT / "localization/editorial-audit"


def verify_phase(locale, phase):
    packets, artifact, _ = a.state(locale, phase)
    a.require(not a.completions(locale, phase, packets), f"{locale}/{phase}: review is incomplete")
    return artifact, a.all_receipts(locale, phase, packets, artifact)


def reconcile(locale, source, regressions, destination):
    work = a.lane(locale)
    complete = a.q.read_json(work / "complete.json")
    a.require(complete["pins"] == a.q.sha(a.INPUTS / "pins.json") and complete["coverage"] == len(source),
              f"{locale}: completion receipt mismatch")
    runs = a.runs(locale)
    a.require(runs and not any(a.live(run) for run in runs), f"{locale}: unresolved CLI ownership")
    full, receipts = verify_phase(locale, "full")
    a.require(sum(len(r["reviewedIds"]) for r in receipts) == len(source), f"{locale}: incomplete full audit")
    dest = destination / locale
    dest.mkdir()
    a.jsonl_write(dest / "full.jsonl", receipts)
    before = a.target_db(full, source)
    findings = [f for r in receipts for f in r["findings"]]
    historical_questions = [{"phase":"full","packet":r["packet"],"question":question}
                            for r in receipts for question in r["questions"]]
    previous = full
    old_ids = set()
    independent = 0
    cycles = sorted(p.name for p in work.glob("delta-*") if p.is_dir())
    a.require(cycles and cycles[-1] == complete["lastPhase"], f"{locale}: independent cycle missing")
    total_proposals = len(findings)
    for i, phase in enumerate(cycles, start=1):
        a.require(phase == f"delta-{i:03}", f"{locale}: cycle number gap")
        cycle = a.q.read_json(work / phase / "cycle.json")
        candidate, checks = verify_phase(locale, phase)
        after = {**before, **{f["id"]: f["replacement"] for f in findings}}
        a.require(a.target_db(candidate, source) == after and cycle["findings"] == findings, f"{locale}: proposed text mismatch")
        a.require(cycle["previous"] == a.q.sha(previous) and cycle["candidate"] == a.q.sha(candidate),
                  f"{locale}: cycle revision mismatch")
        addendum = cycle.get("addendum")
        if addendum:
            notes = work / phase / "notes"
            a.require(not findings and all(a.q.sha(notes/name) == digest for name,digest in addendum.items()),
                      f"{locale}: addendum inputs changed")
            components = note_components(notes, addendum, source, before, regressions)
        else:
            components = a.closure_for(source, before, after, findings, regressions)
        closure = set().union(*map(set,components.values()))
        review = (set(review_ids_for(source, components)) if addendum else closure if i == 1 else
                  set(components["changed"]) | (closure-old_ids) | set(components["invalidated"]))
        a.require(cycle["components"] == components and cycle["closureIds"] == [k for k in source if k in closure]
                  and cycle["reviewIds"] == [k for k in source if k in review], f"{locale}: dependency closure mismatch")
        a.require(cycle["removedIds"] == [k for k in source if k in old_ids and k not in closure],
                  f"{locale}: retired dependency IDs differ")
        review_ids = [key for packet in checks for key in packet["reviewedIds"]]
        a.require(review_ids == cycle["reviewIds"], f"{locale}: independent evidence coverage changed")
        expected_rows = [{"id":k,"source":source[k]["source"],"previous":before[k],"text":after[k]} for k in cycle["closureIds"]]
        rows = work / phase / "review-rows.jsonl"
        a.require(a.q.sha(rows) == cycle["reviewRowsSha256"] and a.q.jsonl(rows) == expected_rows,
                  f"{locale}: dependency comparison rows changed")
        evidence = dest / phase
        evidence.mkdir()
        shutil.copyfile(work / phase / "cycle.json", evidence / "cycle.json")
        if addendum:
            shutil.copytree(notes, evidence / "notes")
        accepted_before = work / phase / "completion-before-addendum.json"
        if accepted_before.is_file():
            shutil.copyfile(accepted_before, evidence / accepted_before.name)
        a.jsonl_write(evidence / "reviews.jsonl", checks)
        independent += len(review_ids)
        before, previous, old_ids = after, candidate, closure
        findings = [f for r in checks for f in r["findings"]]
        total_proposals += len(findings)
        historical_questions.extend({"phase":phase,"packet":r["packet"],"question":question}
                                    for r in checks for question in r["questions"])
    a.require(not findings and a.q.sha(previous) == complete["artifact"], f"{locale}: final independent delta is not clean")
    initial = a.target_db(full, source)
    a.q.write_json(dest / "accepted.json", {
        **complete, "baseline": a.q.sha(full), "cycles": len(cycles), "proposals": total_proposals,
        "changed": [k for k in source if initial[k] != before[k]], "independentReadCount": independent,
        "historicalQuestions": historical_questions,
        "sessions": [{"phase":r["phase"],"model":r["model"],"effort":r["effort"],
                      "thread":a.q.last_event(Path(r["log"])).get("thread.started",{}).get("thread_id")} for r in runs],
    })
    return previous


def finalize():
    pins = a.pin()
    all_states = a.metrics()
    pending = [loc for loc,s in all_states.items() if s["status"] != "complete"]
    a.require(not pending, f"Unfinished editorial audits: {', '.join(pending)}")
    root = a.ROOT
    head = subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
    a.require(head == pins["baselineCommit"], "Canonical HEAD changed while the audit was running")
    branch = subprocess.check_output(["git","branch","--show-current"],cwd=root,text=True).strip()
    a.require(branch == "main", "Open the canonical main checkout")
    subprocess.run([sys.executable,"-B","tools/inventory_text.py","source-inventory","--verify"],cwd=root,check=True)
    images = [r for r in a.q.read_json(root/"extracted/manifest.json")["files"] if r["output"].startswith("textures/")]
    a.require(len(images)==22 and all(a.q.sha(root/"extracted"/r["output"]) == r["sha256"] for r in images),
              "Source artwork fingerprints changed")
    source = a.source_db()
    regressions = a.q.read_json(a.INPUTS/"regressions.json")
    with tempfile.TemporaryDirectory(prefix=".audit-install-",dir=EVIDENCE.parent) as temp:
        stage = Path(temp)
        evidence = stage / "evidence"
        evidence.mkdir()
        for name in ("pins.json","regressions.json"):
            shutil.copyfile(a.INPUTS/name,evidence/name)
        candidates = {loc:reconcile(loc,source,regressions,evidence) for loc in pins["locales"]}
        for loc,candidate in candidates.items():
            dest = a.EXPORT/f"{loc}.jsonl"
            a.require(a.q.sha(dest) in {pins["locales"][loc]["baseline"],a.q.sha(candidate)},
                      f"{loc}: audit cannot overwrite a changed canonical export")
        a.require(not EVIDENCE.exists(), "An editorial evidence directory already exists")
        # Atomic per file. An interrupted install can reconcile from these two verified revisions.
        for loc,candidate in candidates.items():
            staged = stage/f"{loc}.jsonl"
            shutil.copyfile(candidate,staged)
            dest = a.EXPORT/staged.name
            os.replace(staged,dest)
            a.require(a.q.sha(dest)==a.q.sha(candidate),f"{loc}: export readback failed")
        evidence.rename(EVIDENCE)
    print(f"Installed {len(candidates)} audited text exports and their review evidence.")


if __name__ == "__main__":
    try:
        finalize()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(str(error))
