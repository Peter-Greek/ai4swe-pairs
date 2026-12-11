# Browser frontier tier (UI-3), December 7-9, 2026

User request (December 7): "Ok let's design harder browser use also and get that going just the same", that
is, the coding frontier's procedure for browser use: harder tasks on which the fast models fail more than half
the time and Opus solves some, a screen, a band rule, then a measurement of Opus-led pairs against the fast
worker alone.

Design and analysis: `docs/browser-frontier-preregistration.md` (written before any model call on UI-3).

## Files

- Tasks: `src/ai4swe/ui3_tasks.py` (five families, 35 instances), oracle and grader `src/ai4swe/ui3_oracle.py`,
  generic site engine `Site3` in `src/ai4swe/assets/vm-ui2-worker.py`, limits `UI3_LIMITS` in `src/ai4swe/suite.py`.
- Reference and wrong-policy solvers: `tests/fixtures/ui3_reference.py`. Tests: `tests/test_ui3_tasks.py`,
  `tests/test_browser_frontier_tools.py`.
- Tools (`tools/`): `tier.py` (stages, validity, budgets), `register.py` (writes a stage's registration once),
  `bands.py` (band rule, writes `bands.json` once), `collect.py` (bounded collection driver with the gauge),
  `pipeline.py` (screen, bands, measurement registration and collection in sequence), `launch_pipeline.ps1`
  (hidden WMI launch that survives the chat), `watch.py` (one line per finished workflow), `analyze.py`.
- Readiness: `readiness/` (self-tests in action VMs with the scripted solver, no model calls; pytest logs).
- Stages: `screen/` and `measurement/` (plan, preregistration.json, runs, collection log, analysis).

## Run log

- Dec 7, about 17:45 ET: families, oracle, site engine, references and tests written. Offline: all 35
  references pass in 12-27 actions, every wrong policy fails, every wrong-rule variant changes every answer.
  Pages are small (at most 921 characters of text and 21 elements).
- A stale action-VM record from December 6 (both processes gone) blocked the VM slot; it was backed up as
  `%LOCALAPPDATA%/AI4SWE/vm/ui-active.stale-20261207.json` and marked stopped.
- The first VM self-test stopped at once: three suite allowlists (safety, environments, schema) did not admit
  `ui-3` yet. Fixed before any trial ran; the self-test was restarted.
- Readiness: full pytest 768 passed (14.5 min); ui-3 and tool tests 85 passed on the final files. VM
  self-test with the scripted reference solver (no model calls), source `dd2830ec`: 34/35 in the first batch
  (at most 28 tool calls, 105 s); the one failure was a guest boot race before fixture start ("Failed to
  connect to bus", also seen once in UI-2), and b3-access-r4 passed on a later retry. Wrong-policy self-test
  on one screen instance per family: all 5 failed grading, as required.
- Dec 7, 18:33 ET: screen registered (plan `51d240a0`, document SHA-256 `adabe75b`, 45 rows). Gauge 5-hour
  0.12, weekly 0.24. Pipeline launched hidden through WMI (cmd pid 57264, parent WmiPrvSE.exe).
- Dec 8, 03:19 UTC: screen complete, 45 of 45 valid, 44 passes (Hydrogen 15/15, Haiku 14/15, Opus 15/15; the
  one failure: Haiku on claims-cal2, 13 of 16 checks). Band rule: every family excluded as too easy (s = 6, 6,
  6, 6, 5); both bands empty, so stage 2 did not run (`bands.json`, `pipeline-log.jsonl`). Gauge after the
  screen: 5-hour 0.46, weekly 0.27. Claude used 734 requests and 8.9M tokens.
- The user had approved (Dec 8, 00:50 UTC) switching to a harder second design automatically if the bands came
  out empty. The chat session ended around 03:00 UTC before doing so; the switch was made at 13:05 UTC. The
  second design is UI-4: `docs/browser-frontier-ui4-preregistration.md`, `experiments/browser-frontier-ui4-20261208/`.
- UI-4 outcome (Dec 8, 18:31 UTC): the second design was also too easy. Haiku 15/15, Opus 15/15, Hydrogen 4 of 6
  valid (9 Hydrogen rows lost to a Google quota that resets after the cutoff); every family had s >= 3, both
  bands empty, stage 2 not run. Browser frontier reported as not reached by two designs; see
  `experiments/browser-frontier-ui4-20261208/README.md`, section Result.
