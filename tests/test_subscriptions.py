import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai4swe import calibration, engine, sandbox, subscriptions
from ai4swe.providers import Provider, ProviderError
from ai4swe.safety import PERMIT_ENV, SafetyError, require_inference
from ai4swe.schema import Batch, Limits, write_json


def fake_codex_install(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("CODEX_APP_RUNTIME_CLI_PATH", raising=False)
    monkeypatch.setattr(subscriptions.shutil, "which", lambda name: None)
    desktop = tmp_path / "AppData/Local/OpenAI/Codex/bin/current/codex.exe"
    npm = tmp_path / "AppData/Roaming/npm/node_modules/@openai/codex/vendor/codex.exe"
    for path in (desktop, npm):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"fake test executable; never launched")
    return desktop, npm


def test_codex_prefers_active_desktop_runtime_over_shadowing_npm(tmp_path, monkeypatch):
    desktop, npm = fake_codex_install(tmp_path, monkeypatch)
    monkeypatch.setenv("CODEX_APP_RUNTIME_CLI_PATH", str(desktop))
    assert subscriptions.executable("codex-subscription") == desktop.resolve()
    assert subscriptions.executable("codex-subscription") != npm.resolve()


def test_codex_finds_single_desktop_runtime_outside_app_environment(tmp_path, monkeypatch):
    desktop, _ = fake_codex_install(tmp_path, monkeypatch)
    assert subscriptions.executable("codex-subscription") == desktop.resolve()


def test_codex_runtime_hint_cannot_select_an_unrelated_executable(tmp_path, monkeypatch):
    desktop, npm = fake_codex_install(tmp_path, monkeypatch)
    monkeypatch.setenv("CODEX_APP_RUNTIME_CLI_PATH", str(npm))
    assert subscriptions.executable("codex-subscription") == desktop.resolve()


def test_codex_uses_npm_only_when_desktop_runtime_is_absent(tmp_path, monkeypatch):
    desktop, npm = fake_codex_install(tmp_path, monkeypatch)
    desktop.unlink()
    assert subscriptions.executable("codex-subscription") == npm.resolve()


def test_subscriptions_do_not_inherit_api_keys_or_parent_agent_capabilities(monkeypatch):
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY",
                "CLAUDE_CODE_OAUTH_TOKEN", "CODEX_APP_TOOLS_PIPE_PATH", "HTTP_PROXY", "ANTHROPIC_BASE_URL"):
        monkeypatch.setenv(key, "fake-test-value")
        assert key not in subscriptions.safe_env()
    assert subscriptions.safe_env()["CI"] == "1"


@pytest.mark.parametrize("model", subscriptions.models())
def test_cli_argument_arrays_keep_prompt_data_and_tool_restrictions(model, tmp_path):
    prompt = 'Data: `not-a-command` $(not-a-command) "quotes"\nnext line'
    argv, stdin = subscriptions.command(model, Path("native-client.exe"), prompt, tmp_path, 100)
    assert prompt == stdin or prompt in argv
    assert "--dangerously-skip-permissions" not in argv
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv
    if model.provider == "claude-subscription":
        assert argv[argv.index("--tools") + 1] == ""
        assert all(flag in argv for flag in ("--safe-mode", "--restricted", "--strict-mcp-config"))
        assert argv[argv.index("--max-turns") + 1] == "1"
        assert argv[argv.index("--permission-mode") + 1] == "default"
    elif model.provider == "codex-subscription":
        assert argv[argv.index("--sandbox") + 1] == "read-only"
        assert "--ignore-user-config" in argv
        assert "features.shell_tool=false" in argv and "features.multi_agent=false" in argv
        assert "features.hooks=false" in argv and "features.browser_use=false" in argv
    else:
        settings = json.loads(argv[argv.index("--settings") + 1])
        assert settings["useG1Credits"] is False
        assert settings["agentMode"] == "" and "--mode" not in argv
        assert settings["permissions"] == {"allow": [], "ask": [], "deny": subscriptions.DENY}
        assert "read_file(*)" in subscriptions.DENY and "command(*)" in subscriptions.DENY


def codex_account():
    return {"auth_type": "chatgpt", "plan": "plus", "quota": {
        "credits": {"hasCredits": False, "unlimited": False}, "primary": {"usedPercent": 10},
        "secondary": {"usedPercent": 50}, "spendControlReached": False}}


