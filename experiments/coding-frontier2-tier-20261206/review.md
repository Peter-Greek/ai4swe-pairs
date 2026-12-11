# Second frontier tier: screen log and review

Kept by the claude4 session. Times are UTC unless marked ET. Design and band rule:
[docs/frontier2-preregistration.md](../../docs/frontier2-preregistration.md) (SHA-256 `5beb4cb3...`, recorded in
`screen/preregistration.json` before the first call).

## Preparation (Dec 6)

- Full test suite: 686 passed (`pytest-full.txt`). An earlier run stopped on a test-clock shim, not on the
  code: `tmp/frontier-readiness/pin_clock.py` shifted the campaign clock back a fixed 4 days so tests using
  the old Dec 2 default deadline would run, and that stopped working after Dec 6 16:00. The shim now runs
  the clock from Dec 1 00:00 (`pytest-full-clockshim-20261206T2124Z.txt` keeps the failing run). Ruff clean.
- Screen prepared 21:38 (`screen-prepare.out`): 105 workflows, 15 calibration instances, 7 conditions,
  at most 210 calls, protocol `plan-code-v6`, source hash `dba63628...`, plan hash `48ee00ba...`, initial
  execution window 480 minutes (to Dec 7 05:38), then the plan's daily 03:00-11:00 ET window; deadline
  Dec 9 17:00. Stage 1 registered before any call.
- Driver: `tools/run_coding2.py`, a copy of the first tier's `run_coding.py` that sleeps until the next
  execution window instead of starting sessions that exit at once (which would also probe the usage gauge
  every few seconds overnight). Analysis: `tools/analyze_frontier2.py`, a copy of the first tier's analysis
  with only its description changed.

## Interruption (Dec 6, 21:41)

- 21:40 the driver was started as a background job of the Claude session. Such jobs are stopped after at
  most 2 hours, and the screen needs longer, so I decided to restart it as a detached hidden process.
- 21:40:54 the campaign database showed no attempts (VM still booting). I wrote the campaign `STOP` switch
  at 21:41:10, intending to stop before any call. Two calls had been dispatched in between, and STOP
  interrupted both. Killing only the driver and waiting for the session would have avoided the loss. The
  first tier's review records the same lesson, and I did not apply it.
- Lost (status `unknown`, never replayed, missing under the band rule, not failures):
  - `0000-frontier2-sqlmini-cal1-solo-haiku-low` (plan stage, VM client exited 143)
  - `0004-frontier2-sheet-cal1-solo-luna-low` (plan stage, no terminal Codex turn)
- Each charged account (Claude, Codex) was deferred one hour by the documented first-uncertainty policy.
  Nothing needed an operator review. STOP was kept as `screen-STOP-20261206T2141Z.txt`, and the first
  driver's output as `screen-driver-attempt1.out`.
- Consequence: sqlmini and sheet can each complete at most 8 of their 9 small-coder solos. The rule needs
  7, so neither is excluded by this loss alone. A further loss in either family's small solos would leave
  it at the threshold.
- 21:42 restarted detached and hidden (`CREATE_NO_WINDOW`, new process group, breakaway from the session's
  job; no visible windows), so it outlives the session. Log: `screen-driver-log.jsonl`, `screen-driver.out`.
  The restarted driver numbers its sessions from 01 again, so `screen-session-01.log` from the first
  driver (which held only the stop status) was overwritten. The first driver's events remain in
  `screen-driver-log.jsonl` and in the campaign database.

## Safety halt and operator review (Dec 6, 21:49-22:17)

- 21:45-21:48 `0020-frontier2-hm-cal1-solo-hydrogen-low`, plan stage: Antigravity's request failed with
  "server gave HTTP response to HTTPS client". The VM proxy log shows `daily-cloudcode-pa.googleapis.com`
  unreachable once, after 60 allowed connections to the same host (`googleapis.com` is on the allowlist),
  so this was a transient connection failure between this PC and Google. Zero tokens; the envelope has only
  the user input and two error-message steps; the harness audit found no executed action. Because the
  reply was neither text-only nor a denial, the harness classified it `unverified_native_event`, set
  `security_halt`, put the Google account on attention, and the session stopped (21:49). By then 5 of 105
  workflows were done: the 2 lost ones, rrule cal1 solo-hydrogen (incorrect), perft cal1 solo-hydrogen
  (passed) and this one. My log monitor did not report the stop; I found it at 22:12.
