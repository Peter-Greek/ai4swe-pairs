"""Explicit AI check-ins. The experiment runner never renews its own lease."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .safety import SafetyError
from .schema import write_json

REVIEW_SECONDS = 30 * 60
LEASE_SECONDS = 60 * 60


def lease_path(document):
    return Path(document["project"]).resolve() / ".runtime" / "conductor-lease.json"


def lease_reason(document, clock=None):
    if not document.get("conductor", {}).get("required", False):
        return None
    clock = clock or datetime.now(UTC)
    try:
        path = lease_path(document)
        if path.is_symlink() or path.stat().st_size > 8000:
            return "conductor-lease-invalid"
        lease = json.loads(path.read_text(encoding="utf-8"))
        issued = datetime.fromisoformat(lease["issued_at"])
        expires = datetime.fromisoformat(lease["expires_at"])
        start, end = (datetime.fromisoformat(document[k]) for k in ("not_before", "not_after"))
        if any(t.tzinfo is None for t in (issued, expires, start, end)):
            return "conductor-lease-invalid"
        if lease["plan_hash"] != document["plan_hash"] or lease["source_hash"] != document["source_hash"]:
            return "conductor-lease-mismatch"
        if not start <= issued <= clock < expires <= end or not 0 < (expires - issued).total_seconds() <= LEASE_SECONDS:
            return "conductor-lease-expired"
        return None
    except (OSError, ValueError, KeyError, TypeError):
        return "conductor-lease-unavailable"


def heartbeat(plan_path):
    from .overnight import read_plan, utcnow, validate_window
    document = read_plan(plan_path)
    validate_window(document)
    if not document.get("conductor", {}).get("required"):
        raise SafetyError("This plan does not request a conductor lease.")
    if (Path(document["project"]) / ".runtime" / "overnight.stop").exists():
        raise SafetyError("The stop switch is set. It cannot be overridden by a conductor heartbeat.")
    clock = utcnow()
    lease = {"plan_hash": document["plan_hash"], "source_hash": document["source_hash"],
             "issued_at": clock.isoformat(),
             "expires_at": min(clock + timedelta(seconds=LEASE_SECONDS), datetime.fromisoformat(document["not_after"])).isoformat()}
    write_json(lease_path(document), lease)
    return lease


def status(plan_path):
    from .overnight import capacity, read_plan
    document = read_plan(plan_path)
    root = Path(document["project"])
    result = {"plan_hash": document["plan_hash"], "not_before": document["not_before"], "not_after": document["not_after"],
              "lease_reason": lease_reason(document), "capacity": capacity(document, root),
              "stop_requested": (root / ".runtime" / "overnight.stop").exists()}
    pointer = root / ".runtime" / "overnight-active.json"
    if pointer.exists():
        active = json.loads(pointer.read_text(encoding="utf-8"))
        output = Path(active["output"]).resolve()
        if not output.is_relative_to(root / "runs"):
            raise SafetyError("Active run pointer is outside this project's run directory.")
        result["active"] = active
        for name in ("overnight-status.json", "usage-ledger.json"):
            path = output / name
            if path.exists():
                result[name] = json.loads(path.read_text(encoding="utf-8"))
    return result
