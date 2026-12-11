# Frontier coding tier (Dec 5-, 2026)

The user asked (meeting of December 5) for much harder coding problems on which a fast model at the same
effort as Opus passes no more than half the time while Opus itself still passes some of the time, in a
medium and a hard band, so that the effect of Opus planning can be measured. Design and decision rules:
[pre-registration](../../docs/frontier-tier-preregistration.md). This file keeps verified facts separate
from plans and interpretation. Built, run and analysed only by the claude4 session (account rule of
December 5).

## Prepared before any call (verified)

- Six new families in `src/ai4swe/frontier_cases.py` (task version `compact-frontier-1`): regexcount,
  kcover, transit, polynorm, sheet, cron. A seventh draft (an undo/rank multiset) was dropped before any
  call: it looked too easy, and its 20,000-result scale case would exceed the guest's 64 KB output limit.
- Oracle checks against independent methods (`tmp/frontier-check/`, not part of the suite):
  kcover against subset brute force (300 random sets of up to 11 intervals and the edge cases); transit
  against exhaustive journey search (800 random networks and all 14 edge cases); regexcount against a
  parse-tree matcher over every string of length 0-6 (430 patterns) and against vector iteration for
  n = 401 and 437 (matrix-power path); polynorm against numeric evaluation at random points (1,531
  expressions) plus re-normalisation; cron against minute-by-minute search (250 random schedules). No
  disagreement.
- Independent references in `tests/fixtures/frontier/` agree with the oracles on every case of r1..r6 and
  cal1..cal6 plus extra random inputs (about 7,000 cases, 0 mismatches). One reference bug (regexcount
  state minimisation when every state accepts) was found by this comparison and fixed in the reference.
- In the real WASI grader the references pass every group of r1..r6 and cal1..cal3 (200 group runs); the
  largest group uses 1.87 of the 10 billion instructions (about 1.1 billion is interpreter start-up).
- `tests/test_frontier_cases.py`: 33 tests (stub fails, reference passes every group of r1, r2 and cal1 in
  WASI with fuel under 4 billion, determinism, differing repeats, output under 48 KB per group, code prompt
  with a full 4,000-character plan fits the context reservation, edge semantics, campaign preparation for
  the screen and a measurement band). 33 passed.
- Full suite **624 passed**, 56 integration tests deselected (pinned clock), ruff clean
  ([readiness/](readiness/)). The check scripts are kept in [tools/checks/](tools/checks/).
- Screen plan [screen/plan.json](screen/plan.json): 126 workflows (18 calibration instances x 7 conditions),
  at most 252 calls, plan hash `9f3e1889…`, source hash `08b9f36d…`, deadline Dec 9 16:00 UTC.
- Stage-1 [screen/preregistration.json](screen/preregistration.json): document SHA-256 `3ca36ea9…`,
  registered about 02:52 UTC on Dec 6 with zero calls.

## Collection

### Screen (calibration only)

Started 02:53 UTC Dec 6 under [run_coding.py](tools/run_coding.py) (gauge before: 5-hour 0.18, weekly
0.16).

Observed during collection (verified from the saved CLI evidence, no change to the run):

- Two Haiku coding calls with Opus plans (sheet cal1, regexcount cal1) ended as `output_format`. Each
  stream ends with the CLI message that the response exceeded the 8,192 output token maximum, after about
  150 s of thinking. This is the pre-registered 8,192-token stage allowance (thinking counts toward it). They
  remain failures. [tools/analyze_frontier.py](tools/analyze_frontier.py) labels them `output_token_cap` in
  the failure breakdown only. The Codex and Antigravity CLIs meter their limits differently, so this
  allowance may not bind the same way for every provider. Recorded as a limitation.
- The analysis script ([tools/analyze_frontier.py](tools/analyze_frontier.py), stdlib only) was written
  before any measurement call and checked on partial screen data (calibration; never pooled).

Interruptions (Dec 6, verified from the campaign database and process checks):

- **03:10 UTC.** The driver, the compact runner, the VM manager and the VM ended together when the
  controlling Claude session exited (no host reboot: last boot Dec 5 16:44 local). Collection stopped at 33
  of 126. Two calls in flight became `unknown` on recovery and are never replayed: sheet cal1 solo-haiku and
  sheet cal2 solo-hydrogen. The VM state file still said `running`; with both PIDs verified gone, it was
  marked stopped by hand (original kept as `active.before-manual-stop.json` in the run folder).
  `qemu-img check` on the persistent workstation disk: 6 leaked clusters, no corruption.
