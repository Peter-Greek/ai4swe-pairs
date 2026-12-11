import importlib.util
import json
from pathlib import Path

import pytest

from ai4swe import engine
from ai4swe.demo import demo_batch
from ai4swe.schema import plan, write_json


def test_posthoc_success_cannot_reclassify_official_failure_or_repeat_diagnostic(tmp_path, monkeypatch):
    path = Path(__file__).parents[1] / "scripts" / "posthoc-checks.py"
    spec = importlib.util.spec_from_file_location("posthoc_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "__file__", str(tmp_path / "scripts" / path.name))
    monkeypatch.setattr(engine, "machine_info", lambda: {})
    monkeypatch.setattr(module, "validate_manifest", lambda *args: None)
    batch = demo_batch(1, task_ids=["code-clamp"])
    parent = tmp_path / "runs" / "test"
    directory = parent / "overnight-coding-baseline"
    engine.freeze(batch, directory)
    row = plan(batch)[0]
    result_file = directory / "attempts" / row["run_id"] / "result.json"
    result = {**row, "status": "error", "success": False}
    write_json(result_file, result)
    workspace = result_file.parent / "workspace"
    workspace.mkdir()
    (workspace / "solution.py").write_text("# not executed on host")
    calls = []
    monkeypatch.setattr(module, "evaluate", lambda *args, **kwargs: calls.append(1) or {"passed": True})
    output = tmp_path / "experiments" / "diagnostics"
    summary = module.run(parent, output)
    diagnostic = json.loads(Path(summary["files"][0]).read_text())
    assert diagnostic["all_posthoc_checks_passed"] and not diagnostic["official_workflow_success"]
    assert json.loads(result_file.read_text()) == result
    count = len(calls)
    assert module.run(parent, output)["new"] == 0 and len(calls) == count
    with pytest.raises(RuntimeError, match="project"):
        module.run(tmp_path / "unrelated", output)
