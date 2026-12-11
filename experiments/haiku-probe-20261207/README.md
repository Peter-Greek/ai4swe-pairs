# Haiku output-budget probe (exploratory, Dec 7, 2026)

Written by the claude4 session before any probe call. Exploratory: these data choose the Haiku coding
allowance for the frontier2 measurement campaigns. They are never pooled with the screen or measurement
data and are not part of the pre-registered analysis.

## Why

In the frontier2 screen, Haiku (low effort) failed 27 of its 29 coding calls by exceeding the 16,384-token
output allowance. Each failed call spent 65,536 output tokens of hidden thinking (Claude Code's automatic
retries, 4 x 16,384) and no code, about 87K tokens and 287 s per call. Asked whether to run measurement with
the registered allowance, the user replied (Dec 7): let Haiku use as many tokens as it wants, with a 1M
limit, see whether it solves the problem and what it uses, then set the cap and see whether it can be made
to use less. Raising the cap step by step from 16K would only waste tokens.

## Design

- **Round A, `full/` (tier `haiku-probe`):** Haiku-low solo (Haiku plans, then Haiku codes) on the screen's
  calibration instances `frontier2-{sqlmini,rrule,perft,hm}-cal1`, the four families in the measurement
  bands. Same protocol as the screen (`plan-code-v6`: plan of at most 4,000 characters with 8,192 tokens,
  WASI grading, no repair, no replay). Only the coding allowance changes: **128,000 tokens**, Haiku 5.5's
  per-response maximum, so a call cannot reach 1M by itself. Claude Code retries a response that hits the
  ceiling up to 3 times, so one coding call can use at most about 4 x 128K = 512K tokens, within the user's
  1M limit. Per call at most 45 minutes, per workflow at most 1.1M tokens and 55 minutes.
- **What counts as finishing.** The registered stream rules accept a Claude reply only if the model calls
  the formatter within its response. Claude Code's "Output token limit hit" continuation is a user message
  that those rules reject, so a call that hits the 128K ceiling even once fails as `output_format`, as in
  the screen. A probe success therefore means Haiku finished within one 128K response. The CLI still
  makes its continuations before giving up (they do not count toward `--max-turns`), and that is the
  512K worst case. No rule was relaxed for the probe, so its result transfers to the measurement rules.
- **Round B, `nothink/` (tier `haiku-probe-nothink`):** the same four workflows with Claude Code's thinking
  turned off (`MAX_THINKING_TOKENS=0`, `CLAUDE_CODE_DISABLE_THINKING=1` and `alwaysThinkingEnabled: false`;
  Haiku 5.5 accepts disabled thinking at effort high or below). This tests whether Haiku can be made to use
  less. Whether thinking was actually off is checked from the evidence (thinking blocks and the CLI's
  `thinking_tokens` estimates).
- Calibration instances only, already seen in the screen, so the measurement instances r1-r4 stay unseen.
- Recorded per workflow: plan and code output tokens, seconds, whether the coding call ended within the
  allowance, pass/fail and partial credit (fraction of private cases passed).
- Budget: Claude cap 5M tokens and 40 requests per round; the account gauge rules apply (weekly >= 0.40 no
  new Claude calls, >= 0.45 stop all work, 5-hour >= 0.85 pause). Worst case is about 2M tokens per round.

## Harness changes (source hash changes; the screen campaign is complete and unaffected)

- `compact_campaign.py`: tiers `haiku-probe` and `haiku-probe-nothink` (Haiku solo only, calibration only,
  band `probe`, context reservation 262,144 tokens so a 128K output fits, `data_role` `exploratory-probe`).
- Hard bounds raised so a 128K, 45-minute call can run. Callers still pass their own smaller bounds, so the
  frontier2 tier's 16,384 tokens and 420 s are unchanged: guest client output bound 16,384 -> 128,000 tokens
  and call time 480 -> 2,700 s; host call limit 480 -> 2,700 s; SSH bridge 600 -> 3,000 s and 2 MB -> 8 MB of
  output (each capped Haiku call wrote about 4 bytes of thinking signature per token); guest stdout bound
  1 MB -> 6 MB.
- Thinking-off flag: runner packet -> worker permit -> VM client -> guest client, which sets the three
  switches above for Claude only and only when the flag is present (`tests/test_vm_clients.py`).
