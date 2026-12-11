"""Frontier tier (Dec 2026): families, references in WASI, prompt size and campaign preparation."""

import json
from pathlib import Path

import pytest

from ai4swe import compact_campaign as campaign
from ai4swe import compact_protocol, compact_tasks, frontier_cases
from ai4swe.grading import check_cases

NAMES = tuple(frontier_cases.FAMILIES)
FIXTURES = Path(__file__).parent / "fixtures" / "frontier"


def test_family_table_is_complete_and_every_family_has_a_reference():
    assert len(NAMES) == 6
    for name, (entrypoint, args, specification, factory) in frontier_cases.FAMILIES.items():
        assert entrypoint.isidentifier() and callable(factory) and args.strip()
        assert "ValueError" in specification or "None" in specification or "int" in specification
        assert (FIXTURES / (name + ".py")).is_file()
        assert f"def {entrypoint}(" in (FIXTURES / (name + ".py")).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_cases_are_deterministic_json_and_fit_the_guest_output_limit(name):
    first, second = compact_tasks.build_frontier(name, 1), compact_tasks.build_frontier(name, 1)
    assert first.frozen() == second.frozen()
    assert len(first.public_cases) == 3 and len(first.private_cases) >= 3
    for key, cases in first.private_cases.items():
        assert cases and len({c["id"] for c in cases}) == len(cases)
        encoded = json.dumps([{"id": c["id"], "value": c.get("expected"), "exception": c.get("exception")}
                              for c in cases], allow_nan=False)
        assert len(encoded) < 48_000, (name, key)  # the guest prints at most 64 KB
        assert "float" not in {type(c.get("expected")).__name__ for c in cases}
    # Different repeats and the calibration seeds give different hidden instances.
    assert compact_tasks.build_frontier(name, 2).private_cases != first.private_cases
    assert compact_tasks.build_frontier(name, 1, calibration=True).private_cases != first.private_cases


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("repeat, calibration", [(1, False), (2, False), (1, True)])
def test_stub_fails_and_reference_passes_every_group_in_wasi(name, repeat, calibration, tmp_path):
    task = compact_tasks.build_frontier(name, repeat, calibration)
    workspace = tmp_path / "candidate"
    workspace.mkdir()
    (workspace / "solution.py").write_text(task.files["solution.py"], encoding="utf-8")
    assert not check_cases(workspace, task.entrypoint, task.public_cases, timeout=15)["passed"]
    (workspace / "solution.py").write_text((FIXTURES / (name + ".py")).read_text(encoding="utf-8"), encoding="utf-8")
    assert check_cases(workspace, task.entrypoint, task.public_cases, timeout=15, public=True)["passed"]
    for key, cases in task.private_cases.items():
        result = check_cases(workspace, task.entrypoint, list(cases), timeout=15)
        assert result["passed"], (name, repeat, key, result.get("failures"), result.get("error"))
        # Keep a wide margin under the 10e9-instruction budget (about 1.1e9 is interpreter start-up).
        assert result["fuel_used"] < 4_000_000_000, (name, key, result["fuel_used"])
    packet = compact_tasks.public_packet(task)
    assert packet["mode"] == "implement" and "private_cases" not in packet
    assert compact_tasks.BUDGET_NOTE.strip() in task.goal


@pytest.mark.parametrize("name", NAMES)
def test_code_prompt_with_a_full_length_plan_fits_the_context_reservation(name):
    task = compact_tasks.build_frontier(name, 1)
    plan = "x" * compact_protocol.FRONTIER_PLAN_CHARS
    packet = compact_protocol.messages("code", compact_tasks.public_packet(task), plan,
                                       plan_chars=compact_protocol.FRONTIER_PLAN_CHARS)
    assert sum(len(m["content"].encode()) for m in packet) + 32768 + 8192 <= 65536
    planning = compact_protocol.messages("plan", compact_tasks.public_packet(task),
                                         plan_chars=compact_protocol.FRONTIER_PLAN_CHARS)
    assert "4000 characters" in planning[0]["content"]


def test_oracle_edge_semantics_that_the_contracts_promise():
    fc = frontier_cases
    assert fc.regexcount_oracle("a{2}{3}", 6) == 1 and fc.regexcount_oracle("a|", 0) == 1
    assert fc.regexcount_oracle("[^abc]", 1) == 0 and fc.regexcount_oracle("", 0) == 1
    for bad in ("*a", "a{10}", "[]", "a{3,2}", "a b", "(a"):
        with pytest.raises(ValueError):
            fc.regexcount_oracle(bad, 1)
    assert fc.kcover_oracle([[1, 3, 2], [3, 5, 2], [1, 5, 3]], 1) == 4
    assert fc.kcover_oracle([[0, 10, 5]] * 3, 2) == 10
    # Fewest legs among earliest journeys, not the legs of the earliest way to an intermediate station.
    assert fc.transit_oracle(*fc.TRANSIT_EDGE[0]) == [15, 2]
    assert fc.transit_oracle(*fc.TRANSIT_EDGE[2]) == [23, 3]
    assert fc.polynorm_oracle("z^2 + a*z + a^2*b - b^3") == "a^2*b - b^3 + a*z + z^2"
    assert fc.polynorm_oracle("-2^2") == "-4" and fc.polynorm_oracle("2--x") == "x + 2"
    sheet = fc.sheet_oracle({"A1": "=1/0+B1", "B1": "=B1", "C1": "=B1+1/0", "D1": "=-7/2", "E1": "=SUM (1)"})
    assert sheet == {"A1": "#DIV/0!", "B1": "#CYCLE!", "C1": "#CYCLE!", "D1": -3, "E1": "#PARSE!"}
    assert fc.cron_oracle("0 0 29 2 *", "2097-01-01 00:00", 3) == ["2104-02-29 00:00"]
    assert fc.cron_oracle("0 12 13 * 5", "2026-02-01 00:00", 2) == ["2026-02-06 12:00", "2026-02-13 12:00"]
    assert fc.cron_oracle("5 4 * * 7", "2026-06-01 00:00", 1) == fc.cron_oracle("5 4 * * 0", "2026-06-01 00:00", 1)


def test_frontier_prepare_screen_and_measurement_bands(tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad", repeats=1, calibration=True, tier="frontier", families=["nope"],
                             band="screen")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad2", repeats=1, tier="frontier", families=["cron"], band="screen")
        campaign.prepare(tmp_path / "screen", repeats=1, calibration=True, tier="frontier",
                         families=["regexcount", "cron"], band="screen")
        campaign.prepare(tmp_path / "medium", repeats=2, tier="frontier", families=["transit", "sheet"],
                         band="medium")
    _, screen = campaign.load(tmp_path / "screen")
    _, medium = campaign.load(tmp_path / "medium")
    for plan in (screen, medium):
        assert plan["tier"] == "frontier" and plan["task_suite"] == compact_tasks.FRONTIER_VERSION
        assert plan["protocol"] == compact_protocol.FRONTIER_VERSION and plan["plan_chars"] == 4000
    assert screen["data_role"] == "calibration" and screen["band"] == "screen"
    assert {r["task"].rsplit("-", 1)[0] for r in screen["rows"]} == {"frontier-regexcount", "frontier-cron"}
    assert all(r["task"].endswith("-cal1") for r in screen["rows"])
    assert medium["data_role"] == "prospective-measurement" and medium["band"] == "medium"
    assert len(medium["conditions"]) == 16 and medium["families"] == ["transit", "sheet"]
    assert len(medium["rows"]) == 2 * 2 * 16
