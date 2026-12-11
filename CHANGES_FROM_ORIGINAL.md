# Changes from the original working copy

This repository was assembled from the original project folder, a larger working copy that also holds the
raw runtime state of every campaign. It was built in two steps:

1. **November 29, 2026** (first commit): the three compact coding tiers with a trimmed package that contained
   only the compact campaign path.
2. **December 11, 2026**: the December campaigns (browser measurement, Opus-planner tier, both coding frontier
   tiers, both browser frontier screens, pilots and probes), the full current package, all project tests,
   scripts and docs, and the final report.

## Package (`src/ai4swe/`)

`src/ai4swe/` is the project's package as of December 8, 2026, byte for byte (70 files, including `assets/`).
The November trimming (dropped exploratory modules and a reduced `cli.py`) was undone, because the December
campaigns use the browser, VM, frontier and suite modules that were dropped then.

`engine.source_hash()` of this package is `f794b71c...679d`, the source hash frozen in the last campaign's
plan (`experiments/browser-frontier-ui4-20261208/screen/plan/plan.json`), so the package is exactly the code
that ran UI-4. Earlier campaigns ran earlier versions; each campaign's frozen snapshot is under its
`frozen-sources/` (December) or `protocol-source.tar.gz` (November). Finished campaigns cannot be resumed
from here because their queue databases are not published.

## Packaging

* `pyproject.toml`: exact pins. `psutil` is a core dependency because the campaign runner imports it at module
  level. Extras: `sandbox` (wasmtime 50.0.1, pywin32 on Windows), `vm` (pycdlib, passlib), `tools`
  (Playwright, pywinauto; live browser and desktop checks), `dev` (pytest, ruff). Pytest deselects
  `integration` tests by default (`addopts = "-m 'not integration'"`), as the project did.
* `requirements-lock.txt`: the environment of the November clean-clone check (wasmtime 50.0.1 from PyPI).

## Tests

* All 35 test modules of the project are here with the reference fixtures (`tests/fixtures/`), plus
  `test_committed_data.py`. Test bodies are unchanged except where noted below.
* `tests/conftest.py` (added) makes the suite work on a clean machine:
  * Tests that execute code in the WASI sandbox are skipped with a reason until
    `python -m ai4swe sandbox prepare` has been run. These are the tests marked `@pytest.mark.wasi` and the
    tests listed in `SANDBOX_TESTS` in `conftest.py`, which were found by running the suite with and without
    a prepared sandbox on a clean home directory. With the sandbox prepared they all run.
  * `tests/test_vm.py::test_seed_uses_a_readonly_iso_with_exact_nocloud_filenames` is skipped unless the `vm`
    extra (pycdlib) is installed.
  * Tests that read unpacked run archives are skipped until the archive is unpacked (see README).
  * `compact_campaign.prepare` gets a deadline one week ahead when a test does not pass one. The production
    default is the study's fixed cutoff (2026-12-02 16:00 UTC) and `prepare` rejects past deadlines, so
    without this the offline tests would fail after that date. Production code is unchanged.
* `@pytest.mark.wasi` was added to four functions in `test_compact_campaign.py` and `test_compact_recovery.py`
  (November).
* `tests/test_compact_opus_tier.py`: the test that reads the implementation tier's `plan.json` falls back to
  `data/` when `experiments/compact-implement-measurement-20261128-v2` is absent (the November folders live
  under `data/` here).
* Added `tests/test_committed_data.py` (November): the analysis regenerates the published tables; outputs
  cover every workflow and match `results/` and `calls.csv`; task files are rebuilt exactly by the builders and
  match `plan.task_hashes`; prompt files match the code; frozen source snapshots hash to `plan.source_hash`; the
  pre-registration hash is unchanged; no absolute user paths remain; and (WASI) stored candidates re-grade to
  their frozen result.

## Scripts

* `scripts/analyze_compact.py`: `load()` reads `plan.json` rows plus `results/<job>.json` instead of opening
  the absolute-path SQLite database. Output is byte-identical to the original `analysis-all-tiers.md` and
  `analysis.json` (verified on Windows; on other systems only line endings can differ).
* `scripts/analyze_opus_tier.py`: the earlier tiers it pools are read from `data/` when their `experiments/`
  folders are absent. The Opus-tier `analysis.json` regenerates identically from the committed results.
* `scripts/regrade_fuel.py`: reads failed workflows, candidates and tasks from `outputs/` and `tasks/` instead of
  the database and runtime folder; adds `--out`.
* New (November): `scripts/regrade.py`, `scripts/generate_prompts.py`, `scripts/extract_outputs.py`,
  `scripts/committed.py`.
* All other project scripts are copied unchanged. Several of them (frontier analyses, browser collectors) read
  queue databases or raw CLI logs that are not published; they are kept as the code that produced the
  committed outputs.
* `tools/export_from_runtime.py` (November) and `tools/export_december.py` (December) are the one-off exports
  that built `data/`, `experiments/`, `tasks/` and `outputs/` from the runtime folders (provenance; they need
  the unpublished runtime folders).

## Data

* November campaigns are under `data/`, December campaigns under `experiments/`, with the folder names of the
  working copy.
* Absolute paths in copied files were replaced by `<project>`, `<course-folder>`, `%LOCALAPPDATA%`,
  `%USERPROFILE%` or `pytest-of-<user>`, in plain files and inside the archives. This invalidates `plan_hash`
  verification of the committed `plan.json` files (the hash covered the original paths); all other bytes are
  unchanged.
* Browser run folders, pilots and readiness self-tests are packed as deterministic `.tar.gz` archives (member
  paths start at the campaign folder). Each stage's `protocol/source/` snapshot is replaced by
  `protocol/source.txt`, and the snapshot is stored once per campaign as `frozen-sources/<sha16>.tar.gz`.
* Not published: SQLite queue databases, permits (nonces), raw CLI event streams (`native.json`), worker
  stdout/stderr, Windows task definitions (machine and account names), browser screenshots (`screens/`),
  `__pycache__` folders and the runtime `workspaces/` (the graded module of every coding workflow is in
  `outputs/` instead).
* Superseded November campaign folders are reduced to small metadata (see `data/README.md`).

## Docs

All project docs are copied unchanged except `docs/vm-setup.md`, which was rewritten in November without the
machine-specific paths. Some docs describe the earlier batch harness and the Tk console
(`application-control.md`, `overnight-*.md`, `unified-vm-suite.md`); they are kept as the design history.
Links to files of the working copy that are not part of this repository do not resolve here.

## Report

`report/` holds the final report and the findings summary: the PDFs, the LaTeX sources, `study_numbers.py`
(every number with its source file), `make_figures.py` and `make_tables.py`. They are the files of the
working copy's `final-report/final/` folder; only the docstrings of `make_figures.py` and `study_numbers.py`
were changed to describe the repository layout.
