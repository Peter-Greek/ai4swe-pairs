"""Exactly one guarded remote completion. Candidate code is never imported here."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import psutil

from . import compact_audit, compact_protocol, engine, subscriptions, vm_clients
from .providers import Provider, ProviderError
from .safety import PERMIT_ENV, SafetyError, abandon_inflight
from .schema import Model, digest, write_json


def execute(packet_path):
    packet_path = Path(packet_path).resolve()
    packet = json.loads(packet_path.read_text())
    folder = packet_path.parent
    model = Model(**packet["model"])
    if packet["source_hash"] != engine.source_hash():
        raise SafetyError("Worker source drift; no inference")
    write_json(folder / "worker.json", {"pid": os.getpid(), "created": psutil.Process().create_time()})
    os.environ[vm_clients.VM_ENV] = packet["vm_session"]
    os.environ[vm_clients.QUOTA_ENV] = "80"
    permit = {
        "profile": subscriptions.REASONING_PROFILE,
        "billing": "subscription-only",
        "isolation_profile": "stateless-cli-v1",
        "armed": True,
        "revoked": False,
        "not_before": packet["not_before"],
        "not_after": packet["not_after"],
        "source_hash": packet["source_hash"],
        "sandbox_hash": packet["sandbox_hash"],
        "allowed_models": [digest(asdict(model))],
        "cli_identities": {model.id: packet["identity"]},
        "ledger": str(folder / "ledger.json"),
        "cli_runs": str(folder / "cli"),
        "stop_file": packet["stop_file"],
        "max_requests": 1,
        "max_requests_by_model": {model.id: 1},
        "max_tokens": packet["reservation"],
        "max_tokens_by_model": {model.id: packet["reservation"]},
        "native_call_seconds": packet.get("native_seconds", 240),
        "native_overhead_tokens": 32768,
        "native_max_turns": 3,
        "codex_quota_ceiling": 80,
        "controller_owner": packet["controller_owner"],
        "controller_heartbeat": packet["controller_heartbeat"],
        "native_unit": packet["native_unit"],
    }
    if packet.get("thinking") == "off":
        permit["thinking"] = "off"  # exploratory Haiku probe only
    write_json(folder / "permit.json", permit)
    write_json(
        folder / "ledger.json", {"requests": 0, "tokens": 0, "unknown_usage": False, "in_flight": False}
    )
    os.environ[PERMIT_ENV] = str(folder / "permit.json")
    started = time.monotonic()
    result = {
        "status": "unknown",
        "value": None,
        "reply": None,
        "error": None,
        "error_kind": None,
        "stage": packet["stage"],
        "model_id": model.id,
    }
    try:
        remaining = (datetime.fromisoformat(packet["not_after"]) - datetime.now(UTC)).total_seconds()
        reply = Provider(model).complete(
            packet["messages"], packet["max_output"], min(packet.get("native_seconds", 240), remaining), packet["seed"]
        )
        result["reply"] = asdict(reply)
        if reply.input_tokens is None or reply.output_tokens is None:
            raise SafetyError("Missing terminal usage")
        if reply.output_tokens > packet["max_output"]:
            result.update(
                status="model_failure",
                error_kind="output_limit",
                error="Observed native output ceiling exceeded",
            )
        else:
            result.update(status="complete", value=compact_protocol.decode(
                reply.text, packet["stage"], packet.get("plan_chars", compact_protocol.PLAN_CHARS)))
    except ProviderError as exc:
        result["error"] = str(exc)
        files = sorted(folder.glob("cli/*/native.json"), key=lambda p: p.stat().st_mtime)
        if files:
            native = json.loads(files[-1].read_text())
            result["security_event"] = compact_audit.executed_native(model.provider, native["stdout"])
        if exc.delivery == "not-sent":
            result.update(status="not_sent", error_kind="preflight")
        elif exc.native_usage is not None:
            files = sorted(folder.glob("cli/*/native.json"), key=lambda p: p.stat().st_mtime)
            native = json.loads(files[-1].read_text()) if files else {}
            if compact_audit.denied_only(model.provider, native.get("stdout", "")):
                result.update(status="model_failure", error_kind="denied_native_action")
            elif files and compact_audit.text_only(model.provider, native["stdout"]):
                result.update(status="model_failure", error_kind="output_format")
            else:
                result.update(status="attention", error_kind="unverified_native_event")
    except (ValueError, TypeError, KeyError) as exc:
        result.update(
            status="model_failure", error_kind="output_format", error=type(exc).__name__ + ": " + str(exc)
        )
    except BaseException as exc:
        result.update(error_kind=type(exc).__name__, error=str(exc))
    finally:
        write_json(folder / "permit.json", {**permit, "armed": False, "revoked": True})
        ledger = abandon_inflight(folder / "ledger.json")
        usage = ledger.get("current_usage_by_model", {}).get(model.id, {})
        unknown = bool(ledger.get("unknown_usage") or ledger.get("in_flight"))
        if unknown:
            result["status"] = "unknown"
        elif not ledger.get("requests") and result["status"] == "unknown":
            result.update(status="not_sent", error_kind="not_dispatched")
        result.update(
            known_tokens=usage.get("known_tokens", 0),
            charge=usage.get("conservative_charge", 0),
            unknown=unknown,
            requests=0 if result["status"] == "not_sent" else usage.get("requests", 0),
            seconds=time.monotonic() - started,
            finished_at=engine.now(),
            permit_revoked=True,
        )
        write_json(folder / "outcome.json", result)
        os.environ.pop(PERMIT_ENV, None)
    return result
