"""Finite, resumable plan/code study. No supervising LLM is invoked by this runner."""

from __future__ import annotations

import csv
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psutil

from . import (
    compact_analysis,
    compact_audit,
    compact_protocol,
    compact_tasks,
    engine,
    subscriptions,
    vm,
    vm_clients,
)
from .compact_store import Store
from .grading import check_cases
from .providers import ProviderError
from .safety import SafetyError, abandon_inflight
from .sandbox import readiness
from .schema import Model, canonical, digest, write_json

VERSION = "compact-coding-campaign-2"
EASTERN = ZoneInfo("America/New_York")
NAMES = ("luna", "haiku", "hydrogen")
OUTPUT = {"plan": 6144, "code": 6144}
TIERS = {
    "repair": {"output": OUTPUT, "parallel": 2, "daily_requests": 90, "daily_tokens": 2000000},
    # 8192 is the guest bridge's fixed maximum; the store separately allows two active calls.
    "implement": {"output": {"plan": 8192, "code": 8192}, "parallel": 2, "daily_requests": 210,
                  "daily_tokens": 6000000},
    # Low effort only; adds no-plan (direct) and identical solo re-run controls, up to four instances.
    "mid": {"output": {"plan": 8192, "code": 8192}, "parallel": 2, "daily_requests": 210,
            "daily_tokens": 6000000, "efforts": ("low",), "max_repeats": 4},
    # Dec 2026: Opus-low plans for each small coder, next to solos, small cross-model planners, direct
    # controls and an Opus solo. Opus never codes for another model. Per-provider campaign caps.
    "opus": {"output": {"plan": 8192, "code": 8192}, "parallel": 2, "daily_requests": 300,
             "daily_tokens": 5000000, "efforts": ("low",), "max_repeats": 4,
             "requests": {"codex-subscription": 300, "google-subscription": 300, "claude-subscription": 300},
             "tokens": {"codex-subscription": 5000000, "google-subscription": 5000000,
                        "claude-subscription": 4000000}},
    # Dec 2026 frontier tiers: much harder families (frontier_cases) in calibrated medium/hard bands, the same
    # sixteen conditions as the Opus tier, and plans of up to 4,000 characters (protocol plan-code-v5).
    "frontier": {"output": {"plan": 8192, "code": 8192}, "parallel": 2, "daily_requests": 300,
                 "daily_tokens": 6000000, "efforts": ("low",), "max_repeats": 6,
                 "requests": {"codex-subscription": 300, "google-subscription": 300, "claude-subscription": 300},
                 "tokens": {"codex-subscription": 6000000, "google-subscription": 6000000,
                            "claude-subscription": 5000000},
                 "bands": ("screen", "medium", "hard")},
    # Dec 6 second frontier tier: new families (frontier2_cases), the same bands and sixteen conditions; the
    # coding call may use 16,384 output tokens, so the common context, native call limit and per-workflow
    # active time grow with it (protocol plan-code-v6).
    "frontier2": {"output": {"plan": 8192, "code": 16384}, "parallel": 2, "daily_requests": 300,
                  "daily_tokens": 6000000, "efforts": ("low",), "max_repeats": 6, "context": 98304,
                  "native_seconds": 420, "workflow_seconds": 900,
                  "requests": {"codex-subscription": 300, "google-subscription": 300, "claude-subscription": 300},
                  "tokens": {"codex-subscription": 6000000, "google-subscription": 6000000,
                             "claude-subscription": 5000000},
                  "bands": ("screen", "medium", "hard")},
    # Dec 7 amendment 1 (docs/frontier2-amendment-1.md): frontier2 with a 128,000-token code allowance for the
    # three small coders (Opus keeps 8,192 / 16,384), their context reservation, and call and workflow time
    # limits long enough for a Claude call that runs past 128K to end with known usage. Band "rescreen" is
    # Haiku's solos on the screen's calibration instances; "medium"/"hard" are the registered 16 conditions.
    "frontier2b": {"output": {"plan": 8192, "code": 16384}, "parallel": 2, "daily_requests": 300,
                   "daily_tokens": 6000000, "efforts": ("low",), "max_repeats": 6, "context": 98304,
                   "native_seconds": 2400, "workflow_seconds": 3000, "call_lead_seconds": 2700,
                   "code_output_by_model": {"luna-low": 128000, "hydrogen-low": 128000, "haiku-low": 128000},
                   "context_by_model": {"luna-low": 196608, "hydrogen-low": 196608, "haiku-low": 196608},
                   "rescreen_coders": ("haiku-low",),
                   "requests": {"codex-subscription": 300, "google-subscription": 300, "claude-subscription": 300},
                   "tokens": {"codex-subscription": 6000000, "google-subscription": 6000000,
                              "claude-subscription": 5000000},
                   "bands": ("rescreen", "medium", "hard")},
    # Dec 7 exploratory Haiku probe (user request): Haiku-low solo on frontier2 calibration instances with the
    # model's full 128K output ceiling, to measure what the coding call needs before a measurement cap is
    # chosen. Exploratory only; never pooled with the screen or measurement.
    "haiku-probe": {"output": {"plan": 8192, "code": 128000}, "parallel": 1, "daily_requests": 100,
                    "daily_tokens": 6000000, "efforts": ("low",), "max_repeats": 3, "context": 262144,
                    "native_seconds": 2700, "workflow_seconds": 3300, "workflow_tokens": 1100000,
                    "requests": {"codex-subscription": 0, "google-subscription": 0, "claude-subscription": 40},
                    "tokens": {"codex-subscription": 0, "google-subscription": 0,
                               "claude-subscription": 5000000},
                    "coders": ("haiku-low",), "bands": ("probe",)},
    # The same probe with Claude Code's thinking turned off (Haiku 5.5 allows it at effort high or below).
    "haiku-probe-nothink": {"output": {"plan": 8192, "code": 128000}, "parallel": 1, "daily_requests": 100,
                            "daily_tokens": 6000000, "efforts": ("low",), "max_repeats": 3, "context": 262144,
                            "native_seconds": 2700, "workflow_seconds": 3300, "workflow_tokens": 1100000,
                            "requests": {"codex-subscription": 0, "google-subscription": 0,
                                         "claude-subscription": 40},
                            "tokens": {"codex-subscription": 0, "google-subscription": 0,
                                       "claude-subscription": 5000000},
                            "coders": ("haiku-low",), "bands": ("probe",), "thinking": "off"},
}
PROBES = ("haiku-probe", "haiku-probe-nothink")
STRONG = "opus"
DIRECT = "none"
NATIVE_SECONDS = 240
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def now():
    return datetime.now(UTC)


