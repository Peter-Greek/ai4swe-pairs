# Browser frontier tier, second design (UI-4), December 8-9, 2026

The first design (UI-3, `experiments/browser-frontier-tier-20261207/`) was too easy: 44 of 45 screen passes,
every family excluded. Per its pre-registration the families were redesigned; the user approved switching to
this harder design automatically (Dec 8, 00:50 UTC). Design and analysis: `docs/browser-frontier-ui4-preregistration.md`
(written before any model call on UI-4).

## Files

- Tasks `src/ai4swe/ui4_tasks.py` (five families, 35 instances), oracle `src/ai4swe/ui4_oracle.py` (grading is the
  UI-3 grader), limits `UI4_LIMITS` in `src/ai4swe/suite.py`; the guest worker builds `Site3` for `ui-4` too.
- Reference and wrong-policy solvers `tests/fixtures/ui4_reference.py`; tests `tests/test_ui4_tasks.py`,
  `tests/test_browser_frontier_ui4_tools.py`.
- Tools (`tools/`): copies of the UI-3 tier tools with UI-4 constants (task prefix `b4-`, budgets, document, a
  55-minute cutoff margin because a UI-4 workflow may take 50 minutes).
- Drafting record: `tmp/ui4-draft/` (draft sources, `apply.py` that installed them, `RUNBOOK.md`).

## Run log

- Dec 8, 00:00-01:00 UTC: drafted while the UI-3 screen ran, without touching `src`. Offline: all 35 references
  pass in 18-40 actions (UI-3: 12-28) and agree with the oracle; every family's wrong policy fails on every
  instance; every one of the 40 wrong-rule variants changes every instance's answer. Patch tested in a sandbox
  copy of the project (UI-2, UI-3 and UI-4 task and tool tests pass).
- Dec 8, 13:05 UTC: installed with `tmp/ui4-draft/apply.py` (source hash `1f69617c`). Screen plan prepared
  (`screen/plan`, plan hash `06116787`, 45 rows, `UI4_LIMITS`).
- Readiness on source `1f69617c` (no model calls): VM self-test with the scripted reference on one screen instance
  per family 5/5 pass; wrong-policy self-test 5/5 fail grading (rota-cal1 first hit the known guest boot race
  "Failed to connect to bus" and failed grading on a retry). Full pytest: 862 passed, 1 failed:
  `test_supervisor.py::test_native_watchdog_stops_hung_call...`. Cause: importing `ai4swe` now builds the 35 UI-4
  instances (12 s, mostly rota rejection sampling), so the spawned worker in that test did not reach its first
  call within the test's 1.5 s limit. Fixes: `differs()` checks the variants that most often leave the answer
  unchanged first (acceptance requires all variants to differ, so the accepted instances are identical: SHA-256
  of all UI-4 tasks and raw data unchanged, `fa782fb0`/`cd722ad2`); import now about 8 s; the test's limit is 15 s
  (it must exceed worker start-up) with the elapsed bound widened to 35 s. Affected tests pass.
- Dec 8, 13:26 UTC: screen plan re-prepared on source `f794b71c` (plan `50378d74`; the earlier plan was never
  registered, kept as `screen/plan-superseded-1f69617c`), registered (document SHA-256 `20334bb6`, 45 rows, no model
  calls before registration). Gauge 5-hour 0.03, weekly 0.28. Pipeline launched hidden through WMI (cmd pid 44604,
  parent WmiPrvSE.exe); window w01 started 13:26 UTC.
- Windows w01-w03 (13:26-13:28 UTC) were refused by `suite run` before any row started: "Explicit finite
  trial/request/token caps ... are required". The driver passed the sum of the per-model token caps as the
  window's token cap (18M + 18M + 30M = 66M) and `suite run` accepts at most 50M per run; UI-3's smaller budgets
  summed to 36M. The driver was stopped (no row had started, no model call made). Fix in `tools/collect.py`
  (not `src`): each window's per-model token caps are scaled down proportionally to fit 50M; the stage caps are
  still enforced across windows. Test added (`test_window_token_caps_fit_the_suite_bound`); both tools tests now
  drop the other tier's same-named modules so they pass in either order. Relaunched hidden at 13:29 UTC (cmd pid
  85720, parent WmiPrvSE.exe); window w04 accepted with caps 13.6M/13.6M/22.7M.
