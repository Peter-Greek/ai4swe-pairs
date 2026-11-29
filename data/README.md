# Data dictionary

Each `data/<campaign>/` folder is the campaign's export folder from the original working
copy (`experiments/<campaign>/`), with absolute machine paths replaced by placeholders
(`%LOCALAPPDATA%`, `%USERPROFILE%`, `<project>`). Everything else is byte-for-byte the
file the harness wrote. Raw per-call model outputs are in [`../outputs/`](../outputs/README.md),
task definitions in [`../tasks/`](../tasks/README.md).

## Campaigns

| folder | role | tier | workflows | passed | native calls |
| --- | --- | --- | ---: | ---: | ---: |
| `compact-measurement-20261124-v2` | measurement | repair | 432 | 401 | 863 |
| `compact-implement-measurement-20261128-v2` | measurement | implementation (hard) | 288 | 239 | 576 |
| `compact-mid-measurement-20261128` | measurement, pre-registered | mid | 240 | 235 | 432 |
| `compact-calibration-20261124-v2` | calibration for repair | repair (route only) | 6 | 6 | 12 |
| `compact-implement-calibration-20261128-v2` | calibration for implementation | implementation (route only) | 6 | 6 | 12 |
| `compact-mid-calibration-20261128` | calibration for mid | mid (calc only) | 3 | 3 | 6 |

The three measurement campaigns (960 workflows) are the results used in the report.
Calibration rows use separate task instances and seeds and are never pooled with measurement.

Superseded or never-run folders are kept as small metadata only, with no raw outputs:

| folder | what it is | kept |
| --- | --- | --- |
| `compact-calibration-20261124` | first repair calibration, 5/6 passed; Hydrogen-medium planning exceeded the then 2,048-token output cap, after which both stage allowances were raised to 6,144 before any measured call | report, summary, trials/calls CSV, results |
| `compact-measurement-20261124` | repair measurement plan frozen with the old cap; zero calls sent | `superseded.json` |
| `compact-implement-calibration-20261128` | first implementation calibration with a 12,288-token allowance and 3-way parallelism; 2 plan calls were rejected by the guest bridge before any CLI ran (recorded as unknown usage, never replayed) | `superseded.json`, report, summary, trials/calls CSV, results |
| `compact-implement-measurement-20261128` | matching measurement plan; zero calls sent | `superseded.json` |

## Files in a campaign folder

| file | content |
| --- | --- |
| `plan.json` | Frozen plan: models (requested model, effort, provider), the 36 (or 15) conditions, every row (workflow), task hashes, caps, windows, `source_hash`, `plan_hash`. `runtime`/`database` are placeholder paths now (see below). |
| `trials.csv` | One row per planned workflow (columns below). |
| `calls.csv` | One row per native CLI completion (columns below). |
| `results/<job_id>.json` | The controller's final result per workflow, identical to the queue database's `jobs.result` column (verified for every row during export). |
| `summary.json` | Per-condition counts and median active time, failure counts, per-provider usage, machine record. |
| `status.json` | The same status snapshot without the per-condition list. |
| `paired-comparisons.json` | Automatic matched contrasts written by the runner (each cross-model condition vs. the coder's solo and vs. the coder's own planner at the same planner effort). Descriptive. |
| `report.md` | Automatic per-condition table. |
| `notes.md` | The experimenter's notes for the campaign. |
| `analysis.md`, `analysis.json` | Output of `scripts/analyze_compact.py` (task-instance bootstrap). In the mid folder, `analysis.md` equals `analysis-all-tiers.md` (all three tiers plus the pooled analysis). |
| `regrade-fuel-x10.json` | Sensitivity re-grade of failed candidates with 10x WASI fuel (repair: 0 of 6 gradable failures change; implementation: 34 of 43). Frozen grades are not changed. |
| `preregistration.json` (mid) | SHA-256 of `docs/mid-tier-preregistration.md`, plan hash and source hash, recorded before the first mid-tier model call. |
| `plan-before-cap-amendment-20261128.json` (repair) | The repair plan before the Nov 28 scheduling-only amendment; the amendment itself is the `amendments` entry in `plan.json` (daily allowance 90 to 210 requests and 2M to 3M tokens per provider; nothing else changed, checked by `tests/test_committed_data.py`). |
| `calibration-readiness.json`, `validation.json`, `startup-verification.json` (repair) | Receipts written before measurement started. |
| `daemon-status.json`, `automatic-status.json`, `windows-task.json` | Final state of the local daemon and the Windows scheduled task that ran it (paths replaced). The Windows task XML was not published because it holds machine and account names. |
| `protocol-source.tar.gz` (measurement folders) | The frozen package snapshot that ran (`protocol/source/ai4swe/` in the original). Its hash equals `plan.source_hash` (see tests). It includes exploratory modules that are not part of `src/` here. |

`plan_hash` was computed over the original plan, including the absolute `runtime` and
`database` paths. After path scrubbing it no longer verifies; every other field is
unchanged. Calibrations share the `source_hash` of their measurement campaign.

## `trials.csv` (one row per workflow)

