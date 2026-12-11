import json
from datetime import UTC, datetime, timedelta

import pytest

from ai4swe import conductor, overnight
from ai4swe.safety import SafetyError
from ai4swe.schema import write_json


@pytest.fixture
def document(tmp_path):
    return {"project": str(tmp_path), "plan_hash": "plan", "source_hash": "source", "conductor": {"required": True},
            "not_before": "2026-11-16T03:00:00-05:00", "not_after": "2026-11-16T11:00:00-05:00"}


@pytest.mark.parametrize("change,reason", [({}, None), ({"plan_hash": "other"}, "conductor-lease-mismatch"),
    ({"source_hash": "other"}, "conductor-lease-mismatch"),
    ({"issued_at": "2026-11-16T08:00:01+00:00"}, "conductor-lease-expired"),
    ({"expires_at": "2026-11-16T08:00:00+00:00"}, "conductor-lease-expired"),
    ({"expires_at": "2026-11-16T09:00:01+00:00"}, "conductor-lease-expired"),
    ({"expires_at": "2026-11-16T08:03:00"}, "conductor-lease-invalid")])
def test_fresh_check_in_is_required_and_cannot_authorize_another_plan(document, change, reason):
    lease = {"plan_hash": "plan", "source_hash": "source", "issued_at": "2026-11-16T08:00:00+00:00",
             "expires_at": "2026-11-16T08:03:00+00:00"}
    write_json(conductor.lease_path(document), {**lease, **change})
    assert conductor.lease_reason(document, datetime(2026, 11, 16, 8, tzinfo=UTC)) == reason


def test_missing_or_malformed_check_in_fails_closed(document):
    assert conductor.lease_reason(document) == "conductor-lease-unavailable"
    path = conductor.lease_path(document)
    path.parent.mkdir()
    path.write_text("broken")
    assert conductor.lease_reason(document) == "conductor-lease-unavailable"


def test_check_in_expiration_is_exact(document):
    clock = datetime(2026, 11, 16, 8, tzinfo=UTC)
    write_json(conductor.lease_path(document), {"plan_hash": "plan", "source_hash": "source",
               "issued_at": clock.isoformat(), "expires_at": (clock + timedelta(seconds=conductor.LEASE_SECONDS)).isoformat()})
    assert conductor.lease_reason(document, clock + timedelta(seconds=conductor.REVIEW_SECONDS)) is None
    assert conductor.lease_reason(document, clock + timedelta(seconds=conductor.LEASE_SECONDS - 1)) is None
    assert conductor.lease_reason(document, clock + timedelta(seconds=conductor.LEASE_SECONDS)) == "conductor-lease-expired"


def test_review_is_half_hour_and_heartbeat_grants_one_hour(document, monkeypatch):
    clock = datetime(2026, 11, 16, 8, tzinfo=UTC)
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    monkeypatch.setattr(overnight, "utcnow", lambda: clock)
    lease = conductor.heartbeat("fake-plan")
    assert conductor.REVIEW_SECONDS == 1800
    assert datetime.fromisoformat(lease["expires_at"]) - clock == timedelta(hours=1)
    assert conductor.lease_reason(document, clock + timedelta(minutes=30)) is None


def test_heartbeat_before_window_cannot_arm_anything(document, monkeypatch):
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    monkeypatch.setattr(overnight, "utcnow", lambda: datetime(2026, 11, 16, 7, tzinfo=UTC))
    with pytest.raises(SafetyError, match="Prepared only"):
        conductor.heartbeat("fake-plan")
    assert not conductor.lease_path(document).exists()


def test_explicit_heartbeat_is_bounded_by_hard_stop(document, monkeypatch):
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    clock = datetime(2026, 11, 16, 15, 59, tzinfo=UTC)
    monkeypatch.setattr(overnight, "utcnow", lambda: clock)
    lease = conductor.heartbeat("fake-plan")
    assert datetime.fromisoformat(lease["expires_at"]) == datetime(2026, 11, 16, 16, tzinfo=UTC)
    assert conductor.lease_reason(document, clock) is None
    assert json.loads(conductor.lease_path(document).read_text()) == lease


def test_heartbeat_cannot_clear_stop_switch(document, monkeypatch):
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    monkeypatch.setattr(overnight, "utcnow", lambda: datetime(2026, 11, 16, 8, tzinfo=UTC))
    path = conductor.lease_path(document).parent / "overnight.stop"
    path.parent.mkdir()
    path.write_text("stop")
    with pytest.raises(SafetyError, match="stop switch"):
        conductor.heartbeat("fake-plan")
    assert path.read_text() == "stop"


def test_model_inference_gate_also_requires_conductor(tmp_path, monkeypatch):
    from dataclasses import asdict

    from ai4swe import engine, safety, sandbox
    from ai4swe.schema import Model, digest
    clock = datetime.now(UTC)
    model = Model("test", "ollama", "never-loaded", "test", base_url=overnight.MANAGED_URL)
    ledger = tmp_path / "ledger.json"
    permit = {"project": str(tmp_path), "plan_hash": "plan", "source_hash": "source", "sandbox_hash": digest({}),
              "conductor": {"required": True}, "armed": True, "revoked": False,
              "not_before": (clock - timedelta(minutes=1)).isoformat(), "not_after": (clock + timedelta(hours=1)).isoformat(),
              "allowed_models": [digest(asdict(model))], "stop_file": str(tmp_path / "stop"),
              "ledger": str(ledger), "max_requests": 3, "max_tokens": 10000}
    path = tmp_path / "permit.json"
    write_json(path, permit)
    write_json(ledger, {"requests": 0, "tokens": 0, "unknown_usage": False})
    monkeypatch.setenv(safety.PERMIT_ENV, str(path))
    monkeypatch.setattr(engine, "source_hash", lambda: "source")
    monkeypatch.setattr(sandbox, "readiness", lambda **kwargs: {})
    with pytest.raises(SafetyError, match="conductor is unavailable"):
        safety.require_inference(model)
    assert json.loads(ledger.read_text())["requests"] == 0


def test_unattended_start_without_conductor_cannot_create_permit(document, monkeypatch):
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    monkeypatch.setattr(overnight, "utcnow", lambda: datetime(2026, 11, 16, 8, tzinfo=UTC))
    with pytest.raises(SafetyError, match="Live supervision is required"):
        overnight.run("fake-plan", "START_OVERNIGHT")
    assert not (conductor.lease_path(document).parent / "overnight-permit.json").exists()
