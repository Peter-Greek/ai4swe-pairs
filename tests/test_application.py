import json
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ai4swe import application
from ai4swe.application import Application, ApplicationError, project_root
from ai4swe.control import Client, Server, state_path
from ai4swe.demo import ScriptedProvider
from ai4swe.schema import write_json
from ai4swe.ui import detail_text, live_text


@pytest.fixture
def backend(tmp_path):
    shutil.copytree(Path(__file__).parents[1] / "configs", tmp_path / "configs")
    app = Application(tmp_path)
    server = Server(app).start()
    client = Client(server.path)
    try:
        yield app, server, client
    finally:
        app.cancel.set()
        if app.thread:
            app.thread.join(timeout=15)
        server.close()


def raw_request(server, method="GET", endpoint="health", payload=None, token=True, **headers):
    request = urllib.request.Request(server.url + "/v1/" + endpoint,
                                     data=None if payload is None else json.dumps(payload).encode(), method=method,
                                     headers={"Content-Type": "application/json", **({"X-AI4SWE-Token": server.token} if token else {}), **headers})
    return urllib.request.urlopen(request, timeout=5)


def cli(server, *arguments, cwd):
    result = subprocess.run([sys.executable, "-m", "ai4swe", "app", *arguments, "--state", str(server.path)],
                            cwd=cwd, capture_output=True, text=True, timeout=150, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.token not in result.stdout + result.stderr
    return json.loads(result.stdout)


def test_commands_from_another_process_configure_run_and_inspect_results(backend, tmp_path):
    app, server, client = backend
    state = cli(server, "configure", "--preset", "quick-demo", "--tasks", "code-slug", cwd=tmp_path)
    assert state["config"]["task_ids"] == ["code-slug"]
    state = cli(server, "start", "--output", "runs/command-test", "--wait", cwd=tmp_path)
    assert state["phase"] == "completed"
    assert state["completed"] == state["successes"] == 4
    assert Path(state["output"]) == tmp_path / "runs" / "command-test"
    result = state["results"][0]
    detail = cli(server, "results", "--run", result["run_id"], cwd=tmp_path)
    assert all(c["passed"] for c in detail["result"]["checks"].values())
    assert "PASS" in detail_text(detail)
    assert "Scripted" in detail_text(detail)
    assert client.request("history")[0]["completed"] == 4
    client.request("inspect", {"path": "runs/command-test"})
    assert client.request()["phase"] == "viewing"
    assert client.request("events?after=0")[-1]["kind"] == "viewing"
    assert json.loads((Path(state["output"]) / "attempts" / result["run_id"] / "live.json").read_text())["event"] == "finish"
    assert Application(tmp_path).batch.task_ids == ("code-slug",)


def test_live_actions_stop_and_idempotency_use_the_same_controller(backend, monkeypatch):
    app, server, client = backend
    entered, release = threading.Event(), threading.Event()
    original = ScriptedProvider.complete

    def blocked(self, *args):
        entered.set()
        assert release.wait(15)
        return original(self, *args)

    monkeypatch.setattr(ScriptedProvider, "complete", blocked)
    payload = {"output": "runs/stopped"}
    try:
        initial = client.request("start", payload, request_id="one-intended-run")
        repeated = client.request("start", payload, request_id="one-intended-run")
        assert initial["operation"] == repeated["operation"]
        assert entered.wait(10)
        state = client.request()
        assert state["live"]["event"] == "model_request"
        assert "model_request" in live_text(state)
        with pytest.raises(ApplicationError, match="already active"):
            client.request("configure", {"repeats": 2})
        with pytest.raises(ApplicationError, match="already active"):
            client.request("shutdown", {})
        with pytest.raises(ApplicationError, match="different command"):
            client.request("start", {"output": "runs/other"}, request_id="one-intended-run")
        assert client.request("stop", {})["phase"] == "stopping"
    finally:
        release.set()
    final = client.wait(20)
    assert final["phase"] == "cancelled"
    assert len(list((app.root / "runs").glob("*/manifest.json"))) == 1


@pytest.mark.parametrize("options,message", [({"task_ids": []}, "nonempty"),
                                             ({"task_ids": ["missing-task"]}, "unknown tasks"),
                                             ({"repeats": 0}, "repeats"),
                                             ({"limits": {"tokens": -1}}, "positive"),
                                             ({"unused": 1}, "Unknown configuration")])
def test_configuration_errors_are_visible_and_do_not_damage_setup(backend, options, message):
    app, server, client = backend
    before = client.request()["config"]
    with pytest.raises(ApplicationError, match=message):
        client.request("configure", options)
    assert client.request()["config"] == before
    assert client.request("health")["ok"]


def test_installed_inventory_and_connection_errors_are_observable(backend, monkeypatch):
    app, server, client = backend
    inventory = {"models": [{"name": "replacement:latest", "digest": "abcdef123", "details": {"family": "new-family"}}]}
    monkeypatch.setattr(application, "request_json", lambda *args, **kwargs: inventory)
    client.request("check", {"inventory_only": True})
    assert client.wait(5)["models"][0]["name"] == "replacement:latest"
    state = client.request("configure", {"preset": "local-pilot", "model_ids": ["qwen-general"],
                                         "model_names": ["replacement:latest"]})
    assert state["config"]["models"][0]["revision"] == "abcdef123"
    assert state["planned"] == 1

    def unavailable(self):
        raise RuntimeError("test endpoint offline")

    monkeypatch.setattr(application.Provider, "identity", unavailable)
    client.request("check", {})
    state = client.wait(5)
    assert state["phase"] == "error"
    assert "test endpoint offline" in state["error"]
    assert not state["checks"][0]["available"]
    assert client.request("configure", {"preset": "quick-demo"})["phase"] == "idle"


def test_authentication_browser_origins_and_invalid_methods_are_rejected(backend):
    app, server, client = backend
    for method, token, headers, expected in [("GET", False, {}, 401), ("POST", True, {"Origin": "https://example.test"}, 403),
                                             ("DELETE", True, {}, 405)]:
        with pytest.raises(urllib.error.HTTPError) as exc:
            raw_request(server, method, "start", {} if method == "POST" else None, token, **headers)
        assert exc.value.code == expected
    assert server.token not in json.dumps(client.request())
    assert client.request("health")["ok"]


def test_active_backend_is_not_replaced_or_deleted(backend):
    app, server, client = backend
    other = Server(Application(app.root))
    with pytest.raises(ApplicationError, match="already running"):
        other.start()
    other.close()
    assert client.request("health")["ok"]
    assert server.path.exists()


def test_gui_reports_its_rendered_revision_through_the_command_contract(backend):
    app, server, client = backend
    state = client.request("configure", {"repeats": 2})
    client.request("heartbeat", {"pid": 12345, "revision": state["revision"]})
    health = client.request("health")
    assert health["ui"]["attached"]
    assert health["ui"]["rendered_revision"] == state["revision"]
    assert health["revision"] == state["revision"]


def test_default_project_paths_do_not_depend_on_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    expected = Path(__file__).parents[1]
    assert project_root() == expected
    assert state_path() == expected / ".runtime" / "application.json"


def test_client_rejects_nonlocal_connection_descriptors(tmp_path):
    path = tmp_path / "connection.json"
    write_json(path, {"url": "https://example.test", "token": "x" * 40})
    with pytest.raises(ApplicationError, match="loopback"):
        Client(path)


def test_live_start_returns_actionable_safety_error_before_starting(backend, monkeypatch):
    app, server, client = backend
    monkeypatch.delenv("AI4SWE_INFERENCE_PERMIT", raising=False)
    client.request("configure", {"preset": "local-pilot"})
    with pytest.raises(ApplicationError, match="inference is locked") as error:
        client.request("start", {"output": "runs/must-not-start"})
    assert error.value.status == 409
    assert not (app.root / "runs" / "must-not-start").exists()
    assert app.thread is None
