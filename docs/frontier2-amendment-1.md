# Second frontier tier: amendment 1 (code allowance and re-banding)

Written December 7, 2026 by the claude4 session, after the screen and the exploratory Haiku probe and
**before any re-screen or measurement call**. It amends `docs/frontier2-preregistration.md` (SHA-256
`5beb4cb3...`, unchanged). Where the two differ, this amendment applies to stage 2. Everything not listed
here (tasks, conditions, protocol stages, plan length, grading, decision rule, analysis, caps, gauge rules)
stays as registered.

## Why

- In the screen, Haiku's coding calls were cut off by the 16,384-token code allowance in 27 of its 29 calls
  (thinking counts toward output). Its solos and Opus-planned workflows on sqlmini, rrule, perft and hm
  passed 0 of 23. Hydrogen's three Opus-planned sqlmini workflows also failed on the allowance (23-25K
  output tokens). No Luna or Hydrogen solo reached it (largest 6,764 and 15,178).
- Exploratory probe (`experiments/haiku-probe-20261207/`, never pooled): Haiku-low solo on the four cal1
  instances with a 128,000-token allowance, run twice. 6 of 8 passed. Coding calls used 18.6K-59.0K output
  tokens (mean 38K, about 80% thinking) in one response each, at about 255 tokens per second. Thinking
  cannot be turned off for Haiku 5.5 through Claude Code, and Haiku already runs at the lowest effort.
- So the registered allowance measured Haiku's allowance, not its coding, and the bands were set under
  that artifact.

## Decisions (by the user, December 7)

1. **Code allowance 128,000 tokens for the three small coders** (luna-low, hydrogen-low, haiku-low), the
   largest output Haiku 5.5 allows in one response. Plan allowance unchanged (8,192 tokens for every
   planner). **Opus keeps 8,192 plan and 16,384 code tokens.** Its screen solos used at most 14,710 code
   tokens, so an Opus solo can still hit its allowance. That would be a registered-allowance failure of the
   reference condition and is reported as such.
2. **Re-screen Haiku and re-band.** Haiku's screen solos are replaced by a re-screen under the amended
   allowance. Luna's, Hydrogen's and Opus's screen solos are kept (none reached the old allowance).

## Consequential limits (all calls of the amended tier, tier `frontier2b`)

- A Claude call that runs past its allowance fails, and Claude Code first makes up to three continuations
  (rejected by the registered stream rules), about 4 x 128K output tokens in roughly 2,000 s. So that such
  a call ends with known usage instead of being killed mid-stream (unknown usage, never replayed):
  - per-call limit **2,400 s** (was 420 s);
  - a call starts only if at least **2,700 s** remain before the execution window, session and account VM
    end (was 280 s);
  - per-workflow active time **3,000 s** (was 900 s). The per-workflow token cap stays **300,000** (a
    completed 128K call with its plan stays under it; a runaway call has already failed).
- Context reservation: **196,608 tokens** for the small coders (prompt + 32,768 overhead + 128,000 must
  fit), **98,304** for Opus as registered. Each call reserves (context + allowance + 32,768) x 3 tokens
  against the campaign cap, so a small coder's coding call reserves 1,072,128. Campaign caps unchanged
  (Claude 300 requests / 5M tokens; Codex and Google 300 / 6M each).
- The allowance appears in each coder's prompt ("Requested output ceiling: N tokens"). Luna and Hydrogen
  were screened with 16,384 there and are measured with 128,000. Their screen solos are still used for
  the bands because none reached the old allowance. The prompt change is a limitation.

## Re-screen (stage 1b)

- Campaign `rescreen`, tier `frontier2b`, band `rescreen`: **condition `solo-haiku-low` only**, on the same
  15 calibration instances as the screen (five families, cal1-cal3; task hashes must match the screen's).
  15 workflows, at most 30 Claude calls. All five families, so that every family's Haiku solos come from
  one rule (sheet included, although it is excluded now).
- Registered (`rescreen/preregistration.json`, with this document's SHA-256) before its first call.

## Amended band rule (stage 2 input)

- Identical to the registered rule (s = passes of the 9 small-coder solos, o = passes of the 3 Opus solos;
  excluded if s >= 5 or o = 0; medium if 2 <= s <= 4; hard if s <= 1; excluded if fewer than 7 of 9 small
  or fewer than 2 of 3 Opus solos completed; `unknown` and `interrupted_native_call` are missing), except
  that **the three `solo-haiku-low` rows of each family come from the re-screen** instead of the screen.
  Luna, Hydrogen and Opus rows come from the screen.
- Written once to `bands-amended.json` by `register_frontier2.py bands-amended`. It records this
  document's SHA-256 and the re-screen plan hash. The original `bands.json` is kept unchanged for the
  record. The report also shows the original bands and how each family moved.
- One measurement campaign per non-empty amended band, families as assigned. If both bands are empty,
  stage 2 does not run and that is reported.

## Measurement (stage 2)

- As registered (16 conditions, instances r1-r4, decision rule, analysis), on tier `frontier2b` with the
  limits above. Each campaign's registration records this document's SHA-256 and the hash of
  `bands-amended.json`, and refuses families that differ from it.
- Analysis note: the failure taxonomy's `output_token_cap` label now refers to each call's own allowance
  (128,000 for small coders, 16,384 for Opus code, 8,192 for plans).

## Budget and time (estimates from the screen and the probe)

- Claude use per measurement instance (13 Claude calls): about 53K for plans and the Opus solo, plus five
  Haiku coding calls at 24K-61K known tokens each depending on the family. That is about 0.2-0.36M per
  instance. A four-instance family is about 0.8-1.4M. Calls stop when charges plus one reservation would
  pass 5M, so a campaign can spend about 3.9M on charges before its last Haiku coding call is refused. A
  campaign that hits the cap leaves its remaining Claude cells unrun, as registered.
- Re-screen: about 15 x 45K = 0.7M Claude tokens, about one hour of serial calls.
- Collection cutoff unchanged: December 9, 12:00 Eastern.
