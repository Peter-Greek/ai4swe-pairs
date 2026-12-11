"""Second frontier tier (Dec 6, 2026): families, references in WASI, prompt size and determinism."""

import json
from pathlib import Path

import pytest

from ai4swe import compact_protocol, compact_tasks, frontier2_cases
from ai4swe.grading import check_cases

NAMES = tuple(frontier2_cases.FAMILIES)
FIXTURES = Path(__file__).parent / "fixtures" / "frontier2"


def test_family_table_is_complete_and_every_family_has_a_reference():
    for name, (entrypoint, args, specification, factory) in frontier2_cases.FAMILIES.items():
        assert entrypoint.isidentifier() and callable(factory) and args.strip()
        assert specification.strip() and f"{entrypoint}(" in specification
        assert (FIXTURES / (name + ".py")).is_file()
        assert f"def {entrypoint}(" in (FIXTURES / (name + ".py")).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_cases_are_deterministic_json_and_fit_the_guest_output_limit(name):
    first, second = compact_tasks.build_frontier2(name, 1), compact_tasks.build_frontier2(name, 1)
    assert first.frozen() == second.frozen()
    assert first.id == f"frontier2-{name}-r1"
    assert len(first.public_cases) == 3 and len(first.private_cases) >= 3
    for key, cases in first.private_cases.items():
        assert cases and len({c["id"] for c in cases}) == len(cases)
        encoded = json.dumps([{"id": c["id"], "value": c.get("expected"), "exception": c.get("exception")}
                              for c in cases], allow_nan=False)
        assert len(encoded) < 48_000, (name, key)  # the guest prints at most 64 KB
    assert compact_tasks.build_frontier2(name, 2).private_cases != first.private_cases
    assert compact_tasks.build_frontier2(name, 1, calibration=True).private_cases != first.private_cases


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("repeat, calibration", [(1, False), (2, False), (1, True)])
def test_stub_fails_and_reference_passes_every_group_in_wasi(name, repeat, calibration, tmp_path):
    task = compact_tasks.build_frontier2(name, repeat, calibration)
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
    task = compact_tasks.build_frontier2(name, 1)
    plan = "x" * compact_protocol.FRONTIER_PLAN_CHARS
    packet = compact_protocol.messages("code", compact_tasks.public_packet(task), plan,
                                       plan_chars=compact_protocol.FRONTIER_PLAN_CHARS)
    # frontier2 reserves a 98304-token context: prompt bytes (a token is at least one byte) plus the
    # 16384-token code allowance and the 8192-token plan allowance must fit.
    assert sum(len(m["content"].encode()) for m in packet) + 16384 + 8192 <= 98304


def test_sqlmini_semantics_the_contract_promises():
    run = frontier2_cases.sqlmini_oracle
    db = {"p": {"columns": ["id", "n"], "rows": [[1, 7], [2, None], [3, -7]]}, "e": {"columns": ["id"], "rows": []}}
    assert run(db, "SELECT -7 / 2, -7 % 3, 7 % -3, 1 / 0 FROM p WHERE id = 1")["rows"] == [[-3, -1, 1, None]]
    assert run(db, "SELECT COUNT(*), SUM(id) FROM e") == {"columns": ["COUNT(*)", "SUM(id)"], "rows": [[0, None]]}
    assert run(db, "SELECT n FROM p ORDER BY n DESC")["rows"] == [[7], [-7], [None]]
    assert run(db, "SELECT NULL AND 0, NULL OR 1, n IN (1, NULL) FROM p WHERE id = 1")["rows"] == [[0, 1, None]]
    assert run(db, "SELECT x.n AS m FROM p x ORDER BY m LIMIT 1 OFFSET 1")["rows"] == [[-7]]
    for bad in ("SELECT n, COUNT(*) FROM p", "SELECT id FROM p ORDER BY COUNT(*)", "SELECT ID FROM p",
                "SELECT n FROM p HAVING n > 1", "SELECT 1a FROM p", "SELECT id FROM p, e",
                "SELECT id FROM p JOIN e ON 1 = 1", "SELECT DISTINCT n FROM p ORDER BY id"):
        with pytest.raises(ValueError):
            run(db, bad)