- Full call time: the runner starts a call only when at least `call_lead_seconds` remain before the
  execution window, the session and the account VM end (280 s for every registered tier, unchanged). The
  probe sets 3,000 s (45 minutes plus 5 minutes of headroom, because a fresh VM's deadline counts from
  before its boot), so no probe call is cut short by a window, session or VM ending. Without this, a call
  started late in a session would be truncated and would understate what Haiku uses.

## Reading the CLI evidence

`analyze_probe.py` reads each call's saved Claude Code stream. In the screen, a capped coding call had 5
responses, 3 "Output token limit hit" continuations and a terminal output of 65,536 tokens. Each
continuation re-sent only the prompt (about 4.4K cache-creation tokens), not the earlier thinking, so the
model restarted its reasoning each time rather than continuing it. The CLI's `thinking_tokens` estimate
peaked at about 16,250 per response.

## How the result is used

The measurement campaigns are not prepared or registered until the user has seen this probe's result. Any
change to the registered Haiku allowance (or to thinking) will be written as an amendment to
`docs/frontier2-preregistration.md` before stage 2. That file itself stays unchanged.

## Run log (UTC)

- Dec 7 02:28 full suite: 686 passed, 1 failed. The failing test pinned the old 2 MB remote output bound;
  updated to 8 MB (`pytest-full-pinned-bound-20261207T0228Z.txt`). An earlier run was stopped because the
  source changed under it (`pytest-full-stopped-20261207T0215Z.txt`).
- 02:35 added `CLAUDE_CODE_DISABLE_THINKING=1` to the thinking-off switches and a guest test for them.
- 02:48 final full suite: 688 passed, 1 failed (`pytest-full.txt`). The failure was
  `test_supervisor.py::test_native_watchdog_stops_hung_call_and_preserves_partial_evidence`, a 1.5 s watchdog
  timing test outside the compact and VM path that passed in both earlier full runs. Run alone 3 times: 2 of
  2 passed each time, so it is load flakiness. Ruff clean.
- 02:49 round A prepared (`full-prepare.out`) by calling
  `compact_campaign.prepare('experiments/haiku-probe-20261207/full', 1, True, 480, '2026-12-09T17:00:00+00:00',
  'haiku-probe', ['sqlmini', 'rrule', 'perft', 'hm'], 'probe')` directly. The `compact prepare` command does not
  list the probe tiers, and it was left unchanged so the source would not change again. 4 workflows, at most
  8 calls, plan hash `de97ef82...`, source hash `c367ffe4...`, initial window 02:49-10:49.
- 02:50 driver launched hidden through WMI (`launch_driver.ps1`, `--hours 7.5 --session-minutes 470`).
  `check_job.py`: cmd.exe created by WmiPrvSE.exe, outside the chat job. Gauge 5-hour 0.01, weekly 0.21.
- 02:51 first call (sqlmini plan, 14 s), then sqlmini coding call started 02:51:18.
- 03:02 round A complete, 3 of 4 passed, no ceiling hit, no halt, no lost call. The driver ended
  ("complete") and the VM shut down. Per coding call (`full-summary.json`, written by `analyze_probe.py`):

  | family | result | code output tokens | thinking (CLI estimate) | seconds |
  |---|---|---|---|---|
  | sqlmini | pass, all groups | 54,665 | ~43,200 | 213 |
  | rrule | pass, all groups | 46,957 | ~40,900 | 190 |
  | perft | pass, all groups | 18,599 | ~13,550 | 75 |
  | hm | incorrect, partial credit 0.23 (public 2/3, seeded 18/40, rules 40/56, holdouts 0/7) | 22,330 | ~16,500 | 91 |

  Plans used 1,119-3,433 output tokens. Every coding call ended in one response (2 CLI turns: the answer
  and the formatter acknowledgement). Round A total: 189,185 known tokens, 12 minutes. In the screen,
  Haiku's solos on these four instances all failed on the 16,384 allowance. Here hm was a wrong answer
  rather than a cut-off.
- 11:26 (after the chat was restarted; the probe needed nothing in between) round B prepared
  (`nothink-prepare.out`, same call with tier `haiku-probe-nothink`): plan hash `795c6e11...`, same source
  hash and the same four frozen task hashes as round A. Gauge 5-hour 0.01, weekly 0.21. Driver launched the
  same way, outside the chat job (checked).
