"""One-off export used to build this repository from the original working copy (provenance).

It read, never wrote, the original project's ``experiments/<campaign>/`` folders and the
runtime campaign folders (``%LOCALAPPDATA%/AI4SWE/campaigns/<campaign>-<hash>/``: queue
database, ``tasks/``, ``attempts/``, ``workspaces/``). The queue databases were first copied
to a scratch folder (``--db-copies``) so that SQLite never touched the originals. It writes:

* ``data/<campaign>/``  curated campaign files with absolute machine paths replaced by placeholders
* ``data/<campaign>/protocol-source.tar.gz``  the frozen package snapshot whose hash is ``plan.source_hash``
* ``tasks/<tier>/*.json``  the exact task definitions graded by the controller
* ``outputs/<campaign>.jsonl.gz``  one record per workflow with requests, plans, code and usage
* ``prompts/examples/``  real rendered requests, one per tier/family/stage

It cannot be re-run from a clean clone (the runtime folders are not published). It is kept
so the transformation applied to the raw artifacts is inspectable.

    python tools/export_from_runtime.py --project <original project> --runtime <campaigns dir> \
        --db-copies <scratch copy of campaigns dir> --dest .
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import shutil
import sqlite3
import tarfile
from pathlib import Path

FINAL = {
    "compact-measurement-20261124-v2": "repair",
    "compact-implement-measurement-20261128-v2": "implement",
    "compact-mid-measurement-20261128": "mid",
    "compact-calibration-20261124-v2": "repair",
    "compact-implement-calibration-20261128-v2": "implement",
    "compact-mid-calibration-20261128": "mid",
}
# Superseded or never-run folders: small metadata only, no raw model outputs.
SUPERSEDED = {
    "compact-calibration-20261124": ["report.md", "summary.json", "trials.csv", "calls.csv", "results"],
    "compact-implement-calibration-20261128": ["superseded.json", "report.md", "summary.json", "trials.csv",
                                               "calls.csv", "results"],
    "compact-measurement-20261124": ["superseded.json"],
    "compact-implement-measurement-20261128": ["superseded.json"],
}
CAMPAIGN_FILES = [
    "plan.json", "plan-before-cap-amendment-20261128.json", "preregistration.json", "trials.csv", "calls.csv",
    "summary.json", "status.json", "paired-comparisons.json", "report.md", "notes.md", "analysis.md",
    "analysis.json", "analysis-all-tiers.md", "regrade-fuel-x10.json", "calibration-readiness.json",
    "validation.json", "startup-verification.json", "daemon-status.json", "automatic-status.json",
    "windows-task.json", "results",
]
# Raw text replacements, most specific first, filled in by main() from the exporting machine
# (original project folder and user profile). JSON-escaped, plain and forward-slash forms.
PLACEHOLDERS = []


def set_placeholders(project):
    home = Path.home()
    PLACEHOLDERS[:] = [
        (str(Path(project).resolve()), "<project>"),
        (str(home / "AppData" / "Local"), "%LOCALAPPDATA%"),
        (str(home), "%USERPROFILE%"),
    ]


def scrub(text):
    for old, new in PLACEHOLDERS:
        for a, b in ((old, new), (old.replace("\\", "\\\\"), new.replace("\\", "\\\\")),
                     (old.replace("\\", "/"), new.replace("\\", "/"))):
            text = re.sub(re.escape(a), lambda _m, b=b: b, text, flags=re.IGNORECASE)
    return text


def copy_scrubbed(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix in {".json", ".md", ".csv", ".txt"}:
        # Bytes in, bytes out: keeps the original line endings (CRLF from Windows writers).
        text = scrub(src.read_bytes().decode("utf-8"))
        if src.suffix == ".json":
            json.loads(text)
        dst.write_bytes(text.encode("utf-8"))
    else:
        shutil.copyfile(src, dst)


def runtime_folder(runtime_root, plan):
    return Path(runtime_root) / Path(plan["runtime"].replace("\\", "/")).name


def source_tarball(snapshot, target):
    """Deterministic tar.gz of protocol/source/ai4swe (fixed mtimes/owners, sorted)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(p for p in snapshot.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            data = path.read_bytes()
            info = tarfile.TarInfo("ai4swe/" + path.relative_to(snapshot).as_posix())
            info.size, info.mtime, info.mode, info.uid, info.gid = len(data), 0, 0o644, 0, 0
            tar.addfile(info, io.BytesIO(data))
    with gzip.GzipFile(target, "wb", mtime=0) as handle:
        handle.write(buffer.getvalue())


def role(planner, coder, condition):
    if planner == "none":
        return "direct"
    if condition.endswith("-rerun"):
        return "solo-rerun"
    if planner == coder:
        return "solo"
    if planner.rsplit("-", 1)[0] == coder.rsplit("-", 1)[0]:
        return "same-model-mixed-effort"
    return "cross-model"


def request_record(packet):
    identity = {k: v for k, v in packet["identity"].items() if k != "vm_session"}
    return {
        "messages": packet["messages"],
        "max_output": packet["max_output"],
        "reservation": packet["reservation"],
        "seed": packet["seed"],
        "not_before": packet["not_before"],
        "not_after": packet["not_after"],
        "source_hash": packet["source_hash"],
        "sandbox_hash": packet["sandbox_hash"],
        "model": packet["model"],
        "identity": identity,
    }


def export_outputs(name, tier, plan, runtime, db_path, out):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    jobs = {r["id"]: dict(r) for r in db.execute("SELECT * FROM jobs")}
    phases = {(r["job"], r["stage"]): dict(r) for r in db.execute("SELECT * FROM phases")}
    attempts = {}
    for r in db.execute("SELECT * FROM attempts ORDER BY started"):
        attempts.setdefault(r["job"], []).append(dict(r))
    db.close()
    counts = {"workflows": 0, "calls": 0, "candidates": 0, "plans": 0}
    lines = []
    for row in plan["rows"]:
        job = jobs[row["id"]]
        result = json.loads(job["result"]) if job["result"] else None
        stages = []
        for attempt in attempts.get(row["id"], []):
            folder = runtime / "attempts" / Path(attempt["folder"].replace("\\", "/")).name
            packet = json.loads((folder / "packet.json").read_text(encoding="utf-8"))
            outcome = json.loads((folder / "outcome.json").read_text(encoding="utf-8"))
            cli = sorted((folder / "cli").glob("*/request.json"))
            for request in cli:
                if json.loads(request.read_text(encoding="utf-8"))["messages"] != packet["messages"]:
                    raise SystemExit(f"CLI request differs from controller packet: {folder}")
            reply = outcome.get("reply")
            stages.append({
                "stage": attempt["stage"],
                "attempt_id": attempt["id"],
                "attempt_folder": folder.name,
                "provider": attempt["provider"],
                "model_id": outcome.get("model_id"),
                "attempt_state": attempt["state"],
                "started": attempt["started"],
                "finished": attempt["finished"],
                "reservation": attempt["reservation"],
                "charge": attempt["charge"],
                "requests": attempt["requests"],
                "known_tokens": attempt["known_tokens"],
                "unknown": bool(attempt["unknown"]),
                "request": request_record(packet),
                "outcome": {k: outcome.get(k) for k in (
                    "status", "error", "error_kind", "security_event", "value", "known_tokens", "charge",
                    "requests", "unknown", "seconds", "finished_at", "permit_revoked") if k in outcome},
                "reply": None if reply is None else {k: v for k, v in reply.items() if k != "request_id"},
            })
            counts["calls"] += 1
        plan_phase = phases.get((row["id"], "plan"), {})
        code_phase = phases.get((row["id"], "code"), {})
        candidate = runtime / "workspaces" / row["id"] / "solution.py"
        source = candidate.read_text(encoding="utf-8") if candidate.is_file() else None
        code_value = json.loads(code_phase["value"]) if code_phase.get("value") else None
        if source is not None and source != code_value:
            raise SystemExit(f"Graded candidate differs from the stored code phase: {row['id']}")
        plan_text = json.loads(plan_phase["value"]) if plan_phase.get("value") else None
        counts["workflows"] += 1
        counts["candidates"] += source is not None
        counts["plans"] += plan_text is not None
        lines.append(json.dumps({
            "campaign": name,
            "tier": tier,
            "data_role": plan["data_role"],
            "job_id": row["id"],
            "task": row["task"],
            "family": row["task"].split("-")[1],
            "repeat": row["repeat"],
            "condition": row["condition"],
            "role": role(row["planner"], row["coder"], row["condition"]),
            "planner": row["planner"],
            "coder": row["coder"],
            "state": job["state"],
            "plan_phase_state": plan_phase.get("state"),
            "code_phase_state": code_phase.get("state"),
            "plan_text": plan_text,
            "candidate_source": source if source is not None else code_value,
            "candidate_graded": source is not None,
            "result": result,
            "stages": stages,
        }, ensure_ascii=False, sort_keys=False))
    text = scrub("\n".join(lines) + "\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(out, "wb", mtime=0, compresslevel=9) as handle:
        handle.write(text.encode("utf-8"))
    return counts


def examples(name, tier, plan, records_path, dest, done):
    """First measured workflow per family: its plan and code requests (and a direct request in mid)."""
    with gzip.open(records_path, "rt", encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle]
    for record in records:
        for stage in record["stages"]:
            kind = "direct" if record["role"] == "direct" else stage["stage"]
            key = (tier, record["family"], kind)
            if key in done:
                continue
            done.add(key)
            request = stage["request"]
            target = dest / "prompts/examples" / tier / f"{record['family']}.{kind}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps({
                "source": {"campaign": name, "job_id": record["job_id"], "attempt_folder": stage["attempt_folder"],
                           "stage": stage["stage"], "model_id": stage["model_id"]},
                "max_output": request["max_output"],
                "requested_model": request["identity"]["requested_model"],
                "effort": request["identity"]["effort"],
                "messages": request["messages"],
            }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--db-copies", required=True)
    parser.add_argument("--dest", required=True)
    args = parser.parse_args()
    project, dest = Path(args.project), Path(args.dest)
    set_placeholders(project)
    summary = {}
    done_examples = set()
    for name, tier in FINAL.items():
        folder = project / "experiments" / name
        plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
        target = dest / "data" / name
        for item in CAMPAIGN_FILES:
            path = folder / item
            if path.is_dir():
                for child in sorted(path.iterdir()):
                    copy_scrubbed(child, target / item / child.name)
            elif path.is_file():
                copy_scrubbed(path, target / item)
        if plan["data_role"] == "prospective-measurement":
            source_tarball(folder / "protocol/source/ai4swe", target / "protocol-source.tar.gz")
        runtime = runtime_folder(args.runtime, plan)
        for task in sorted((runtime / "tasks").glob("*.json")):
            copy_scrubbed(task, dest / "tasks" / tier / task.name)
        db = runtime_folder(args.db_copies, plan) / "state.sqlite3"
        out = dest / "outputs" / f"{name}.jsonl.gz"
        summary[name] = export_outputs(name, tier, plan, runtime, db, out)
        if plan["data_role"] == "prospective-measurement":
            examples(name, tier, plan, out, dest, done_examples)
    for name, items in SUPERSEDED.items():
        folder = project / "experiments" / name
        for item in items:
            path = folder / item
            if path.is_dir():
                for child in sorted(path.iterdir()):
                    copy_scrubbed(child, dest / "data" / name / item / child.name)
            elif path.is_file():
                copy_scrubbed(path, dest / "data" / name / item)
    for doc in ("compact-study-plan.md", "mid-tier-preregistration.md"):
        shutil.copyfile(project / "docs" / doc, dest / "docs" / doc)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