def test_rrule_semantics_the_contract_promises():
    run = frontier2_cases.rrule_oracle
    # RFC 5545 examples: every other week on Tuesday and Sunday, WKST changes the result.
    start = "1997-08-05T09:00:00"
    assert run("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SU;WKST=SU", start, start, 4)[1:] == [
        "1997-08-17T09:00:00", "1997-08-19T09:00:00", "1997-08-31T09:00:00"]
    assert run("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SU;WKST=MO", start, start, 4)[1:] == [
        "1997-08-10T09:00:00", "1997-08-19T09:00:00", "1997-08-24T09:00:00"]
    assert run("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-2", "1997-09-29T09:00:00", start, 3) == [
        "1997-09-29T09:00:00", "1997-10-30T09:00:00", "1997-11-27T09:00:00"]
    # Days that do not exist never occur; dtstart occurs only if the rule produces it.
    assert run("FREQ=MONTHLY", "2026-01-31T10:00:00", "2026-01-01T00:00:00", 2) == [
        "2026-01-31T10:00:00", "2026-03-31T10:00:00"]
    assert run("FREQ=MONTHLY;BYMONTHDAY=1;COUNT=2", "2026-05-05T12:00:00", "2000-01-01T00:00:00", 9) == [
        "2026-06-01T12:00:00", "2026-07-01T12:00:00"]
    # Plain and ordinal BYDAY items are a union (python-dateutil intersects them).
    assert len(run("FREQ=MONTHLY;BYDAY=MO,-1FR", "2026-03-01T09:00:00", "2026-03-01T00:00:00", 6)) == 6
    # WEEKLY BYSETPOS sees the whole first week, not only the days from dtstart on (dateutil's first week).
    assert run("FREQ=WEEKLY;BYSETPOS=3;BYDAY=TU,MO,TH", "1963-11-05T16:00:00", "1963-11-05T16:00:00", 1) == [
        "1963-11-07T16:00:00"]
    # ISO weeks at year ends and the end of the calendar.
    assert run("FREQ=YEARLY;BYWEEKNO=53;BYDAY=TH", "2015-01-01T10:00:00", "2015-01-01T00:00:00", 2) == [
        "2015-12-31T10:00:00", "2020-12-31T10:00:00"]
    assert run("FREQ=WEEKLY;BYDAY=FR,SA,SU", "9999-12-20T23:00:00", "9999-12-25T00:00:00", 9)[-1] == "9999-12-31T23:00:00"
    for bad in ("FREQ=WEEKLY;BYDAY=1MO", "FREQ=DAILY;COUNT=2;UNTIL=20300101T000000", "FREQ=DAILY;BYSETPOS=1",
                "FREQ=MONTHLY;BYWEEKNO=2", "freq=DAILY", "FREQ=DAILY;", "FREQ=DAILY;INTERVAL=0"):
        with pytest.raises(ValueError):
            run(bad, start, start, 3)
    with pytest.raises(ValueError):
        run("FREQ=DAILY", start, start, 501)


def test_perft_matches_published_tables_and_mirrors():
    run = frontier2_cases.perft_oracle
    keys = ("nodes", "captures", "en_passant", "castles", "promotions", "checks", "checkmates")
    kiwipete = frontier2_cases.PERFT_BASES[1]
    for fen in (kiwipete, frontier2_cases._pf_flip(kiwipete)):
        assert tuple(run(fen, 2)[k] for k in keys) == (2039, 351, 1, 91, 0, 3, 0)
    assert tuple(run(frontier2_cases.PERFT_BASES[3], 2)[k] for k in keys) == (264, 87, 0, 6, 48, 10, 0)
    assert run(frontier2_cases.PERFT_BASES[2], 3)["checks"] == 267
    assert run("8/8/8/K2pP2r/8/8/8/7k w - d6 0 1", 1)["en_passant"] == 0  # rank pin through both pawns
    assert run("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", 1)["nodes"] == 0  # stalemate
    assert run("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", 1)["checkmates"] == 1
    assert run(frontier2_cases.PERFT_BASES[0], 0) == dict.fromkeys(keys, 0) | {"nodes": 1}
    for bad in frontier2_cases.PERFT_INVALID[:6] + ["4k3/8/8/8/8/8/4R3/4K3 w - - 0 1"]:
        with pytest.raises(ValueError):
            run(bad, 1)
    with pytest.raises(ValueError):
        run(frontier2_cases.PERFT_BASES[0], 6)


