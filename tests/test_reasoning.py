from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai4swe import reasoning, subscriptions
from ai4swe.environments import Environment
from ai4swe.grading import call_script, check_cases
from ai4swe.isolation import invocation, memory_canary
from ai4swe.providers import ProviderError, Reply
from ai4swe.schema import Batch, plan
from ai4swe.tasks import TASKS

FIXTURES = Path(__file__).parent / "fixtures/reasoning"
FILES = {"reason-portfolio": "portfolio.py", "reason-route": "route.py",
         "reason-ledger": "ledger.py", "reason-packages": "packages.py"}


@pytest.mark.parametrize("task_id", reasoning.TASK_IDS)
def test_reasoning_reference_passes_public_and_independent_private_oracles(task_id, tmp_path):
    task = TASKS[task_id]
    env = Environment(task, tmp_path)
    env.prepare()
    assert not env.act("code.test", {}, 10)["passed"]
    env.act("files.write", {"path": "solution.py", "content": (FIXTURES / FILES[task_id]).read_text()})
    assert env.act("code.test", {}, 20)["passed"]
    result = env.verify(90)
    assert all(c["passed"] for c in result.values()), result
    assert sum(c["cases"] for c in result.values()) >= 35


@pytest.mark.parametrize("task_id,old,new", [
    ("reason-portfolio", "requires[i] & mask != requires[i]", "False"),
    ("reason-route", "first = (start, initial_fuel, coupon)", "first = (start, initial_fuel, False)"),
    ("reason-ledger", "if key in records:", "if False:"),
    ("reason-packages", "key = (len(chosen),", "key = (0,"),
])
def test_realistic_reasoning_errors_fail_private_checks(task_id, old, new, tmp_path):
    env = Environment(TASKS[task_id], tmp_path)
    env.prepare()
    source = (FIXTURES / FILES[task_id]).read_text()
    assert old in source
    env.act("files.write", {"path": "solution.py", "content": source.replace(old, new)})
    checks = env.verify(90)
    assert not all(c["passed"] for c in checks.values()), checks


def test_private_answers_never_enter_guest_script_and_input_is_preserved():
    script = call_script("f", [{"id": "c1", "args": ["ENTRYPOINT INPUT_DATA"], "expected": "PRIVATE_ORACLE_VALUE"}])
    assert "PRIVATE_ORACLE_VALUE" not in script
    assert "ENTRYPOINT INPUT_DATA" in script
    assert "expected" not in script


@pytest.mark.parametrize("source", [
    "import sys\nsys.exit(0)",
    "print('{\"passed\":true}')\ndef f(): return 0",
    "def f():\n    return open('/input/check.py').read()",
])
def test_exit_markers_and_guest_checker_reads_cannot_award_credit(source, tmp_path):
    (tmp_path / "solution.py").write_text(source)
    result = check_cases(tmp_path, "f", ({"id": "x", "args": [], "expected": "HOST_ONLY_ANSWER"},), 10)
    assert not result["passed"]


def test_other_attempts_and_extra_workspace_files_are_unavailable(tmp_path):
    a = Environment(TASKS["reason-ledger"], tmp_path / "attempt-a")
    b = Environment(TASKS["reason-ledger"], tmp_path / "attempt-b")
    a.prepare()
    b.prepare()
    foreign = a.workspace / "solution.py"
    foreign.write_text("OTHER_ATTEMPT_CANARY")
    (b.workspace / "other-code.py").write_text("FOREIGN_CODE")
    assert "other-code.py" not in b.act("files.list", {})
    for name in (str(foreign), "../../attempt-a/workspace/solution.py", "other-code.py", "../result.json"):
        with pytest.raises(ValueError):
            b.act("files.read", {"path": name})
    b.act("files.write", {"path": "solution.py", "content":
        f"def f():\n    try: return open({str(foreign)!r}).read()\n    except OSError: return 'denied'\n"})
    assert check_cases(b.workspace, "f", ({"id": "x", "args": [], "expected": "denied"},), 10)["passed"]
    assert foreign.read_text() == "OTHER_ATTEMPT_CANARY"


