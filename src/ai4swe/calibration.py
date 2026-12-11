"""Small, serial, subscription-only calibration sessions with separate pilot cohorts."""
from __future__ import annotations

import csv
import json
import os
import statistics
import threading
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import subscriptions
from .engine import machine_info, now, run_batch, source_hash
from .providers import Provider, ProviderError
from .safety import PERMIT_ENV, SafetyError
from .sandbox import readiness
from .schema import Batch, Limits, digest, plan, write_json


def prior_usage(parents):
    """Carry reviewed, terminal diagnostic submissions forward, keeping unknowns explicit."""
    routes, sources = {}, {}
    roots = [Path(p).resolve() for p in parents or []]
    if len(set(roots)) != len(roots):
        raise ValueError("Duplicate prior calibration roots would double count usage")
    def collect(path, expected=None):
        path = Path(path).resolve()
        fingerprint = subscriptions.sha(path)
        if expected and expected != fingerprint:
            raise SafetyError("Prior ledger changed after its snapshot")
        if str(path) in sources:
            if sources[str(path)]["sha256"] != fingerprint:
                raise SafetyError("Conflicting prior ledger snapshots")
            return
        state = json.loads(path.read_text(encoding="utf-8"))
        permit = json.loads(path.with_name("permit.json").read_text(encoding="utf-8"))
        if state.get("in_flight") or permit.get("armed") or not permit.get("revoked"):
            raise SafetyError("Prior calibration is not quiescent/revoked")
        if "current_usage_by_model" in state:
            increments = state["current_usage_by_model"]
        else:
            prior = state.get("prior_reviewed_usage", {})
            count = state["requests"] - prior.get("requests", 0)
            known = state["tokens"] - prior.get("conservative_charge", 0)
            if count < 0 or known < 0:
                raise SafetyError("Prior ledger has invalid carried-forward counters")
            unknown = int(bool(state["unknown_usage"]))
            increments = {path.parent.name: {"requests": count, "known_tokens": known,
                                            "conservative_charge": known + unknown * state.get("reserved_tokens", 0),
                                            "unknown_calls": unknown}}
        sources[str(path)] = {"path": str(path), "sha256": fingerprint, "state": state,
                              "incremental_usage_by_model": increments}

    for parent in roots:
        if not (parent / "completion.json").exists():
            raise ValueError("Prior calibration must have completed process cleanup")
        plan = json.loads((parent / "plan.json").read_text(encoding="utf-8"))
        for entry in plan.get("prior_usage", {}).get("evidence", []):
            collect(entry["path"], entry["sha256"])
        for path in sorted(parent.glob("controls/*/ledger.json")):
            collect(path)
    for entry in sources.values():
        for mid, usage in entry["incremental_usage_by_model"].items():
            group = routes.setdefault(mid, {"requests": 0, "known_tokens": 0,
                                            "conservative_charge": 0, "unknown_calls": 0})
            for key in group:
                group[key] += usage[key]
    return {"routes": routes, "evidence": list(sources.values())} if roots else {}


def prepare(output, selected=None, repeats=2, task_ids=None, parents=None, design="solo", turns=16,
            sampling="full", seconds=900, deadline=None):
    root = Path(output).resolve()
    if root.exists():
        raise ValueError("Choose a fresh calibration output directory; previous results are immutable")
    selected = selected or ["terra", "haiku", "hydrogen"]
    task_ids = task_ids or ["code-clamp", "code-intervals"]
    available = {m.id: m for m in subscriptions.models()}
    if not selected or len(set(selected)) != len(selected) or set(selected) - available.keys():
        raise ValueError("Select unique providers from terra, haiku, hydrogen")
    batches = [Batch("subscription-" + mid, (available[mid],), tuple(task_ids), repeats=repeats,
                     backend="wasi", limits=Limits(seconds=seconds, verification_seconds=30, tokens=200000,
                                                   turns=turns, tool_calls=12, output_tokens=1600))
               for mid in selected]
    if design not in {"solo", "matrix"}:
        raise ValueError("Calibration design must be solo or matrix")
    if design == "matrix":
        if len(selected) < 2:
            raise ValueError("Matrix calibration needs at least two providers")
        batches = [Batch("subscription-matrix", tuple(available[mid] for mid in selected), tuple(task_ids),
                         repeats=repeats, backend="wasi", limits=batches[0].limits, sampling=sampling)]
    elif sampling != "full":
        raise ValueError("coverage sampling requires a matrix design")
    if deadline:
        end = datetime.fromisoformat(deadline)
        if end.tzinfo is None or end <= datetime.now(UTC):
            raise ValueError("deadline must be timezone-aware and in the future")
        deadline = end.isoformat()
    # Batch.read's domain check also runs for all future saved configurations.
    batches = [Batch.from_dict(asdict(batch)) for batch in batches]
    runtime = readiness(full=True)
    identities = {}
    for model in (available[mid] for mid in selected):
        try:
            identities[model.id] = Provider(model).identity()
        except (ProviderError, OSError, ValueError) as exc:
            identities[model.id] = {"blocked": True, "reason": str(exc)}
    document = {"schema_version": 1, "profile": subscriptions.PROFILE, "created_at": now(),
                "billing": "subscription-only", "source_hash": source_hash(), "sandbox_hash": digest(runtime),
                "machine": machine_info(), "identities": identities,
                "batches": [asdict(b) for b in batches], "design": design,
                "max_requests_per_route": 100 if design == "matrix" else 40,
                "max_tokens_per_route": 2000000 if design == "matrix" else 800000,
                "max_session_seconds": 3 * 3600,
                "deadline": deadline,
                "prior_usage": prior_usage(parents),
                "execution": "prepared only; no inference sent", "concurrency": 1}
    document["plan_hash"] = digest(document)
    root.mkdir(parents=True)
    write_json(root / "plan.json", document)
    write_json(root / "status.json", {"status": "prepared", "updated_at": now()})
    return document


