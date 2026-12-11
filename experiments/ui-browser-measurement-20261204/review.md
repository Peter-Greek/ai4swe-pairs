# UI-2 browser measurement (Dec 4, 2026)

Pre-registered measurement of planner/worker pairs against the worker's solo on the 16 unseen UI-2
browser instances. Design: [pre-registration](../../docs/ui2-browser-preregistration.md) (approved by the
user on Dec 4), registered in [preregistration.json](preregistration.json) before any measurement call.
Results are in [analysis.md](analysis.md) once collection has run; this file keeps verified facts
separate from plans and interpretation.

## Verified before the first measurement call

### Source changes (host controller only; guest bridge and UI-2 worker unchanged)

- **Zero-usage 429 pause** (`providers.UsageLimitReached`, `subscriptions.claude_usage_limit`,
  `safety.finish_inference(usage_limit=...)`, `safety.ProviderPaused`): only the exact Claude refusal shape
  from the Dec 3 pilot (exit 1, HTTP 429 `usage_limit_reached`, `rate_limit_error`, first party, zero
  counters, zero cost, empty `modelUsage`, one turn, "You've hit your ... limit") and only when the run's
  permit names a pause file. The call keeps its full reservation charged to the model
  (`conservative_charge`, plus `charged_reservation_tokens` in the global checks), the global
  unknown-usage flag stays false, and `provider-pauses.json` is written in the run folder. Later calls
  for that provider in the run are refused before delivery, and `run_batch` leaves its rows
  unattempted (`batch/skipped-paused.json`) so another run can take them. The interrupted workflow ends
  as `infrastructure_interrupted`. Every other refusal shape keeps the earlier unknown-usage stop.
- **Soft pause:** an operator-written pause entry with `"soft": true` only stops new rows; calls of a
  running workflow still go through. A later 429 hardens it. The collection driver uses it when the
  account gauge asks for a Claude pause during a window.
- **Claude two native turns** (`subscriptions.parse_reply(recoverable_extra_turn=...)`, `Reply.protocol_violation`,
  `engine.run_one`): only with the run's `claude_two_turn_recoverable` permit flag, the strict text route,
  `--tools ""` in the actual argv, exactly 2 turns, no denials, no error, success, no server tool use and no
  subagents. The reply is charged; its action is not executed; the engine logs `protocol_error` and asks
  for a valid action. Admission probes stay strict.
- **Run control:** `--select` rows now run in the given order (so the pre-registered order is followed);
  no workflow starts unless the permit window still holds the 900 s limit plus 120 s; admission probes
  and calls are limited to the models used by the selected rows (`callable_models`).
- Source hash `c12d902d…` ([source-hashes.json](source-hashes.json)); guest bridge `f60fa261…` and UI-2
  worker `7b5c5c5f…` are byte-identical to the pilot.

### Tests and VM checks (zero inference)

- New tests: [tests/test_ui2_measurement_controls.py](../../tests/test_ui2_measurement_controls.py), 15 tests,
  with fixtures copied from the pilot evidence (`tests/fixtures/claude_native/`, checked for credentials:
  only session IDs and timestamps).
- Full non-UI suite: **534 passed, 12 failed** ([output](readiness/pytest-full-final.txt)); the 12 are the
  known compact tests whose default deadline (Dec 2) has passed. With the pinned clock the 54 compact
  tests pass ([output](readiness/pytest-compact-pinned-clock.txt)). Ruff passed.
- Real action VMs: ui-2 reference solver **4/4 passed** on `b2-shop-3`, `b2-invoices-2`, `b2-calendar-4`,
  `b2-tickets-1` ([log](readiness/self-test-ui2-reference.log)); wrong policy **0/2** on `b2-shop-1`
  (fails `coupon`) and `b2-tickets-2` (fails `ticket-T-283`) ([log](readiness/self-test-ui2-wrong.log)).
- Metadata-only identity on the account VM ([identity-check.json](readiness/identity-check.json)): Luna (Codex
  plus, quota 1% / 11%, model listed), Haiku and **Opus** (team plan, `team_labs_premium`, extra usage off,
  profile `.claude2`), Hydrogen (catalog lists `gemini-4-hydrogen-low`). The VM was stopped afterwards.

### Plan and registration

- Plan: `suite prepare --models luna haiku hydrogen opus --efforts low --domains browser --pairing cross-model`
  on the 16 `b2-*-1..4` instances: 256 rows, plan hash `dfa1c571…`.
- [preregistration.json](preregistration.json): document SHA-256
  `f952061618c12f35c22f1887d71929932fb0451e7e0af3a7171a88e69507a2a6`, the 80 selected rows and the run order,
  registered 2026-12-04 10:52 UTC with zero measurement calls.
- Tools: [collect.py](tools/collect.py) (bounded driver), [campaign.py](tools/campaign.py) (validity and budgets),
  [analyze.py](tools/analyze.py) (pre-registered analysis; its pooled estimator reproduces the published coding
  result, +1.9 pp, 95% CI [-3.2, +7.4], upper +6.5, over 36 instances), [identity_check.py](tools/identity_check.py),
  [register.py](tools/register.py).

- Also verified before the first call: the default ui-1 self-test passed **12/12** on real VMs with 0 model
  calls ([log](readiness/self-test-ui1.log)).

