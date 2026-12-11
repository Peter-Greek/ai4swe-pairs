"""Collect preparation evidence. Read-only metadata/tests only; never starts inference."""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import psutil

from ai4swe.engine import source_hash
from ai4swe.overnight import capacity, read_plan, validate_window
from ai4swe.providers import request_json
from ai4swe.safety import PERMIT_ENV, SafetyError
from ai4swe.sandbox import readiness, sha
from ai4swe.schema import digest, write_json

project = Path(__file__).resolve().parents[1]
evidence = project / "experiments" / "overnight-preparation-20261115"
prepared = evidence / "prepared"
document = read_plan(prepared / "plan.json")
runtime = readiness()
tree = ET.parse(evidence / "final-tests.xml")
suites = tree.getroot().findall("testsuite")
tests = {key: sum(int(s.get(key, "0")) for s in suites) for key in ("tests", "failures", "errors", "skipped")}
tests["seconds"] = sum(float(s.get("time", "0")) for s in suites)
lint = subprocess.run([sys.executable, "-m", "ruff", "check", "src", "tests", "scripts/verify-preparation.py"],
                      cwd=project, capture_output=True, text=True, timeout=30, check=False)
try:
    validate_window(document)
    clock_gate = {"inside_window": True, "inference_started": False}
except SafetyError as error:
    clock_gate = {"inside_window": False, "launch_blocked": True, "message": str(error), "inference_started": False}
try:
    user_service = request_json("http://127.0.0.1:11434/api/ps", timeout=2)
except RuntimeError:
    user_service = {"availability": "unavailable; no service was started"}
proof = json.loads((prepared / "sandbox-probes.json").read_text(encoding="utf-8"))
files = [p for p in prepared.iterdir() if p.is_file()]
files += [evidence / "final-tests.xml", evidence / "final-test-console.log", evidence / "windows-inventory.json",
          project / "requirements-lock.txt", project / "scripts" / "start-overnight.ps1",
          project / "scripts" / "stop-overnight.ps1", project / "docs" / "overnight-run.md"]
result = {"verified_at": datetime.now(UTC).isoformat(), "source_hash": source_hash(), "plan_hash": document["plan_hash"],
          "runtime_hash": digest(runtime), "tests": tests, "real_ui_tests_excluded": 8,
          "lint_passed": lint.returncode == 0, "lint_output": lint.stdout + lint.stderr,
          "sandbox_probes": {"passed": proof["passed"], "checks": len(proof["checks"]), "proof_hash": digest(proof)},
          "model_inference_calls_issued_during_preparation": 0, "clock_gate": clock_gate,
          "armed": document["armed"], "auto_start": document["auto_start"], "planned_trials": document["planned_live_runs"],
          "permit_environment_present": PERMIT_ENV in os.environ,
          "global_permit_file_present": (project / ".runtime" / "overnight-permit.json").exists(),
          "global_running_lock_present": (project / ".runtime" / "overnight.running").exists(),
          "live_owned_server_smoke_tested": False, "live_gpu_inference_smoke_tested": False,
          "capacity_now": capacity(document, project), "total_ram_bytes": psutil.virtual_memory().total,
          "existing_user_ollama_metadata_only": user_service,
          "provenance": "JUnit from scripted/fake-provider core suite; real WASI probes; CIM Windows inventory; metadata-only /api/ps.",
          "sha256": {str(p.relative_to(project)): sha(p) for p in files}}
write_json(evidence / "verification.json", result)
print(json.dumps({k: result[k] for k in ("tests", "lint_passed", "sandbox_probes", "armed", "auto_start", "planned_trials", "capacity_now")}, indent=2))
if tests["failures"] or tests["errors"] or not proof["passed"] or lint.returncode:
    raise SystemExit(1)
