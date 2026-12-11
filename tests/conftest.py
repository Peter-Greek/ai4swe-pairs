"""Shared offline test setup for the ai4swe-pairs repository (added for clean-clone use).

* Tests marked ``wasi`` execute candidates in the read-only CPython-WASI sandbox. They are
  skipped with a clear reason when the pinned sandbox has not been prepared with
  ``python -m ai4swe sandbox prepare`` (or the ``sandbox`` extra is not installed).
  ``SANDBOX_TESTS`` lists the project tests that need the sandbox but carry no marker in the
  original test files; they get the ``wasi`` marker here. The list was found by running the
  suite on a clean home directory with and without a prepared sandbox.
* The VM seed test needs the ``vm`` extra (pycdlib) and is skipped without it.
* The UI-4 review test reads the screen's run folders, which are committed as an archive; it
  is skipped until the archive is unpacked (see README).
* ``compact_campaign.prepare`` defaults to the study's fixed collection deadline
  (2026-12-02 16:00 UTC) and refuses deadlines in the past. Tests that do not pass a
  deadline get one a week ahead so that they keep working after the study ended. The
  production default is unchanged.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ai4swe import compact_campaign
from ai4swe.sandbox import SandboxUnavailable, readiness

ROOT = Path(__file__).resolve().parents[1]

SANDBOX_TESTS = {
    "test_application.py": {
        "test_commands_from_another_process_configure_run_and_inspect_results",
        "test_live_actions_stop_and_idempotency_use_the_same_controller",
        "test_live_start_returns_actionable_safety_error_before_starting",
    },
    "test_coding_protocol.py": {"test_new_measurement_instances_are_separate_and_reference_solvable"},
    "test_compact_opus_tier.py": {
        "test_plain_subset_enumeration_exceeds_the_stated_budget",
        "test_realistic_mutants_fail_every_measurement_instance",
        "test_reference_passes_every_group_within_the_stated_budget",
    },
    "test_engine.py": {
        "test_completion_at_exact_token_limit_is_allowed",
        "test_final_checks_override_false_completion_claim",
        "test_pair_trajectory_preserves_roles_and_charges_both_agents",
    },
    "test_frontier_cases.py": {"test_stub_fails_and_reference_passes_every_group_in_wasi"},
    "test_frontier2_cases.py": {"test_stub_fails_and_reference_passes_every_group_in_wasi"},
    "test_native_coding_protocol.py": {
        "test_leader_cannot_finish_before_an_assigned_worker_reports",
        "test_overlong_native_output_cannot_execute_a_pending_action",
        "test_selected_frozen_row_cannot_execute_neighboring_conditions",
        "test_solo_cannot_finish_without_testing_the_current_candidate",
    },
    "test_reasoning.py": {
        "test_exit_markers_and_guest_checker_reads_cannot_award_credit",
        "test_other_attempts_and_extra_workspace_files_are_unavailable",
        "test_realistic_reasoning_errors_fail_private_checks",
        "test_reasoning_reference_passes_public_and_independent_private_oracles",
    },
    "test_safety.py": {
        "test_oversized_and_hardlinked_candidates_cannot_execute",
        "test_real_sandbox_denies_dangerous_capabilities_and_bounds_resources",
    },
    "test_supervisor.py": {
        "test_native_watchdog_stops_hung_call_and_preserves_partial_evidence",
        "test_native_worker_crash_is_a_failed_attempt_not_a_retry",
    },
    "test_tasks.py": {
        "test_candidate_early_success_exit_does_not_skip_final_checks",
        "test_coding_bugs_fail_and_correct_solutions_pass",
    },
}

VM_EXTRA_TESTS = {("test_vm.py", "test_seed_uses_a_readonly_iso_with_exact_nocloud_filenames")}

UI4_RUNS = ROOT / "experiments" / "browser-frontier-ui4-20261208" / "screen" / "runs"
UNPACKED_RUN_TESTS = {
    ("test_browser_frontier_ui4_tools.py", "test_installed_screen_review_names_an_existing_attempt"): UI4_RUNS,
}


def _wasi_unavailable_reason():
    try:
        readiness(full=False)
    except SandboxUnavailable as exc:
        return str(exc)
    return None


def pytest_collection_modifyitems(config, items):
    reason = _wasi_unavailable_reason()
    skip_wasi = pytest.mark.skip(
        reason="needs the prepared WASI sandbox (pip install -e .[sandbox]; python -m ai4swe sandbox prepare): "
        + (reason or "")
    )
    has_pycdlib = importlib.util.find_spec("pycdlib") is not None
    for item in items:
        key = (item.path.name, getattr(item, "originalname", None) or item.name)
        if key[1] in SANDBOX_TESTS.get(key[0], ()):
            item.add_marker(pytest.mark.wasi)
        if reason is not None and "wasi" in item.keywords:
            item.add_marker(skip_wasi)
        if key in VM_EXTRA_TESTS and not has_pycdlib:
            item.add_marker(pytest.mark.skip(reason="needs the vm extra (pip install -e .[vm])"))
        folder = UNPACKED_RUN_TESTS.get(key)
        if folder is not None and not folder.is_dir():
            archive = folder.parent / "runs.tar.gz"
            item.add_marker(pytest.mark.skip(
                reason=f"needs the unpacked runs: tar -xzf {archive.relative_to(ROOT).as_posix()} "
                f"-C {folder.parents[1].relative_to(ROOT).as_posix()}"
            ))


@pytest.fixture(autouse=True)
def _future_campaign_deadline(monkeypatch):
    original = compact_campaign.prepare

    def prepare(*args, **kwargs):
        if len(args) < 5 and kwargs.get("deadline") is None:
            kwargs["deadline"] = (datetime.now(UTC) + timedelta(days=7)).isoformat()
        return original(*args, **kwargs)

    monkeypatch.setattr(compact_campaign, "prepare", prepare)