def read_plan(root):
    doc = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in doc.items() if k != "plan_hash"}) != doc.get("plan_hash"):
        raise ValueError("Calibration plan hash mismatch")
    if doc["source_hash"] != source_hash() or doc["sandbox_hash"] != digest(readiness(full=True)):
        raise SafetyError("Source/runtime changed since preparation; preserve this cohort and prepare a new one")
    return doc


def _permit(root, doc, batch, clock):
    route = root / "controls" / (batch.name if len(batch.models) > 1 else batch.models[0].id)
    route.mkdir(parents=True, exist_ok=False)
    permit = {"profile": doc["profile"], "billing": "subscription-only", "armed": True, "revoked": False,
              "isolation_profile": doc.get("isolation_profile"),
              "not_before": clock.isoformat(),
              "not_after": min(clock + timedelta(seconds=doc["max_session_seconds"]),
                               datetime.fromisoformat(doc["deadline"]) if doc.get("deadline") else
                               clock + timedelta(seconds=doc["max_session_seconds"])).isoformat(),
              "allowed_models": [digest(asdict(m)) for m in batch.models],
              "cli_identities": {m.id: doc["identities"][m.id] for m in batch.models},
              "cli_runs": str(root / "cli"), "stop_file": str(root / "STOP"),
              "ledger": str(route / "ledger.json"), "source_hash": doc["source_hash"],
              "sandbox_hash": doc["sandbox_hash"], "max_requests": doc["max_requests_per_route"],
              "max_tokens": doc["max_tokens_per_route"]}
    prior = {"requests": 0, "known_tokens": 0, "conservative_charge": 0, "unknown_calls": 0}
    for model in batch.models:
        model_prior = doc.get("prior_usage", {}).get("routes", {}).get(model.id, {})
        for key in prior:
            prior[key] += model_prior.get(key, 0)
    write_json(route / "ledger.json", {"requests": prior.get("requests", 0),
                                       "tokens": prior.get("conservative_charge", 0),
                                       "prior_reviewed_usage": prior,
                                       "unknown_usage": False, "in_flight": False})
    write_json(route / "permit.json", permit)
    return route / "permit.json"