## Collection (verified)

Driver log: [collection-log.jsonl](collection-log.jsonl); per-run folders under `runs/`.

| Window | Time (UTC, Dec 4) | Attempts | Passed | How it ended |
| --- | --- | ---: | ---: | --- |
| w01 (driver) | 10:57-14:31 | 78 | 66 | window guard (16 min left), no error |
| w02 (driver) | 14:31-14:46 | 6 | 4 | fatal `Per-model request cap reached` (Haiku's per-window share) |
| w03 (manual, one row) | 14:48-14:55 | 1 | 1 | completed; Claude then had 20 requests left |

- **77 of 80 rows have a valid result.** The 3 missing rows are condition 5 (`opus-low-leads-haiku-low` on
  shop-4, calendar-4, tickets-4): the Claude total of 1,000 requests ran out, as the pre-registered order
  anticipated (the exploratory arm runs last).
- **8 attempts were excluded and re-run fresh** (mechanical rule): one VM fixture start failure before any model
  call (`b2-shop-3` Hydrogen solo, "Failed to connect to bus"), six refusals before delivery by the per-window
  Haiku token share and one by the per-window Haiku request share. The shares came from my driver splitting
  Claude's remainder between Opus and Haiku too conservatively (Opus was given 6 requests and 90K tokens per
  row and used about 3 calls). The excluded attempts used 25 Claude requests and about 54K tokens, which is
  roughly one more condition-5 workflow. No call was replayed.
- No unknown usage, no 429 usage-limit refusal and no provider pause occurred. The Claude two-turn relaxation fired
  once (a Haiku solo on invoices; the workflow continued and passed).
- Account gauge (team seat, shared with this agent): 5-hour 0.13 → 0.79 and weekly 0.01 → 0.08 over the browser
  collection (10:57-14:47); never at a pause threshold. Codex quota at admission: 1% / 11%.

### Budget used (conservative charge = known tokens; all calls had known usage)

| Provider | Requests | Tokens | Cap |
| --- | ---: | ---: | --- |
| Codex (Luna, leader) | 87 | 1,119,122 | 200 / 3M |
| Claude team plan (Haiku + Opus) | 980 | 8,910,515 | 1,000 / 10M |
| Google (Hydrogen) | 498 | 6,921,983 | 700 / 10M |

## Results (verified; pre-registered analysis in [analysis.md](analysis.md))

| Condition | Valid | Passed | Median calls | Median tokens | Median active s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 Hydrogen solo | 16 | 15 | 18 | 235K | 178 |
| 2 Haiku solo | 16 | 16 | 22 | 207K | 157 |
| 3 Luna leads Hydrogen | 16 | 12 | 18 | 239K | 193 |
| 4 Luna leads Haiku | 16 | 16 | 22 | 184K | 160 |
| 5 Opus leads Haiku (exploratory) | 13 | 12 | 24 | 210K | 154 |

- **Primary:** pair minus the worker's solo, averaged per instance over its pairs (16 instances):
  **Δ = −8.3 pp, 95% CI [−18.8, 0.0], 90% CI [−16.7, −2.1], one-sided 95% upper bound −2.1 pp.** The
  hypothesis that pairs are better by at least 10 pp is rejected. Equivalence within ±10 pp is not shown (the
  90% interval reaches −16.7 pp). No instance had a pair better than its solo; 3 had a pair worse.
- By pair type: Luna leads Hydrogen −18.8 pp [−37.5, 0.0]; Luna leads Haiku 0.0 pp; Opus leads Haiku −7.7 pp
  [−23.1, 0.0] (13 instances). **Haiku's solo passed 16/16, so both Haiku contrasts are ceiling-limited**
  (pre-registered rule); I do not claim equivalence from them. Exploratory Opus vs Luna leader for Haiku:
  −7.7 pp (one instance, the refusal below).
- Partial credit: Δ = −6.5 pp [−14.3, 0.0].
- **Pooled with the 36 coding instances (52 instances, stratified):** +0.0 pp, 95% CI [−4.6, +4.7], one-sided
  upper +3.9 pp (all pairs); +0.4 pp, upper +4.4 pp without condition 5.
- **Failures (6 of 77):**
  - Luna as leader closed the workflow with `done` and said it could not perform the browser task, without
    delegating (3 of the 4 Luna-leads-Hydrogen failures; 0 worker calls). This is the pilot's "tools are
    unavailable" belief appearing in the leader role.
  - Hydrogen attempted a native tool and the strict Google parser stopped the workflow (2: one solo, one with
    Luna leading).
  - Haiku refused one worker turn (`stop_reason: refusal`, "[reasoning_extraction]") in an Opus-led invoices
    workflow (the only condition-5 failure).
- Protocol errors (each costs a turn, the workflow continues): Luna leaders tried actions a leader may not use
  19 times, plus a few malformed-JSON replies across conditions.

## Interpretation (mine, not part of the verified record)

Browser pairs did not beat a single model: the one pair type that differed from its solo was worse, and the
reason was the leader, not the worker (Luna declined to delegate). With Haiku as the worker the solo was already
perfect, so neither a small nor a strong leader could show a gain. Pooled with coding, the overall pair effect
stays near zero with an upper bound below +5 pp.
