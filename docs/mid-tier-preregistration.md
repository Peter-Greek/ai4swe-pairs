# Mid tier: pre-registered analysis

Written November 28, 2026, after the repair and implementation tiers finished and
**before any mid-tier model call**. The campaign plan hash is recorded in
`experiments/compact-mid-measurement-20261128/plan.json`; this file's SHA-256 is
recorded in that folder's `preregistration.json`.

## Why this tier

The repair tier was at ceiling and the implementation tier's failures were mostly one
family exceeding an unstated compute budget. Neither showed a pair-vs-solo difference
whose interval excluded zero, so the data could not distinguish "no effect" from "too
noisy". This tier asks a narrower question with more independent task instances and
explicit controls: **on easy-to-mid coding tasks, is a plan-then-code pair meaningfully
better than the coder working alone?**

## Design (fixed)

- Four new families that stress contract details rather than performance: an
  expression evaluator with non-Python precedence and error types (`calc`), timed
  inventory holds (`holds`), full text justification with hyphenation and paragraphs
  (`justify`), and an LFU cache with decay (`lfu`). Sizes are small and stated. Expected
  outputs come from oracles written independently of the trusted reference solutions;
  the two agree on 43,000 generated cases across 200 seeds.
- Four seeded instances per family = 16 task instances. Each instance has 2–3 public
  examples and 38–82 private cases (calc 82, justify 43, holds 40, lfu 38).
- Luna, Haiku and Hydrogen at **low effort only**. Fifteen conditions per instance:
  3 **direct** (one coding call, no plan), 3 **solo** (same model plans then codes),
  3 **solo re-runs** (identical to solo, sampled independently), 6 **cross-model pairs**.
  240 workflows, 432 native calls.
- Same two-stage protocol, prompts, 8,192-token stage allowance, WASI grading and
  accounting as the implementation tier. Direct workflows use the implementation prompt
  without the plan sentence. No repair loop, no resampling, unknown calls never replayed.

## Primary hypothesis and decision rule

Unit of independence: the task instance. Intervals are percentile bootstraps (4,000
resamples) over task instances, stratified by tier when tiers are pooled.

- **Δ = pair success − matched coder-solo success** (same task instance, coder model).
- **Non-superiority (primary):** reject "pair is better by at least δ = +10 percentage
  points" if the one-sided 95% upper bound of Δ is below +10 pp.
- **Equivalence (secondary):** declare equivalence within ±10 pp if the 90% interval
  lies inside (−10, +10) pp (two one-sided tests).
- Reported both for the mid tier alone and pooled across all three tiers using
  low-effort cross-model pairs and low-effort solos (12 + 8 + 16 = 36 instances).
- Whatever the result, it is reported. A positive Δ whose interval excludes zero would be
  reported as evidence for pairing.

## Secondary analyses

1. **Noise floor:** Δ_rerun = solo re-run − solo on the same instance. If |Δ| is no larger
   than |Δ_rerun|, the pairing effect is indistinguishable from resampling the same
   configuration.
2. **Does planning help at all:** solo − direct and pair − direct.
3. Partial credit (fraction of private cases passed) for every contrast above.
4. Cost: median known tokens and active seconds per workflow for direct, solo and pair;
   success per 100K tokens.
5. Failure taxonomy (wrong answer / exception type / output limit / format / unknown).
6. Per-family and per-coder breakdowns are descriptive only.

## Threats recorded in advance

Model+CLI configurations, not raw models; mutable aliases; four families; low effort
only; the planner sees the same contract as the coder; subscription CLIs hide sampling
parameters; cases within an instance are not independent.