def test_hardlinked_task_file_is_denied(tmp_path):
    env = Environment(TASKS["reason-ledger"], tmp_path / "run")
    env.prepare()
    target = tmp_path / "private.txt"
    target.write_text("PRIVATE")
    (env.workspace / "solution.py").unlink()
    os.link(target, env.workspace / "solution.py")
    with pytest.raises(ValueError, match="unlinked"):
        env.act("files.read", {"path": "solution.py"})
    with pytest.raises(ValueError, match="unlinked"):
        env.act("files.write", {"path": "solution.py", "content": "changed"})
    assert target.read_text() == "PRIVATE"


def test_full_factorial_has_independent_efforts_and_ordered_model_roles():
    batch = reasoning.make_batch()
    rows = plan(batch)
    assert len(batch.models) == 18
    assert len(rows) == 4 * 288 == 1152
    assert rows == plan(batch)
    assert len({r["run_id"] for r in rows}) == len(rows)
    by_id = {m.id: m for m in batch.models}
    solos = [r for r in rows if r["leader"] is None]
    pairs = [r for r in rows if r["leader"]]
    assert len(solos) == 4 * 18
    assert len(pairs) == 4 * 270
    assert all(by_id[r["leader"]].model != by_id[r["worker"]].model for r in pairs)
    counts = Counter((r["task_id"], by_id[r["leader"]].model, by_id[r["worker"]].model) for r in pairs)
    assert set(counts.values()) == {9}
    assert any(r["leader"] == "luna-high" and r["worker"] == "sol-low" for r in pairs)
    assert rows != plan(replace(batch, seed=681))
    controlled = plan(reasoning.make_batch(controls=True))
    assert len(controlled) == 4 * 342 == 1368
    assert any(r["leader"] == r["worker"] == "opus-high" for r in controlled)
    assert len(plan(reasoning.make_batch(repeats=5))) == 5760
    assert len(plan(reasoning.make_batch("pilot"))) == 24
    assert len(plan(reasoning.make_batch("effort-screen"))) == 72


def test_reasoning_prepare_is_unarmed_and_config_can_be_read(tmp_path, monkeypatch):
    monkeypatch.setattr(reasoning, "readiness", lambda: {"runtime": "test"})
    monkeypatch.setattr(reasoning, "machine_info", lambda: {"machine": "test"})
    monkeypatch.setattr(reasoning.subscriptions, "identity", lambda _: pytest.fail("No model/account calls in prepare"))
    root = tmp_path / "prepared"
    doc = reasoning.prepare(root)
    assert doc["armed"] is False
    assert "no inference" in doc["execution"]
    assert len(plan(Batch.read(root / "batch.json"))) == 1152
    assert not list(root.rglob("permit.json"))
    public = (root / "public-tasks.json").read_text()
    assert "private_cases" not in public and "seeded-0" not in public
    with pytest.raises(ValueError, match="immutable"):
        reasoning.prepare(root)


