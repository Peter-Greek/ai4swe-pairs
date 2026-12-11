# Development and verification

Python 3.11+ is required. The prepared environment uses Python 3.12.14;
`requirements-lock.txt` records the packages installed during initialization.
Its pywin32/comtypes entries are Windows-specific. Install `.[tools,dev,sandbox]`
and run `python -m ai4swe sandbox prepare` before core tests. A missing runtime
fails closed. Setup prepares a pinned WASI guest; it never invokes a local model.
The project extras are the dependency specification for macOS/Linux.

## Commands

```powershell
.venv\Scripts\python.exe -m ruff check src tests scripts/ui-smoke.py
.venv\Scripts\python.exe -m pytest -m "not integration" -q
.venv\Scripts\python.exe -m ai4swe sandbox self-test
.venv\Scripts\python.exe -m ai4swe doctor --output experiments/my-environment.json
```

The CI definition in [tests.yml](../.github/workflows/tests.yml) runs core and
sandbox checks on Linux, Windows and macOS when this project is a
repository root. That workflow has been prepared, not run on GitHub; only
Windows sandbox operation is verified locally. Real UI integration is locked
until a disposable-guest backend is implemented. The historical eight tests
are excluded by default and were not rerun during overnight preparation.

## What the tests establish

- Balanced 240-run scheduling, m² growth, reproducible shuffle and configuration
  rejection of invalid budgets, duplicate models and evidence mislabeling.
- Buggy starter code fails controller checks; reference repairs pass acceptance
  and public regression checks. Unsaved form changes and damaged metadata fail.
- Leaders cannot execute task tools. Both agents' token usage is charged.
  False completion claims, missing counters, protocol mistakes and token
  overruns cannot produce a complete success.
- Scoped tools reject path escape, test replacement and arbitrary command
  arguments. Actual WASI probes also verify denied host file access, writes,
  process/network access, secrets and bounded memory/output/infinite loops.
- HTTP wire tests exercise each adapter against a local server and verify
  provider-specific requests, cache accounting and missing actual billing.
  No model inference occurs in these tests. Fake fixed JSON servers and scripted
  responses are used. Live calls fail without a scoped time-window permit.
- Resume preserves completed failures and uncertain attempts. Config/source
  drift and manifest alteration are detected. Native watchdog tests kill an
  intentionally hung provider and record an abrupt worker exit without retry.
- Analysis counts failed attempts in per-success denominators, preserves
  missing values, rejects duplicates/mixed evidence and matches task/repeat
  cells. Task-grouped exports reject pilot/synthetic results. Billing import
  rejects unmatched, duplicate or negative charges.
- Coordinator tests use fake services to exercise deadline/stop/resource-failure
  shutdown, permit revocation and evidence preservation without loading models.
- Historical integration tests filled/saved real Chromium and Windows fixtures.
  Current policy blocks those host operations pending guest isolation.

These tests do not establish any model's general competence, the scientific
quality of the starter suite, live hosted access, macOS desktop correctness or
validity of a universal model ranking.

## Windows COM diagnostic

The initial native test run passed all eight tests but CPython's faulthandler
printed repeated first-chance COM exception diagnostics (`0x8001010d`). A clean
repeat with the pytest faulthandler plugin disabled passed the same assertions.
The project initializes the native worker's COM apartment as MTA and keeps
UI Automation off the console's UI thread, following Microsoft's
[UI Automation threading guidance](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-threading).

Pywinauto has an upstream [pytest/COM diagnostic issue](https://github.com/pywinauto/pywinauto/issues/858)
with a different COM exception code. It supports investigating the diagnostic
interaction, but does not prove the exact cause of the local `0x8001010d`.
Disabling the diagnostic plugin is an output workaround, not a claimed COM
bug fix; actual assertion failures and crashes remain failures.

## UI check

**November 14 update:** use the [application command backend](application-control.md)
for current testing and operation. The UI smoke procedure below describes the
original November 11 verification. Its legacy script now uses the command API
without launching or automating a GUI. Default pytest selection excludes the
eight integration tests; do not run computer-use automation without the user's
explicit permission.

`scripts/ui-smoke.py` creates the real console, invokes its start callback on
a tiny 12-run synthetic batch, pumps the Tk event loop, and checks progress
rows, result counts, evidence labels, successful checks and restored button
state. It writes a JSON result and briefly holds the window for visual QA.
This verifies callbacks and rendering; it does not test every OS file picker.

```powershell
.venv\Scripts\python.exe scripts/ui-smoke.py
```

The desktop capture tool timed out twice during initialization. The local
capture-windows-screen workflow supplied a target-window image instead. Keep
the actual screenshot and result JSON in `experiments/`, with hashes in its
evidence manifest.

## Extending the suite

Add a controller-owned task with a public goal, initial state, allowed tools
and fixed final checks. Add a reference solution only to `demo.py`; live
providers must never import scripted solutions. Include a test showing that
the initial state fails and a correct solution passes. Add the task to a
pilot config first. Freeze a new suite/version before scored use.

To add a provider, preserve explicit request boundaries and native token
missingness, then add a local wire-protocol test. Do not assume an SDK's
automatic retries are free or unbilled. Record model revisions and any
adapter-specific decoding/tool differences in the frozen batch.
