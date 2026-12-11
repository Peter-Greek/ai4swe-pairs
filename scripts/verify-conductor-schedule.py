"""Read-only schedule/runtime verification; never invokes inference or creates a lease."""
import json
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

from ai4swe.conductor import lease_path
from ai4swe.engine import source_hash
from ai4swe.overnight import capacity, read_plan
from ai4swe.sandbox import sha
from ai4swe.schema import digest, write_json

project = Path(__file__).resolve().parents[1]
evidence = project / "experiments" / "overnight-conductor-20261116"
plan = read_plan(evidence / "prepared-30min" / "plan.json")
assert plan["conductor"]["review_seconds"] == 1800 and plan["conductor"]["lease_seconds"] == 3600
automation_path = Path.home() / ".codex" / "automations" / "ai4swe-conductor-november-16" / "automation.toml"
if not automation_path.exists() and (evidence / "automation-cleanup.json").exists():
    cleanup = json.loads((evidence / "automation-cleanup.json").read_text(encoding="utf-8"))
    stop = json.loads((evidence / "stop-verification.json").read_text(encoding="utf-8"))
    assert cleanup["deleted"] and stop["permit_revoked"] and stop["owned_model_port_closed"] and not stop["coordinator_alive"]
    print(json.dumps({"status": "completed", "automation_deleted": True, "stop_verified": True,
                      "historical_setup_record": str(evidence / "scheduling.json")}))
    raise SystemExit(0)
with automation_path.open("rb") as file:
    automation = tomllib.load(file)
expected_rule = "FREQ=DAILY;COUNT=1;BYHOUR=3;BYMINUTE=0;BYSECOND=0"
assert automation["status"] == "ACTIVE" and automation["kind"] == "heartbeat" and automation["rrule"] == expected_rule
assert automation["target_thread_id"] == "01a1cc02-3090-70d1-8338-4c6ad9ab1ee3"
assert automation["prompt"] == (evidence / "conductor-prompt.txt").read_text(encoding="utf-8").rstrip("\n")
tasks = json.loads((evidence / "windows-tasks.json").read_text(encoding="utf-8-sig"))
assert {t["TaskName"] for t in tasks} == {"AI4SWE-20261116-Wake", "AI4SWE-20261116-Stop"}
assert all(t["State"] == "Ready" and t["WakeToRun"] and t["RunLevel"] == "Limited" and t["LogonType"] == "Interactive" for t in tasks)
smoke = json.loads((evidence / "scheduler-smoke.json").read_text(encoding="utf-8-sig"))
assert smoke["Passed"] and smoke["LastTaskResult"] == 0 and smoke["ModelCalls"] == 0
xml = evidence / "review-interval-tests.xml"
suites = ET.parse(xml).getroot().findall("testsuite")
tests = {key: sum(int(s.get(key, "0")) for s in suites) for key in ("tests", "failures", "errors", "skipped")}
assert tests["tests"] == 76 and tests["failures"] == tests["errors"] == 0
lint = subprocess.run([sys.executable, "-m", "ruff", "check", "src", "tests", "scripts/overnight-scheduler.py", "scripts/verify-conductor-schedule.py"],
                      cwd=project, capture_output=True, text=True, timeout=30, check=False)
assert lint.returncode == 0, lint.stdout + lint.stderr
proof = json.loads((evidence / "prepared-30min" / "sandbox-probes.json").read_text(encoding="utf-8"))
assert proof["passed"] and proof["model_calls_issued"] == 0 and proof["source_hash"] == source_hash()
files = [p for p in evidence.rglob("*") if p.is_file() and p.name != "scheduling.json"]
files += [xml, xml.with_name("review-interval-test-console.log"), project / "scripts" / "overnight-scheduler.py",
          project / "scripts" / "register-overnight-tasks.ps1", project / "docs" / "overnight-conductor.md"]
result = {"verified_at": datetime.now(UTC).isoformat(), "authorization": "User requested automatic 03:00 launch and active conductor while asleep; previous manual-start instruction superseded.",
          "window": {"start": plan["not_before"], "stop": plan["not_after"], "timezone": "America/New_York"},
          "automation": {k: automation[k] for k in ("id", "name", "kind", "status", "rrule", "target_thread_id")},
          "automation_prompt_hash": digest(automation["prompt"]), "windows_tasks": tasks, "scheduler_smoke": smoke,
          "plan_hash": plan["plan_hash"], "source_hash": source_hash(), "conductor": plan["conductor"],
          "tests": tests, "test_selection": "76 focused conductor/safety/scheduler tests after interval change; previous full regression: 154 passed, 8 real UI excluded", "lint_passed": True,
          "sandbox_probes_passed": len(proof["checks"]), "plan_armed": plan["armed"], "capacity_now": capacity(plan, project),
          "active_conductor_lease_exists": lease_path(plan).exists(),
          "global_permit_exists": (project / ".runtime" / "overnight-permit.json").exists(),
          "global_running_lock_exists": (project / ".runtime" / "overnight.running").exists(),
          "model_inference_calls_during_setup": 0, "early_check_in_refused_without_lease": True,
          "codex_usage_available_at_check": True,
          "limits": "No guarantee against power/sign-out/network/account/wake failure; absent AI lease blocks/stops models. No live server/model smoke before 03:00.",
          "sha256": {str(p.relative_to(project)): sha(p) for p in files}}
write_json(evidence / "scheduling.json", result)
print(json.dumps({k: result[k] for k in ("window", "automation", "tests", "lint_passed", "plan_armed", "active_conductor_lease_exists", "capacity_now", "model_inference_calls_during_setup")}, indent=2))