def test_hm_semantics_and_canonical_printing():
    run = frontier2_cases.hm_oracle
    assert run("fun f g x -> f x (g x)") == "('a -> 'b -> 'c) -> ('a -> 'b) -> 'a -> 'c"
    assert run("fun x -> let f = fun y -> (x, y) in (f 1, f true)") == "'a -> ('a * int) * ('a * bool)"
    assert run("fun x -> fun y -> (x, (y, x))") == "'a -> 'b -> 'a * ('b * 'a)"
    assert run("[fun x -> x; fun y -> y + 1]") == "(int -> int) list"
    assert run("let rec f f = f + 1 in f") == "int -> int"  # the parameter shadows f
    assert run("let hd = fun x -> x in hd [1]") == "int list"  # built-ins can be shadowed
    letters = " ".join("abcdefghijklmnopqrstuvwxyz") + " a' b'"
    assert run(f"fun {letters} -> (a', b')").endswith("'z -> 'a1 -> 'b1 -> 'a1 * 'b1")
    for bad in ("fun x -> x x", "(fun id -> (id 1, id true)) (fun x -> x)", "let rec f x = (f 1, f true) in f",
                "1 < 2 < 3", "f fun x -> x", "(1, 2, 3)", "[1;]", "fun x x -> x", "let rec f = 1 in f",
                "12ab", "true = true"):
        with pytest.raises(ValueError):
            run(bad)


def test_fixtures_are_the_current_oracle_sections():
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[1]
    before = {p.name: p.read_bytes() for p in FIXTURES.glob("*.py")}
    tool = root / "experiments" / "coding-frontier2-tier-20261206" / "tools" / "make_fixtures.py"
    subprocess.run([sys.executable, str(tool)], cwd=root, check=True, capture_output=True)
    after = {p.name: p.read_bytes() for p in FIXTURES.glob("*.py")}
    assert before == after


def test_frontier2_prepare_screen_plan_without_any_model_call(tmp_path, monkeypatch):
    from ai4swe import compact_campaign as campaign

    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad", repeats=1, calibration=True, tier="frontier2", families=["cron"],
                             band="screen")  # a first-tier family is not a frontier2 family
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad2", repeats=1, tier="frontier2", families=["hm"], band="screen")
        report = campaign.prepare(tmp_path / "screen", repeats=3, calibration=True, tier="frontier2",
                                  families=list(NAMES), band="screen")
        campaign.prepare(tmp_path / "hard", repeats=4, tier="frontier2", families=["perft", "hm"], band="hard")
    _, screen = campaign.load(tmp_path / "screen")
    _, hard = campaign.load(tmp_path / "hard")
    assert report["workflows"] == 5 * 3 * 7 and report["max_model_calls"] == 210
    for plan in (screen, hard):
        assert plan["tier"] == "frontier2" and plan["task_suite"] == compact_tasks.FRONTIER2_VERSION
        assert plan["protocol"] == compact_protocol.FRONTIER2_VERSION == "plan-code-v6"
        assert plan["plan_chars"] == 4000 and plan["output"] == {"plan": 8192, "code": 16384}
        assert plan["native_seconds"] == 420 and plan["max_workflow_active_seconds"] == 900
        assert plan["max_workflow_tokens"] == 300000
        assert {m["context"] for m in plan["models"]} == {98304}
        assert plan["campaign_requests_by_provider"]["claude-subscription"] == 300
    assert screen["data_role"] == "calibration" and screen["band"] == "screen"
    assert {r["task"].rsplit("-", 1)[1] for r in screen["rows"]} == {"cal1", "cal2", "cal3"}
    pairs = [(r["task"], r["condition"]) for r in screen["rows"]]
    assert len(set(pairs)) == len(pairs) == 105
    calls = {}
    by_id = {m["id"]: m for m in screen["models"]}
    for row in screen["rows"]:
        for role in ("planner", "coder"):
            provider = by_id[row[role]]["provider"]
            calls[provider] = calls.get(provider, 0) + 1
    assert calls == {"codex-subscription": 45, "google-subscription": 45, "claude-subscription": 120}
    assert hard["data_role"] == "prospective-measurement" and len(hard["conditions"]) == 16
    assert len(hard["rows"]) == 2 * 4 * 16


