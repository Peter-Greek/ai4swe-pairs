# Proposed pre-registered UI measurement (revised Dec 4, 2026, after both pilot windows)

Status: **proposal only.** Nothing here has run. It becomes the pre-registration only after the user
approves it; I then record this file's SHA-256 in the measurement plan folder before the first
measurement call (same procedure as `docs/mid-tier-preregistration.md`). The Dec 3 version of this file
is superseded; its decisions are carried forward below.

## What the pilot changed (20 calibration workflows, see review.md)

- **Browser works** for Hydrogen and Haiku (7/8 solos, both pairs passed) and is close to ceiling.
- **Luna cannot execute UI tasks through Codex** (0/5 executor workflows: says the tools are unavailable,
  adds prose or double JSON, Codex overhead reaches the token cap). It worked as a leader (1/1). So Luna
  appears **only as a leader (planner)**.
- **Desktop, as designed, is at floor** (0/6). It is not in the primary measurement; see the optional arm.
- **Budget:** the user set a total of roughly 5-10M native tokens per provider. The 600K figure is a
  per-workflow ceiling, not a total; I keep it at 600K, because raising it would only let a single Luna
  workflow burn more of the total.
- **Claude:** all Claude calls use the professor's team plan (`~/.claude2`, team, extra usage off).

## Recommended design: browser, 80 workflows

- **Instances:** the 16 unseen measurement instances `b2-{invoices,shop,calendar,tickets}-{1..4}`. Unit of
  independence = task instance. Low effort, one repeat, frozen plan order (seed 680).
- **Conditions (16 workflows each):**
  1. Hydrogen solo
  2. Haiku solo
  3. Luna leads Hydrogen
  4. Luna leads Haiku
  5. **Capable leader leads Haiku:** Claude Opus 5.5 (low) on the team plan. This needs approval because the
     original brief excluded Opus. If it is not approved: Hydrogen leads Haiku.
- **Primary contrast:** Δ = pair success − success of the worker's own solo on the same instance
  (3 vs 1; 4 and 5 vs 2), averaged over that instance's pairs.
- **Limits per workflow (all conditions):** 900 s (40 s verification), 44 turns, 36 tool calls, 600K native
  tokens, 8,192 output tokens per call, 180 s per native call, per-call reservation
  (context + output + 32,768) x 3, Codex 80% quota ceiling checked before each call.

## Hypotheses and analysis (fixed before data)

- **Primary:** percentile bootstrap of Δ over the 16 instances (4,000 resamples).
  **Non-superiority:** reject "pairs are better by at least +10 pp" if the one-sided 95% upper bound of Δ
  is below +10 pp. **Equivalence:** within ±10 pp if the 90% interval lies inside (−10, +10).
- **Secondary:**
  - Pooled with the three coding tiers (36 + 16 = 52 instances), stratified by tier/domain.
  - Capable leader vs small leader for the same worker (5 vs 4), descriptive and exploratory.
  - Partial credit (fraction of checks passed).
  - Calls, native tokens and active seconds per workflow; leader overhead.
  - Failure taxonomy: wrong answer, not saved, protocol error, transport stop, turn/tool/token/time limit, infrastructure.
- Every result is reported whatever its sign. If a worker's solo passes 15/16 or more, I report that its
  contrast is ceiling-limited rather than claiming equivalence from it.
- Luna's exclusion as a worker, and the reason, are recorded in advance.

## Budget, caps and schedule

Estimated from the pilot means (Hydrogen worker 0.24M solo / 0.30M in a pair; Haiku 0.17-0.20M; a leader
about 0.03-0.05M):

| Provider | Role | Estimate | Cap (enforced across all windows) |
| --- | --- | ---: | ---: |
| Google (Hydrogen) | worker in 1, 3 | ~8.6M, ~550 requests | 10M, 700 requests |
| Claude team plan (Haiku, Opus) | worker in 2, 4, 5; leader in 5 | ~9.9M, ~860 requests | 10M, 1,000 requests |
| Codex (Luna) | leader in 3, 4 | ~1.6M, ~110 requests | 3M, 200 requests |

Claude is close to its cap, so conditions 1-4 run first, interleaved by instance, and condition 5 runs last.
Hitting a cap leaves cells missing; they are reported, not imputed. Time is about 80 x 4 min = 5.5 hours
of serial running, in two windows of at most 4 hours.

- Dec 4: approval; freeze plan and pre-registration hash; make the small runner changes approved below.
- Dec 4-6: two collection windows, preferably overnight; quotas checked before each window.
- Optional desktop work (below) Dec 6-7 only if approved and budget remains.
- **Dec 9, 12:00 Eastern: hard collection cutoff.** Dec 9-10 analysis and report. Dec 11 submission.

## Decisions for the user

| # | Decision | My recommendation |
| --- | --- | --- |
| A | Approve the 80-workflow browser design and the caps above | Yes |
| B | Capable leader: Opus 5.5 low on the team plan in condition 5 | Yes: cheap (a leader makes 2-4 calls) and it tests whether a stronger planner helps a small executor |
| C | Usage limits: on a zero-usage HTTP 429 `usage_limit_reached`, pause that provider until its reset (reservation stays charged), mark the workflow infrastructure-interrupted, exclude it, and re-run it fresh later | Yes (small runner change plus tests) |
| D | Claude strict-turn rule: today a reply with 2 native turns but no permission denial and a valid final action ends the workflow (1 of 5 Haiku pilot workflows). Treat it as a recoverable protocol error, like malformed JSON, which costs the turn. | Yes (it penalizes Claude only; Codex internal retries are not penalized) |
| E | Desktop: redesign each app as a single screen (no tabs, no scrolling), re-validate with zero inference, then calibrate with about 4 Haiku solos (~80 requests, ~1M tokens). If at least 2/4 pass, add an exploratory arm of 8 instances x (Haiku solo, Luna leads Haiku, Opus leads Haiku) = 24 workflows (~5M Claude tokens, beyond the 10M above). | Only if you want desktop in the report; it raises Claude's total to about 15M |

## Threats recorded in advance

Model+CLI configurations, not raw models; mutable subscription aliases; synthetic fixtures with four
families; browser solos near ceiling; Luna only as a planner because of Codex transport behavior; Opus and
Haiku share a vendor in condition 5; desktop (computer use) may be absent or exploratory only; leaders see
the worker's observations only after delegating; low effort only; one repeat per condition.