@pytest.mark.parametrize("change", ["api", "credits", "unknown_credits", "quota", "unknown_quota", "spend"])
def test_subscription_admission_blocks_billing_ambiguity_and_low_headroom(change):
    account = codex_account()
    if change == "api":
        account["auth_type"] = "apiKey"
    elif change == "credits":
        account["quota"]["credits"]["hasCredits"] = True
    elif change == "unknown_credits":
        account["quota"]["credits"] = None
    elif change == "quota":
        account["quota"]["secondary"]["usedPercent"] = 80
    elif change == "unknown_quota":
        account["quota"]["primary"] = None
    else:
        account["quota"]["spendControlReached"] = True
    with pytest.raises(ProviderError):
        subscriptions.check_codex_account(account)


def test_subscription_admission_accepts_verified_included_allowance():
    subscriptions.check_codex_account(codex_account())


def test_codex_usage_counts_cached_tokens_once_and_leaves_model_unattested():
    raw = "\n".join(json.dumps(x) for x in [
        {"type": "thread.started", "thread_id": "test-session"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": '{"type":"done"}'}},
        {"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 20, "cached_input_tokens": 80}}])
    reply = subscriptions.parse_reply("codex-subscription", raw, "gpt-6.1-terra", "low")
    assert (reply.input_tokens, reply.output_tokens, reply.cache_tokens) == (100, 20, 80)
    assert reply.model == "" and reply.requested_model == "gpt-6.1-terra"


@pytest.mark.parametrize("item_type", ["command_execution", "file_change", "mcp_tool_call", "web_search",
                                      "image_generation", "unrecognized_new_tool", "error"])
def test_native_codex_tool_events_or_unrecognized_items_fail_closed(item_type):
    with pytest.raises(ProviderError):
        subscriptions.parse_reply("codex-subscription", json.dumps({
            "type": "item.completed", "item": {"type": item_type}}), "gpt-6.1-terra", "low")


def test_codex_expected_disabled_host_diagnostic_retains_native_usage_and_warning():
    events = [
        {"type": "thread.started", "thread_id": "test"},
        {"type": "item.completed", "item": {"type": "error", "message": subscriptions.CODE_MODE_DISABLED_WARNING}},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "OK"}},
        {"type": "turn.completed", "usage": {"input_tokens": 11055, "cached_input_tokens": 8192,
                                                 "output_tokens": 16}},
    ]
    reply = subscriptions.parse_reply("codex-subscription", "\n".join(json.dumps(e) for e in events),
                                      "gpt-6.1-terra", "low")
    assert reply.text == "OK" and reply.input_tokens + reply.output_tokens == 11071
    assert reply.transport_warning == subscriptions.CODE_MODE_DISABLED_WARNING


@pytest.mark.parametrize("case", ["after-turn", "different-error", "actual-tool", "turn-failed"])
def test_disabled_host_warning_does_not_mask_runtime_errors_or_tool_calls(case):
    warning = {"type": "item.completed", "item": {"type": "error", "message": subscriptions.CODE_MODE_DISABLED_WARNING}}
    events = [warning, {"type": "turn.started"}]
    if case == "after-turn":
        events = [{"type": "turn.started"}, warning]
    elif case == "different-error":
        events.append({"type": "item.completed", "item": {"type": "error", "message": "different problem"}})
    elif case == "actual-tool":
        events.append({"type": "item.completed", "item": {"type": "command_execution", "command": "fake"}})
    else:
        events.append({"type": "turn.failed", "error": {"message": "native failure"}})
    with pytest.raises(ProviderError):
        subscriptions.parse_reply("codex-subscription", "\n".join(json.dumps(e) for e in events),
                                  "gpt-6.1-terra", "low")


def claude_envelope():
    return {"subtype": "success", "num_turns": 1, "permission_denials": [], "result": "OK",
            "modelUsage": {"claude-haiku-5-5": {}}, "duration_api_ms": 500,
            "total_cost_usd": 0.99, "usage": {"input_tokens": 10, "output_tokens": 20,
            "cache_creation_input_tokens": 30, "cache_read_input_tokens": 40}}


def test_claude_counters_include_cache_but_no_api_price_is_called_actual_subscription_spend():
    reply = subscriptions.parse_reply("claude-subscription", json.dumps(claude_envelope()), "claude-haiku-5-5", "low")
    assert (reply.input_tokens, reply.output_tokens, reply.cache_tokens) == (80, 20, 40)
    assert reply.native_service_seconds == 0.5
    assert reply.actual_usd is None and reply.estimated_usd is None


@pytest.mark.parametrize("change", [{"num_turns": 2}, {"is_error": True}, {"subtype": "error_max_turns"},
                                     {"permission_denials": [{"tool_name": "Bash"}]},
                                     {"modelUsage": {"claude-opus-5-5": {}}}])
def test_claude_extra_turns_tools_fallbacks_and_soft_failures_are_rejected(change):
    with pytest.raises(ProviderError):
        subscriptions.parse_reply("claude-subscription", json.dumps({**claude_envelope(), **change}),
                                  "claude-haiku-5-5", "low")


def test_google_thinking_is_already_in_output_total_and_reported_time_is_preserved():
    reply = subscriptions.parse_reply("google-subscription", json.dumps({
        "status": "SUCCESS", "num_turns": 1, "response": "OK", "duration_seconds": 1.7,
        "usage": {"input_tokens": 100, "output_tokens": 50, "thinking_tokens": 34, "cache_read_tokens": 20}}),
        "gemini-4-hydrogen", "low")
    assert reply.input_tokens + reply.output_tokens == 170
    assert reply.native_input_tokens == 100
    assert reply.native_turn_seconds == 1.7 and reply.cache_tokens == 20
    assert reply.model == ""  # Native JSON doesn't attest resolved model identity.


@pytest.mark.parametrize("status,turns", [("ERROR", 1), ("SUCCESS", 2), (None, 1)])
def test_google_soft_failures_and_native_tool_loops_cannot_pass(status, turns):
    with pytest.raises(ProviderError):
        subscriptions.parse_reply("google-subscription", json.dumps({"status": status, "num_turns": turns}),
                                  "gemini-4-hydrogen", "low")


@pytest.fixture
def isolated_clients(tmp_path, monkeypatch):
    exe = tmp_path / "client.exe"
    exe.write_bytes(b"fake unit-test client; never executed")
    monkeypatch.setattr(subscriptions, "executable", lambda provider: exe)
    monkeypatch.setattr(engine, "source_hash", lambda: "test-source")
    monkeypatch.setattr(calibration, "source_hash", lambda: "test-source")
    monkeypatch.setattr(sandbox, "readiness", lambda **kwargs: {})
    monkeypatch.setattr(calibration, "readiness", lambda **kwargs: {})
    monkeypatch.setattr(calibration, "machine_info", lambda: {"test": True})
    monkeypatch.setattr(Provider, "identity", lambda self: {
        "executable": str(exe), "executable_sha256": subscriptions.sha(exe)})
    monkeypatch.setattr(subscriptions.shutil, "disk_usage", lambda path: type("Disk", (), {"free": 100 * 1024**3})())
    import psutil
    monkeypatch.setattr(psutil, "virtual_memory", lambda: type("Memory", (), {"available": 32 * 1024**3})())
    return tmp_path / "session"


def test_smoke_revoke_and_no_resubmission_even_when_response_is_lost(isolated_clients, monkeypatch):
    root = isolated_clients
    calibration.prepare(root, ["haiku"], repeats=1)
    calls = []

    def failed(*args):
        calls.append(1)
        raise ProviderError("uncertain delivery")

    monkeypatch.setattr(Provider, "_complete", failed)
    summary = calibration.run(root, smoke_only=True)
    assert summary["routes"]["haiku"]["status"] == "failed" and calls == [1]
    permit = json.loads((root / "controls/haiku/permit.json").read_text())
    ledger = json.loads((root / "controls/haiku/ledger.json").read_text())
    assert permit["revoked"] and not permit["armed"]
    assert ledger["unknown_usage"] and ledger["requests"] == 1
    with pytest.raises(ValueError, match="already been attempted"):
        calibration.run(root, smoke_only=True)
    assert calls == [1]


def test_stop_and_source_drift_block_before_inference(isolated_clients, monkeypatch):
    root = isolated_clients
    calibration.prepare(root, ["haiku"], repeats=1)
    (root / "STOP").touch()
    with pytest.raises(SafetyError, match="stop switch"):
        calibration.run(root, smoke_only=True)
    assert not (root / "execution.json").exists()
    (root / "STOP").unlink()
    monkeypatch.setattr(calibration, "source_hash", lambda: "changed")
    with pytest.raises(SafetyError, match="Source/runtime changed"):
        calibration.run(root, smoke_only=True)


def test_preparation_never_arms_or_calls_inference(isolated_clients, monkeypatch):
    monkeypatch.setattr(Provider, "_complete", lambda *args: pytest.fail("Preparation invoked a model"))
    doc = calibration.prepare(isolated_clients, ["haiku", "hydrogen"], repeats=2)
    assert doc["concurrency"] == 1 and not (isolated_clients / "controls").exists()
    assert not (isolated_clients / "execution.json").exists()
    assert all(len(Batch.from_dict(raw).models) == 1 for raw in doc["batches"])
    with pytest.raises(ValueError, match="fresh"):
        calibration.prepare(isolated_clients)


def test_legacy_local_permit_cannot_authorize_a_subscription(isolated_clients, monkeypatch):
    model = subscriptions.models()[1]
    clock = datetime.now(UTC)
    p = isolated_clients.parent / "local-permit.json"
    write_json(p, {"armed": True, "revoked": False, "not_before": (clock - timedelta(seconds=1)).isoformat(),
                   "not_after": (clock + timedelta(hours=1)).isoformat()})
    monkeypatch.setenv(PERMIT_ENV, str(p))
    with pytest.raises(SafetyError, match="hosted calls are disabled"):
        require_inference(model)


def test_subscription_models_require_supported_effort_and_no_api_key():
    model = subscriptions.models()[1]
    assert replace(model, effort="high").effort == "high"
    for change in ({"effort": "ultra"}, {"key_env": "FAKE_API_KEY"}):
        with pytest.raises(ValueError):
            replace(model, **change)


def test_verification_reserve_preserves_time_for_controller():
    assert Limits(seconds=60, verification_seconds=30).verification_seconds == 30
    for reserve in (60, -1, True, float("nan")):
        with pytest.raises(ValueError):
            Limits(seconds=60, verification_seconds=reserve)


def test_reviewed_diagnostic_usage_is_carried_without_filling_missing_native_counts(tmp_path):
    parent = tmp_path / "diagnostic"
    route = parent / "controls/hydrogen"
    write_json(parent / "completion.json", {})
    write_json(parent / "plan.json", {})
    write_json(route / "ledger.json", {"requests": 2, "tokens": 100, "unknown_usage": True,
                                        "in_flight": False, "reserved_tokens": 66000})
    write_json(route / "permit.json", {"armed": False, "revoked": True})
    original = (route / "ledger.json").read_bytes()
    carry = calibration.prior_usage([parent])
    assert carry["routes"]["hydrogen"] == {"requests": 2, "known_tokens": 100,
                                            "conservative_charge": 66100, "unknown_calls": 1}
    assert (route / "ledger.json").read_bytes() == original
    with pytest.raises(ValueError, match="Duplicate"):
        calibration.prior_usage([parent, parent])
    write_json(route / "permit.json", {"armed": True, "revoked": False})
    with pytest.raises(SafetyError, match="not quiescent"):
        calibration.prior_usage([parent])


def test_matrix_plan_has_solos_and_both_fixed_role_directions(isolated_clients):
    from ai4swe.schema import plan
    doc = calibration.prepare(isolated_clients, ["haiku", "hydrogen"], repeats=1,
                              task_ids=["code-clamp"], design="matrix")
    assert len(doc["batches"]) == 1
    batch = Batch.from_dict(doc["batches"][0])
    assert {r["condition"] for r in plan(batch)} == {
        "solo-haiku", "solo-hydrogen", "haiku-leads-hydrogen", "hydrogen-leads-haiku"}
    with pytest.raises(ValueError, match="calibration pilots"):
        replace(batch, mode="scored")


def test_small_matrix_covers_all_conditions_on_anchor_and_all_task_types(isolated_clients):
    from ai4swe.schema import plan
    doc = calibration.prepare(isolated_clients, ["terra", "haiku", "hydrogen"], repeats=1,
                              task_ids=["code-clamp", "code-slug", "code-intervals", "code-csv"],
                              design="matrix", sampling="small-matrix", seconds=180,
                              deadline=(datetime.now(UTC) + timedelta(minutes=20)).isoformat())
    batch = Batch.from_dict(doc["batches"][0])
    rows = plan(batch)
    assert len(rows) == 12 and len({r['run_id'] for r in rows}) == 12
    anchor = [r for r in rows if r['task_id'] == 'code-clamp']
    assert len(anchor) == 9 and len({r['condition'] for r in anchor}) == 9
    assert {r['task_id'] for r in rows} == set(batch.task_ids)
    assert rows == plan(batch)
    permit = calibration._permit(isolated_clients, doc, batch, datetime.now(UTC))
    assert json.loads(permit.read_text())['not_after'] == doc['deadline']


def test_expired_study_deadline_blocks_before_submission(isolated_clients):
    with pytest.raises(ValueError, match="deadline"):
        calibration.prepare(isolated_clients, ["terra"], deadline="2020-01-01T00:00:00+00:00")


def test_deadline_watch_stops_an_active_submission_and_revokes_permit(isolated_clients, monkeypatch):
    import time
    root = isolated_clients
    calibration.prepare(root, ["terra"], deadline=(datetime.now(UTC) + timedelta(seconds=1)).isoformat())
    calls = []

    def wait_for_deadline(*args):
        calls.append(1)
        end = time.monotonic() + 5
        while not (root / "STOP").exists() and time.monotonic() < end:
            time.sleep(0.01)
        assert (root / "STOP").exists()
        raise ProviderError("test deadline interrupted delivery")

    monkeypatch.setattr(Provider, "_complete", wait_for_deadline)
    summary = calibration.run(root, smoke_only=True)
    assert calls == [1] and summary['routes']['terra']['status'] == 'failed'
    assert json.loads((root / 'controls/terra/permit.json').read_text())['revoked']
    assert json.loads((root / 'controls/terra/ledger.json').read_text())['unknown_usage']


def test_expired_prepared_plan_does_not_create_an_execution(isolated_clients):
    from ai4swe.schema import digest
    root = isolated_clients
    doc = calibration.prepare(root, ['terra'])
    doc['deadline'] = '2020-01-01T00:00:00+00:00'
    doc['plan_hash'] = digest({k: v for k, v in doc.items() if k != 'plan_hash'})
    write_json(root / 'plan.json', doc)
    with pytest.raises(SafetyError, match='deadline has expired'):
        calibration.run(root)
    assert not (root / 'execution.json').exists()


def test_carry_forward_deduplicates_ancestors_and_only_adds_current_cohort_delta(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    ledger1 = first / "controls/haiku/ledger.json"
    write_json(first / "completion.json", {})
    write_json(first / "plan.json", {})
    write_json(ledger1, {"requests": 2, "tokens": 100, "in_flight": False, "unknown_usage": False})
    write_json(ledger1.with_name("permit.json"), {"armed": False, "revoked": True})
    carry1 = calibration.prior_usage([first])
    write_json(second / "completion.json", {})
    write_json(second / "plan.json", {"prior_usage": carry1})
    ledger2 = second / "controls/haiku/ledger.json"
    write_json(ledger2, {"requests": 5, "tokens": 250, "in_flight": False, "unknown_usage": False,
                         "prior_reviewed_usage": carry1["routes"]["haiku"]})
    write_json(ledger2.with_name("permit.json"), {"armed": False, "revoked": True})
    carry2 = calibration.prior_usage([first, second])
    assert carry2["routes"]["haiku"]["requests"] == 5
    assert carry2["routes"]["haiku"]["known_tokens"] == 250
    assert len(carry2["evidence"]) == 2


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows owned Job containment")
def test_native_bootstrap_waits_for_packet_and_job_close_kills_descendants(tmp_path):
    import subprocess
    import sys
    import time

    import psutil
    import win32job

    process, job = sandbox.start_guarded([sys.executable, "-m", "ai4swe.subscription_worker"], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=0x08000000, memory_bytes=2 * 1024**3, active_processes=6, cpu_rate=1500)
    child = None
    try:
        time.sleep(0.2)
        descendants = psutil.Process(process.pid).children(recursive=True)
        # The venv redirector can already have started its interpreter, but it
        # cannot have started the eventual requested child before its stdin gate.
        assert all("time.sleep(30)" not in " ".join(p.cmdline()) for p in descendants)
        limits = win32job.QueryInformationJobObject(job.handle, win32job.JobObjectExtendedLimitInformation)
        assert limits["BasicLimitInformation"]["ActiveProcessLimit"] == 6
        assert limits["JobMemoryLimit"] == 2 * 1024**3
        process.stdin.write(json.dumps({"argv": [sys.executable, "-c", "import time; time.sleep(30)"],
                                       "stdin": "", "cwd": str(tmp_path), "env": subscriptions.safe_env()}).encode())
        process.stdin.close()
        end = time.monotonic() + 5
        while time.monotonic() < end:
            children = [p for p in psutil.Process(process.pid).children(recursive=True)
                        if "time.sleep(30)" in " ".join(p.cmdline())]
            if children:
                child = children[0]
                break
            time.sleep(0.05)
        assert child is not None
        job.close()
        process.wait(timeout=5)
        child.wait(timeout=5)
        assert not child.is_running()
    finally:
        if job:
            job.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