def test_haiku_probe_prepares_haiku_solos_with_the_full_output_ceiling(tmp_path, monkeypatch):
    from ai4swe import compact_campaign as campaign

    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad", repeats=1, tier="haiku-probe", families=["hm"], band="probe")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad2", repeats=1, calibration=True, tier="haiku-probe",
                             families=["cron"], band="probe")
        campaign.prepare(tmp_path / "probe", repeats=1, calibration=True, tier="haiku-probe",
                         families=["sqlmini", "rrule", "perft", "hm"], band="probe")
        campaign.prepare(tmp_path / "nothink", repeats=1, calibration=True, tier="haiku-probe-nothink",
                         families=["hm"], band="probe")
    _, probe = campaign.load(tmp_path / "probe")
    _, nothink = campaign.load(tmp_path / "nothink")
    assert probe["conditions"] == [{"id": "solo-haiku-low", "planner": "haiku-low", "coder": "haiku-low"}]
    assert [mm["id"] for mm in probe["models"]] == ["haiku-low"] and probe["models"][0]["context"] == 262144
    assert probe["output"] == {"plan": 8192, "code": 128000} and probe["native_seconds"] == 2700
    assert probe["max_workflow_tokens"] == 1100000 and probe["data_role"] == "exploratory-probe"
    # A probe call starts only when a full 45-minute call fits before the window, session and VM end.
    assert probe["call_lead_seconds"] == 3000
    assert campaign.Runner(tmp_path / "probe", minutes=60).lead == 3000
    assert sorted(r["task"] for r in probe["rows"]) == sorted(f"frontier2-{f}-cal1" for f in
                                                              ("sqlmini", "rrule", "perft", "hm"))
    assert "thinking" not in probe and nothink["thinking"] == "off"
    # The probe reuses the screen's calibration instances exactly.
    screen_tasks = compact_tasks.build_frontier2("hm", 1, calibration=True)
    assert screen_tasks.id == "frontier2-hm-cal1"
    worst = campaign.reservation(campaign.models(("low",), 262144)[0], "code", probe["output"])
    assert worst <= probe["campaign_tokens_by_provider"]["claude-subscription"] / 3


def test_amended_tier_gives_small_coders_128k_and_keeps_opus_allowances(tmp_path, monkeypatch):
    """Amendment 1 (docs/frontier2-amendment-1.md): per-coder code allowance, re-screen of Haiku only."""
    from ai4swe import compact_campaign as campaign

    small = ("luna-low", "hydrogen-low", "haiku-low")
    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad", repeats=3, calibration=True, tier="frontier2b", families=["hm"],
                             band="screen")
        with pytest.raises(ValueError):
            campaign.prepare(tmp_path / "bad2", repeats=4, tier="frontier2b", families=["hm"], band="rescreen")
        campaign.prepare(tmp_path / "rescreen", repeats=3, calibration=True, tier="frontier2b",
                         families=["sheet", "sqlmini", "rrule", "perft", "hm"], band="rescreen")
        campaign.prepare(tmp_path / "medium", repeats=4, tier="frontier2b", families=["rrule", "hm"], band="medium")
    _, rescreen = campaign.load(tmp_path / "rescreen")
    _, medium = campaign.load(tmp_path / "medium")
    assert rescreen["conditions"] == [{"id": "solo-haiku-low", "planner": "haiku-low", "coder": "haiku-low"}]
    assert len(rescreen["rows"]) == 15 and rescreen["data_role"] == "calibration"
    assert [mm["id"] for mm in rescreen["models"]] == ["haiku-low"]
    # The re-screen reuses the screen's calibration instances exactly.
    expected = {}
    for family in ("sheet", "sqlmini", "rrule", "perft", "hm"):
        for repeat in (1, 2, 3):
            task = compact_tasks.build_frontier2(family, repeat, calibration=True)
            expected[task.id] = campaign.digest(task.frozen())
    assert rescreen["task_hashes"] == expected
    models = {mm["id"]: mm for mm in medium["models"]}
    assert models["opus-low"]["context"] == 98304 and all(models[c]["context"] == 196608 for c in small)
    assert len(medium["conditions"]) == 16 and medium["output"] == {"plan": 8192, "code": 16384}
    assert medium["code_output_by_model"] == {c: 128000 for c in small}
    assert medium["amendment"] == "docs/frontier2-amendment-1.md" and medium["protocol"] == "plan-code-v6"
    assert (medium["native_seconds"], medium["call_lead_seconds"]) == (2400, 2700)
    assert (medium["max_workflow_active_seconds"], medium["max_workflow_tokens"]) == (3000, 300000)
    runner = campaign.Runner(tmp_path / "medium", minutes=60)
    variants = runner.variants
    for coder in small:
        assert campaign.allowance(variants[coder], "code", runner.output, runner.by_model) == 128000
        assert campaign.allowance(variants[coder], "plan", runner.output, runner.by_model) == 8192
        assert campaign.reservation(variants[coder], "code", runner.output, runner.by_model) == 1072128
    assert campaign.allowance(variants["opus-low"], "code", runner.output, runner.by_model) == 16384
    assert campaign.reservation(variants["opus-low"], "code", runner.output, runner.by_model) == 442368
    assert runner.lead == 2700
    # Registered frontier2 plans are unaffected: no per-coder allowance, the old call lead.
    assert campaign.allowance(variants["haiku-low"], "code", {"plan": 8192, "code": 16384}) == 16384
