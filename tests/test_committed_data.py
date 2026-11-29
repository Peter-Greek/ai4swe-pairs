"""Consistency of the committed data, prompts and analysis (added for this repository; no model calls)."""

from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import json
import sys
import tarfile
from pathlib import Path, PureWindowsPath

import pytest

from ai4swe import compact_protocol, compact_tasks
from ai4swe.schema import digest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MEASURED = {
    "compact-measurement-20261124-v2": (432, 401),
    "compact-implement-measurement-20261128-v2": (288, 239),
    "compact-mid-measurement-20261128": (240, 235),
}
CALIBRATION = {
    "compact-calibration-20261124-v2": 6,
    "compact-implement-calibration-20261128-v2": 6,
    "compact-mid-calibration-20261128": 3,
}
FINAL = [*MEASURED, *CALIBRATION]


def script(name):
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def plan(name):
    return json.loads((DATA / name / "plan.json").read_text(encoding="utf-8"))


def records(name):
    with gzip.open(ROOT / "outputs" / f"{name}.jsonl.gz", "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def text(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def test_analysis_regenerates_the_published_all_tier_tables(tmp_path, monkeypatch, capsys):
    analyze = script("analyze_compact")
    folders = [str(DATA / name) for name in MEASURED]
    monkeypatch.setattr(sys, "argv", ["analyze_compact.py", folders[2], folders[1], folders[0], "--out", str(tmp_path)])
    analyze.main()
    capsys.readouterr()
    published = DATA / "compact-mid-measurement-20261128"
    assert text(tmp_path / "analysis.md") == text(published / "analysis-all-tiers.md")
    assert json.loads(text(tmp_path / "analysis.json")) == json.loads(text(published / "analysis.json"))


@pytest.mark.parametrize("name", FINAL)
def test_outputs_cover_every_workflow_and_match_results_and_calls(name):
    rows, found = plan(name)["rows"], records(name)
    assert [r["job_id"] for r in found] == [r["id"] for r in rows]
    for record in found:
        stored = DATA / name / "results" / (record["job_id"] + ".json")
        assert record["result"] == json.loads(stored.read_text(encoding="utf-8"))
        assert record["candidate_graded"] == bool(record["result"]["checks"])
        stages = [s["stage"] for s in record["stages"]]
        assert stages == (["code"] if record["role"] == "direct" else ["plan", "code"][: len(stages)])
        assert sum(s["requests"] for s in record["stages"]) == record["result"]["model_calls"]
    with (DATA / name / "calls.csv").open(encoding="utf-8", newline="") as handle:
        calls = {row["id"]: row for row in csv.DictReader(handle)}
    stages = {s["attempt_id"]: s for r in found for s in r["stages"]}
    assert set(calls) == set(stages)
    assert all(int(calls[k]["known_tokens"]) == s["known_tokens"] for k, s in stages.items())
    expected = MEASURED.get(name, (CALIBRATION.get(name), None))
    assert len(found) == expected[0]
    if expected[1] is not None:
        assert sum(r["result"]["success"] for r in found) == expected[1]


def test_measured_campaigns_total_960_workflows():
    assert sum(len(records(name)) for name in MEASURED) == 960


@pytest.mark.parametrize("name", FINAL)
def test_task_fixtures_are_rebuilt_exactly_by_the_builders_and_match_plan_hashes(name):
    document = plan(name)
    tier = document.get("tier", "repair")
    builder = {"repair": compact_tasks.build, "implement": compact_tasks.build_hard, "mid": compact_tasks.build_mid}[tier]
    for task_id, expected_hash in document["task_hashes"].items():
        stored = json.loads((ROOT / "tasks" / tier / f"{task_id}.json").read_text(encoding="utf-8"))
        family, variant = task_id.split("-")[1:3]
        calibration = variant.startswith("cal")
        rebuilt = builder(family, int(variant.removeprefix("cal").removeprefix("r")), calibration)
        assert json.loads(json.dumps(rebuilt.frozen())) == stored
        assert digest(stored) == expected_hash


def test_prompt_files_match_the_protocol_code_and_real_requests():
    generate = script("generate_prompts")
    for name, expected in generate.expected_files().items():
        assert (ROOT / "prompts" / name).read_text(encoding="utf-8") == expected, name
    examples = sorted((ROOT / "prompts/examples").glob("*/*.json"))
    assert len(examples) == 4 * 2 + 4 * 2 + 4 * 3
    for path in examples:
        example = json.loads(path.read_text(encoding="utf-8"))
        tier, kind = path.parent.name, path.name.split(".")[1]
        stage = "plan" if kind == "plan" else "code"
        mode = "repair" if tier == "repair" else "implement"
        system, user = example["messages"]
        assert system["content"] == compact_protocol.prompt(stage, mode, kind == "direct")
        assert system["response_schema"] == compact_protocol.schema(stage)
        packet = json.loads(user["content"])
        assert ("mode" in packet) == (tier != "repair")
        assert ("implementation_plan" in packet) == (kind == "code")


def test_frozen_source_snapshots_hash_to_the_plan_source_hash():
    # engine.source_hash() keys files by their OS-relative path; the campaigns ran on Windows.
    for name in MEASURED:
        with tarfile.open(DATA / name / "protocol-source.tar.gz") as tar:
            files = {
                str(PureWindowsPath(*Path(m.name).parts[1:])): tar.extractfile(m).read().hex()
                for m in tar.getmembers()
                if m.isfile() and Path(m.name).suffix in {".py", ".ps1", ".swift", ".sh"}
            }
        assert digest(dict(sorted(files.items()))) == plan(name)["source_hash"]
        calibration = name.replace("measurement", "calibration")
        assert plan(calibration)["source_hash"] == plan(name)["source_hash"]


def test_mid_tier_preregistration_hash_is_unchanged():
    record = json.loads((DATA / "compact-mid-measurement-20261128/preregistration.json").read_text(encoding="utf-8"))
    document = (ROOT / "docs/mid-tier-preregistration.md").read_bytes()
    assert hashlib.sha256(document).hexdigest() == record["sha256"]


def test_repair_cap_amendment_changed_only_scheduling_fields():
    folder = DATA / "compact-measurement-20261124-v2"
    before = json.loads((folder / "plan-before-cap-amendment-20261128.json").read_text(encoding="utf-8"))
    after = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    assert changed == {"daily_requests_per_provider", "daily_tokens_per_provider", "amendments", "plan_hash"}


def test_committed_files_contain_no_absolute_user_paths():
    needles = [str(Path.home()), str(Path.home()).replace("\\", "\\\\"), str(Path.home()).replace("\\", "/")]
    for path in [*DATA.rglob("*.json"), *DATA.rglob("*.md"), *DATA.rglob("*.csv")]:
        content = path.read_text(encoding="utf-8")
        assert not any(n in content for n in needles), path
    for path in (ROOT / "outputs").glob("*.gz"):
        content = gzip.decompress(path.read_bytes()).decode("utf-8")
        assert not any(n in content for n in needles), path


@pytest.mark.wasi
@pytest.mark.parametrize("name", list(MEASURED))
def test_stored_candidates_regrade_to_the_frozen_result_in_wasi(name):
    regrade = script("regrade")
    graded = [r for r in records(name) if r["candidate_graded"]]
    sample = [graded[0], next(r for r in graded if not r["result"]["success"])]
    assert regrade.main([str(DATA / name), "--jobs", *[r["job_id"] for r in sample]]) == 0
