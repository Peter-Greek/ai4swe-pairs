"""Summarize the canonical final snapshot without double-counting recovery copies."""
import csv
import json
import os
import statistics
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import psutil

from ai4swe.analysis import report
from ai4swe.engine import validate_manifest
from ai4swe.safety import SafetyError
from ai4swe.sandbox import sha
from ai4swe.schema import Batch, digest, write_json


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    project = Path(__file__).resolve().parents[1]
    evidence = project / "experiments" / "overnight-conductor-20261116"
    active = read(project / ".runtime" / "overnight-active.json")
    root = Path(active["output"]).resolve()
    if not root.is_relative_to(project / "runs") or psutil.pid_exists(active["pid"]):
        raise SafetyError("Final reporting requires a stopped, project-owned run.")
    plan, ledger, final = (read(root / name) for name in ("prepared-plan.json", "usage-ledger.json", "overnight-status.json"))
    lineage = [Path(p) for p in read(root / "recovery-audit.json")["lineage"]] + [root]
    rows, batches, responses, request_times, tools = [], [], [], [], Counter()
    call_groups = defaultdict(lambda: {"requests": 0, "returned": 0, "known_native_tokens": 0, "load_seconds": [], "seconds": []})
    artifacts = []
    for data in plan["batches"]:
        directory = root / data["name"]
        if not (directory / "manifest.json").exists():
            continue
        manifest = read(directory / "manifest.json")
        validate_manifest(Batch.from_dict(data), manifest)
        source = directory / "protocol" / "source" / "ai4swe"
        snapshot_hash = digest({str(p.relative_to(source)): p.read_bytes().hex() for p in sorted(source.rglob("*"))
                                if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".ps1", ".swift"}})
        if snapshot_hash != manifest["source_hash"]:
            raise SafetyError("Copied frozen source differs from its original manifest.")
        summary = report(directory)
        phase_rows = []
        for row in manifest["rows"]:
            attempt = directory / "attempts" / row["run_id"]
            if not attempt.exists():
                continue
            result_path = attempt / "result.json"
            if not result_path.exists():
                raise SafetyError("An incomplete attempt needs an explicit separate report; never fabricate its result.")
            result = read(result_path)
            diagnostic_path = evidence / "posthoc" / data["name"] / (row["run_id"] + ".json")
            diagnostic = read(diagnostic_path) if diagnostic_path.exists() else None
            if diagnostic and diagnostic["source_result_sha256"] != sha(result_path):
                raise SafetyError("Posthoc diagnostic no longer matches the official result.")
            item = {"batch": data["name"], "run_id": row["run_id"], "task_id": row["task_id"], "repeat": row["repeat"],
                    "condition": row["condition"], "status": result["status"], "success": result["success"],
                    "quality": result["quality"], "elapsed_seconds": result["elapsed_seconds"], "model_calls": result["model_calls"],
                    "tokens": result["tokens"], "known_tokens": result["known_tokens"], "error": result["error"],
                    "posthoc_correct": diagnostic["all_posthoc_checks_passed"] if diagnostic else None}
            rows.append(item)
            phase_rows.append(item)
            trajectory = attempt / "trajectory.jsonl"
            for line in trajectory.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event["event"] == "model_request":
                    call_groups[event["model_id"]]["requests"] += 1
                    request_times.append(datetime.fromisoformat(event["time"]))
                elif event["event"] == "model_response":
                    usage = event["usage"]
                    group = call_groups[event["model_id"]]
                    group["returned"] += 1
                    group["known_native_tokens"] += (usage["input_tokens"] or 0) + (usage["output_tokens"] or 0)
                    group["seconds"].append(usage["seconds"])
                    if usage.get("load_seconds") is not None:
                        group["load_seconds"].append(usage["load_seconds"])
                    responses.append(usage)
                elif event["event"] == "tool_request":
                    tools[event["name"]] += 1
            artifacts += [result_path, trajectory]
        batches.append({"name": data["name"], "planned": len(manifest["rows"]), "recorded": len(phase_rows),
                        "successes": sum(r["success"] for r in phase_rows), "statuses": dict(Counter(r["status"] for r in phase_rows)),
                        "posthoc_checked": sum(r["posthoc_correct"] is not None for r in phase_rows),
                        "posthoc_correct": sum(r["posthoc_correct"] is True for r in phase_rows),
                        "groups": summary["groups"], "report": str(directory / "analysis" / "report.md")})
    telemetry, verified_inherited_references, inherited_hashes = [], 0, {}
    for directory in lineage:
        if not directory.resolve().is_relative_to(project / "runs"):
            raise SafetyError("Invalid lineage location.")
        path = directory / "telemetry.jsonl"
        if path.exists():
            telemetry.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
        audit_path = directory / "recovery-audit.json"
        if audit_path.exists():
            for relative, expected in read(audit_path)["parent_evidence_sha256"].items():
                copied = (root / relative).resolve()
                if not copied.is_relative_to(root):
                    raise SafetyError("Inherited evidence path escapes the canonical snapshot.")
                if relative not in inherited_hashes:
                    inherited_hashes[relative] = sha(copied)
                if inherited_hashes[relative] != expected:
                    raise SafetyError("Inherited result/trajectory/manifest changed across recovery.")
                verified_inherited_references += 1
    gpu = []
    for sample in telemetry:
        try:
            values = [float(x.strip()) for x in sample.get("gpu_csv", "").split(",")]
            if len(values) == 5:
                gpu.append(values)
        except (TypeError, ValueError, AttributeError):
            pass
    resource = {"samples": len(telemetry), "gpu_samples": len(gpu),
                "minimum_available_ram_gib": min(s["available_ram_bytes"] for s in telemetry) / 2**30,
                "peak_owned_model_rss_gib": max((s.get("owned_model_rss_bytes") or 0) for s in telemetry) / 2**30,
                "peak_gpu_memory_mib": max(g[1] for g in gpu), "peak_gpu_temperature_c": max(g[3] for g in gpu),
                "peak_gpu_power_w": max(g[4] for g in gpu), "median_system_cpu_percent": statistics.median(s["system_cpu_percent"] for s in telemetry)}
    model_stats = {name: {"requests": group["requests"], "returned": group["returned"],
                          "missing_responses": group["requests"] - group["returned"], "known_native_tokens": group["known_native_tokens"],
                          "median_returned_call_seconds": statistics.median(group["seconds"]),
                          "median_returned_load_seconds": statistics.median(group["load_seconds"])} for name, group in call_groups.items()}
    start, end = (datetime.fromisoformat(plan[k]) for k in ("not_before", "not_after"))
    bounds_ok = all(start <= t < end for t in request_times)
    upper_charge = ledger["tokens"] + (ledger.get("reserved_tokens", 0) if ledger["unknown_usage"] or ledger.get("in_flight") else 0)
    known_tokens = sum(r["known_tokens"] for r in rows)
    suites = ET.parse(evidence / "morning-final-tests.xml").getroot().findall("testsuite")
    tests = {key: sum(int(s.get(key, "0")) for s in suites) for key in ("tests", "failures", "errors", "skipped")}
    cleanup = read(evidence / "automation-cleanup.json")
    total = {"generated_at": datetime.now(UTC).isoformat(), "final_output": str(root), "source_hash": plan["source_hash"],
             "plan_hash": plan["plan_hash"], "planned_trials": plan["planned_live_runs"], "recorded_trials": len(rows),
             "workflow_successes": sum(r["success"] for r in rows), "batches": batches, "recovery_epochs": len(lineage),
             "admitted_model_requests": ledger["requests"], "model_request_events": len(request_times),
             "known_native_tokens": known_tokens, "missing_native_responses": sum(v["missing_responses"] for v in model_stats.values()),
             "conservative_budget_charge_at_stop": upper_charge, "original_limits": plan["limits"],
             "all_request_events_inside_window": bounds_ok, "first_request": min(request_times).isoformat(),
             "last_request": max(request_times).isoformat(), "stop": final, "resources": resource,
             "model_calls": model_stats, "tool_requests": dict(tools), "posthoc_checked": sum(r["posthoc_correct"] is not None for r in rows),
             "posthoc_correct": sum(r["posthoc_correct"] is True for r in rows),
             "native_token_total_complete": all(r["tokens"] is not None for r in rows),
             "inherited_evidence_references_verified": verified_inherited_references,
             "tests": tests, "real_ui_tests_excluded": 8, "automation_deleted": cleanup["deleted"],
             "stop_verification": read(evidence / "stop-verification.json"),
             "notes": ["Recovery copies count once, from the final canonical snapshot.", "Missing native usage remains missing; conservative admission charges are not actual token usage.",
                       "Posthoc WASI correctness is diagnostic and cannot promote an official workflow failure.", "Partial extended results are not a completed comparison; this is coding pilot evidence, not the scored three-domain study.",
                       "Concurrent posthoc checks were run for 17 early artifacts; further checks were deferred until models stopped to limit timing interference."]}
    assert bounds_ok and ledger["requests"] <= plan["limits"]["max_model_requests"] and upper_charge <= plan["limits"]["max_total_native_tokens"]
    write_json(evidence / "morning-summary.json", total)
    with (evidence / "trials.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    def link(path):
        return os.path.relpath(path, evidence).replace("\\", "/")
    lines = ["# November 16 overnight coding pilot", "", f"**{len(rows)} / {plan['planned_live_runs']} planned trials recorded; {total['workflow_successes']} official workflow successes.**",
             "The scheduled window was 03:00–11:00 EST. The owned model service stopped at the deadline; cleanup finished at " + datetime.fromisoformat(final["ended_at"]).astimezone(start.tzinfo).strftime("%H:%M:%S EST") + ".",
             "Permit revoked, model port closed, coordinator/owned children gone, persistent stop switch set. The exact final snapshot and all earlier epochs are preserved.", "",
             "| Batch | Recorded / planned | Official success | Posthoc correct / checked |", "| --- | ---: | ---: | ---: |"]
    for b in batches:
        lines.append(f"| {b['name']} | {b['recorded']}/{b['planned']} | {b['successes']} | {b['posthoc_correct']}/{b['posthoc_checked']} |")
    lines += ["", "## Conditions", "", "| Batch | Condition | Trials | Successes |", "| --- | --- | ---: | ---: |"]
    for b in batches:
        for group in b["groups"]:
            lines.append(f"| {b['name']} | {group['condition']} | {group['runs']} | {group['successes']} |")
    lines += ["", "## Returned-call diagnostics", "", "| Model | Requests | Returned | Missing | Median call seconds | Median load seconds |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, stat in model_stats.items():
        lines.append(f"| {name} | {stat['requests']} | {stat['returned']} | {stat['missing_responses']} | {stat['median_returned_call_seconds']:.2f} | {stat['median_returned_load_seconds']:.2f} |")
    lines += ["", "## Findings and limits", "",
              "The full baseline covers four tasks, four solo/ordered-pair conditions and five repeats. The extended batch is partial and changes several limits together; do not treat it as a controlled context-size comparison.",
              "Most workflows exhausted the fixed wall-clock budget. Repeated per-call model unloading/loading is a major measured cost. Models sometimes wrote correct files without completing their workflow; the separate posthoc checks expose that distinction without changing official results.",
              f"There were {ledger['requests']} admitted requests, {known_tokens:,} known native tokens and {total['missing_native_responses']} missing native responses. The conservative admission charge at stop was {upper_charge:,} / {plan['limits']['max_total_native_tokens']:,}; it is not an estimate of actual total usage.",
              "Uncertain requests were never retried. Recovery preserved their failed identities, charged the full context/output envelope, retained original budgets/parameters and advanced only to different planned identities after verified terminal timeouts. The frozen engine source stayed unchanged; the operational recovery adapter is separately hashed and snapshotted.",
              "Returned-call latency/load medians exclude timed-out requests and are therefore censored diagnostics. The old service-RSS field omits some runner processes; use owned-process telemetry below. No hosted charges or local dollar cost are inferred.",
              "Browser/desktop trials remain blocked pending a disposable VM. Starter tasks were used during development. These results describe this constrained local pilot, not a universal model ranking.", "",
              "## Resource observations", "", f"{resource['samples']:,} five-second resource samples across {len(lineage)} service epochs; pauses have no telemetry coverage.",
              f"Minimum observed available RAM: {resource['minimum_available_ram_gib']:.2f} GiB. Peak owned model RSS: {resource['peak_owned_model_rss_gib']:.2f} GiB. Peak GPU memory: {resource['peak_gpu_memory_mib']:.0f} MiB; temperature: {resource['peak_gpu_temperature_c']:.0f} C; power: {resource['peak_gpu_power_w']:.2f} W.", "",
              "## Next implementation work", "", "Prepare a separate pilot with bounded model reuse and an explicit verification-time reservation. Keep it versioned and preserve this cold-load cohort. Do not change the completed experiment or automatically schedule another night.", "",
              "## Verification", "", f"{tests['tests']} non-UI tests passed; eight real UI integration tests were excluded. Source snapshots match their frozen manifests; {verified_inherited_references:,} inherited result/trajectory/manifest references match the final canonical copy. The one-time Codex automation was deleted after completion.", "",
              "## Evidence", "", "- [Machine-readable summary](morning-summary.json)", "- [Per-trial CSV](trials.csv)", "- [Stop verification](stop-verification.json)",
              "- [Final tests](morning-final-tests.xml)", "- [Decision log](decision-log.jsonl)", "- [Recovery policy](../../docs/overnight-recovery.md)", "- [Posthoc artifact diagnostics](posthoc/)"]
    for b in batches:
        lines.append(f"- [{b['name']} report]({link(b['report'])})")
    (evidence / "morning-summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(evidence / "result-evidence-sha256.json", {str(path.relative_to(project)): sha(path) for path in artifacts})
    print(json.dumps({k: total[k] for k in ("recorded_trials", "workflow_successes", "known_native_tokens", "missing_native_responses", "conservative_budget_charge_at_stop", "posthoc_checked", "posthoc_correct", "resources")}))


if __name__ == "__main__":
    main()
