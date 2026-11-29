# Changes from the original working copy

This repository was assembled from the original project folder (a larger working copy that
also contains earlier exploratory systems). The source of the mid-tier campaign
(`data/compact-mid-measurement-20261128/protocol-source.tar.gz`, hash `5ad0db51...`) was the
starting point; it is a superset of the code used by the repair and implementation tiers
(their own frozen snapshots are in their data folders).

## Package (`src/ai4swe/`)

Kept unchanged, byte for byte (the compact campaign path and everything it imports,
directly, lazily inside functions, or launches as a subprocess or guest file):

`__init__`, `__main__`, `analysis`, `coding_protocol`, `compact_analysis`, `compact_audit`,
`compact_campaign`, `compact_daemon`, `compact_protocol`, `compact_store`, `compact_tasks`,
`compact_worker`, `conductor`, `engine`, `environments`, `grading`, `isolation`,
`measurement_tasks`, `mid_cases`, `overnight`, `prompts`, `providers`, `reasoning_cases`,
`reasoning_tasks`, `safety`, `sandbox`, `sandbox_worker`, `schema`, `subscriptions`,
`subscription_worker`, `supervisor`, `tasks`, `ui_deps`, `ui_tasks`, `vm`, `vm_clients`,
`vm_mux`, `vm_proxy`, `vm_ui`, `vm_worker`, and all of `assets/`.

Some of these (`engine`, `environments`, `overnight`, `conductor`, `supervisor`, `vm_ui`,
`ui_tasks`) belong to the earlier batch harness, but the compact path imports them (for
example `engine.source_hash`, `safety`, the shared task catalogue), so removing them would
have meant changing code that ran.

Dropped (not imported by the compact path): `application`, `billing`, `calibration`,
`coding_study`, `control`, `dataset`, `demo`, `doctor`, `reasoning`, `suite`, `ui` (Tk
console), `vm_study`. These implemented the Tk experiment console and its command API, the
Ollama/overnight batch runner commands, the subscription timing calibration, the reasoning
effort study, the earlier prospective coding study and the unified browser/desktop VM suite.

Changed:

* `cli.py`: trimmed to the `compact`, `sandbox` and `vm` commands. The `compact` and
  `sandbox` branches are copied unchanged; the removed branches (`doctor`, `tasks`, `plan`,
  `freeze`, `run`, `demo`, `report`, `export`, `reconcile`, `ui`, `app`, `overnight`,
  `conductor`, `calibrate`, `reasoning`, `coding-study`, `suite`) only dispatched to
  exploratory modules. The top-level imports of those modules were removed with them.

Consequence: `engine.source_hash()` hashes every `.py/.ps1/.swift/.sh` file in the package,
so the trimmed package has a different source hash from every frozen campaign and the
runner's source guard would refuse to resume any of them. This is intended: the finished
campaigns are data here (their queue databases are not published), and a new campaign
freezes the trimmed source in its own plan.

## Packaging

* `pyproject.toml`: exact pins. `psutil` moved from the optional extras to the core
  dependencies because `compact_campaign`, `compact_worker` and `compact_daemon` import it at
  module level. Extras: `sandbox` (wasmtime 50.0.1, pywin32 on Windows), `vm` (pycdlib, passlib),
  `dev` (pytest, ruff). The `tools` extra (Playwright, pywinauto) and the `integration`
  pytest marker were dropped with the browser/desktop code.
* `requirements-lock.txt`: regenerated from the clean-clone environment (the original pinned a
  local wasmtime wheel path; wasmtime 50.0.1 is installed from PyPI here).

## Tests

* Kept: `tests/test_compact_campaign.py`, `tests/test_compact_recovery.py` and the reference
  fixtures `tests/fixtures/reasoning/` and `tests/fixtures/mid/`. Test bodies are unchanged.
* Added `@pytest.mark.wasi` to the four test functions (37 parametrized cases) that execute
  code in the WASI sandbox, and `tests/conftest.py`, which skips them with a clear reason when
  the sandbox is not prepared.
* `tests/conftest.py` also supplies a deadline one week ahead to `compact_campaign.prepare` when
  a test does not pass one. The production default is the study's fixed cutoff
  (2026-12-02 16:00 UTC) and `prepare` rejects deadlines in the past, so without this the
  offline tests would start failing after that date. Production code is unchanged.
* Added `tests/test_committed_data.py`: the analysis regenerates the published tables; outputs
  cover every workflow and match `results/` and `calls.csv`; task files are rebuilt exactly by
  the builders and match `plan.task_hashes`; prompt files match the code; frozen source
  snapshots hash to `plan.source_hash`; the pre-registration hash is unchanged; the cap
  amendment changed only scheduling fields; no absolute user paths remain; and (WASI) stored
  candidates re-grade to their frozen result.
* The other test files of the original (UI, overnight, reasoning, suite, providers, ...) test
  dropped modules and were not copied.

## Scripts

* `scripts/analyze_compact.py`: `load()` now reads `plan.json` rows plus `results/<job>.json`
  instead of opening the absolute-path SQLite database. Everything else is unchanged. The
  results files are the database's `jobs.result` values verbatim, and rows are read in
  `plan["rows"]` order, which equals the database's row order; the bootstrap was already seeded
  (`seed=680`). Output is byte-identical to the original `analysis-all-tiers.md` and
  `analysis.json` (verified on Windows; on other systems only line endings can differ).
* `scripts/regrade_fuel.py`: reads failed workflows, candidates and tasks from `outputs/` and
  `tasks/` instead of the database and runtime folder; adds `--out` and a check that the
  patched source copy is the one imported. Re-running it reproduces the committed
  `regrade-fuel-x10.json` summaries (repair 0/6, implementation 34/43); only `fuel_used`
  values differ slightly between runs.
* New: `scripts/regrade.py` (re-grade stored candidates and compare with the frozen grade),
  `scripts/generate_prompts.py` (writes `prompts/` from `compact_protocol`),
  `scripts/extract_outputs.py` (unpack outputs for browsing), `scripts/committed.py` (loader).
* `tools/export_from_runtime.py`: the one-off export that built `data/`, `tasks/`, `outputs/`
  and `prompts/examples/` (provenance; needs the unpublished runtime folders).
* Not carried over: VM/Windows helper scripts (`open-vm.ps1`, `register-compact-task.ps1`, ...),
  overnight and UI scripts, evidence collectors.

## Data

* Absolute paths in copied files were replaced by `%LOCALAPPDATA%`, `%USERPROFILE%` or
  `<project>`. This invalidates `plan_hash` verification of the committed `plan.json` files (the
  hash covered the original `runtime`/`database` paths); all other bytes are unchanged.
* Not published: SQLite queue databases, permits (nonces), raw CLI event streams
  (`native.json`), worker stdout/stderr, ledgers, heartbeat files, `windows-task.xml`
  (machine and account names), and the runtime `workspaces/` (the graded module of every
  workflow is in `outputs/` instead).
* Superseded campaign folders are reduced to small metadata (see `data/README.md`).

## Docs

`docs/compact-study-plan.md`, `docs/mid-tier-preregistration.md` (byte-identical; its SHA-256
is recorded in `preregistration.json`) and `docs/vm-setup.md` are copied unchanged. Links in
them to documents of the original working copy that are not part of this repository
(e.g. `prospective-coding-study.md`, `../scripts/open-vm.ps1`) do not resolve here.
