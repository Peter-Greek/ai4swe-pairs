import json

import pytest

from ai4swe.billing import reconcile
from ai4swe.dataset import export_outcomes, task_split
from ai4swe.schema import write_json


def test_whole_task_split_is_stable_and_does_not_use_repeat_or_condition():
    assert task_split("code-clamp") == task_split("code-clamp")
    assert {task_split("code-clamp") for repeat in range(5) for condition in range(4)} == {task_split("code-clamp")}


def test_pilot_and_synthetic_exports_are_rejected(tmp_path):
    for mode in ("pilot", "synthetic"):
        write_json(tmp_path / "manifest.json", {"config": {"mode": mode}})
        with pytest.raises(ValueError, match="scored evidence"):
            export_outcomes(tmp_path, tmp_path / "export")


def billing_fixture(tmp_path, incomplete=False):
    write_json(tmp_path / "manifest.json", {"config": {"models": [{"id": "a", "provider": "openai"}]},
                                            "rows": [{"run_id": "one"}]})
    run = tmp_path / "attempts" / "one"
    write_json(run / "result.json", {"actual_usd": None})
    events = [{"event": "model_request", "model_id": "a"},
              {"event": "model_response", "model_id": "a", "usage": {"request_id": "resp-1"}}]
    if incomplete:
        events.append({"event": "model_request", "model_id": "a"})
    (run / "trajectory.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return run


def test_actual_charges_reconciled_by_observed_response_id(tmp_path):
    run = billing_fixture(tmp_path)
    csv = tmp_path / "bill.csv"
    csv.write_text("request_id,actual_usd\nresp-1,0.25\n")
    assert reconcile(tmp_path, csv)["complete_runs"] == 1
    assert json.loads((run / "result.json").read_text())["actual_usd"] == 0.25


def test_uncertain_attempt_keeps_actual_charge_missing(tmp_path):
    run = billing_fixture(tmp_path, incomplete=True)
    csv = tmp_path / "bill.csv"
    csv.write_text("request_id,actual_usd\nresp-1,0.25\n")
    assert reconcile(tmp_path, csv)["complete_runs"] == 0
    assert json.loads((run / "result.json").read_text())["actual_usd"] is None


@pytest.mark.parametrize("content", ["request_id,actual_usd\nunknown,1\n", "request_id,actual_usd\nresp-1,-1\n",
                                     "request_id,actual_usd\nresp-1,1\nresp-1,2\n"])
def test_unmatched_duplicate_negative_charges_rejected(tmp_path, content):
    billing_fixture(tmp_path)
    csv = tmp_path / "bill.csv"
    csv.write_text(content)
    with pytest.raises(ValueError):
        reconcile(tmp_path, csv)