def run(output, smoke_only=False, progress=None):
    root = Path(output).resolve()
    doc = read_plan(root)
    if (root / "execution.json").exists():
        raise ValueError("This calibration has already been attempted; no automatic retry/resubmission")
    if (root / "STOP").exists():
        raise SafetyError("Calibration stop switch is set")
    clock = datetime.now(UTC)
    deadline = datetime.fromisoformat(doc["deadline"]) if doc.get("deadline") else None
    if deadline and clock >= deadline:
        raise SafetyError("Calibration deadline has expired")
    with (root / "execution.json").open("x", encoding="utf-8") as handle:
        json.dump({"started_at": clock.isoformat(), "smoke_only": smoke_only}, handle)
    start = time.monotonic()
    prior_permit = os.environ.get(PERMIT_ENV)
    routes = {}
    permits = []
    watcher_done = threading.Event()

    def deadline_watch():
        remaining = (deadline - datetime.now(UTC)).total_seconds()
        if not watcher_done.wait(max(0, remaining)):
            (root / "STOP").write_text("Fixed study deadline reached\n", encoding="utf-8")

    watcher = threading.Thread(target=deadline_watch, daemon=True) if deadline else None
    if watcher:
        watcher.start()
    try:
        for raw in doc["batches"]:
            batch = Batch.from_dict(raw)
            sample = plan(batch)[:doc.get("max_trials", len(plan(batch)))]
            active_ids = {r[role] for r in sample for role in ("leader", "worker") if r[role]}
            active_models = [m for m in batch.models if m.id in active_ids]
            route_id = batch.name if len(batch.models) > 1 else batch.models[0].id
            if (root / "STOP").exists() or time.monotonic() - start >= doc["max_session_seconds"]:
                break
            blocked = {m.id: doc["identities"][m.id]["reason"] for m in active_models
                       if doc["identities"][m.id].get("blocked")}
            if blocked:
                routes[route_id] = {"status": "blocked", "reason": str(blocked)}
                if progress:
                    progress(route_id, routes[route_id])
                continue
            permit = _permit(root, doc, batch, clock)
            permits.append(permit)
            os.environ[PERMIT_ENV] = str(permit)
            write_json(root / "status.json", {"status": "smoke", "provider": route_id, "updated_at": now()})
            try:
                smokes = {}
                for model in active_models:
                    if doc["profile"] == subscriptions.REASONING_PROFILE:
                        from .isolation import memory_canary
                        smokes[model.id] = memory_canary(model, Provider(model), root)
                        continue
                    reply = Provider(model).complete([
                        {"role": "system", "content": "Return exactly the JSON requested. No tools."},
                        {"role": "user", "content": 'Return {"type":"done","summary":"subscription-smoke-ok"}.'}],
                        128, 120, 680)
                    write_json(root / (model.id + "-smoke.json"), asdict(reply))
                    if json.loads(reply.text) != {"type": "done", "summary": "subscription-smoke-ok"}:
                        raise ProviderError("Unexpected subscription smoke response; pilot not admitted")
                    if reply.input_tokens is None or reply.output_tokens is None:
                        raise ProviderError("Native token counters missing; pilot not admitted")
                    smokes[model.id] = {"seconds": reply.seconds, "reported_model": reply.model or None}
                routes[route_id] = {"status": "smoke_passed", "smokes": smokes}
                if progress:
                    progress(route_id, routes[route_id])
                if not smoke_only:
                    cancel = threading.Event()

                    def update(result, count, total, permit=permit, route_id=route_id, cancel=cancel):
                        ledger = json.loads((permit.parent / "ledger.json").read_text(encoding="utf-8"))
                        state = {"status": "running", "provider": route_id, "completed": count, "planned": total,
                                 "last_result": {k: result[k] for k in ("run_id", "status", "success")},
                                 "updated_at": now()}
                        write_json(root / "status.json", state)
                        if progress:
                            progress(route_id, state)
                        if ledger["unknown_usage"] or (root / "STOP").exists() or count >= doc.get("max_trials", total + 1):
                            cancel.set()

                    results = run_batch(batch, root / "batches" / route_id, cancel=cancel, progress=update)
                    routes[route_id].update({"status": "pilot_complete" if not cancel.is_set() else "stopped",
                                             "completed": len(results), "successes": sum(r["success"] for r in results)})
                    if (len(results) == doc.get("max_trials") and not (root / "STOP").exists()
                            and not json.loads((permit.parent / "ledger.json").read_text())["unknown_usage"]):
                        routes[route_id]["status"] = "bounded_sample_complete"
            except (ProviderError, SafetyError, OSError, ValueError) as exc:
                routes[route_id] = {"status": "failed", "reason": str(exc), "retry": False}
                if progress:
                    progress(route_id, routes[route_id])
            finally:
                content = json.loads(permit.read_text(encoding="utf-8"))
                write_json(permit, {**content, "armed": False, "revoked": True})
    finally:
        watcher_done.set()
        if watcher:
            watcher.join(timeout=2)
        if prior_permit is None:
            os.environ.pop(PERMIT_ENV, None)
        else:
            os.environ[PERMIT_ENV] = prior_permit
        write_json(root / "completion.json", {"finished_at": now(), "elapsed_seconds": time.monotonic() - start,
                                               "routes": routes, "billing": "subscription-only"})
        write_json(root / "status.json", {"status": "finished", "routes": routes, "updated_at": now()})
    return summarize(root)