- **Operator error in w04 (Dec 8, 13:31 UTC).** While w04's first workflow (`0003-b4-expenses-cal1-solo-hydrogen-low`)
  was running, I rehearsed the measurement stage in a sandbox copy (`tmp/ui4-sandbox`, `collect.py measurement
  --dry-run`). The sandbox driver crashed on a missing file, but its exit path (`stop_account_vm('driver exit')`)
  uses the real, shared VM home, so it stopped the live account VM at 13:31:04 (STOP file "Explicit owned VM
  stop" in VM run `773869e2`). The workflow then ended `error` ("TimeoutError: VM manager did not answer") after one
  model call whose usage is unknown, and the driver stopped as registered ("unknown usage in w04", 13:31:40).
  Review decision, recorded in `screen/reviewed.json` and read by `tools/tier.py` (`Stage.reviewed`): that one
  attempt counts as infrastructure (excluded and re-run; it still counts toward the three-attempt limit), and
  w04's unknown usage is acknowledged with its conservative charge (1,002,631 tokens of the Google screen budget)
  kept in the totals. `tools/analyze.py` reports the review under `operator_review`. Tests:
  `test_operator_review_reclassifies_one_attempt_and_acknowledges_its_unknown_usage` and
  `test_installed_screen_review_names_an_existing_attempt`. No other result is affected; no model output was read
  to make the decision. Rule going forward: no driver copy, rehearsal or test suite runs on this PC while a
  window is live (the full pytest rerun waits until collection ends; the earlier run is the readiness record).
- Dec 8, 13:36 UTC: relaunched hidden (cmd pid 70728, parent WmiPrvSE.exe); gauge 5-hour 0.07, weekly 0.28.
  Window w05 started with all 45 rows pending (caps 13.8M/13.8M/22.3M, deadline 17:26 UTC).
- **Google quota exhausted (Dec 8, 15:48 UTC).** Hydrogen's first call in `allocation-cal2` was refused with zero
  usage: `RESOURCE_EXHAUSTED (code 429)` "Individual quota reached ... Resets in 104h12m57s", i.e. about Dec 13
  00:01 UTC, after the collection cutoff (w05 `cli/hydrogen-low-6b04110d/native.json`). The harness recognizes only
  Claude usage-limit messages, so it ended the workflow as a generic `ProviderError` ("VM client exited 3").
  Actions, all under the registered usage-limit rule (refusal pauses the provider; the workflow is excluded and
  re-run): Google paused in w05's own `provider-pauses.json` at 15:51:31 UTC (the harness skips paused providers'
  rows, so no further Hydrogen workflow started); the attempt is listed in `screen/reviewed.json` as
  infrastructure; `screen/provider-blocks.json` (new, read by `tools/tier.py` `Stage.operator_blocks` and
  `tools/collect.py`) blocks Google until the stated reset for any later driver launch. The running driver also
  cannot record false Hydrogen failures: after w05 it blocks Google for an hour, and any later window that selects
  Hydrogen rows first runs the per-model memory canary, whose refusal ends that window before any row starts.
  Checked at the same time: the w05 `access-cal1` Hydrogen failure (14:36) was a transport error ("request
  failed ... EOF") with known usage (3,581 tokens), which the registration counts as a valid failure; it stands.
  Consequence: Hydrogen has 5 valid screen results (the five cal1 rows plus expenses-cal2); its other 9 screen
  rows cannot run before the cutoff. Under the band rule a family needs 5 of 6 fast solos valid, so only families
  whose result is already decided by `s >= 3` are unaffected; the rest would be excluded as incomplete. The
  Haiku and Opus screen rows continue.
- Dec 8, 16:35 UTC: w05 ended (26 workflows completed, 2 Hydrogen rows skipped by the pause); the driver blocked
  Google for an hour and started w06 with the 13 remaining Haiku and Opus rows (deadline 20:25 UTC). By then
  expenses, allocation and claims each had s >= 3 fast passes, so they are too easy whatever the missing Hydrogen
  rows would show; access (s = 2) and rota (s = 1) were still open.
- End-of-screen handling, set up at 16:39 UTC so it does not depend on the chat: `tools/pipeline.py` now treats
  "nothing runnable" as the end of screen collection when every pending row needs a provider the operator blocked
  until after the cutoff (`lost_to_cutoff`, event `screen_rows_lost_to_cutoff`): those cells are lost to the
  cutoff exactly as if collection had waited for it, and `bands.json` is then written by `tools/bands.py --final`
  as registered (a family with fewer than 5 of 6 fast solos valid is excluded as incomplete). The running pipeline
  loaded its code before this; `tools/handoff.py` (started hidden through WMI by `tools/launch_handoff.ps1`, cmd
  pid 18932, parent WmiPrvSE.exe; log `handoff-log.jsonl`) waits for it to exit and relaunches it once, only if it
  stopped on a window `ProviderError` (the expected Hydrogen canary refusal) or "nothing runnable", with no suite
  run alive and both VM slots stopped. It never kills a process or writes a STOP file. Tests:
  `test_pending_rows_blocked_past_the_cutoff_count_as_lost`, `test_operator_provider_block_is_read_with_its_reset_time`,
  `test_driver_applies_operator_blocks_before_selecting_rows`.
- Dec 8, 18:27-18:31 UTC: w06 ended (13 of 13 Haiku and Opus workflows passed). The old driver started w07 with
  the 9 Hydrogen rows. Google's quota then let some calls through: the Hydrogen canary (2 calls) and the first
  call of `allocation-cal2` (10,228 tokens) succeeded, and the next call was refused at 18:28:57 UTC
  (RESOURCE_EXHAUSTED, "Resets in 101h32m32s"). Google was paused in w07 at 18:29:30 UTC; the one other Hydrogen
  workflow already started (`access-cal2`) was stopped by the harness at its next call before delivery
  (`infrastructure_interrupted`), and the other 7 rows were skipped. The refused `allocation-cal2` attempt is in
  `screen/reviewed.json` (usage-limit refusal, excluded). With every family already at s >= 3, more Hydrogen
  rows could not change any band and would only draw on an account at its quota, so the operator stopped the old
  driver while it slept in `waiting_for_reset` (no suite run alive, both VM slots stopped; `operator_stop` event
  in `pipeline-log.jsonl`), stopped the handoff, and relaunched the pipeline (cmd pid 52948) at 18:30:59 UTC.
  The new driver found nothing runnable (Google blocked until Dec 13), the pipeline counted the 9 Hydrogen rows
  as lost to the cutoff and wrote `bands.json` at 18:31:01 UTC: **both bands empty; stage 2 does not run.**

## Result

The UI-4 screen ended with 36 of 45 workflows valid and 34 passes; 9 Hydrogen rows were lost to the Google quota
(reset after the cutoff). `screen/analysis.md`, `screen/trials.csv`, `bands.json`.

| condition | valid | passes | median calls | median tokens | median active s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hydrogen low solo | 6 of 15 | 4 | 30 | 593,570 | 357 |
| Haiku low solo | 15 of 15 | 15 | 37 | 774,788 | 610 |
| Opus low solo | 15 of 15 | 15 | 32 | 511,779 | 338 |

| family | s (fast passes) | fast valid | o (Opus) | band rule outcome (`bands.json`) |
| --- | ---: | ---: | ---: | --- |
| expenses | 5 | 5 of 6 | 3 of 3 | excluded, too easy |
| allocation | 4 | 4 of 6 | 3 of 3 | excluded, incomplete (s >= 3 already) |
| access | 3 | 4 of 6 | 3 of 3 | excluded, incomplete (s >= 3 already) |
| rota | 3 | 4 of 6 | 3 of 3 | excluded, incomplete (s >= 3 already) |
| claims | 4 | 4 of 6 | 3 of 3 | excluded, incomplete (s >= 3 already) |

- The registered rule checks completeness first, so four families are labelled "incomplete". Each of them already
  has s >= 3 fast passes, which excludes a family as too easy, and s can only grow with more passes, so no
  outcome of the 9 missing Hydrogen workflows could have put any family in a band. The band result (both empty)
  does not depend on the missing cells.
- Haiku passed all 15 UI-4 screen workflows and Opus all 15. Hydrogen's two failures were a transport error
  (access-cal1, "request failed ... EOF") and one wrong field (rota-cal1, 13 of 14 checks). UI-4 roughly doubled
  the work per workflow compared with UI-3 (Claude: 22.1M tokens for 30 workflows, against 8.9M for 30 in UI-3)
  without making the fast models fail.
- As the pre-registration states for this case, stage 2 does not run and **the browser frontier is reported as
  not reached by two designs** (UI-3: 44 of 45 passes; UI-4: 34 of 36 valid passes).
- Usage over the stage (conservative charge): Claude 1,079 requests, 22,073,096 tokens (all known); Google 178
  requests, 3,488,111 known tokens plus the one w04 call charged at its reservation (4,471,151 in all).
  Infrastructure exclusions: 6 attempts (w04 operator VM stop; two guest boot races; two Google quota refusals;
  one workflow stopped by the Google pause), each re-run or lost to the cutoff as above.
- After collection (Dec 8, 18:31-18:46 UTC, nothing live): full pytest 869 passed, 146 deselected, 0 failed in
  14.6 min (`readiness/pytest-full-after-collection.txt`). This includes the watchdog test fixed before launch
  and the six tool tests added during collection.