def models(efforts=("low", "medium"), context=65536):
    return tuple(replace(m, context=context) for m in subscriptions.reasoning_models(NAMES, efforts))


def allowance(model, stage, output=OUTPUT, by_model=None):
    """Output tokens for one call: the stage allowance, or the coder's own code allowance (tier frontier2b)."""
    if stage == "code" and by_model and model.id in by_model:
        return by_model[model.id]
    return output[stage]


def reservation(model, stage, output=OUTPUT, by_model=None):
    return (model.context + allowance(model, stage, output, by_model) + 32768) * 3


def conditions(variants=None, solos=False, controls=False):
    variants = variants or models()
    result = [{"id": "solo-" + m.id, "planner": m.id, "coder": m.id} for m in variants]
    if controls and not solos:
        # Direct: one coding call with no plan. Re-run: an identical solo, sampled independently.
        result += [{"id": "direct-" + m.id, "planner": DIRECT, "coder": m.id} for m in variants]
        result += [{"id": "solo-" + m.id + "-rerun", "planner": m.id, "coder": m.id} for m in variants]
    if not solos:
        result += [
            {"id": a.id + "-plans-" + b.id, "planner": a.id, "coder": b.id}
            for a in variants
            for b in variants
            if a.id != b.id
        ]
    return result


def opus_conditions(coders, strong, calibration=False):
    """Opus tier: per coder a solo and an Opus-planned pair; measurement adds direct controls, every small
    cross-model planner and an Opus solo."""
    result = [{"id": "solo-" + m.id, "planner": m.id, "coder": m.id} for m in coders]
    result += [{"id": strong.id + "-plans-" + m.id, "planner": strong.id, "coder": m.id} for m in coders]
    if not calibration:
        result += [{"id": "direct-" + m.id, "planner": DIRECT, "coder": m.id} for m in coders]
        result += [{"id": a.id + "-plans-" + b.id, "planner": a.id, "coder": b.id}
                   for a in coders for b in coders if a.id != b.id]
    result.append({"id": "solo-" + strong.id, "planner": strong.id, "coder": strong.id})
    return result


def operator_paused(root, provider):
    """An operator pause file (account usage gauge) stops new calls for one provider."""
    return (Path(root) / ("PAUSE-" + provider)).exists()


def next_window(plan, clock):
    """Return the next allowed start/end, always clipped to this finite campaign."""
    end = datetime.fromisoformat(plan["deadline"])
    if clock >= end:
        return None
    initial = tuple(datetime.fromisoformat(plan[k]) for k in ("initial_start", "initial_end"))
    if initial[0] <= clock < initial[1]:
        return clock, min(initial[1], end)
    local = clock.astimezone(EASTERN)
    for day in range(2):
        date = (local + timedelta(days=day)).date()
        start = datetime(date.year, date.month, date.day, 3, tzinfo=EASTERN).astimezone(UTC)
        finish = datetime(date.year, date.month, date.day, 11, tzinfo=EASTERN).astimezone(UTC)
        if clock < finish:
            start = max(start, clock)
            if start < end:
                return start, min(finish, end)
    return None


