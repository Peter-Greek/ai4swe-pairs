"""Prepare factorial reasoning studies. Preparation never arms a permit or calls a model."""
from __future__ import annotations

import csv
import json
import subprocess
from dataclasses import asdict
from pathlib import Path

from . import subscriptions
from .engine import machine_info, now, source_hash
from .isolation import VERSION as ISOLATION_VERSION
from .isolation import invocation
from .reasoning_tasks import VERSION
from .sandbox import readiness
from .schema import Batch, Limits, digest, plan, write_json
from .tasks import TASKS

TASK_IDS = tuple(t.id for t in TASKS.values() if t.suite == VERSION)


def make_batch(stage="factorial", repeats=1, controls=False, seed=680):
    if stage not in {"pilot", "effort-screen", "factorial"}:
        raise ValueError("unknown reasoning stage")
    if controls and stage != "factorial":
        raise ValueError("same-model controls apply to the factorial stage")
    variants = subscriptions.reasoning_models(efforts=("medium",) if stage == "pilot" else subscriptions.EFFORTS)
    pairing = ("all-configs" if controls else "cross-model") if stage == "factorial" else "solo"
    return Batch(f"reasoning-{stage}", variants, TASK_IDS, repeats=repeats, seed=seed,
                 mode="pilot", backend="wasi", pairing=pairing,
                 limits=Limits(seconds=1200, verification_seconds=90, tokens=500000,
                               turns=48, tool_calls=32, output_tokens=6144))