| column | meaning |
| --- | --- |
| `id` | Job id `<rank>-<task>-<condition>`. |
| `task` | Task instance, e.g. `repair-route-r2`, `implement-portfolio-r1`, `mid-calc-r3`, `...-cal1` for calibration. |
| `condition` | `solo-<cfg>`, `<planner>-plans-<coder>`, and in the mid tier `direct-<cfg>` and `solo-<cfg>-rerun`. A configuration `<cfg>` is `luna|haiku|hydrogen` + `-low|-medium`. |
| `repeat` | Variant / instance number (repair 1-3, implementation 1-2, mid 1-4). |
| `planner`, `coder` | Configurations. `planner = none` for direct workflows. |
| `state` | `done` or `pending`. All final campaigns are fully `done`. |
| `success` | True only if the workflow produced a module that passed the public examples and every private group, within the workflow limits. |
| `status` | `passed`, `incorrect` (graded and failed), or the failure kind when no gradable module was produced (see below). |
| `active_seconds` | Sum of native worker wall time for the stages plus grading time. Excludes queue and window waiting and controller preflight. |
| `queue_to_finish_seconds` | From the first stage dispatch to the final grade, including waits between the stages. |
| `known_tokens` | Sum over the workflow's calls of `known_tokens` (below). |
| `usage_complete` | False when any call lacked terminal usage counters (an "unknown" call). Such calls keep their full reservation as `charge`. |
| `public_passed`, `private_passed` | Grading of the public examples / all private groups. Empty when nothing was graded. |
| `grader_seconds` | Time spent grading in WASI. |
| `failure_kind` | Set when the workflow ended without a gradable module: `output_limit`, `output_format`, `unknown`. Other possible kinds in the code (`workflow_token_overrun`, `workflow_time_overrun`, `denied_native_action`, `preflight`) did not occur in the final campaigns. |

## `calls.csv` (one row per native completion)

| column | meaning |
| --- | --- |
| `id` | Attempt id (queue database). |
| `job`, `stage` | Workflow and `plan` or `code`. |
| `provider` | `codex-subscription` (GPT-6 Luna), `claude-subscription` (Claude Haiku 5.5), `google-subscription` (Gemini 4 Hydrogen). |
| `state` | `settled` for every final call. |
| `started`, `finished` | UTC timestamps. |
| `requests` | External requests counted for the call (1). |
| `charge` | Tokens charged against the budget: `known_tokens` if usage was reported, otherwise the full conservative reservation. |
| `known_tokens` | `input_tokens + output_tokens` as reported by the CLI's terminal usage event, summed over the CLI's internal formatting turns. |
| `unknown` | 1 if the call had no terminal usage (never replayed). One call in the repair tier. |
| `status`, `failure_kind` | Worker outcome: `complete`, `model_failure` with `output_limit` / `output_format`, or `unknown`. |
| `seconds` | Worker wall time for the call. |
| `input_tokens` | All input tokens including cached input. Claude: input + cache-creation + cache-read; Gemini: input + cache-read (its CLI excludes cache reads); Codex: its `input_tokens`, which already include cached input. |
| `output_tokens` | Output tokens as reported, including reasoning/thinking where the CLI reports it. A call whose `output_tokens` exceeded the requested ceiling is an `output_limit` failure. |
| `cache_tokens` | Cached input tokens read, as reported (already included in `input_tokens`). |
| `native_turns` | CLI-internal turns (the Claude structured-output formatter uses 2). |
| `native_input_tokens`, `native_service_seconds`, `native_turn_seconds` | Extra CLI counters when available (e.g. Claude API duration). |
| `requested_model`, `effort` | `gpt-6-luna`, `claude-haiku-5-5`, `gemini-4-hydrogen`; `low` or `medium`. |

## `results/<job_id>.json`

`job_id`, `status`, `success`, `failure_kind`, `active_seconds`, `grader_seconds`,
`queue_to_finish_seconds`, `known_tokens`, `usage_complete`, `public_passed`,
`private_passed`, `model_calls`, `finished_at`, and `checks`: one entry per graded group
(`public` plus each private group, e.g. `fresh-seeded`, `bounded-scale`, `holdout-scale`,
`rules-and-errors`). Each check has `passed`, `cases`, `passed_cases`, `failures` (case ids;
expected/actual only for the public group), `returncode`, `fuel_used`, `seconds`,
`guest_memory_limit_bytes`, `output_limited`, `mounts` (all read-only) and `sandbox: "wasi"`.
`checks` is empty when no module was produced.

**Partial credit** in the analysis = passed private cases / private cases, 0 when nothing was graded.

## Definitions used in the analysis

* **Role**: `solo` (planner = coder), `same-model-mixed-effort` (same model, other effort),
  `cross-model`, `direct` (no plan), `solo-rerun` (independent repeat of a solo).
* **Unit of independence**: the task instance (12 repair, 8 implementation, 16 mid). Intervals
  are percentile bootstraps over task instances (4,000 resamples, seed 680), stratified by
  tier when pooled. Conditions sharing a task instance are not independent samples.
* Subscription usage has no attributable per-call dollar cost; tokens and active seconds are
  reported instead.
