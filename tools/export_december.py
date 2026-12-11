"""One-off export of the December 2026 campaigns into this repository (provenance).

Companion to ``export_from_runtime.py``, which built the November part of the repository. This script
read, never wrote, the original project folder (``experiments/<campaign>/``) and, for the coding
campaigns, the runtime campaign folders (``%LOCALAPPDATA%/AI4SWE/campaigns/<name>-<hash>/``). The queue
databases were copied to a scratch folder first, so SQLite never opened the originals. It writes:

* ``experiments/<campaign>/``  the December campaign folders: notes, reviews, plans, pre-registrations,
  CSVs, analyses, campaign tools and test logs, with absolute machine paths replaced by placeholders.
  - Folders with many raw files (browser ``runs/``, ``pilot/`` and readiness ``self-test*`` folders) are
    packed into ``<folder>.tar.gz`` next to where they were (``tar -xzf`` restores them).
  - Every frozen ``protocol/source/`` package snapshot is stored once per campaign as
    ``frozen-sources/<sha256-prefix>.tar.gz`` and replaced in place by ``protocol/source.txt`` naming it.
  - Browser screenshots (``screens/*.png``) are omitted. They were saved as evidence and never sent to a
    model (see ``experiments/browser-modality-audit-20261205/review.md``); they total about 650 MB.
* ``tasks/<tier>/*.json``  the task definitions graded by the controller (coding campaigns).
* ``outputs/<campaign>__<stage>.jsonl.gz``  one record per coding workflow with requests, plans, code and
  usage, in the same format as the November outputs.

It cannot be re-run from a clean clone (the original folders are not published).

    python tools/export_december.py --project <original project> --runtime <campaigns dir> \
        --db-copies <scratch copy of campaigns dir> --dest .
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_from_runtime as nov  # noqa: E402

CAMPAIGNS = [
    "ui-tasks-v2-20261202",
    "ui-browser-measurement-20261204",
    "coding-opus-tier-20261204",
    "browser-modality-audit-20261205",
    "coding-frontier-tier-20261205",
    "results-analysis-20261205",
    "coding-frontier2-tier-20261206",
    "browser-visual-pilot-20261206",
    "haiku-probe-20261207",
    "browser-frontier-tier-20261207",
    "browser-frontier-ui4-20261208",
]
# Coding stage folders with a compact-campaign plan: tier label for tasks/ and the outputs export.
CODING = {
    "coding-opus-tier-20261204/calibration": "opus",
    "coding-opus-tier-20261204/measurement": "opus",
    "coding-frontier-tier-20261205/screen": "frontier1",
    "coding-frontier2-tier-20261206/screen": "frontier2",
    "coding-frontier2-tier-20261206/rescreen": "frontier2",
    "coding-frontier2-tier-20261206/measurement-medium": "frontier2",
    "haiku-probe-20261207/full": "frontier2",
    "haiku-probe-20261207/nothink": "frontier2",
}
TEXT = {".json", ".jsonl", ".md", ".csv", ".txt", ".log", ".out", ".err", ".py", ".ps1", ".sh", ".swift",
        ".html", ".xml", ".yaml", ".yml", ".toml", ".cfg", ".ini", ".tex", ".pid"}
SKIP_SUFFIX = {".pyc", ".sqlite3", ".db", ".db-wal", ".db-shm", ".lock"}
SKIP_DIRS = {"__pycache__", "screens", ".pytest_cache"}
PACK_NAMES = {"runs", "pilot"}


def placeholders(project):
    """(old, new) pairs, most specific first. Each is matched in plain, JSON-escaped (x2, x4, x8) and
    forward-slash forms, case-insensitively."""
    home = Path.home()
    pairs = [
        (str(Path(project).resolve()), "<project>"),
        (str(Path(project).resolve().parent), "<course-folder>"),
        (str(home / "AppData" / "Local"), "%LOCALAPPDATA%"),
        (str(home), "%USERPROFILE%"),
    ]
    rules = []
    for old, new in pairs:
        for n in (8, 4, 2, 1):
            rules.append((old.replace("\\", "\\" * n), new.replace("\\", "\\" * n)))
        rules.append((old.replace("\\", "/"), new.replace("\\", "/")))
    rules.append((f"pytest-of-{home.name}", "pytest-of-<user>"))
    return [(re.compile(re.escape(a), re.IGNORECASE), b) for a, b in rules]


RULES = []


def scrub(text):
    for pattern, new in RULES:
        text = pattern.sub(lambda _m, b=new: b, text)
    return text


def scrub_bytes(path, data):
    if path.suffix.lower() not in TEXT:
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    text = scrub(text)
    if path.suffix.lower() == ".json" and text.strip():
        json.loads(text)
    return text.encode("utf-8")


def skipped(rel):
    parts = rel.parts
    return any(p in SKIP_DIRS for p in parts) or rel.suffix.lower() in SKIP_SUFFIX


def tar_bytes(entries):
    """Deterministic tar.gz of (name, bytes) entries."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, data in sorted(entries):
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode, info.uid, info.gid = len(data), 0, 0o644, 0, 0
            tar.addfile(info, io.BytesIO(data))
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=0, compresslevel=9) as handle:
        handle.write(buffer.getvalue())
    return out.getvalue()