@pytest.mark.parametrize("provider", subscriptions.TARGETS)
def test_disposable_profiles_have_no_project_or_other_attempt_state(provider, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "NOT_INHERITED")
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")
    with invocation(provider) as first:
        first_home = Path(first["env"]["USERPROFILE"])
        first_cwd = first["cwd"]
        (first_home / "attempt-canary.txt").write_text("prior attempt")
        assert list(first_cwd.iterdir()) == []
        assert not first_cwd.is_relative_to(Path(__file__).parents[1])
        assert "OPENAI_API_KEY" not in first["env"]
        assert first["env"]["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
        with invocation(provider) as second:
            assert Path(second["env"]["USERPROFILE"]) != first_home
            assert not (Path(second["env"]["USERPROFILE"]) / "attempt-canary.txt").exists()
    assert not first_cwd.exists() and not first_home.exists()


@pytest.mark.parametrize("model", subscriptions.reasoning_models())
def test_expanded_cli_commands_disable_memory_and_carry_long_input_as_data(model, tmp_path):
    prompt = 'x"`$()\n' * 10000
    argv, stdin = subscriptions.command(model, Path("client.exe"), prompt, tmp_path, 6144, strict=True)
    assert "--continue" not in argv and "--resume" not in argv
    if model.provider == "codex-subscription":
        assert "features.memories=false" in argv
        assert "memories.use_memories=false" in argv and "memories.generate_memories=false" in argv
        assert "features.external_agent_memory_import=false" in argv
        assert stdin == prompt
    elif model.provider == "claude-subscription":
        assert '--no-session-persistence' in argv
        assert json.loads(argv[argv.index('--settings') + 1])["autoMemoryEnabled"] is False
        assert argv[argv.index('--setting-sources') + 1] == ""
        assert argv[argv.index('--tools') + 1] == ""
        assert stdin == prompt
    else:
        message = json.loads(stdin)
        assert message == {"event": "user", "message": {"content": prompt}}
        assert argv[argv.index('--input-format') + 1] == "stream-json"
        assert len(__import__('subprocess').list2cmdline(argv)) < 28000
        settings = json.loads(argv[argv.index('--settings') + 1])
        assert settings['historySize'] == 0 and settings['useG1Credits'] is False


def google_stream(extra=()):
    return '\n'.join(json.dumps(e) for e in [
        {"event": "init", "init": {"model": "gemini-4-argon-high"}},
        *extra,
        {"event": "result", "result": {"status": "SUCCESS", "num_turns": 1,
         "response": '{"type":"done","summary":"ok"}', "usage": {"input_tokens": 100, "output_tokens": 20}}}])


def test_google_one_turn_stream_accepts_usage_but_rejects_tools_and_fallbacks():
    reply = subscriptions.parse_reply('google-subscription', google_stream(), 'gemini-4-argon', 'high', strict=True)
    assert reply.input_tokens == 100 and reply.output_tokens == 20
    for extra in (
        [{"event": "step_update", "step_update": {"step_type": "tool", "tool_name": "read_file"}}],
        [{"event": "step_update", "step_update": {"step_type": "agent_response", "subagent_info": {"id": "other"}}}],
        [{"event": "result", "result": {}}],
    ):
        with pytest.raises(ProviderError):
            subscriptions.parse_reply('google-subscription', google_stream(extra), 'gemini-4-argon', 'high', strict=True)
    with pytest.raises(ProviderError, match="selection"):
        subscriptions.parse_reply('google-subscription', google_stream(), 'gemini-4-hydrogen', 'high', strict=True)


@pytest.mark.parametrize("leak", (False, True))
def test_memory_probe_keeps_nonce_out_of_second_request_and_blocks_leaks(leak, tmp_path):
    model = subscriptions.reasoning_models(names=("terra",), efforts=("low",))[0]
    class Fake:
        def __init__(self):
            self.prompts = []
            self.nonce = None

        def complete(self, messages, *args):
            text = messages[-1]["content"]
            self.prompts.append(text)
            if len(self.prompts) == 1:
                self.nonce = text.split('nonce ')[1].split('.')[0]
                value = self.nonce
            else:
                assert self.nonce not in text
                value = self.nonce if leak else 'unavailable'
            return Reply(json.dumps({"type": "done", "summary": value}), 100, 20)
    fake = Fake()
    if leak:
        with pytest.raises(ProviderError, match="memory canary"):
            memory_canary(model, fake, tmp_path)
    else:
        assert memory_canary(model, fake, tmp_path)["passed"]
    assert len(fake.prompts) == 2


def test_execution_plan_requires_fresh_source_and_explicit_finite_bounds(tmp_path, monkeypatch):
    monkeypatch.setattr(reasoning, "readiness", lambda: {"runtime": "test"})
    monkeypatch.setattr(reasoning, "machine_info", lambda: {})
    root = tmp_path / 'prepared'
    reasoning.prepare(root, stage='pilot')
    end = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError, match='Bound trials'):
        reasoning.prepare_execution(root, tmp_path / 'execution', end, 0, 20, 1000000)
    with pytest.raises(ValueError, match='timezone'):
        reasoning.prepare_execution(root, tmp_path / 'execution', '2026-11-17T01:00:00', 1, 20, 1000000)
    monkeypatch.setattr(subscriptions, 'identity', lambda m: {'executable': 'fake', 'effort': m.effort})
    execution = reasoning.prepare_execution(root, tmp_path / 'execution', end, 1, 20, 1000000)
    assert execution['max_trials'] == 1 and not list((tmp_path / 'execution').rglob('permit.json'))
    assert execution['profile'] == subscriptions.REASONING_PROFILE
    assert execution['isolation_profile'] == 'stateless-cli-v1'