def prepare(output, repeats=3, calibration=False, initial_minutes=90, deadline=None, tier="repair",
            families=None, band=None):
    root = Path(output).resolve()
    if tier not in TIERS:
        raise ValueError("Unknown compact task tier")
    limits = TIERS[tier]
    if root.exists() or type(repeats) is not int or not 1 <= repeats <= limits.get("max_repeats", 3):
        raise ValueError("Use a fresh output and a prespecified number of repetitions")
    if not 5 <= initial_minutes <= 480:
        raise ValueError("Initial execution window must be 5..480 minutes")
    builder = {"implement": compact_tasks.build_hard, "mid": compact_tasks.build_mid,
               "opus": compact_tasks.build_opus, "frontier": compact_tasks.build_frontier,
               "frontier2": compact_tasks.build_frontier2, "frontier2b": compact_tasks.build_frontier2,
               **{probe: compact_tasks.build_frontier2 for probe in PROBES}}.get(
                   tier, compact_tasks.build)
    clock = now()
    end = datetime.fromisoformat(deadline) if deadline else datetime(2026, 12, 2, 16, tzinfo=UTC)
    if end.tzinfo is None or not clock < end <= clock + timedelta(days=11):
        raise ValueError("Campaign deadline must be aware, future, and within eleven days")
    runtime = Path.home() / "AppData/Local/AI4SWE/campaigns" / (root.name + "-" + uuid.uuid4().hex[:12])
    context = limits.get("context", 65536)
    variants = models(limits.get("efforts", ("low", "medium")), context)
    cells, tasks = [], {}
    names = compact_tasks.MID_NAMES if tier == "mid" else compact_tasks.NAMES
    kinds = (names[0] if tier == "mid" else "route",) if calibration else names
    cs = conditions(variants, solos=calibration, controls=tier == "mid")
    if tier == "opus":
        strong = replace(subscriptions.reasoning_models((STRONG,), ("low",))[0], context=65536)
        cs = opus_conditions(variants, strong, calibration)
        kinds = ("portfolio", "route") if calibration else names
        variants = (*variants, strong)
    if tier in {"frontier", "frontier2", "frontier2b"}:
        from . import frontier2_cases, frontier_cases

        known = frontier_cases.FAMILIES if tier == "frontier" else frontier2_cases.FAMILIES
        families = tuple(families or ())
        if not families or len(set(families)) != len(families) or not set(families) <= set(known):
            raise ValueError("Name each frontier family once; unknown families are refused")
        first = "rescreen" if tier == "frontier2b" else "screen"
        if band not in limits["bands"] or (band == first) != bool(calibration):
            raise ValueError(f"Frontier bands: {first} (calibration only), medium or hard (measurement)")
        strong = replace(subscriptions.reasoning_models((STRONG,), ("low",))[0], context=context)
        if "context_by_model" in limits:
            variants = tuple(replace(m, context=limits["context_by_model"].get(m.id, context)) for m in variants)
        cs = opus_conditions(variants, strong, calibration)
        kinds = families
        variants = (*variants, strong)
        if tier == "frontier2b" and calibration:
            # Amendment 1 re-screen: only Haiku's solos are rerun; the other screen solos are kept.
            variants = tuple(m for m in variants if m.id in limits["rescreen_coders"])
            cs = [{"id": "solo-" + m.id, "planner": m.id, "coder": m.id} for m in variants]
    if tier in PROBES:
        from . import frontier2_cases

        families = tuple(families or ())
        if not families or len(set(families)) != len(families) or not set(families) <= set(frontier2_cases.FAMILIES):
            raise ValueError("Name each frontier2 family once; unknown families are refused")
        if not calibration or band not in limits["bands"]:
            raise ValueError("The Haiku probe uses calibration instances only, band 'probe'")
        variants = tuple(m for m in variants if m.id in limits["coders"])
        cs = [{"id": "solo-" + m.id, "planner": m.id, "coder": m.id} for m in variants]
        kinds = families
    rng = random.Random(261124119)
    for repeat in range(1, repeats + 1):
        for round_number in range(len(kinds)):
            order = list(range(len(cs)))
            rng.shuffle(order)
            for index in order:
                task = builder(kinds[(index + round_number) % len(kinds)], repeat, calibration)
                tasks[task.id] = task
                cells.append(
                    {
                        "id": f"{len(cells):04d}-{task.id}-{cs[index]['id']}",
                        "task": task.id,
                        "repeat": repeat,
                        "condition": cs[index]["id"],
                        "planner": cs[index]["planner"],
                        "coder": cs[index]["coder"],
                    }
                )
    value = {
        "version": VERSION,
        "data_role": "calibration" if calibration else "prospective-measurement",
        "protocol": compact_protocol.VERSION,
        "created_at": clock.isoformat(),
        "source_hash": engine.source_hash(),
        "models": [asdict(m) for m in variants],
        "rows": cells,
        "conditions": cs,
        "task_hashes": {key: digest(task.frozen()) for key, task in tasks.items()},
        "runtime": str(runtime),
        "database": str(runtime / "state.sqlite3"),
        "deadline": end.isoformat(),
        "initial_start": clock.isoformat(),
        "initial_end": min(end, clock + timedelta(minutes=initial_minutes)).isoformat(),
        "daily_window": "03:00-11:00 America/New_York",
        "repeats": repeats,
        "max_parallel_calls": limits["parallel"],
        "max_parallel_per_provider": 1,
        "max_workflow_tokens": 300000,
        "max_workflow_active_seconds": limits.get("workflow_seconds", 480),
        "daily_tokens_per_provider": limits["daily_tokens"],
        "campaign_tokens_per_provider": 8000000,
        "daily_requests_per_provider": limits["daily_requests"],
        "campaign_requests_per_provider": 300,
        "quota_ceiling": 80,
        "quota_poll_seconds": 1800,
        "billing": "subscription-only",
        "memory": "off; fresh invocation per stage; own trial plan only",
        "pipeline": "exactly plan then code; solo uses same model/effort for both; no repair/resampling",
        "scope": "coding only; full six-by-six plan/code factorial including same-model effort controls; mutable-alias native-CLI experiment",
        "unknown_policy": "never replay; retain full reservation; verified unit cleanup then 1h cooldown on first transport uncertainty, second requires attention",
        "armed": False,
    }
    if tier != "repair":
        # Older repair plans omit these keys; their hashes and the runner defaults are unchanged.
        value.update(tier=tier, task_suite=compact_tasks.HARD_VERSION, output=limits["output"])
    if tier == "opus":
        value.update(task_suite=compact_tasks.OPUS_VERSION, campaign_requests_by_provider=limits["requests"],
                     campaign_tokens_by_provider=limits["tokens"],
                     operator_pause="a PAUSE-<provider> file in the campaign folder stops new calls for that provider")
    if tier in {"frontier", "frontier2", "frontier2b"}:
        second = tier in {"frontier2", "frontier2b"}
        value.update(task_suite=compact_tasks.FRONTIER2_VERSION if second else compact_tasks.FRONTIER_VERSION,
                     protocol=compact_protocol.FRONTIER2_VERSION if second else compact_protocol.FRONTIER_VERSION,
                     plan_chars=compact_protocol.FRONTIER_PLAN_CHARS, families=list(kinds), band=band,
                     campaign_requests_by_provider=limits["requests"], campaign_tokens_by_provider=limits["tokens"],
                     operator_pause="a PAUSE-<provider> file in the campaign folder stops new calls for that provider")
        if second:
            value.update(native_seconds=limits["native_seconds"])
        if tier == "frontier2b":
            value.update(amendment="docs/frontier2-amendment-1.md", call_lead_seconds=limits["call_lead_seconds"],
                         code_output_by_model=limits["code_output_by_model"])
    if tier in PROBES:
        if limits.get("thinking"):
            value.update(thinking=limits["thinking"])
        value.update(task_suite=compact_tasks.FRONTIER2_VERSION, protocol=compact_protocol.FRONTIER2_VERSION,
                     plan_chars=compact_protocol.FRONTIER_PLAN_CHARS, families=list(kinds), band=band,
                     data_role="exploratory-probe", native_seconds=limits["native_seconds"],
                     # A fresh VM's deadline counts from before boot, so 5 minutes of headroom per call.
                     call_lead_seconds=limits["native_seconds"] + 300, max_workflow_tokens=limits["workflow_tokens"],
                     campaign_requests_by_provider=limits["requests"], campaign_tokens_by_provider=limits["tokens"],
                     operator_pause="a PAUSE-<provider> file in the campaign folder stops new calls for that provider")
    value["plan_hash"] = digest(value)
    root.mkdir(parents=True)
    runtime.mkdir(parents=True)
    for key, task in tasks.items():
        write_json(runtime / "tasks" / (key + ".json"), task.frozen())
    source = Path(__file__).parent
    for path in source.rglob("*"):
        if (
            path.is_file()
            and "__pycache__" not in path.parts
            and path.suffix in {".py", ".ps1", ".swift", ".sh"}
        ):
            target = root / "protocol/source/ai4swe" / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    write_json(root / "plan.json", value)
    store = Store(value["database"])
    store.initialize(value)
    store.close()
    return {
        "output": str(root),
        "workflows": len(cells),
        "conditions": len(cs),
        "max_model_calls": len(cells) * 2,
        "armed": False,
        "deadline": value["deadline"],
    }


def load(output):
    root = Path(output).resolve()
    plan = json.loads((root / "plan.json").read_text())
    if plan["plan_hash"] != digest({k: v for k, v in plan.items() if k != "plan_hash"}):
        raise SafetyError("Frozen campaign plan was modified")
    return root, plan


