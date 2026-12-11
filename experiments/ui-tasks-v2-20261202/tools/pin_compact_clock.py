"""Pytest plugin (verification only): pin the frozen compact campaign clock to 2026-12-01 12:00 UTC.

The compact tests default to the closed Dec 2 16:00 UTC collection cutoff, so they fail once that
date passes. This plugin changes no source; it only shows the failures are calendar-dependent.
"""
from datetime import UTC, datetime

import pytest


@pytest.fixture(autouse=True)
def _pinned_compact_clock(monkeypatch):
    from ai4swe import compact_campaign
    monkeypatch.setattr(compact_campaign, 'now', lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
