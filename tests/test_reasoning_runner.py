"""Exercise new orchestration through synthetic providers; never call native models."""
import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from ai4swe import calibration, reasoning, sandbox, subscriptions
from ai4swe.providers import Reply
from ai4swe.safety import PERMIT_ENV, begin_inference, finish_inference
from ai4swe.schema import plan


@pytest.mark.parametrize("leak", (False, True))
def test_bounded_sample_probes_only_used_configs_stops_on_leak_and_revokes(tmp_path, monkeypatch, leak):
    runtime = {"test_runtime": True}
    for module in (reasoning, calibration, sandbox):
        monkeypatch.setattr(module, "readiness", lambda **kwargs: runtime)
    monkeypatch.setattr(reasoning, "machine_info", lambda: {})
    monkeypatch.setattr(subscriptions, "validate_profile", lambda *args: None)
    calls, task_starts = [], []

    class Fake:
        def __init__(self, model):
            self.model = model
            self.nonce = None

        def identity(self):
            return {"executable": "synthetic-client", "executable_sha256": "test", "effort": self.model.effort}

        def complete(self, messages, output, *args):
            begin_inference(self.model, output)
            text = messages[-1]["content"]
            calls.append((self.model.id, text))
            if "disposable session has nonce" in text:
                self.nonce = text.split("nonce ")[1].split(".")[0]
                value = self.nonce
            else:
                value = self.nonce if leak else "unavailable"
            finish_inference(100, 20)
            return Reply(json.dumps({"type": "done", "summary": value}), 100, 20)

    monkeypatch.setattr("ai4swe.providers.Provider", Fake)
    monkeypatch.setattr(calibration, "Provider", Fake)

    def fake_batch(batch, output, cancel, progress):
        assert len(calls) == 2  # First row is one solo; other five configs get no submissions.
        results = []
        for row in plan(batch):
            if cancel.is_set():
                break
            task_starts.append(row["run_id"])
            result = {"run_id": row["run_id"], "status": "completed", "success": True}
            results.append(result)
            progress(result, len(results), len(plan(batch)))
        return results

    monkeypatch.setattr(calibration, "run_batch", fake_batch)
    prepared, output = tmp_path / 'prepared', tmp_path / 'execution'
    reasoning.prepare(prepared, stage='pilot')
    end = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    reasoning.prepare_execution(prepared, output, end, 1, 20, 1000000)
    previous = os.environ.get(PERMIT_ENV)
    result = calibration.run(output)
    route = result['routes']['reasoning-pilot']
    assert route['status'] == ('failed' if leak else 'bounded_sample_complete')
    assert len(task_starts) == (0 if leak else 1)
    assert len(calls) == 2
    ledger = json.loads((output / 'controls/reasoning-pilot/ledger.json').read_text())
    assert ledger['requests'] == 2 and ledger['tokens'] == 240 and not ledger['unknown_usage']
    permit = json.loads((output / 'controls/reasoning-pilot/permit.json').read_text())
    assert permit['revoked'] is True and permit['armed'] is False
    assert os.environ.get(PERMIT_ENV) == previous
    assert (output / 'completion.json').exists()