def status(output):
    root, plan = load(output)
    store = Store(plan["database"])
    try:
        result = {
            "planned": len(plan["rows"]),
            "done": 0,
            "passed": 0,
            "pending": 0,
            "source_matches": engine.source_hash() == plan["source_hash"],
            "data_role": plan["data_role"],
            "deadline": plan["deadline"],
            "session": store.get("session"),
            "machine": store.get("machine"),
            "providers": store.rows("SELECT * FROM providers"),
            "usage": {},
            "updated_at": engine.now(),
        }
        for row in store.rows("SELECT state,result FROM jobs"):
            result["done" if row["state"] == "done" else "pending"] += 1
            if row["result"]:
                result["passed"] += bool(json.loads(row["result"]).get("success"))
        for provider in {m["provider"] for m in plan["models"]}:
            result["usage"][provider] = store.usage(provider)
        result["active_calls"] = len(store.rows("SELECT id FROM attempts WHERE state='running'"))
        return result
    finally:
        store.close()


def export(output):
    root, plan = load(output)
    store = Store(plan["database"])
    rows, calls = [], []
    try:
        for item in store.rows("SELECT * FROM jobs ORDER BY rank"):
            result = json.loads(item["result"]) if item["result"] else {}
            rows.append(
                {k: item[k] for k in ("id", "task", "condition", "repeat", "planner", "coder", "state")}
                | {
                    "success": result.get("success"),
                    "status": result.get("status"),
                    "active_seconds": result.get("active_seconds"),
                    "queue_to_finish_seconds": result.get("queue_to_finish_seconds"),
                    "known_tokens": result.get("known_tokens"),
                    "usage_complete": result.get("usage_complete"),
                    "public_passed": result.get("public_passed"),
                    "private_passed": result.get("private_passed"),
                    "grader_seconds": result.get("grader_seconds"),
                    "failure_kind": result.get("failure_kind"),
                }
            )
        for a in store.rows("SELECT * FROM attempts ORDER BY started"):
            result = json.loads(a["result"]) if a["result"] else {}
            reply = result.get("reply") or {}
            calls.append(
                {
                    k: a[k]
                    for k in (
                        "id",
                        "job",
                        "stage",
                        "provider",
                        "state",
                        "started",
                        "finished",
                        "requests",
                        "charge",
                        "known_tokens",
                        "unknown",
                    )
                }
                | {
                    "status": result.get("status"),
                    "failure_kind": result.get("error_kind"),
                    "seconds": result.get("seconds"),
                    **{
                        k: reply.get(k)
                        for k in (
                            "input_tokens",
                            "output_tokens",
                            "cache_tokens",
                            "native_turns",
                            "native_input_tokens",
                            "native_service_seconds",
                            "native_turn_seconds",
                            "requested_model",
                            "effort",
                        )
                    },
                }
            )
        for filename, records in [("trials.csv", rows), ("calls.csv", calls)]:
            columns = list(dict.fromkeys(k for row in records for k in row))
            with (root / filename).open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, columns)
                writer.writeheader()
                writer.writerows(records)
        summary = status(root)
        write_json(root / "status.json", summary)
        summary["failure_counts"] = {}
        summary["conditions"] = []
        for condition in plan["conditions"]:
            observed = [r for r in rows if r["condition"] == condition["id"] and r["state"] == "done"]
            summary["conditions"].append(
                {
                    "condition": condition["id"],
                    "planned": sum(r["condition"] == condition["id"] for r in rows),
                    "observed": len(observed),
                    "passed": sum(bool(r["success"]) for r in observed),
                    "median_active_seconds": statistics.median(r["active_seconds"] for r in observed)
                    if observed
                    else None,
                }
            )
        for row in rows:
            if row["failure_kind"]:
                key = row["failure_kind"]
                summary["failure_counts"][key] = summary["failure_counts"].get(key, 0) + 1
        summary["actual_usage_complete"] = not any(v["unknown"] for v in summary["usage"].values())
        write_json(
            root / "paired-comparisons.json",
            compact_analysis.contrasts(rows, plan["models"], plan["conditions"]),
        )
        summary["interpretation"] = (
            "Four task families, three matched repair variants; cases are not independent trials. Model+CLI configurations, not raw-model rankings."
        )
        write_json(root / "summary.json", summary)
        lines = [
            "# Compact coding campaign",
            "",
            f"{summary['done']}/{summary['planned']} workflows finished; {summary['passed']} passed. Role: {plan['data_role']}.",
            "",
            "Two native completions per successful workflow: plan, then implement. Queue/window waiting is excluded from active time.",
            "",
            "| Configuration | Observed | Passed | Median active seconds |",
            "| --- | ---: | ---: | ---: |",
        ]
        for c in summary["conditions"]:
            median = f"{c['median_active_seconds']:.1f}" if c["median_active_seconds"] is not None else ""
            lines.append(f"| {c['condition']} | {c['observed']} | {c['passed']} | {median} |")
        lines += [
            "",
            "Quota-blocked work remains queued. Native policy violations remain failures. Uncertain requests are never replayed; their full reservation remains charged.",
            "",
            "Dollar subscription cost is not attributable. CLI internal formatting, cached input and reported thinking/output are counted. Mutable aliases and finite tasks limit generalization.",
            "",
            "[Trial CSV](trials.csv) · [Call/context CSV](calls.csv) · [Matched comparisons](paired-comparisons.json) · [Summary](summary.json) · [Live status](status.json) · [Frozen plan](plan.json)",
            "",
        ]
        (root / "report.md").write_text("\n".join(lines), encoding="utf-8")
        return summary
    finally:
        store.close()


def runtime_pin(identity):
    return {k: identity[k] for k in ("provider", "executable_sha256", "cli_version", "worker_sha256")}


def quota_retry(identity, clock):
    """Only verified quota exhaustion receives an automatic metadata-only retry."""
    quota = identity.get("account", {}).get("quota", {})
    resets = []
    for key in ("primary", "secondary"):
        window = quota.get(key, {})
        used, reset = window.get("usedPercent"), window.get("resetsAt")
        if type(used) in {int, float} and 80 <= used <= 100:
            resets.append(
                reset + 60 if type(reset) is int and reset > clock.timestamp() else clock.timestamp() + 1800
            )
    return max(resets) if resets else None


