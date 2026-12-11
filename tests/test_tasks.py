from pathlib import Path

import pytest

from ai4swe.demo import SOLUTIONS
from ai4swe.environments import Environment, SimulatedEnvironment, contained, make_environment
from ai4swe.tasks import TASKS


@pytest.mark.parametrize("task_id", [t.id for t in TASKS.values() if t.domain == "coding" and t.suite == "starter-1"])
def test_coding_bugs_fail_and_correct_solutions_pass(task_id, tmp_path):
    env = Environment(TASKS[task_id], tmp_path)
    env.prepare()
    assert not all(c["passed"] for c in env.verify().values())
    env.act("files.write", {"path": "solution.py", "content": SOLUTIONS[task_id]})
    assert env.act("code.test", {})["passed"]
    assert all(c["passed"] for c in env.verify().values())


@pytest.mark.parametrize("task_id", [t.id for t in TASKS.values() if t.domain != "coding" and t.suite == 'starter-1'])
def test_saved_state_and_regressions_are_required(task_id, tmp_path):
    task = TASKS[task_id]
    env = SimulatedEnvironment(task, tmp_path)
    env.prepare()
    assert not all(c["passed"] for c in env.verify().values())
    env.state.update(task.expected)
    # An unsaved in-memory change cannot pass final verification.
    assert not all(c["passed"] for c in env.verify().values())
    env.save()
    assert all(c["passed"] for c in env.verify().values())
    untouched = next(k for k in task.initial if k not in task.expected)
    env.state[untouched] = "corrupted"
    env.save()
    assert not env.verify()["preserved-fields"]["passed"]


@pytest.mark.parametrize('task_id', [t.id for t in TASKS.values() if t.suite == 'ui-1'])
def test_vm_only_ui_fixtures_cannot_silently_use_state_simulation(task_id, tmp_path):
    env = SimulatedEnvironment(TASKS[task_id], tmp_path)
    with pytest.raises(ValueError, match='disposable VM'):
        env.prepare()


def test_tool_and_path_boundaries(tmp_path):
    env = SimulatedEnvironment(TASKS["web-contact"], tmp_path)
    env.prepare()
    with pytest.raises(ValueError, match="unavailable"):
        env.act("files.write", {"path": "state.json", "content": "{}"})
    with pytest.raises(ValueError):
        contained(env.workspace, "../state.json")
    with pytest.raises(ValueError):
        contained(env.workspace, str(Path(tmp_path.anchor) / "outside"))


def test_agent_cannot_overwrite_tests_or_inject_test_arguments(tmp_path):
    env = Environment(TASKS["code-clamp"], tmp_path)
    env.prepare()
    with pytest.raises(ValueError, match="editable"):
        env.act("files.write", {"path": "test_public.py", "content": "pass"})
    with pytest.raises(ValueError):
        env.act("code.test", {"command": "arbitrary"})


def test_candidate_early_success_exit_does_not_skip_final_checks(tmp_path):
    env = Environment(TASKS["code-clamp"], tmp_path)
    env.prepare()
    env.act("files.write", {"path": "solution.py", "content": "import sys\nsys.exit(0)\n"})
    assert not env.act("code.test", {})["passed"]
    assert not any(c["passed"] for c in env.verify().values())


@pytest.mark.integration
@pytest.mark.parametrize("task_id", [t.id for t in TASKS.values() if t.domain in {"desktop", "browser"}])
def test_native_controls_really_save_state(task_id, tmp_path):
    task = TASKS[task_id]
    env = make_environment(task, tmp_path, "native")
    try:
        env.prepare()
        prefix = "browser" if task.domain == "browser" else "desktop"
        assert env.act(prefix + ".observe", {})
        for key, value in task.expected.items():
            env.act(prefix + ".fill", {"field": key, "value": value})
        env.act(prefix + ".click", {"name": "Save"})
        assert all(c["passed"] for c in env.verify().values())
    finally:
        env.close()