class Campaign:
    def __init__(self, src, dest):
        self.src, self.dest = src, dest
        self.sources = {}

    def frozen_source(self, folder):
        """Store a protocol/source snapshot once; return the text of its pointer file."""
        entries = []
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            rel = path.relative_to(folder)
            if skipped(rel):
                continue
            entries.append(("ai4swe/" + rel.as_posix() if rel.parts[0] != "ai4swe" else rel.as_posix(),
                            path.read_bytes()))
        digest = hashlib.sha256()
        for name, data in sorted(entries):
            digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
        key = digest.hexdigest()[:16]
        if key not in self.sources:
            target = self.dest / "frozen-sources" / f"{key}.tar.gz"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar_bytes(entries))
            self.sources[key] = len(entries)
        return (f"Frozen package snapshot omitted here; stored once as frozen-sources/{key}.tar.gz "
                f"({len(entries)} files) at the campaign root.\n").encode()

    def walk(self, folder, exclude=()):
        """Yield (relative path, bytes) for a folder, with frozen sources swapped for pointer files.
        Folders in ``exclude`` (absolute paths) are left out entirely."""
        sources = []
        for path in sorted(folder.rglob("source")):
            if (path.is_dir() and path.parent.name == "protocol" and not skipped(path.relative_to(folder))
                    and not any(s in path.parents for s in sources)
                    and not any(e == path or e in path.parents for e in exclude)):
                sources.append(path)
        for source in sources:
            yield source.relative_to(folder).parent / "source.txt", self.frozen_source(source)
        for path in sorted(folder.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(folder)
            if skipped(rel) or any(s in path.parents for s in sources) or any(e in path.parents for e in exclude):
                continue
            yield rel, scrub_bytes(path, path.read_bytes())

    def export(self):
        packed = []
        for path in sorted(self.src.rglob("*")):
            rel = path.relative_to(self.src)
            if not path.is_dir() or skipped(rel) or any(p in rel.parents for p in packed):
                continue
            if path.name in PACK_NAMES or (path.name.startswith("self-test") and "readiness" in rel.parts):
                packed.append(rel)
        for rel in packed:
            entries = [((rel / r).as_posix(), data) for r, data in self.walk(self.src / rel)]
            target = self.dest / rel.parent / f"{rel.name}.tar.gz"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar_bytes(entries))
        for rel, data in self.walk(self.src, exclude=[self.src / p for p in packed]):
            target = self.dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return {"packed": [p.as_posix() for p in packed], "frozen_sources": self.sources}


def export_outputs(name, tier, plan, runtime, db_path, out):
    """Same record format as ``export_from_runtime.export_outputs``. Difference: a call that ended without
    an ``outcome.json`` (usage unknown, settled at its full reservation and never replayed) is kept with an
    empty outcome and ``"outcome_file": false`` instead of stopping the export."""
    import sqlite3

    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    jobs = {r["id"]: dict(r) for r in db.execute("SELECT * FROM jobs")}
    phases = {(r["job"], r["stage"]): dict(r) for r in db.execute("SELECT * FROM phases")}
    attempts = {}
    for r in db.execute("SELECT * FROM attempts ORDER BY started"):
        attempts.setdefault(r["job"], []).append(dict(r))
    db.close()
    counts = {"workflows": 0, "calls": 0, "candidates": 0, "plans": 0, "calls_without_outcome": 0}
    lines = []
    for row in plan["rows"]:
        job = jobs[row["id"]]
        result = json.loads(job["result"]) if job["result"] else None
        stages = []
        for attempt in attempts.get(row["id"], []):
            folder = runtime / "attempts" / Path(attempt["folder"].replace("\\", "/")).name
            packet = json.loads((folder / "packet.json").read_text(encoding="utf-8"))
            outcome_path = folder / "outcome.json"
            outcome = json.loads(outcome_path.read_text(encoding="utf-8")) if outcome_path.is_file() else {}
            counts["calls_without_outcome"] += not outcome_path.is_file()
            for request in sorted((folder / "cli").glob("*/request.json")):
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
                "outcome_file": outcome_path.is_file(),
                "request": nov.request_record(packet),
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
            "role": nov.role(row["planner"], row["coder"], row["condition"]),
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--db-copies", required=True)
    parser.add_argument("--dest", required=True)
    args = parser.parse_args()
    project, dest = Path(args.project), Path(args.dest)
    RULES[:] = placeholders(project)
    nov.scrub = scrub  # the November output export uses this module's wider placeholder set
    summary = {"campaigns": {}, "outputs": {}}
    for name in CAMPAIGNS:
        target = dest / "experiments" / name
        if target.exists():
            shutil.rmtree(target)
        summary["campaigns"][name] = Campaign(project / "experiments" / name, target).export()
    for stage, tier in CODING.items():
        folder = project / "experiments" / stage
        plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
        runtime = nov.runtime_folder(args.runtime, plan)
        for task in sorted((runtime / "tasks").glob("*.json")):
            target = dest / "tasks" / tier / task.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(scrub_bytes(task, task.read_bytes()))
        db = nov.runtime_folder(args.db_copies, plan) / "state.sqlite3"
        out = dest / "outputs" / f"{stage.replace('/', '__')}.jsonl.gz"
        summary["outputs"][stage] = export_outputs(stage, tier, plan, runtime, db, out)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