class Runner:
    def __init__(self, output, minutes=480, max_jobs=None):
        self.root, self.plan = load(output)
        self.store = Store(self.plan["database"])
        self.runtime = Path(self.plan["runtime"])
        self.variants = {m["id"]: Model(**m) for m in self.plan["models"]}
        self.owner = {"pid": os.getpid(), "created": psutil.Process().create_time()}
        self.active = {}
        self.vm_run = None
        self.session_end = min(
            datetime.fromisoformat(self.plan["deadline"]), now() + timedelta(minutes=minutes)
        )
        self.max_jobs = max_jobs
        self.output = self.plan.get("output", OUTPUT)
        self.by_model = self.plan.get("code_output_by_model")  # amendment 1: per-coder code allowance
        self.plan_chars = self.plan.get("plan_chars", compact_protocol.PLAN_CHARS)
        self.native_seconds = self.plan.get("native_seconds", NATIVE_SECONDS)
        # No call starts unless this many seconds remain before the window, session and VM end. 280 s for
        # every registered tier; the exploratory Haiku probe needs a full 45-minute call to fit.
        self.lead = self.plan.get("call_lead_seconds", 280)
        self.initial_done = self.store.rows("SELECT COUNT(*) n FROM jobs WHERE state='done'")[0]["n"]
        self.lock = self.runtime / "controller.lock"
        self.last_export = 0

    def beat(self):
        write_json(
            self.runtime / "heartbeat.json",
            {"owner": self.owner, "epoch": time.time(), "source_hash": self.plan["source_hash"]},
        )

    def event(self, kind, **data):
        self.store.event(engine.now(), kind, data)

    def guard(self):
        if engine.source_hash() != self.plan["source_hash"]:
            raise SafetyError("Campaign source changed; create a separately versioned campaign")
        if (self.root / "STOP").exists():
            raise SafetyError("Campaign stop switch set")
        if self.store.get("security_halt"):
            raise SafetyError("Campaign has an unresolved native execution event")

    def acquire(self):
        if self.lock.exists():
            old = json.loads(self.lock.read_text())
            try:
                if abs(psutil.Process(old["pid"]).create_time() - old["created"]) < 0.01:
                    return False
            except psutil.Error:
                pass
            try:
                self.lock.unlink()
            except FileNotFoundError:
                pass
        try:
            with self.lock.open("x") as handle:
                handle.write(canonical(self.owner))
        except FileExistsError:
            return False
        return True

    def ensure_vm(self, end):
        current = vm.active(vm.home())
        if current and current.get("running"):
            saved = self.store.get("owned_vm")
            if current["run"] != self.vm_run and current["run"] != saved:
                raise SafetyError("An unrelated VM is open; campaign will not take it over")
            self.vm_run = current["run"]
            if current["deadline_epoch"] < time.time() + self.lead:
                if self.active:
                    return False
                vm.request(vm.home(), "stop")
                for _ in range(30):
                    if not (vm.active(vm.home()) or {}).get("running"):
                        break
                    time.sleep(1)
                current = None
        if not current or not current.get("running"):
            if self.active:
                raise SafetyError("Owned VM died while calls were active")
            current = vm.start(
                vm.home(),
                "login",
                minutes=min(240, max(5, int((end - now()).total_seconds() / 60))),
                visible=False,
                profile="power",
                accelerator="whpx",
            )
            self.vm_run = current["run"]
            self.store.put("owned_vm", self.vm_run)
            ready = False
            for _ in range(45):
                self.beat()
                try:
                    if vm.ssh(vm.home(), "true", timeout=8)["exit_code"] == 0:
                        ready = True
                        break
                except (TimeoutError, OSError):
                    pass
                time.sleep(1)
            if not ready:
                raise SafetyError("Owned account VM did not become ready")
            os.environ[vm_clients.VM_ENV] = Path(self.vm_run).name
            os.environ[vm_clients.QUOTA_ENV] = "80"
            vm_clients.deploy()  # Deploy only while no invocation is active.
        os.environ[vm_clients.VM_ENV] = Path(self.vm_run).name
        os.environ[vm_clients.QUOTA_ENV] = "80"
        return True

    def preflight(self, model):
        try:
            identity = vm_clients.identity(model)
        except ProviderError as exc:
            if model.provider == "codex-subscription" and "quota ceiling" in str(exc):
                raw = vm_clients.remote({"op": "metadata", "provider": model.provider})
                until = quota_retry(raw, now())
                if until:
                    self.store.defer(model.provider, until, "verified subscription quota ceiling")
                    self.event("quota_deferred", provider=model.provider, retry_at=until)
                    return None
            self.store.defer(
                model.provider,
                time.time() + 1800,
                "metadata-only retry: " + type(exc).__name__ + ": " + str(exc),
            )
            self.event("admission_attention", provider=model.provider, reason=str(exc))
            return None
        provider = self.store.provider(model.provider)
        pin = runtime_pin(identity)
        if provider["pin"] and json.loads(provider["pin"]) != pin:
            self.store.defer(
                model.provider, 0, "native runtime changed after first admission", attention=True
            )
            return None
        self.store.ready(model.provider, pin)
        return identity

    def budget_available(self, model, stage):
        day = now().astimezone(EASTERN).date().isoformat()
        need = reservation(model, stage, self.output, self.by_model)
        total, daily = self.store.usage(model.provider), self.store.usage(model.provider, day)
        tokens = self.plan.get("campaign_tokens_by_provider", {}).get(
            model.provider, self.plan["campaign_tokens_per_provider"])
        requests = self.plan.get("campaign_requests_by_provider", {}).get(
            model.provider, self.plan["campaign_requests_per_provider"])
        if total["charged"] + need > tokens or total["requests"] >= requests:
            self.store.defer(
                model.provider, 0, "fixed campaign allowance cannot cover a full reservation", attention=True
            )
            return False
        if (
            daily["charged"] + need > self.plan["daily_tokens_per_provider"]
            or daily["requests"] >= self.plan["daily_requests_per_provider"]
        ):
            local = now().astimezone(EASTERN) + timedelta(days=1)
            until = datetime(local.year, local.month, local.day, 3, tzinfo=EASTERN).timestamp()
            self.store.defer(model.provider, until, "daily allowance exhausted; original charges retained")
            return False
        return True

    def task(self, identifier):
        data = json.loads((self.runtime / "tasks" / (identifier + ".json")).read_text())
        if digest(data) != self.plan["task_hashes"][identifier]:
            raise SafetyError("Frozen task data changed")
        return compact_tasks.thaw(data)

    def dispatch(self, item, end):
        model, stage = self.variants[item["model"]], item["stage"]
        if not self.budget_available(model, stage):
            return False
        identity = self.preflight(model)
        if identity is None:
            return False
        task = self.task(item["task"])
        direct = item["planner"] == DIRECT
        messages = compact_protocol.messages(
            stage,
            compact_tasks.public_packet(task),
            self.store.phase_value(item["id"], "plan") if stage == "code" and not direct else None,
            direct=direct,
            plan_chars=self.plan_chars,
        )
        supplied = sum(len(m["content"].encode("utf-8")) for m in messages)
        if supplied + 32768 + allowance(model, stage, self.output, self.by_model) > model.context:
            raise SafetyError("Inline prompt cannot fit the declared common context")
        folder = self.runtime / "attempts" / uuid.uuid4().hex
        folder.mkdir(parents=True)
        day = now().astimezone(EASTERN).date().isoformat()
        attempt = self.store.allocate(
            item["id"], stage, model.provider, day, folder, reservation(model, stage, self.output, self.by_model),
            engine.now()
        )
        state = vm.active(vm.home())
        stop_at = min(
            end, datetime.fromtimestamp(state["deadline_epoch"] - 30, UTC),
            now() + timedelta(seconds=self.native_seconds + 20),
        )
        packet = {
            "source_hash": self.plan["source_hash"],
            "model": asdict(model),
            "identity": identity,
            "messages": messages,
            "stage": stage,
            "max_output": allowance(model, stage, self.output, self.by_model),
            "reservation": reservation(model, stage, self.output, self.by_model),
            "seed": item["repeat"],
            "not_before": engine.now(),
            "not_after": stop_at.isoformat(),
            "sandbox_hash": digest(readiness(full=False)),
            "vm_session": Path(self.vm_run).name,
            "controller_owner": self.owner,
            "controller_heartbeat": str(self.runtime / "heartbeat.json"),
            "stop_file": str(self.root / "STOP"),
            "native_unit": "ai4swe-call-" + attempt,
        }
        if self.plan_chars != compact_protocol.PLAN_CHARS:
            packet["plan_chars"] = self.plan_chars
        if self.native_seconds != NATIVE_SECONDS:
            packet["native_seconds"] = self.native_seconds
        if self.plan.get("thinking"):
            packet["thinking"] = self.plan["thinking"]
        write_json(folder / "packet.json", packet)
        handles = [(folder / name).open("wb") for name in ("worker.stdout", "worker.stderr")]
        process = subprocess.Popen(
            [sys.executable, "-m", "ai4swe", "compact", "worker", "--packet", str(folder / "packet.json")],
            stdout=handles[0],
            stderr=handles[1],
            creationflags=NO_WINDOW,
        )
        for handle in handles:
            handle.close()
        self.store.process(attempt, process.pid, psutil.Process(process.pid).create_time())
        self.active[attempt] = {
            "process": process,
            "folder": folder,
            "provider": model.provider,
            "job": item["id"],
            "started": time.monotonic(),
        }
        self.event("stage_started", attempt=attempt, job=item["id"], stage=stage, model=model.id)
        return True

    def stop_unit(self, attempt):
        # The identifier is a controller-generated UUID, never model text.
        if len(attempt) != 32 or any(c not in "0123456789abcdef" for c in attempt):
            raise SafetyError("Invalid owned unit identifier")
        current = vm.active(vm.home())
        if not current or not current.get("running"):
            return True
        if current["run"] not in {self.vm_run, self.store.get("owned_vm")}:
            return False
        prefix = "sudo -u research -H /usr/bin/env XDG_RUNTIME_DIR=/run/user/1001 systemctl --user "
        unit = "ai4swe-call-" + attempt
        try:
            vm.ssh(vm.home(), prefix + "stop " + unit, timeout=15)
            result = vm.ssh(vm.home(), prefix + "is-active " + unit, timeout=15)
            return result["stdout"].strip() in {"inactive", "unknown", "failed"}
        except (OSError, TimeoutError, ValueError):
            return not (vm.active(vm.home()) or {}).get("running")

    def recover_result(self, attempt):
        folder = Path(attempt["folder"])
        outcome = folder / "outcome.json"
        if outcome.exists():
            return json.loads(outcome.read_text())
        # A completed native envelope can be recovered without another model invocation.
        files = list(folder.glob("cli/*/native.json"))
        packet = (
            json.loads((folder / "packet.json").read_text()) if (folder / "packet.json").exists() else None
        )
        ledger_path = folder / "ledger.json"
        if files and packet:
            native = json.loads(files[-1].read_text())
            model = Model(**packet["model"])
            usage = subscriptions.terminal_usage(model.provider, native["stdout"], model.model, model.effort)
            if usage is not None:
                result = {
                    "status": "attention",
                    "value": None,
                    "error_kind": "recovered_protocol_failure",
                    "known_tokens": sum(usage),
                    "charge": sum(usage),
                    "requests": 1,
                    "unknown": False,
                    "seconds": max(0, (now() - datetime.fromisoformat(attempt["started"])).total_seconds()),
                }
                try:
                    reply = subscriptions.parse_reply(
                        model.provider,
                        native["stdout"],
                        model.model,
                        model.effort,
                        strict=True,
                        response_schema=compact_protocol.schema(attempt["stage"]),
                    )
                    value = compact_protocol.decode(reply.text, attempt["stage"], self.plan_chars)
                    if native["exit_code"] != 0 or reply.output_tokens > allowance(
                            model, attempt["stage"], self.output, self.by_model):
                        raise ValueError("Native failure/overrun")
                    result.update(status="complete", value=value, reply=asdict(reply))
                except (ValueError, ProviderError, TypeError, KeyError):
                    if compact_audit.denied_only(model.provider, native["stdout"]):
                        result.update(status="model_failure", error_kind="denied_native_action")
                    elif compact_audit.text_only(model.provider, native["stdout"]):
                        result.update(status="model_failure", error_kind="output_format")
                    else:
                        result.update(status="attention", error_kind="unverified_native_event")
                result["security_event"] = compact_audit.executed_native(model.provider, native["stdout"])
                if ledger_path.exists():
                    # Derived recovery does not erase the original uncertain ledger.
                    result["recovered_from_terminal_envelope"] = True
                write_json(
                    folder / "recovery-receipt.json",
                    {
                        "attempt": attempt["id"],
                        "native_envelope_hash": digest(native),
                        "recovered_at": engine.now(),
                        "result": result,
                        "original_ledger_preserved": True,
                        "new_model_calls": 0,
                    },
                )
                return result
        ledger = abandon_inflight(ledger_path) if ledger_path.exists() else {}
        requests = ledger.get("requests", 0)
        return {
            "status": "unknown" if requests else "not_sent",
            "value": None,
            "error_kind": "interrupted_native_call" if requests else "not_dispatched",
            "known_tokens": ledger.get("tokens", 0),
            "charge": attempt["reservation"] if requests else 0,
            "requests": int(bool(requests)),
            "unknown": bool(requests),
            "seconds": 0,
        }

    def apply_result(self, attempt, result, cleaned=True):
        if not self.store.settle(attempt["id"], result, engine.now()):
            return
        provider = attempt["provider"]
        if result.get("security_event"):
            self.store.put(
                "security_halt",
                {"attempt": attempt["id"], "reason": "unexpected successful native execution"},
            )
        if result["status"] == "not_sent":
            self.store.defer(
                provider,
                time.time() + 1800,
                "not delivered: " + (result.get("error") or result.get("error_kind", "")),
            )
            return
        if result["status"] == "unknown":
            count = self.store.usage(provider)["unknown"]
            self.store.defer(
                provider,
                time.time() + 3600,
                "uncounted call failed, full reservation retained; request will never be replayed",
                attention=not cleaned or count >= 2,
            )
        elif result["status"] == "attention":
            if result.get("error_kind") == "unverified_native_event":
                self.store.put(
                    "security_halt", {"attempt": attempt["id"], "reason": "unverified native event"}
                )
            self.store.defer(provider, 0, result.get("error") or "unverified native event", attention=True)
        if result["status"] != "complete":
            self.finish_job(attempt["job"], result.get("error_kind") or result["status"])
        self.event("stage_finished", attempt=attempt["id"], status=result["status"], charge=result["charge"])

    def finish_job(self, job, failure=None):
        row = self.store.rows("SELECT * FROM jobs WHERE id=?", (job,))[0]
        if row["state"] == "done":
            return
        attempts = self.store.rows("SELECT * FROM attempts WHERE job=? ORDER BY started", (job,))
        outcomes = [json.loads(a["result"]) for a in attempts if a["result"]]
        active_seconds = sum(r.get("seconds", 0) for r in outcomes)
        known = sum(r["known_tokens"] for r in outcomes)
        if known > self.plan["max_workflow_tokens"]:
            failure = "workflow_token_overrun"
        if active_seconds > self.plan["max_workflow_active_seconds"]:
            failure = "workflow_time_overrun"
        checks, grade_seconds = {}, 0
        source = self.store.phase_value(job, "code")
        if failure is None and source is not None:
            task = self.task(row["task"])
            workspace = self.runtime / "workspaces" / job
            workspace.mkdir(parents=True, exist_ok=True)
            candidate = workspace / "solution.py"
            if candidate.exists() and candidate.read_text(encoding="utf-8") != source:
                raise SafetyError("Stored candidate changed before grading recovery")
            candidate.write_text(source, encoding="utf-8")
            tick = time.monotonic()
            checks["public"] = check_cases(
                workspace, task.entrypoint, task.public_cases, timeout=15, public=True
            )
            for key, cases in task.private_cases.items():
                checks[key] = check_cases(workspace, task.entrypoint, cases, timeout=15)
            grade_seconds = time.monotonic() - tick
        success = failure is None and bool(checks) and all(c.get("passed") for c in checks.values())
        if active_seconds + grade_seconds > self.plan["max_workflow_active_seconds"]:
            failure, success = "workflow_time_overrun", False
        result = {
            "job_id": job,
            "status": failure or ("passed" if success else "incorrect"),
            "success": success,
            "failure_kind": failure,
            "active_seconds": active_seconds + grade_seconds,
            "grader_seconds": grade_seconds,
            "queue_to_finish_seconds": (
                now() - datetime.fromisoformat(attempts[0]["started"])
            ).total_seconds()
            if attempts
            else 0,
            "known_tokens": known,
            "usage_complete": not any(r["unknown"] for r in outcomes),
            "public_passed": checks.get("public", {}).get("passed"),
            "private_passed": bool(checks)
            and all(c.get("passed") for k, c in checks.items() if k != "public"),
            "checks": checks,
            "model_calls": sum(r["requests"] for r in outcomes),
            "finished_at": engine.now(),
        }
        self.store.finish(job, result)
        write_json(self.root / "results" / (job + ".json"), result)
        self.event("workflow_finished", job=job, success=success, failure=failure)

    def kill_owned_worker(self, attempt):
        owners = [{"pid": attempt.get("pid"), "created": attempt.get("created")}]
        worker = Path(attempt["folder"]) / "worker.json"
        if worker.exists():
            owners.append(json.loads(worker.read_text()))
        for owner in owners:
            if not owner.get("pid"):
                continue
            try:
                process = psutil.Process(owner["pid"])
                if abs(process.create_time() - owner["created"]) > 0.01:
                    continue
                children = process.children(recursive=True)
                for child in children:
                    child.terminate()
                process.terminate()
                _, alive = psutil.wait_procs([process, *children], timeout=5)
                for child in alive:
                    child.kill()
            except psutil.Error:
                pass

    def revoke(self, folder):
        permit = Path(folder) / "permit.json"
        if permit.exists():
            document = json.loads(permit.read_text())
            write_json(permit, {**document, "armed": False, "revoked": True})

    def recover(self):
        for attempt in self.store.rows("SELECT * FROM attempts WHERE state='running'"):
            self.event("recovery", attempt=attempt["id"])
            self.kill_owned_worker(attempt)
            cleaned = self.stop_unit(attempt["id"])
            result = self.recover_result(attempt)
            self.revoke(attempt["folder"])
            self.apply_result(attempt, result, cleaned)
        self.grade_ready()

    def grade_ready(self):
        for row in self.store.rows("""SELECT j.id FROM jobs j WHERE j.state='pending'
            AND EXISTS(SELECT 1 FROM phases p WHERE p.job=j.id AND p.stage='code' AND p.state='complete')"""):
            self.finish_job(row["id"])

    def collect(self):
        for identifier, active in list(self.active.items()):
            process = active["process"]
            overdue = time.monotonic() - active["started"] > self.native_seconds + 45
            if process.poll() is None and not overdue:
                continue
            attempt = self.store.rows("SELECT * FROM attempts WHERE id=?", (identifier,))[0]
            cleaned = True
            if overdue:
                cleaned = self.stop_unit(identifier)
                self.kill_owned_worker(attempt)
            result = self.recover_result(attempt)
            if result["status"] == "unknown":
                cleaned = self.stop_unit(identifier)
            self.revoke(attempt["folder"])
            self.apply_result(attempt, result, cleaned)
            del self.active[identifier]
        self.grade_ready()

    def stop_vm(self):
        current = vm.active(vm.home())
        if current and current.get("running") and current["run"] == self.vm_run:
            if self.active:
                raise SafetyError("Cannot rotate a VM with active calls")
            vm.request(vm.home(), "stop")
            for _ in range(30):
                if not (vm.active(vm.home()) or {}).get("running"):
                    break
                time.sleep(1)
        self.vm_run = None

    def loop(self):
        if not self.acquire():
            self.store.close()
            return {"already_running": True}
        phase, error, last_busy = "running", None, time.monotonic()
        try:
            import ctypes

            self.guard()
            self.beat()
            self.store.put("machine", engine.machine_info())
            self.store.put(
                "session",
                {
                    "phase": phase,
                    "owner": self.owner,
                    "started_at": engine.now(),
                    "end_at": self.session_end.isoformat(),
                },
            )
            self.recover()
            while now() < self.session_end:
                self.beat()
                self.guard()
                window = next_window(self.plan, now())
                if window is None or window[0] > now():
                    phase = "waiting-for-window"
                    break
                end = min(self.session_end, window[1])
                if os.name == "nt":
                    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
                self.collect()
                done = self.store.rows("SELECT COUNT(*) n FROM jobs WHERE state='done'")[0]["n"]
                if done == len(self.plan["rows"]):
                    phase = "complete"
                    break
                if (
                    self.max_jobs is not None
                    and done - self.initial_done >= self.max_jobs
                    and not self.active
                ):
                    phase = "paused-at-job-limit"
                    break
                if now() + timedelta(seconds=self.lead) >= end and not self.active:
                    phase = "paused-at-window-end"
                    break
                eligible = [
                    p
                    for p in self.store.rows("SELECT * FROM providers")
                    if p["state"] != "attention" and p["until"] <= time.time()
                ]
                if eligible:
                    phase = "running"
                if not eligible and not self.active:
                    phase = "waiting-for-accounts"
                    # Quotas are checked with metadata only, never LLM polling.
                    soonest = min(
                        (
                            p["until"]
                            for p in self.store.rows("SELECT * FROM providers")
                            if p["state"] != "attention"
                        ),
                        default=0,
                    )
                    if not soonest:
                        phase = "needs-attention"
                        break
                if (
                    len(self.active) < self.plan["max_parallel_calls"]
                    and now() + timedelta(seconds=self.lead) < end
                    and psutil.virtual_memory().available >= 8 * 1024**3
                ):
                    for item in self.store.candidates():
                        busy = {a["provider"] for a in self.active.values()}
                        model = self.variants[item["model"]]
                        state = self.store.provider(model.provider)
                        if (
                            model.provider in busy
                            or state["state"] == "attention"
                            or state["until"] > time.time()
                            # Operator pause (account usage gauge): no new call; running calls finish.
                            or operator_paused(self.root, model.provider)
                        ):
                            continue
                        if not self.ensure_vm(end):
                            break
                        self.beat()
                        if self.dispatch(item, end):
                            last_busy = time.monotonic()
                        if len(self.active) >= self.plan["max_parallel_calls"]:
                            break
                if not self.active and time.monotonic() - last_busy > 120:
                    self.stop_vm()
                if time.monotonic() - self.last_export > 30:
                    self.store.put(
                        "session",
                        {
                            "phase": phase,
                            "owner": self.owner,
                            "updated_at": engine.now(),
                            "end_at": self.session_end.isoformat(),
                        },
                    )
                    export(self.root)
                    self.last_export = time.monotonic()
                time.sleep(0.5 if self.active else 15)
        except BaseException as exc:
            phase, error = "stopped", type(exc).__name__ + ": " + str(exc)
            self.event("controller_stopped", error=error)
        finally:
            for identifier in list(self.active):
                attempt = self.store.rows("SELECT * FROM attempts WHERE id=?", (identifier,))[0]
                cleaned = self.stop_unit(identifier)
                self.kill_owned_worker(attempt)
                self.revoke(attempt["folder"])
                self.apply_result(attempt, self.recover_result(attempt), cleaned)
                del self.active[identifier]
            try:
                self.stop_vm()
            except BaseException as exc:
                phase, error = "stopped", "VM cleanup: " + type(exc).__name__ + ": " + str(exc)
            if os.name == "nt":
                __import__("ctypes").windll.kernel32.SetThreadExecutionState(0x80000000)
            if phase == "running":
                phase = "paused-at-session-end"
            self.store.put(
                "session",
                {
                    "phase": phase,
                    "owner": self.owner,
                    "finished_at": engine.now(),
                    "error": error,
                    "end_at": self.session_end.isoformat(),
                },
            )
            if self.lock.exists() and json.loads(self.lock.read_text()) == self.owner:
                self.lock.unlink()
            self.store.close()
            export(self.root)
        return status(self.root)


