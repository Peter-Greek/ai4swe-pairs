"""Fail-closed execution gates. Preparing a plan never grants inference permission."""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .schema import digest, write_json

PERMIT_ENV = "AI4SWE_INFERENCE_PERMIT"


class SafetyError(RuntimeError):
    pass


def require_inference(model, now=None):
    value = os.environ.get(PERMIT_ENV)
    if not value:
        raise SafetyError("Model inference is locked. Prepare a guarded plan, then explicitly start it inside its approved time window.")
    try:
        path = Path(value)
        if not path.is_absolute() or path.stat().st_size > 100_000:
            raise SafetyError("Invalid inference permit path/size.")
        permit = json.loads(path.read_text(encoding="utf-8"))
        start, end = datetime.fromisoformat(permit["not_before"]), datetime.fromisoformat(permit["not_after"])
        clock = now or datetime.now(UTC)
        if start.tzinfo is None or end.tzinfo is None or end <= start or not start <= clock < end:
            raise SafetyError("Inference is outside the explicitly approved run window.")
        if permit.get("armed") is not True or permit.get("revoked") is not False:
            raise SafetyError("Inference permit is not armed or was revoked.")
        if permit.get("profile") in {"subscription-calibration-v1", "subscription-reasoning-v1"}:
            from .subscriptions import validate_profile
            validate_profile(model, permit)
        elif model.provider != "ollama" or model.key_env or model.base_url != "http://127.0.0.1:11580":
            raise SafetyError("This run only permits pinned local Ollama models on loopback; hosted calls are disabled.")
        if digest(asdict(model)) not in permit["allowed_models"]:
            raise SafetyError("This model/configuration is not authorized by the active plan.")
        if Path(permit["stop_file"]).exists():
            raise SafetyError("The run stop switch is set.")
        from .conductor import lease_reason
        reason = lease_reason(permit, clock)
        if reason:
            raise SafetyError("The AI conductor is unavailable: " + reason)
        ledger = json.loads(Path(permit["ledger"]).read_text(encoding="utf-8"))
        if ledger["unknown_usage"] or ledger["requests"] >= permit["max_requests"] or ledger["tokens"] >= permit["max_tokens"]:
            raise SafetyError("The shared inference budget is exhausted or native usage is unknown.")
        from .engine import source_hash
        if permit["source_hash"] != source_hash():
            raise SafetyError("Implementation changed after arming; inference has been stopped.")
        from .sandbox import readiness
        runtime = readiness(full=False)
        if permit["sandbox_hash"] != digest(runtime):
            raise SafetyError("Isolated runtime changed after arming; inference has been stopped.")
        return (end - clock).total_seconds()
    except (ValueError, KeyError, OSError) as exc:
        raise SafetyError("Missing or invalid inference permit; no model call was sent.") from exc


def begin_inference(model, max_output):
    remaining = require_inference(model)
    permit = json.loads(Path(os.environ[PERMIT_ENV]).read_text(encoding="utf-8"))
    path = Path(permit["ledger"])
    ledger = json.loads(path.read_text(encoding="utf-8"))
    if ledger.get("in_flight"):
        ledger["unknown_usage"] = True
        write_json(path, ledger)
        raise SafetyError("A previous model request did not finish accounting. No automatic retry is allowed.")
    overhead = permit.get('native_overhead_tokens', 0)
    if type(overhead) is not int or not 0 <= overhead <= 32768:
        raise SafetyError('Invalid native overhead reservation')
    native_turns = permit.get('native_max_turns', 1)
    if type(native_turns) is not int or not 1 <= native_turns <= 3:
        raise SafetyError('Invalid native turn reservation')
    reservation = (model.context + max_output + overhead) * native_turns
    if ledger["tokens"] + reservation > permit["max_tokens"]:
        raise SafetyError("The remaining shared token budget cannot cover this request's maximum context/output.")
    limit = permit.get('max_tokens_by_model', {}).get(model.id)
    prior = ledger.get('current_usage_by_model', {}).get(model.id, {}).get('conservative_charge', 0)
    if limit is not None and (type(limit) is not int or prior + reservation > limit):
        raise SafetyError('Per-model token allowance cannot cover the next full reservation')
    ledger["requests"] += 1
    ledger["in_flight"] = True
    ledger["reserved_tokens"] = reservation
    if permit.get("profile") in {"subscription-calibration-v1", "subscription-reasoning-v1"}:
        ledger["in_flight_model"] = model.id
        usage = ledger.setdefault("current_usage_by_model", {}).setdefault(
            model.id, {"requests": 0, "known_tokens": 0, "conservative_charge": 0, "unknown_calls": 0})
        usage["requests"] += 1
    write_json(path, ledger)
    return remaining


def finish_inference(input_tokens=None, output_tokens=None):
    permit = json.loads(Path(os.environ[PERMIT_ENV]).read_text(encoding="utf-8"))
    path = Path(permit["ledger"])
    ledger = json.loads(path.read_text(encoding="utf-8"))
    ledger["in_flight"] = False
    model_usage = ledger.get("current_usage_by_model", {}).get(ledger.get("in_flight_model"))
    if input_tokens is None or output_tokens is None:
        ledger["unknown_usage"] = True
        if model_usage is not None:
            model_usage["unknown_calls"] += 1
            model_usage["conservative_charge"] += ledger.get("reserved_tokens", 0)
    else:
        ledger["tokens"] += input_tokens + output_tokens
        if model_usage is not None:
            model_usage["known_tokens"] += input_tokens + output_tokens
            model_usage["conservative_charge"] += input_tokens + output_tokens
        if input_tokens + output_tokens > ledger.get("reserved_tokens", 0):
            ledger["unknown_usage"] = True
    write_json(path, ledger)


def abandon_inflight(path):
    """Charge a crashed/killed worker once before a cell permit is retired."""
    path = Path(path)
    ledger = json.loads(path.read_text(encoding='utf-8'))
    if ledger.get('in_flight'):
        ledger['in_flight'] = False
        ledger['unknown_usage'] = True
        mid = ledger.get('in_flight_model')
        if mid:
            usage = ledger.setdefault('current_usage_by_model', {}).setdefault(mid,
                {'requests': 0, 'known_tokens': 0, 'conservative_charge': 0, 'unknown_calls': 0})
            usage['unknown_calls'] += 1
            usage['conservative_charge'] += ledger.get('reserved_tokens', 0)
        write_json(path, ledger)
    return ledger


def validate_execution(batch):
    from .sandbox import readiness
    from .tasks import TASKS
    if batch.backend not in {"simulated", "vm"} and any(TASKS[t].domain != "coding" for t in batch.task_ids):
        raise SafetyError("Host browser/desktop automation is locked. Use a disposable VM for real UI trials.")
    if batch.backend == 'vm':
        if any(TASKS[t].domain != 'coding' and TASKS[t].suite != 'ui-1' for t in batch.task_ids):
            raise SafetyError('VM UI batches require versioned synthetic guest fixtures')
        if batch.mode != 'synthetic':
            from .vm_clients import session
            session()
    if any(TASKS[t].domain == "coding" for t in batch.task_ids):
        readiness(full=False)
    if batch.mode != "synthetic":
        if batch.backend not in {"wasi", "vm"}:
            raise SafetyError("Real model batches must explicitly use the read-only WASI sandbox backend.")
        for model in batch.models:
            require_inference(model)