def table(path, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def prepare(output, stage="factorial", repeats=1, controls=False, seed=680):
    root = Path(output).resolve()
    if root.exists():
        raise ValueError("Choose a fresh reasoning cohort; existing plans/results are immutable")
    batch = make_batch(stage, repeats, controls, seed)
    rows = plan(batch)
    variants = {m.id: m for m in batch.models}
    enriched = [{**r, "leader_model": variants[r["leader"]].model if r["leader"] else None,
                 "leader_effort": variants[r["leader"]].effort if r["leader"] else None,
                 "worker_model": variants[r["worker"]].model, "worker_effort": variants[r["worker"]].effort}
                for r in rows]
    solos = sum(r["leader"] is None for r in rows)
    document = {"schema_version": 1, "profile": subscriptions.REASONING_PROFILE,
                "created_at": now(), "execution": "prepared only; no inference sent", "armed": False,
                "stage": stage, "isolation_profile": ISOLATION_VERSION, "billing": "subscription-only",
                "source_hash": source_hash(), "sandbox_hash": digest(readiness()), "machine": machine_info(),
                "batch": asdict(batch), "rows_hash": digest(rows), "suite": VERSION,
                "task_hash": digest({t: TASKS[t].frozen() for t in TASK_IDS}),
                "counts": {"models": len({m.model for m in batch.models}), "model_effort_configs": len(batch.models),
                           "tasks": len(TASK_IDS), "repeats": repeats, "solo_trials": solos,
                           "pair_trials": len(rows) - solos, "total_trials": len(rows),
                           "conditions_per_task_repeat": len(rows) // (len(TASK_IDS) * repeats)},
                "serial_time_ceiling_hours": len(rows) * batch.limits.seconds / 3600,
                "execution_requirements": [
                    "Explicit later run command with an absolute deadline and finite shared request/token caps.",
                    "Fresh source/runtime/account checks; unavailable models block with no substitution.",
                    "Two budgeted fresh-session memory probes per model-effort configuration before task trials.",
                    "Serial CLI calls; no API keys, paid overflow, local model, native agent tools or UI automation.",
                    "Native CLI profiles disable local memory; candidate code executes only inside WASI."],
                "limitations": [
                    "CLI model aliases remain mutable; results compare model plus native CLI behavior.",
                    "Low/medium/high are provider-specific categories, not equal reasoning compute.",
                    "CLI output and model context ceilings are requested/accounted, not uniformly hard-enforced.",
                    "Trusted CLI processes are not in an OS filesystem sandbox; candidate WASI processes are.",
                    "Memory canaries do not establish provider retention/training policy or disable prompt caching.",
                    "Task difficulty and solve duration need real-model pilot evidence; no duration is predicted here."]}
    document["plan_hash"] = digest(document)
    root.mkdir(parents=True)
    write_json(root / "plan.json", document)
    write_json(root / "batch.json", asdict(batch))
    write_json(root / "rows.json", enriched)
    write_json(root / "public-tasks.json", {t: TASKS[t].public_packet() for t in TASK_IDS})
    table(root / "rows.csv", enriched)
    table(root / "model-effort-grid.csv", [{"id": m.id, "provider": m.provider, "model": m.model,
                                           "effort": m.effort, "availability": "requires native account preflight"}
                                          for m in batch.models])
    return document


def doctor():
    """Metadata only in the same fresh home/cwd used by inference. Never a model turn."""
    checks = {}
    for provider in subscriptions.TARGETS:
        try:
            exe = subscriptions.executable(provider)
            with invocation(provider) as launch:
                args = ([exe, "models"] if provider == "google-subscription" else
                        [exe, "auth", "status"] if provider == "claude-subscription" else [exe, "login", "status"])
                result = subprocess.run([str(x) for x in args], cwd=launch["cwd"], env=launch["env"],
                                        stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                        encoding="utf-8", errors="replace", timeout=15,
                                        creationflags=subscriptions.NO_WINDOW)
                if provider == "google-subscription":
                    available = result.stdout.splitlines()
                    catalog = {f"{name}-{effort}": any(line.split("\t")[0] == f"{slug}-{effort}" for line in available)
                               for name, (p, slug, _) in subscriptions.CATALOG.items() if p == provider
                               for effort in subscriptions.EFFORTS}
                    passed = result.returncode == 0 and all(catalog.values())
                elif provider == "claude-subscription":
                    auth = json.loads(result.stdout)
                    passed = (result.returncode == 0 and auth.get("loggedIn") is True
                              and auth.get("authMethod") == "claude.ai" and auth.get("apiProvider") == "firstParty")
                    catalog = {"model_availability": "not exposed by auth status; later smoke required"}
                else:
                    passed = result.returncode == 0 and "chatgpt" in (result.stdout + result.stderr).lower()
                    catalog = {"model_availability": "native quota/catalog admission still required before submission"}
                checks[provider] = {"passed": passed, "exit_code": result.returncode,
                                    "executable_sha256": subscriptions.sha(exe), "catalog": catalog,
                                    "fresh_home": True, "fresh_cwd": True, "credential_copies": 0}
        except (OSError, ValueError, subprocess.TimeoutExpired, RuntimeError) as exc:
            checks[provider] = {"passed": False, "error_type": type(exc).__name__}
    return {"created_at": now(), "model_calls_issued": 0, "checks": checks,
            "passed": all(v["passed"] for v in checks.values()),
            "behavioral_memory_probes": "pending; require an explicitly started bounded run"}


def prepare_execution(prepared, output, deadline, max_trials, max_requests, max_tokens):
    """Convert a frozen plan into a bounded calibration session. Still sends no inference."""
    from datetime import UTC, datetime

    from .providers import Provider, ProviderError
    from .safety import SafetyError

    doc = json.loads((Path(prepared) / "plan.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in doc.items() if k != "plan_hash"}) != doc["plan_hash"]:
        raise ValueError("Reasoning plan hash mismatch")
    if doc["source_hash"] != source_hash() or doc["sandbox_hash"] != digest(readiness()):
        raise SafetyError("Source/runtime changed; prepare a new cohort")
    batch = Batch.from_dict(doc["batch"])
    if doc["rows_hash"] != digest(plan(batch)) or doc["task_hash"] != digest({t: TASKS[t].frozen() for t in batch.task_ids}):
        raise SafetyError("Task/row plan changed; prepare a new cohort")
    end = datetime.fromisoformat(deadline)
    if end.tzinfo is None:
        raise ValueError("deadline must include a timezone")
    seconds = (end - datetime.now(UTC)).total_seconds()
    if not 0 < seconds <= 8 * 3600:
        raise ValueError("Use an aware future deadline within eight hours")
    if not 1 <= max_trials <= len(plan(batch)) or not 3 <= max_requests <= 500 or not 100000 <= max_tokens <= 10000000:
        raise ValueError("Bound trials, requests (3..500), and tokens (100,000..10,000,000) explicitly")
    sample = plan(batch)[:max_trials]
    active = {r[role] for r in sample for role in ("leader", "worker") if r[role]}
    if max_requests <= 2 * len(active):
        raise ValueError("Request cap must cover two isolation probes per active configuration plus task calls")
    root = Path(output).resolve()
    if root.exists():
        raise ValueError("Execution output must be fresh")
    # Probe each selected physical model once; preserve exact requested effort in its identity.
    identities, cache = {}, {}
    for model in batch.models:
        key = (model.provider, model.model)
        if key not in cache:
            try:
                cache[key] = Provider(model).identity()
            except (ProviderError, OSError, ValueError) as exc:
                cache[key] = {"blocked": True, "reason": str(exc)}
        identities[model.id] = {**cache[key], "effort": model.effort}
    session = {"schema_version": 1, "profile": subscriptions.REASONING_PROFILE, "created_at": now(),
               "billing": "subscription-only", "source_hash": doc["source_hash"], "sandbox_hash": doc["sandbox_hash"],
               "machine": machine_info(), "identities": identities, "batches": [asdict(batch)],
               "design": "matrix", "isolation_profile": ISOLATION_VERSION, "max_trials": max_trials,
               "max_requests_per_route": max_requests, "max_tokens_per_route": max_tokens,
               "max_session_seconds": seconds, "deadline": deadline, "prior_usage": {},
               "parent_plan_hash": doc["plan_hash"], "concurrency": 1,
               "execution": "prepared only; no inference sent"}
    session["plan_hash"] = digest(session)
    root.mkdir(parents=True)
    write_json(root / "plan.json", session)
    write_json(root / "status.json", {"status": "prepared", "updated_at": now()})
    return session