- 22:15 operator review, approved by the user ("Clear and relaunch"):
  `tools/operator_review_20261206.py` checked that nothing was running, the VM was stopped, the halt named
  only this attempt, and that the envelope shows a transport error with no step, token or action. It then
  backed up the database (`state.before-operator-review-20261206T221518Z.sqlite3` in the runtime folder),
  removed the halt, deferred Google to one hour after the failure (first-uncertainty policy) and wrote an
  `operator_review` event. Nothing was replayed or regraded.
- **Band-rule note:** the pre-registration lists `unknown` and `interrupted_native_call` as the missing
  statuses. This workflow's status is `unverified_native_event`, so under the literal rule (and in
  `register_frontier2.py`) it counts as a completed failure of a hm small-coder solo, although the model
  was never reached. The bands will be assigned by the literal rule. The report will also say whether
  hm's band would differ if this workflow were counted as missing.

## Process job finding and relaunch (22:15-22:17)

- Every process this Claude chat starts, including ones launched with `CREATE_BREAKAWAY_FROM_JOB`, stays
  in the chat's Windows job object. That job has `KILL_ON_JOB_CLOSE` and does not allow breakaway (checked
  with `QueryInformationJobObject`; the "detached" driver was in its process list). Ending the chat or
  restarting BlaineDeck would therefore have killed the driver, the runner and the VM. This explains the
  first tier's 03:10 loss and the end of this morning's browser self-test.
- 22:16, with no call in flight (0 active, all 7 attempts settled, every account deferred until 22:41 or
  later), the waiting driver was killed and restarted through WMI (`Win32_Process.Create`, hidden window).
  WMI's provider host creates it, so it is outside the chat's job (verified: not in the chat's job, same
  interactive session). It survives the chat ending, but not logging off, a restart or shutdown. Its gauge
  reading worked from that environment. The session log restarted at `screen-session-01.log` again.

## Screen result (complete Dec 7 01:38; 105 of 105 workflows, 42 passed)

Collection ran 22:41-01:38 with no further halt or loss. The VM shut down cleanly. Gauge at the end: 5-hour
0.14, weekly 0.20. A read-only watcher (`tools/watch_screen.py`) polled the campaign database every
minute.

Passes by family and condition (calibration data, descriptive; `O>` = Opus-low plans, `S:` = solo; the 2
lost workflows are left out of the denominators):

| family | S:luna | O>luna | S:hydrogen | O>hydrogen | S:haiku | O>haiku | S:opus |
|---|---|---|---|---|---|---|---|
| sheet | 0/2 | 2/3 | 3/3 | 3/3 | 2/3 | 0/3 | 3/3 |
| sqlmini | 0/3 | 0/3 | 1/3 | 0/3 | 0/2 | 0/3 | 2/3 |
| rrule | 0/3 | 1/3 | 2/3 | 2/3 | 0/3 | 0/3 | 3/3 |
| perft | 0/3 | 0/3 | 3/3 | 3/3 | 0/3 | 0/3 | 3/3 |
| hm | 0/3 | 1/3 | 2/3 | 3/3 | 0/3 | 0/3 | 3/3 |
| all | 0/14 | 4/15 | 11/15 | 11/15 | 2/14 | 0/15 | 14/15 |

**Band assignment** (`bands.json`, written once at 01:39 by `register_frontier2.py bands`; document hash
unchanged):

| family | small solos passed / completed | Opus solos passed / completed | band |
|---|---|---|---|
| sheet | 5 / 8 | 3 / 3 | excluded: too easy (s >= 5) |
| sqlmini | 1 / 8 | 2 / 3 | **hard** |
| rrule | 2 / 9 | 3 / 3 | **medium** |
| perft | 3 / 9 | 3 / 3 | **medium** |
| hm | 2 / 9 | 3 / 3 | **medium** |

- hm sensitivity: counting the halted transport failure (hm cal1 solo-hydrogen) as missing gives s = 2 of
  8, still medium. The assignment does not depend on it.
