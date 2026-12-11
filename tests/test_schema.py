from collections import Counter
from dataclasses import replace

import pytest

from ai4swe.demo import demo_batch
from ai4swe.engine import parse_action
from ai4swe.schema import Batch, Limits, Model, digest, plan


def test_initial_matrix_is_balanced_and_reproducible():
    batch = demo_batch()
    rows = plan(batch)
    assert len(rows) == 240
    assert rows == plan(batch)
    assert len({r["run_id"] for r in rows}) == 240
    assert set(Counter((r["task_id"], r["condition"]) for r in rows).values()) == {5}
    assert set(Counter(r["condition"] for r in rows).values()) == {60}
    assert rows != plan(replace(batch, seed=42))


def test_added_model_gets_solo_and_both_role_orders():
    batch = demo_batch()
    batch = replace(batch, models=batch.models + (Model("c", "scripted", "fixture-c", "fixture-c"),))
    assert len(plan(batch)) == 60 * 3**2


@pytest.mark.parametrize("kwargs", [{"seconds": 0}, {"tokens": -1}, {"tokens": 3.2}, {"turns": True},
                                   {"seconds": float("nan")}, {"seconds": float("inf")}])
def test_invalid_limits_fail(kwargs):
    with pytest.raises(ValueError):
        Limits(**kwargs)


@pytest.mark.parametrize("url", ["http://example.com", "https://key:secret@example.com", "file:///tmp/test"])
def test_endpoint_restrictions(url):
    with pytest.raises(ValueError):
        Model("a", "openai", "model", "family", base_url=url)


def test_synthetic_cannot_be_labeled_scored_or_pilot():
    with pytest.raises(ValueError, match="synthetic only"):
        replace(demo_batch(), mode="pilot")
    with pytest.raises(ValueError, match="synthetic only"):
        replace(demo_batch(), mode="scored")


def test_real_study_draft_has_240_runs():
    from pathlib import Path
    batch = Batch.read(Path(__file__).parents[1] / "configs" / "study-draft.json")
    assert len(plan(batch)) == 240
    with pytest.raises(ValueError, match="five repeats"):
        replace(batch, repeats=1)
    with pytest.raises(ValueError, match="distinct"):
        replace(batch, models=(batch.models[0], replace(batch.models[1], family=batch.models[0].family)))


def test_parse_action_rejects_extra_payload():
    with pytest.raises(ValueError):
        parse_action('{"type":"done","summary":"ok","shell":"anything"}')
    with pytest.raises(ValueError):
        parse_action('{"type":"tool","name":"files.read","arguments":[]}')
    assert parse_action('```json\n{"type":"done","summary":"ok"}\n```')["type"] == "done"


def test_canonical_digest_is_order_independent():
    assert digest({"a": 1, "b": 2}) == digest({"b": 2, "a": 1})


def test_atomic_json_write_tolerates_a_brief_windows_reader_lock(tmp_path, monkeypatch):
    from pathlib import Path

    from ai4swe.schema import write_json
    original = Path.replace
    attempts = []

    def transient_lock(self, target):
        attempts.append(1)
        if len(attempts) == 1:
            raise PermissionError("simulated reader sharing violation")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", transient_lock)
    path = tmp_path / "state.json"
    write_json(path, {"revision": 2})
    assert len(attempts) == 2
    assert '"revision": 2' in path.read_text()
