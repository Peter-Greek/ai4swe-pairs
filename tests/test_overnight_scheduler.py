import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai4swe.overnight import END, START
from ai4swe.safety import SafetyError
from ai4swe.schema import digest, write_json


@pytest.fixture
def helper(tmp_path, monkeypatch):
    source = Path(__file__).parents[1] / "scripts" / "overnight-scheduler.py"
    spec = importlib.util.spec_from_file_location("night_scheduler_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "__file__", str(tmp_path / "scripts" / "overnight-scheduler.py"))
    plan_path = tmp_path / "experiments" / "plan.json"
    document = {"project": str(tmp_path), "not_before": START, "not_after": END, "conductor": {"required": True}}
    document["plan_hash"] = digest(document)
    write_json(plan_path, document)
    return module, tmp_path, plan_path


def clock_at(module, monkeypatch, value):
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return value
    monkeypatch.setattr(module, "datetime", FrozenDatetime)


@pytest.mark.parametrize("operation", ["wake", "stop"])
def test_dry_run_does_not_wake_kill_or_load_models(helper, monkeypatch, operation):
    module, root, plan = helper
    monkeypatch.setattr(sys, "argv", ["scheduler", operation, "--plan", str(plan), "--dry-run"])
    assert module.main() == 0
    assert not (root / ".runtime").exists()


def test_wake_cannot_run_before_its_single_window(helper, monkeypatch):
    module, root, plan = helper
    clock_at(module, monkeypatch, datetime(2026, 11, 16, 7, tzinfo=UTC))
    monkeypatch.setattr(sys, "argv", ["scheduler", "wake", "--plan", str(plan)])
    with pytest.raises(SafetyError, match="Wake helper is outside"):
        module.main()
    assert not (root / ".runtime").exists()


def test_stop_cannot_run_early_or_kill_anything(helper, monkeypatch):
    module, root, plan = helper
    clock_at(module, monkeypatch, datetime(2026, 11, 16, 8, tzinfo=UTC))
    monkeypatch.setattr(sys, "argv", ["scheduler", "stop", "--plan", str(plan)])
    with pytest.raises(SafetyError, match="Stop helper is outside"):
        module.main()
    assert not (root / ".runtime").exists()


def test_stop_without_active_run_only_sets_project_stop_file(helper, monkeypatch):
    module, root, plan = helper
    clock_at(module, monkeypatch, datetime(2026, 11, 16, 16, tzinfo=UTC))
    monkeypatch.setattr(sys, "argv", ["scheduler", "stop", "--plan", str(plan)])
    assert module.main() == 0
    assert (root / ".runtime" / "overnight.stop").exists()
    assert json.loads((root / ".runtime" / "scheduler-stop.json").read_text())["status"] == "stop-requested"


@pytest.mark.parametrize("matching", [True, False])
def test_hard_stop_only_targets_verified_project_coordinator(helper, monkeypatch, matching):
    import psutil
    module, root, plan = helper
    clock_at(module, monkeypatch, datetime(2026, 11, 16, 16, tzinfo=UTC))
    monkeypatch.setattr(sys, "argv", ["scheduler", "stop", "--plan", str(plan)])
    output = root / "runs" / "test-owned"
    runtime = root / ".runtime"
    write_json(runtime / "overnight-active.json", {"pid": 777, "output": str(output), "plan_hash": "active-plan"})
    write_json(runtime / "overnight-permit.json", {"project": str(root), "not_after": END,
              "ledger": str(output / "usage-ledger.json"), "plan_hash": "active-plan"})
    (runtime / "overnight.running").write_text("777")
    operations = []

    def wait(timeout):
        if timeout == 10:
            raise psutil.TimeoutExpired(timeout)

    process = SimpleNamespace(cmdline=lambda: ["python", "-m", "ai4swe", "overnight", "run"] if matching else ["python", "unrelated.py"],
                              cwd=lambda: str(root), wait=wait, terminate=lambda: operations.append("terminate"))
    monkeypatch.setattr(psutil, "Process", lambda pid: process)
    if matching:
        assert module.main() == 0
        assert operations == ["terminate"]
    else:
        with pytest.raises(SafetyError, match="does not identify"):
            module.main()
        assert operations == []
    assert (runtime / "overnight.stop").exists()


@pytest.mark.parametrize("modified", [False, True])
def test_recovery_launcher_requires_matching_path_and_hash(helper, modified):
    from ai4swe.sandbox import sha
    module, root, _ = helper
    script = root / "scripts" / "recover-overnight.py"
    script.parent.mkdir()
    script.write_text("# trusted recovery test")
    metadata = {"recovery_launcher": str(script), "recovery_launcher_sha256": sha(script)}
    if modified:
        script.write_text("# changed")
    assert module.owned_command(["python", str(script), "--plan", "test"], root, metadata, metadata) is (not modified)
    assert not module.owned_command(["python", "unrelated.py"], root, metadata, metadata)