- **04:58-05:03 UTC.** Restarted as a detached process so it would outlive the session. The detached
  launch gave console children visible windows that took focus from the user's applications, so I wrote
  the campaign `STOP` switch (kept as `screen-STOP-20261206T0503Z.txt`). STOP interrupts calls in flight: a
  third call became `unknown` (sheet cal2 solo-luna). Killing only the driver process would have avoided
  that loss. Restarted at 05:05 UTC with a hidden console (`CREATE_NO_WINDOW`), no visible windows.
- **Consequence under the pre-registered rule:** sheet has 3 of its 9 small-coder solos missing, so at most
  6 can complete. It will be excluded as "too few completed screen workflows" whatever the remaining
  results. No call is replayed. Any supplementary sheet screen would be a deviation from the
  pre-registration and needs the user's decision. It would be reported as such.
- **Operator review, 05:05 UTC.** After the interruptions, all three accounts were on `attention` hold,
  because unit cleanup could not be verified while the VM was down. Each account had exactly one uncertain
  call, and its guest units ended with the VM. The documented policy (docs/compact-study-plan.md:
  first uncertainty after verified cleanup is a one-hour deferral, a second needs attention) was therefore
  applied: `attention` became `deferred`, keeping the original one-hour retry time (05:58-06:03 UTC). The
  database was backed up first and an `operator_review` event was written
  ([tools/attention_review_20261206.py](tools/attention_review_20261206.py)). Nothing is replayed.
  The driver restarted hidden at 05:05 UTC and waits for the accounts.

### Screen result (complete 07:02 UTC Dec 6; 126 of 126 workflows, 95 passed)

Successes by family and condition (calibration data, descriptive; `O>` = Opus-low plans, `S:` = solo; 3 lost
workflows are excluded from the denominators):

| family | S:luna | O>luna | S:hydrogen | O>hydrogen | S:haiku | O>haiku | S:opus |
|---|---|---|---|---|---|---|---|
| cron | 1/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| kcover | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| polynorm | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| regexcount | 2/3 | 1/3 | 3/3 | 2/3 | 0/3 | 0/3 | 3/3 |
| sheet | 0/2 | 1/3 | 1/2 | 3/3 | 0/2 | 0/3 | 1/3 |
| transit | 1/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| all | 10/17 | 12/18 | 16/17 | 17/18 | 12/17 | 12/18 | 16/18 |

**Band assignment.** `register_frontier.py bands` wrote [bands.json](bands.json) at 07:02 with sheet as
**hard**. That was wrong: the script counted a workflow as missing only when its status was `unknown`,
but the harness records interrupted calls as `interrupted_native_call`, so the 3 lost sheet solos were
counted as completed failures. The pre-registered rule counts workflows lost to infrastructure as missing.
The script was fixed (and the same test in `analyze_frontier.py`). The corrected assignment
[bands-corrected.json](bands-corrected.json) (same rule, same data, records the SHA-256 of the file it
supersedes) gives:

- regexcount 5/9 small passes, kcover 9/9, transit 7/9, polynorm 9/9, cron 7/9: **excluded as too easy**
  (Opus solo 3/3 on each).
- sheet 1/6 small passes (3 of 9 lost), Opus 1/3: **excluded as too few completed** (fewer than 7 of 9).
- **Both bands are empty.** Per the pre-registration the tier stops here; no measurement campaign was
  prepared and nothing is relabelled. Redesign is decided with the user. `bands.json` is kept unedited as
  evidence of the error; registration code now reads `bands-corrected.json` when it exists.

Observations (calibration, descriptive, not a test of the hypothesis):

- Hydrogen at low effort (16/17 solo) matched Opus at low effort (16/18). With three small coders pooled,
  a family can only reach the bands if Hydrogen also fails often.
- **Every Haiku failure (5 solo, 6 with Opus plans) was the 8,192-token output allowance**, with thinking
  counted toward it, not a wrong answer. Luna's failures were wrong answers (7 solo). Haiku's difficulty
  here therefore reflects the token allowance more than the problems.
- Opus plans changed little: matched difference +0.02 (95% interval -0.10 to +0.13, 51 pairs). Opus solo
  minus Opus-planned pair +0.13 (-0.04 to +0.30). Median plan lengths: Opus 2,691 characters (4% at the
  4,000 cap), Luna 1,298, Hydrogen 2,855, Haiku 3,061.
- Full output: [screen-analysis/analysis.json](screen-analysis/analysis.json).