def summarize(output):
    root = Path(output).resolve()
    trials = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(root.glob("batches/*/attempts/*/result.json"))]

    def stats(values):
        return {"n": len(values), "mean": statistics.mean(values), "median": statistics.median(values),
                "min": min(values), "max": max(values),
                "sample_stdev": statistics.stdev(values) if len(values) > 1 else None} if values else {"n": 0}

    groups = {}
    for result in trials:
        key = result["condition"]
        group = groups.setdefault(key, [])
        group.append(result)
    model_calls = []
    for path in sorted(root.glob("batches/*/attempts/*/trajectory.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event.get("event") == "model_response":
                usage = event["usage"]
                native = usage.get("native_turn_seconds")
                if native is None:
                    native = usage.get("native_service_seconds")
                model_calls.append({"run_id": path.parent.name, "model_id": event["model_id"],
                                    "role": event["role"], **usage,
                                    "outside_native_duration_seconds": (max(0, usage["seconds"] - native)
                                                                         if native is not None else None)})
    completion = root / "completion.json"
    routes = json.loads(completion.read_text(encoding="utf-8")).get("routes", {}) if completion.exists() else {}
    summary = {"evidence_kind": "pilot", "billing": "subscription-only", "routes": routes,
               "trials": len(trials),
               "successes": sum(t["success"] for t in trials), "groups": {
                   k: {"successes": sum(t["success"] for t in v), "completed": len(v),
                       "wall_seconds": stats([t["elapsed_seconds"] for t in v]),
                       "verification_seconds": stats([t["verification_seconds"] for t in v
                                                       if t["verification_seconds"] is not None]),
                       "tokens": stats([t["tokens"] for t in v if t["tokens"] is not None])}
                   for k, v in groups.items()},
               "by_task": {f"{k}/{task}": {"successes": sum(t["success"] for t in v if t["task_id"] == task),
                                            "wall_seconds": stats([t["elapsed_seconds"] for t in v if t["task_id"] == task])}
                           for k, v in groups.items() for task in sorted({t["task_id"] for t in v})},
               "model_calls": {mid: {"wall_seconds": stats([c["seconds"] for c in model_calls if c["model_id"] == mid]),
                                      "outside_native_duration_seconds": stats([c["outside_native_duration_seconds"]
                                          for c in model_calls if c["model_id"] == mid
                                          and c["outside_native_duration_seconds"] is not None])}
                               for mid in sorted({c["model_id"] for c in model_calls})},
               "ledgers": {p.parent.name: json.loads(p.read_text(encoding="utf-8"))
                           for p in sorted(root.glob("controls/*/ledger.json"))},
               "limits": ["Small calibration, not a scored benchmark or a model ranking.",
                          "Hosted model compute is remote. Wall time includes this PC's CLI, network and WASI overhead.",
                          "Seed, temperature and hard output-token ceilings are not exposed consistently by these CLIs.",
                          "No API-price dollar estimate represents subscription usage."]}
    write_json(root / "summary.json", summary)
    if model_calls:
        fields = list(model_calls[0])
        with (root / "model-calls.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(model_calls)
    lines = ["# Subscription calibration", "", f"Pilot trials: {len(trials)}; workflow successes: {summary['successes']}.",
             "Billing policy: included subscription usage only. Execution is serial. No local model is loaded.", "",
             "| Condition | Successes | Mean wall seconds | Median | Range | Mean verification seconds |",
             "| --- | ---: | ---: | ---: | --- | ---: |"]
    for name, group in summary["groups"].items():
        wall, verify = group["wall_seconds"], group["verification_seconds"]
        verification = f"{verify['mean']:.2f}" if verify["n"] else "unknown"
        lines.append(f"| {name} | {group['successes']}/{group['completed']} | {wall['mean']:.2f} | "
                     f"{wall['median']:.2f} | {wall['min']:.2f}–{wall['max']:.2f} | {verification} |")
    lines += ["", "## Account routes", ""] + [f"- {mid}: {route['status']}. {route.get('reason', '')}" for mid, route in routes.items()]
    lines += ["", "## Interpretation", ""] + [f"- {item}" for item in summary["limits"]]
    lines += ["- Native CLI duration and total transport time are separate fields. Their difference includes startup, preflight and client work; it is not pure network time.",
              "- Google and Codex JSON do not attest the resolved model. Requested IDs are recorded separately; absent actual IDs stay missing.",
              "- Request limits count CLI submissions. Internal client retries are not fully observable; this harness never resubmits a failed call.",
              "", "Machine, CLI versions, binary hashes and configuration are in [plan.json](plan.json).",
              "Results and source snapshots are under `batches/`; private native CLI evidence is under `cli/`.", ""]
    (root / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return summary