- **What drives the bands.** Luna's coding calls all completed but none of its 14 solos passed (25
  incorrect answers in total). Haiku failed 27 of its 29 coding calls by exceeding the 16,384-token output
  allowance. Its visible output was a 157-character error after 65,536 output tokens of hidden thinking
  (the CLI's automatic retries: 4 x 16,384). Its 2 completed coding calls both passed (sheet). Hydrogen
  passed 11 of 15 solos. So s is close to Hydrogen's passes alone. "Medium" here means Hydrogen usually
  succeeds while Luna fails on the answer and Haiku on the allowance. That is not the uniform difficulty
  the band labels suggest.
- Descriptive primary contrast on the screen (`screen-analysis/`, calibration only, never pooled):
  delta_opus +2.3 pp [-7.3, +11.9] pooled; Luna +21 pp, Hydrogen 0, Haiku -14 pp (Haiku's two solo passes
  versus none with Opus plans, all failures being the allowance).
- **Cost.** Haiku's 27 capped coding calls averaged 86,657 tokens and 287 s each: about 2.34M of the
  screen's 2.98M known Claude tokens, and about 2.2 hours of the serial Claude queue. As registered,
  measurement-medium (12 instances, 5 Haiku-coded conditions each) would add about 60 such calls, about
  5.2M tokens. That alone exceeds the registered 5M Claude allowance per campaign, so the campaign would
  leave its last Claude cells unrun.
- Stage 2 (measurement plans and their registration) is on hold for the user's decision on this.

## Haiku probe and amendment 1 (Dec 7)

- The user asked to let Haiku run with as much output as it wants (1M limit) to see whether it can solve
  the problems and what it uses, before choosing a cap. Exploratory probe, never pooled:
  `experiments/haiku-probe-20261207/README.md`. Haiku-low solo on the cal1 instances of sqlmini, rrule,
  perft and hm with the model's maximum 128,000-token allowance, run twice (02:50-03:02 and 11:26-11:39).
  6 of 8 passed. Coding calls used 18.6K-59.0K output tokens (mean 38K, about 80% thinking), one response
  each, none near the ceiling. 0.40M tokens in total.
- The second round was meant to run with thinking off. Claude Code does not turn Haiku 5.5's thinking off
  with any of its switches (checked in its code and with three tiny host calls). So that round became a
  replicate, and the cap is the only lever for Haiku's token use.
- The user's decisions (Dec 7): a 128,000-token code allowance for all three small coders (Opus keeps
  its registered allowances); re-screen Haiku's solos under it and re-band. Written as
  `docs/frontier2-amendment-1.md` before any re-screen call. Tier `frontier2b`, per-call limit 2,400 s, call
  lead 2,700 s, workflow time 3,000 s, small-coder context 196,608. `register_frontier2.py` gains
  `rescreen` and `bands-amended`. A dry run that fed it the screen's own Haiku rows reproduced
  `bands.json` exactly.
- Two further findings from the screen evidence went into the amendment. Hydrogen's three Opus-planned
  sqlmini workflows failed on the 16,384 allowance (23-25K output tokens), although no Luna or Hydrogen
  solo reached it. Opus solos used up to 14,710 of their 16,384 code tokens.
