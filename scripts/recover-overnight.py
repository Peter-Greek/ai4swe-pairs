"""Explicit conductor recovery: immutable parent, standard resume, conservative global budgets.

This operational adapter never retries a completed/uncertain attempt. It copies
the frozen batch into a fresh epoch and uses the unchanged engine's resume API.
Missing native usage remains missing; admission budgets charge every previous
request its full context/output envelope. Every epoch still halts on new unknown
usage. A deliberate invocation may authorize a bounded sequence of different
remaining trial identities after terminal, budget-limited timeouts only.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
from pathlib import Path

from ai4swe import overnight
from ai4swe.engine import validate_manifest
from ai4swe.safety import PERMIT_ENV, SafetyError
from ai4swe.sandbox import sha
from ai4swe.schema import Batch


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def inspect_parent(document, parent):
    project, parent = Path(document["project"]).resolve(), Path(parent).resolve()
    if not parent.is_relative_to(project / "runs") or parent == project / "runs":
        raise SafetyError("Recovery parent must be a specific run inside this project.")
    snapshot = read(parent / "prepared-plan.json")
    if snapshot != json.loads(json.dumps(document)):
        raise SafetyError("Recovery must use the exact original reviewed plan.")
    if read(parent / "overnight-status.json")["status"] not in {"stopped", "error", "completed"}:
        raise SafetyError("Parent is not terminal; a live epoch must never be duplicated.")
    if (project / ".runtime" / "overnight.running").exists():
        raise SafetyError("A coordinator lock exists; recovery cannot take over another process.")
    permit_path = project / ".runtime" / "overnight-permit.json"
    if permit_path.exists() and read(permit_path).get("revoked") is not True:
        raise SafetyError("The previous permit has not been revoked.")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 11580))  # Requires the previous owned service to be gone.
    lineage = list(read(parent / "recovery-audit.json").get("lineage", [])) if (parent / "recovery-audit.json").exists() else []
    lineage.append(str(parent))
    if len(set(lineage)) != len(lineage):
        raise SafetyError("Recovery lineage repeats a run.")
    previous_bytes = 0
    for folder in lineage:
        folder = Path(folder).resolve()
        if not folder.is_relative_to(project / "runs"):
            raise SafetyError("Invalid recovery lineage location.")
        for file in folder.rglob("*"):
            if file.is_symlink():
                raise SafetyError("Recovery evidence may not contain symlinks.")
            if file.is_file():
                previous_bytes += file.stat().st_size
    requests, completed, evidence_hashes = [], [], {}
    for data in document["batches"]:
        batch = Batch.from_dict(data)
        directory = parent / batch.name
        if not directory.exists():
            continue
        manifest = read(directory / "manifest.json")
        validate_manifest(batch, manifest)
        if (directory / ".running").exists():
            raise SafetyError("A frozen batch still has a running lock.")
        rows = {row["run_id"]: row for row in manifest["rows"]}
        models = {m.id: m for m in batch.models}
        for attempt in sorted((directory / "attempts").iterdir()):
            if not attempt.is_dir():
                continue
            if attempt.name not in rows or not (attempt / "result.json").exists():
                raise SafetyError("An incomplete/unrecognized attempt must be investigated, never retried.")
            result, row = read(attempt / "result.json"), rows[attempt.name]
            if any(result[k] != row[k] for k in ("run_id", "task_id", "condition", "repeat")):
                raise SafetyError("Parent result identity mismatch.")
            completed.append({"batch": batch.name, "run_id": attempt.name, "success": result["success"]})
            pending = None
            trajectory = attempt / "trajectory.jsonl"
            for line in trajectory.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event["event"] == "model_request":
                    if pending is not None:
                        raise SafetyError("Multiple unresolved requests in one attempt cannot be reconciled.")
                    model, output = models[event["model_id"]], event["max_output_tokens"]
                    if not isinstance(output, int) or not 0 < output <= batch.limits.output_tokens:
                        raise SafetyError("Request envelope is missing or exceeds its frozen output limit.")
                    pending = {"batch": batch.name, "run_id": attempt.name, "model_id": model.id,
                               "budget_charge": model.context + output, "native_tokens": None}
                    requests.append(pending)
                elif event["event"] == "model_response":
                    if pending is None:
                        raise SafetyError("Native response has no recorded request.")
                    usage = event["usage"]
                    values = [usage.get("input_tokens"), usage.get("output_tokens")]
                    if all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in values):
                        pending["native_tokens"] = sum(values)
                        pending["budget_charge"] = max(pending["budget_charge"], sum(values))
                    pending = None
            for file in (attempt / "result.json", trajectory, directory / "manifest.json"):
                evidence_hashes[str(file.relative_to(parent))] = sha(file)
    ledger = read(parent / "usage-ledger.json")
    if ledger["requests"] > len(requests):
        raise SafetyError("Ledger contains requests absent from the preserved trajectories.")
    charge = sum(r["budget_charge"] for r in requests)
    limits = document["limits"]
    if (len(completed) >= limits["max_live_runs"] or len(requests) >= limits["max_model_requests"]
            or charge >= limits["max_total_native_tokens"] or previous_bytes >= limits["max_artifact_bytes"]):
        raise SafetyError("The original aggregate budget cannot admit another epoch.")
    return {"parent": str(parent), "lineage": lineage, "prior_completed_trials": completed,
            "prior_requests": len(requests), "prior_token_budget_charge": charge,
            "prior_known_native_tokens": sum(r["native_tokens"] or 0 for r in requests),
            "prior_unknown_requests": sum(r["native_tokens"] is None for r in requests),
            "request_accounting": requests, "parent_ledger_sha256": sha(parent / "usage-ledger.json"),
            "parent_evidence_sha256": evidence_hashes, "prior_artifact_bytes": previous_bytes,
            "accounting": "Admission charge is the full context/output envelope per historical request; missing native metrics remain missing. Completed attempts are copied unchanged and skipped by standard resume."}


def recover(plan_path, parent, confirmation):
    if confirmation != "CONTINUE_REMAINING_WITH_BOUNDED_BUDGET":
        raise SafetyError("Explicit conductor recovery confirmation is required.")
    document = overnight.read_plan(plan_path)
    overnight.validate_window(document)
    audit = inspect_parent(document, parent)
    original_write, original_run_batch, original_monitor = overnight.write_json, overnight.run_batch, overnight.monitor_reason
    original_service = overnight.OwnedOllama
    script, script_hash = Path(__file__).resolve(), sha(__file__)
    holder = {}

    def audited_write(path, value):
        if Path(path).name == "usage-ledger.json" and value == {"requests": 0, "tokens": 0, "unknown_usage": False}:
            value = {**value, "requests": audit["prior_requests"], "tokens": audit["prior_token_budget_charge"],
                     "prior_unknown_requests": audit["prior_unknown_requests"],
                     "prior_native_usage_complete": audit["prior_unknown_requests"] == 0,
                     "prior_budget_charge": audit["prior_token_budget_charge"],
                     "budget_token_semantics": "historical conservative admission charge plus newly reported native tokens"}
        if Path(path).name in {"overnight-permit.json", "overnight-active.json"}:
            value = {**value, "recovery_launcher": str(script), "recovery_launcher_sha256": script_hash}
        return original_write(path, value)

    class RecoveryService(original_service):
        def __init__(self, plan, output):
            super().__init__(plan, output)
            holder["service"] = self
            for data in document["batches"]:
                source = Path(audit["parent"]) / data["name"]
                if source.exists():
                    shutil.copytree(source, self.output / data["name"])
            original_write(self.output / "recovery-audit.json", {**audit, "launcher": str(script), "launcher_sha256": script_hash})
            shutil.copyfile(script, self.output / "recovery-launcher.py")

    def resume(batch, destination, *args, **kwargs):
        kwargs["resume"] = (Path(destination) / "manifest.json").exists()
        return original_run_batch(batch, destination, *args, **kwargs)

    def monitor(plan, output, stop, ledger):
        if sha(script) != script_hash:
            return "recovery-source-changed"
        current_bytes = sum(p.stat().st_size for p in Path(output).rglob("*") if p.is_file() and not p.is_symlink())
        if audit["prior_artifact_bytes"] + current_bytes >= document["limits"]["max_artifact_bytes"]:
            return "aggregate-artifact-budget"
        return original_monitor(plan, output, stop, ledger)

    overnight.write_json, overnight.run_batch, overnight.monitor_reason = audited_write, resume, monitor
    overnight.OwnedOllama = RecoveryService
    try:
        return overnight.run(plan_path, "START_OVERNIGHT")
    finally:
        if "service" in holder:
            holder["service"].close()
        project = Path(document["project"])
        lock, permit_path = project / ".runtime" / "overnight.running", project / ".runtime" / "overnight-permit.json"
        if lock.exists() and lock.read_text() == str(os.getpid()):
            permit = read(permit_path)
            permit["revoked"] = True
            original_write(permit_path, permit)
            lock.unlink()
        os.environ.pop(PERMIT_ENV, None)
        overnight.write_json, overnight.run_batch, overnight.monitor_reason = original_write, original_run_batch, original_monitor
        overnight.OwnedOllama = original_service


def timeout_eligible(document, output, previous_trials):
    previous = {(r["batch"], r["run_id"]) for r in previous_trials}
    uncertain = []
    for data in document["batches"]:
        for file in (Path(output) / data["name"] / "attempts").glob("*/result.json"):
            result = read(file)
            if (data["name"], result["run_id"]) in previous or result.get("token_usage_complete", True):
                continue
            uncertain.append((data, result))
    return len(uncertain) == 1 and all(
        result.get("status") == "error" and "TimeoutError" in (result.get("error") or "")
        and result.get("elapsed_seconds", 0) >= data["limits"]["seconds"]
        for data, result in uncertain)


def conduct_remaining(plan_path, parent, confirmation, max_epochs=1):
    if not 1 <= max_epochs <= 160:
        raise SafetyError("Conductor progression must be bounded to 1..160 epochs.")
    document = overnight.read_plan(plan_path)
    before = inspect_parent(document, parent)
    epochs = []
    for _ in range(max_epochs):
        result = recover(plan_path, parent, confirmation)
        epochs.append(result)
        if (result["status"] != "stopped" or result.get("reason") not in {"unknown-native-usage", "usage-budget-or-unknown-usage"}
                or len(epochs) >= max_epochs):
            break
        if not timeout_eligible(document, result["output"], before["prior_completed_trials"]):
            return {**result, "epochs": epochs, "progression_stopped": "Non-timeout/ambiguous failure needs deliberate review."}
        try:
            after = inspect_parent(document, result["output"])
        except (SafetyError, OSError, ValueError) as error:
            return {**result, "epochs": epochs, "progression_stopped": str(error)}
        if len(after["prior_completed_trials"]) <= len(before["prior_completed_trials"]):
            return {**result, "epochs": epochs, "progression_stopped": "No new terminal trial; no restart is permitted."}
        parent, before = result["output"], after
    return {**epochs[-1], "epochs": epochs}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--parent", required=True)
    parser.add_argument("--confirm")
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--epochs", type=int, default=1, help="explicit upper bound for advancing different trials after terminal timeouts; never request retries")
    args = parser.parse_args()
    if args.inspect:
        result = inspect_parent(overnight.read_plan(args.plan), args.parent)
    else:
        result = conduct_remaining(args.plan, args.parent, args.confirm, args.epochs)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
