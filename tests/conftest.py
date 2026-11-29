"""Shared offline test setup for the ai4swe-pairs repository (added for clean-clone use).

* Tests marked ``wasi`` execute candidates in the read-only CPython-WASI sandbox. They are
  skipped with a clear reason when the pinned sandbox has not been prepared with
  ``python -m ai4swe sandbox prepare`` (or the ``sandbox`` extra is not installed).
* ``compact_campaign.prepare`` defaults to the study's fixed collection deadline
  (2026-12-02 16:00 UTC) and refuses deadlines in the past. Tests that do not pass a
  deadline get one a week ahead so that they keep working after the study ended. The
  production default is unchanged.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ai4swe import compact_campaign
from ai4swe.sandbox import SandboxUnavailable, readiness


def _wasi_unavailable_reason():
    try:
        readiness(full=False)
    except SandboxUnavailable as exc:
        return str(exc)
    return None


def pytest_collection_modifyitems(config, items):
    reason = _wasi_unavailable_reason()
    if reason is None:
        return
    skip = pytest.mark.skip(
        reason="needs the prepared WASI sandbox (pip install -e .[sandbox]; python -m ai4swe sandbox prepare): "
        + reason
    )
    for item in items:
        if "wasi" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _future_campaign_deadline(monkeypatch):
    original = compact_campaign.prepare

    def prepare(*args, **kwargs):
        if len(args) < 5 and kwargs.get("deadline") is None:
            kwargs["deadline"] = (datetime.now(UTC) + timedelta(days=7)).isoformat()
        return original(*args, **kwargs)

    monkeypatch.setattr(compact_campaign, "prepare", prepare)