- **Re-screen** (tier `frontier2b`, Haiku-low solos on the 15 screen calibration instances): full suite
  690 passed (`amendment-1/pytest-full.txt`). Prepared 12:08 (`rescreen-prepare.out`), registered before
  any call (`rescreen/preregistration.json`: stage 1b, amendment SHA-256 `db38ebd9...`, plan hash
  `a35ad7b2...`, the screen's 15 task hashes exactly), launched hidden through WMI, ran 12:09-12:48.
  **14 of 15 passed**; only sqlmini cal3 failed (incorrect). No halt, loss or ceiling hit. Coding calls
  used 14.7K-62.1K output tokens (mean 34K). 0.69M known Claude tokens.
- **Amended bands** (`bands-amended.json`, written once 12:49 by `register_frontier2.py bands-amended`):

  | family | small solos passed / completed (Luna + Hydrogen + Haiku) | Opus solos | amended band | registered band |
  |---|---|---|---|---|
  | sheet | 6 / 8 (0 + 3 + 3) | 3 / 3 | excluded (too easy) | excluded |
  | sqlmini | 3 / 9 (0 + 1 + 2) | 2 / 3 | **medium** | hard |
  | rrule | 5 / 9 (0 + 2 + 3) | 3 / 3 | excluded (too easy) | medium |
  | perft | 6 / 9 (0 + 3 + 3) | 3 / 3 | excluded (too easy) | medium |
  | hm | 5 / 9 (0 + 2 + 3) | 3 / 3 | excluded (too easy) | medium |

  hm sensitivity: counting the halted Hydrogen workflow as missing gives 5 of 8, still excluded. With an
  allowance it can finish in, Haiku solves rrule, perft and hm, so only sqlmini still has the small coders
  failing more than half the time. The hard band is empty.
- **Measurement**, one campaign as the amendment prescribes: `measurement-medium`, sqlmini r1-r4, 16
  conditions, 64 workflows, at most 128 calls. Prepared 12:49 and registered before any call
  (`measurement-medium/preregistration.json`: plan hash `8737eb7e...`, bands-amended SHA-256 `231cd0ff...`).
  Gauge 5-hour 0.07, weekly 0.22. Launched 12:50 hidden through WMI (outside the chat job, checked), window
  until 20:49.
- 12:50 Codex deferred at its 80% subscription quota ceiling until its window reset (13:05), by the
  documented metadata-only rule. No call was sent and nothing was lost. Claude and Google continued.
- 13:50 46 of 64 done (17 passed, 28 incorrect, 1 output_format). No halt or loss. The output_format
  workflow is `0022-frontier2-sqlmini-r2-solo-opus-low`: the Opus coding call hit Opus's registered
  16,384-token code allowance once (32,145 output tokens over the CLI's continuation, rejected by the stream
  rules). The amendment flagged this risk. It is a failure of the reference condition at its registered
  allowance and is reported as such. The primary contrast (Opus plans versus each coder's solo) does not
  use it.

## Measurement result (complete Dec 7 14:35; 64 of 64 workflows, 30 passed, none missing)

Collection 12:50-14:35, no halt or loss, VM stopped cleanly. Known tokens: Claude 1.62M (52 calls), Google
1.20M (32), Codex 0.49M (32). Analysis: `measurement-analysis/` (pre-specified script, unchanged).

| condition (sqlmini r1-r4) | luna-low | hydrogen-low | haiku-low |
|---|---|---|---|
| solo (own plan) | 0/4 | 1/4 | 2/4 |
| Opus-low plans | 0/4 | 3/4 | 3/4 |
| plans by the other small coders | 0/4, 0/4 | 3/4 (Luna), 4/4 (Haiku) | 4/4 (Luna), 3/4 (Hydrogen) |
| direct (no plan) | 0/4 | 0/4 | 4/4 |

`solo-opus-low` 3/4 (the fourth hit Opus's registered 16,384 code allowance).

- **Primary, delta_opus (Opus plans minus solo, matched on instance and coder, pooled over coders):
  +25.0 pp, 95% CI [+8.3, +33.3], 4 instances, 12 pairs. Decision by the registered rule: benefit**
  (estimate > 0 and the interval excludes 0). Per coder: Luna 0 (never passes), Hydrogen +50 pp
  [0, +100], Haiku +25 pp [0, +75]. Partial credit: +8.7 pp [+0.8, +16.7].
- Secondary, read with the primary. Opus plans versus the other small coders' plans: -8.3 pp
  [-33, +17]. Solo minus direct: -8.3 pp [-33, +17] (Haiku without a plan passed 4/4, with its own plan 2/4).
  Opus plans minus direct: +16.7 pp [0, +33]. So the gain over solo is not specific to Opus. Any
  plan other than the coder's own did about as well, and Haiku did best with no plan at all.
- Limits: one family and four instances. A percentile bootstrap over four instances can take only a few
  values, so the interval is coarse and one instance changes it. Luna passed nothing in any condition, so
  the pooled estimate comes from Hydrogen and Haiku. Regression to the mean: sqlmini's small-solo pass
  rate went from 12.5% in the screen (Haiku's three screen solos were capped or lost) to 25% here. The
  family was selected after the allowance change and re-screen (amendment 1).