- 11:27 round B's first call (sqlmini plan) still returned a thinking block (CLI estimate ~1,050 tokens;
  `packet.json` and `permit.json` carry `thinking: off`). **The thinking-off switches do not work for Haiku
  5.5 through Claude Code.** In the host CLI's code (2.1.337), the request gets `thinking: {type: "disabled"}`
  only if the CLI's model capabilities allow it. `CLAUDE_CODE_DISABLE_THINKING=1` makes the CLI send no
  thinking parameter at all, which leaves the API default (adaptive thinking, on). `thinking_switch_check.py`
  made three tiny host calls on the claude4 account (2.1.337, effort low, `thinking-switch-check.json`):
  baseline, `MAX_THINKING_TOKENS=0` with `alwaysThinkingEnabled: false`, and that plus
  `CLAUDE_CODE_DISABLE_THINKING=1`. All three returned a thinking block (~220-250 tokens). A first version
  with an easier prompt produced no thinking in any variant, so it could not tell them apart. The CLI has no
  thinking flag (`--help`: only `--effort`), and Haiku already runs at the lowest effort, `low`. The API
  itself accepts disabled thinking for Haiku 5.5 at effort high or below, but the study reaches models
  only through their CLIs. So round B is in effect a second run of round A under the same conditions (the
  switches it sets were not acted on). It was left to finish (cost about 0.2M tokens) as a replicate for
  how much token use varies.
- 11:39 round B complete, 3 of 4 passed, no ceiling hit, no halt, no lost call; driver ended, VM stopped
  (`nothink-summary.json`). Thinking blocks were present in every call (estimates up to ~52,500).

## Result (both rounds; Haiku-low solo, 128K allowance, every coding call finished in one response)

| family (cal1) | round A: result, code output tokens | round B: result, code output tokens |
|---|---|---|
| sqlmini | pass, 54,665 | fail (partial 0.92: seeded 27/36, rules 41/48), 57,793 |
| rrule | pass, 46,957 | pass, 59,005 |
| perft | pass, 18,599 | pass, 20,064 |
| hm | fail (partial 0.23), 22,330 | pass, 26,929 |

- 6 of 8 passed. In the screen, with the 16,384 allowance, Haiku's solos and Opus-planned workflows on
  these four families passed 0 of 23, all cut off by the allowance.
- Coding calls used 18.6K-59.0K output tokens (mean 38.3K), about 80% of it thinking (CLI estimates), at
  about 255 output tokens per second (75-234 s). Plans used 1.1K-3.4K. No call came within half of 128K.
- Need depends on the family: sqlmini and rrule 47-59K, perft and hm 19-27K. Both failures produced
  complete programs with wrong answers. They used about as many tokens as the passes on the same instance.
- Cost: 401,320 known tokens for both rounds (A 189,185, B 212,135), about 25 minutes of calls.
- Thinking cannot be turned off through Claude Code for Haiku 5.5 (above), and Haiku already runs at the
  lowest effort. So the coding allowance itself is the only lever for Haiku's token use in this harness.

## What this means for the cap (for the user's decision; nothing registered yet)

- A completed call costs what it uses, whatever the cap. The cap only matters when Haiku would go past
  it: the call then fails, and the CLI's 3 continuations (rejected by the stream rules) burn about 4 x the
  cap. A cap just above the observed need, such as 64K (8% above the 59K rrule call), would cut some
  legitimate calls and waste about 256K each. 128K, the model's maximum, left every observed call under
  half of it.
- Time follows tokens: a runaway at cap X takes about 4X / 255 seconds. The per-call limit must cover
  that, or the call is killed mid-stream and its usage becomes unknown (account deferred, never replayed).
  For 128K that is about 2,000 s (limit 2,400 s); for 96K about 1,500 s (1,800 s); for 64K about 1,000 s
  (1,200 s). Calls must also start only when that much time is left (the probe's full-call-time rule).
- Budget: each Haiku coding call reserves (context + cap + 32,768) x 3 tokens against the 5M Claude
  allowance. At 128K with a 196,608 context that is about 1.07M, so Claude calls stop when charges pass
  about 3.9M. Estimated Claude use: medium band (rrule, perft, hm; 12 instances, 13 Claude calls each)
  about 3.0M, hard band (sqlmini; 4 instances) about 1.5M. Both fit.
- **Bands.** The screen's bands were set with Haiku cut off by the allowance in 27 of its 29 coding calls.
  On cal1, Haiku passed perft and rrule in both rounds. If Haiku's screen solos had run under a 128K cap,
  perft (3 of 9 small solos passed) and rrule (2 of 9) would probably reach s >= 5 and be excluded as too
  easy. sqlmini (hard, 1 of 8) would probably move to medium. Keeping the registered bands with a new cap
  would put Haiku on families it mostly solves, against the tier's premise that the fast coders fail more
  than half the time.
