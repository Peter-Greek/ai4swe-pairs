# Compact coding collection

Active measurement began November 24 at approximately 3:58PM Eastern through
the limited-user Windows task. The first two completed measured workflows
passed, with complete known usage. This is an early operational check, not a
model ranking. [Live report](report.md), [CSV](trials.csv),
[per-call context/timing](calls.csv), [matched contrasts](paired-comparisons.json),
[status](status.json), [frozen plan](plan.json).

The [study plan](../../docs/compact-study-plan.md) explains the 36-condition
factorial, 144 workflows per complete pass / 432 maximum, four repair families,
three matched faulty variants, six solo and six same-model effort controls.
Only Luna, Haiku and Hydrogen at low/medium effort are included. Every successful
workflow has exactly two external native completions; native formatting turns
are counted inside those calls. No supervising AI is invoked per completion.

The original small calibration passed 5/6: medium Hydrogen's planner exceeded
the common 2,048-token output cap, using 2,760. It remains
[preserved](../compact-calibration-20261124/report.md). Before any measured call,
both stage allowances were set uniformly to 6,144. The initial unstarted
measurement version is [superseded](../compact-measurement-20261124/superseded.json),
with its old wake task disabled.

Final-source [calibration](../compact-calibration-20261124-v2/report.md) passed
**6/6**, 12 external calls, 125,190 normalized known tokens, zero unknown calls.
All twelve permits were revoked; no security halt occurred. Median active
workflow time was **22.9 seconds** (range 20.0–47.3) on this separate routing
calibration. These times are not an estimate for all four measurement families.
[Readiness receipt](calibration-readiness.json), [test receipt](validation.json).
441 regressions passed before only the uniform limit/version constant change;
59 focused final-source queue/transport checks and all-source lint passed after
it. Sixteen host UI integration tests were excluded. All twelve faulty modules
fail and all twelve reference repairs pass in real WASI checks.

The [Windows task](windows-task.json) runs a finite hidden Python queue, with
daily 3AM wake and logon recovery through December 2, 11AM Eastern. It has already
started successfully and is independent of the Codex chat's remaining usage.
The initial immediate window lasts 90 minutes; later allowed windows are 3–11AM.
The PC needs power and Windows logged in. Collection may pause for unavailable
accounts, quotas, source/runtime changes or an unverified execution event; no
unknown dispatched call is replayed. Report export and 30-minute metadata
backoff consume no supervising language-model tokens.

`trials.csv` contains every planned cell and its state. `active_seconds` sums
native worker wall time and grading, excluding queue/window waits and controller
preflight. `queue_to_finish_seconds` begins at first stage dispatch and includes
subsequent waits, not initial time spent queued. `known_tokens` includes input,
output/thinking and accounted cache/formatting overhead. `usage_complete` is false
when a request lacks terminal counters; `charge` in `calls.csv` retains its full
reservation. Exact subscription dollar cost is not attributable. Time/context
comparisons exclude unknown-usage pairs and retain model failures alongside
correctness. A failed workflow is not relabeled as correct because code happened
to pass a later check.

All code execution remains controller-owned, read-only WASI. Native CLIs run in
the account VM with fresh homes and memory/file/shell/browser tools disabled.
The current hardware record is a GTX 1060 6GB, 32 logical CPUs and about 64GiB
RAM. No local inference, paid API, host UI automation, restart or old-result
overwrite was used. The older fifteen holdout workflows/eleven passes remain
a separate protocol cohort.

## November 28 scheduling amendment

At 02:54 ET (266/432 done, all 166 pending rows needing Luna, zero active calls,
daemon idle before the 03:00 window), the user asked to finish collection by
the end of the weekend using available Codex quota. Only the per-provider
**daily** allowances were raised: 90 → 210 requests and 2,000,000 → 3,000,000
normalized tokens. 198 Codex calls, 33 Claude and 33 Google calls remained.
Rows, conditions, tasks, prompts, model variants, source hash, campaign caps
(300 requests / 8M tokens), the 80% Codex quota ceiling, per-workflow limits,
daily window, deadline and unknown-usage policy are unchanged. The amendment
is recorded inside [plan.json](plan.json) (`amendments`), the original is kept
as [plan-before-cap-amendment-20261128.json](plan-before-cap-amendment-20261128.json)
(hash `d7660fa5…`, new `e55757e6…`), and the queue database was backed up
beside itself in the runtime folder before its stored plan hash was updated.
The idle daemon was stopped and restarted through its own Windows task.
The change affects scheduling only; rows finished after it are still labeled by
their finish time in `trials.csv`.