def run(output, minutes=480, max_jobs=None):
    if type(minutes) is not int or not 5 <= minutes <= 480:
        raise ValueError("Controller sessions must be bounded to 5..480 minutes")
    return Runner(output, minutes, max_jobs).loop()


def auto(output, calibration=None, minutes=480):
    """Scheduled finite job, not a recurring LLM prompt. Calibration remains separate."""
    if type(minutes) is not int or not 5 <= minutes <= 480:
        raise ValueError("Automatic sessions must be bounded to 5..480 minutes")
    root, plan = load(output)
    if plan["source_hash"] != engine.source_hash():
        raise SafetyError("Frozen source changed; automatic delivery blocked")
    if (root / "STOP").exists():
        return {"stopped": True}
    if not status(root)["pending"]:
        return status(root)
    ends = min(now() + timedelta(minutes=minutes), datetime.fromisoformat(plan["deadline"]))
    if calibration:
        croot, cplan = load(calibration)
        if cplan["source_hash"] != plan["source_hash"] or cplan["data_role"] != "calibration":
            raise SafetyError("Calibration and measurement must use the same frozen source")
        cstatus = status(croot)
        if cstatus["pending"]:
            run(croot, minutes=min(10, minutes))
        cstore = Store(cplan["database"])
        try:
            if cstore.get("security_halt"):
                raise SafetyError(
                    "Calibration detected unverified native execution; automatic measurement blocked"
                )
            usable = cstore.rows("SELECT COUNT(*) n FROM phases WHERE stage='code' AND state='complete'")[0][
                "n"
            ]
        finally:
            cstore.close()
        if not usable:
            write_json(
                root / "automatic-status.json",
                {"phase": "waiting-for-calibration", "checked_at": engine.now()},
            )
            return status(root)
    remaining = int((ends - now()).total_seconds() / 60)
    if remaining < 5:
        return status(root)
    result = run(root, minutes=min(480, remaining))
    if result.get("already_running"):
        return result
    write_json(
        root / "automatic-status.json",
        {
            "phase": result["session"]["phase"],
            "checked_at": engine.now(),
            "done": result["done"],
            "planned": result["planned"],
        },
    )
    return result
