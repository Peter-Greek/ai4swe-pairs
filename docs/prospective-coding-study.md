# Prospective coding collection, November 24

This protocol gives Luna, Haiku and Hydrogen the same medium effort, coding
contracts, action interface, public tests and shared per-workflow budget. It
replaces the ambiguous pilot prompt and separates development calibration from
new private measurement instances. It does not alter the preserved low-effort
block in `experiments/luna-coding-matrix-20261124`.

## Admission and the frozen baseline

The `coding-actions-v2` interface returns exactly one object containing string
fields `action`, `path` and `text`. Each native CLI receives the same role-specific
JSON schema. Before a worker report exists, the leader's schema permits only
delegation. The controller separately rejects premature completion and tools
outside a role. Only a worker/solo can request file actions or public testing.
Worker/solo schemas withhold report/done until code.test has returned on the
current candidate. Every successful write clears that tested state. This
requires public evidence without requiring the tests to pass to report failure.

Native tools remain disabled. Claude's schema mechanism uses the in-memory
`StructuredOutput` formatter. Its stream must advertise only that formatter,
contain exactly one matching format invocation/result, and attest the same final
object. An exact installed-client enforcement message may add one formatting
turn. Any other tool, server, prompt or extra turn is rejected. Native turn
counts and all native token counts are retained: this overhead is part of the
CLI configuration being measured. See [Claude's CLI reference](https://code.claude.com/docs/en/cli-reference)
and [structured output documentation](https://code.claude.com/docs/en/headless).

Google can also use a second text-only schema enforcement turn. Its terminal
schema must match the requested schema, response/input steps must agree with
one or two reported turns, and every native execution step remains forbidden.
Google's native `input_tokens` excludes `cache_read_tokens`; both are included
in normalized input context and the native uncached value is retained separately.
The [official stream examples](https://antigravity.google/docs/cli/headless/)
show these counters separately. Historical frozen ledgers are not rewritten.

Admission runs live memory canaries and leader/worker format probes for all three
accounts. Five development calibration workflows then check real public-test
loops, termination, role behavior and complete accounting. The gate does not
require perfect private correctness. New measurement plans require a passed
calibration with the current source hash. Source changes require new admission;
calibration evidence is never relabeled as prospective measurement.

The initial strict calibration gate additionally demanded error-free model
workflows. That is retained in each original completion record, but is not the
harness-readiness criterion. A fully accounted model failure that tried only
the nonexistent native `code.test` tool is a failed trial, not a reason to keep
sampling until the model succeeds. The exact no-such-tool reply, advertised
formatter-only tool list, matching call/result, terminal usage and disabled MCP
are checked before classifying that failure as safely blocked. No action from
that response is executed and that cell is never retried. Fresh, independently
scheduled cells may still use the account. Unknown usage and other native
execution/protocol failures retain account quarantine.

`harness-readiness.json` separately records readiness. It verifies the archived
source, complete accounting, revoked permits, actual public-test loops and live
admission, and preserves the original strict gate and failed model outcomes.
Coordinator-only changes can reuse calibration only when the entire
model-facing source plus the invocation, model and budget definitions match
their archived fingerprint. The receipt identifies changed coordinator files;
the subsequent measurement plan freezes the full current source again.
Native binary versions/hashes are pinned from calibration and rechecked before
each cell. Account-specific quota/admission failures retire only that account.

## Equal limits and bounded collection

| Limit | Value |
| --- | --- |
| Effort | Medium for all three models |
| Workflow wall time / verification reserve | 1,200 / 90 seconds |
| Native call wall time | At most 240 seconds |
| Shared workflow tokens | 500,000 |
| External model responses / tool actions | 40 / 32 |
| Requested native output ceiling | 6,144 tokens; an observed overrun cannot execute an action |
| Declared context allowance | 131,072 tokens |
| Native instruction allowance | 32,768 tokens reserved equally |
| Full per-request reservation | Three native context/output/overhead turns, at most 509,952 tokens; equal across accounts |
| Prospective token allocation | 2,000,000 per account, 6,000,000 total; no redistribution |
| Prospective external requests | At most 720 |
| Planned coverage | Four tasks × nine solo/ordered-pair conditions × three repeats = 108 workflows |
| Collection deadline | November 24, 2026, 11 AM Eastern (16:00 UTC) |

These are upper bounds, not a promise that all 108 workflows will be delivered.
Rows are fixed before measurement; each nine-row round covers every condition,
and four rounds cover every task/condition. Quota, time and token reserve gates
may censor coverage. Repeats use fresh sessions with the same prespecified task
instances. Native caching is recorded separately from persistent memory.

The first fully delivered 36-workflow repeat is the primary balanced comparison
set, if available. Report additional complete repeats separately and mark
partial repeats as descriptive. Do not treat a surviving account's extra rows
as a balanced comparison with a quarantined account. Runtime versions/hashes
remain in each cell's admission and manifest; any changed native runtime is a
configuration difference that must be flagged before comparative analysis.

Context admission conservatively counts UTF-8 bytes of the supplied transcript
plus the native allowance; it is not a shared tokenizer. Actual vendor input,
output and cache counters determine accounting. A failed native response with
validated terminal counters remains counted, even though its action is rejected.
A response without terminal counters retains the entire reservation and is
reported as unknown actual usage. No request is automatically replayed.

An uncertain call quarantines its account; no later row may use that account.
Independent healthy accounts can continue under separate cell permits and their
original allocations. Native protocol violations also retire the affected
account. Parent death/reused PID blocks further delivery; native calls have
cgroup deadlines and descendant cleanup. A stop file blocks new calls. The
controller rotates only its own VM between cells and never resumes an
interrupted inference.

If a supervised worker is killed before it can finish accounting, scope cleanup
converts its in-flight reservation to an unknown charge exactly once before
revoking the permit. A fresh cell cannot erase that account quarantine.

## Isolation and measurement

The account VM has no shared host folders, clipboard, host devices or GPU
passthrough. Native clients have fresh working directories and stateless
profiles, with subscription authentication used in place. API keys, paid credits,
overflow billing, shell/file/browser tools, plugins and subagents are denied.
Candidates execute only in the read-only WASI runner with bounded fuel, memory,
output and time and without network or host filesystem access. The controller
allows editing only the current task file; other attempts, reference solutions,
private oracles and expected outputs are never supplied to an agent.

The measurement task IDs are `measure-portfolio`, `measure-route`,
`measure-ledger` and `measure-packages`. They preserve the published development
contracts/public examples and use separately generated private inputs plus new
scale cases. Their reference implementations were verified in WASI. Development
private edge cases are not reused as measurement inputs. Correctness still
depends on these finite generated instances; the suite does not prove general
algorithmic correctness or uniformly hard reasoning.

Retain per-workflow results, trajectories, candidate source, public test
observations, final private checks, wall/agent/verification time, native input,
output and cache counts, role costs, native turns, hardware and runtime hashes.
Report completed workflows separately from correct saved candidates. Account
quarantines, skipped/unattempted rows and missing usage remain explicit.

This is real subscription inference, but engine evidence remains `pilot`: vendor
aliases are mutable, native wrappers differ, sample coverage can be sparse, and
the selected CLI configurations include their formatting overhead. Dollar API
list prices are not actual subscription spend and are not substituted for it.
Do not merge the new medium-effort/holdout results with the old low-effort suite
into a model ranking.
Equal effort labels and budgets do not establish equal internal compute or
tokenizers. Native CLI seed/temperature controls are not attested. Per-call input
can aggregate internal formatting turns; it is not a peak single-turn context.
Individual grader cases are not independent experimental trials.

## Quota-window continuation

The first cohort ended with five passes and two blocked native file-read
attempts in seven delivered workflows. Luna was excluded by the fixed Codex
quota ceiling. A separate frozen eight-solo Luna cohort waits until 07:13:26
Eastern, checks actual quota availability, and stops by 11AM. Its 1.5M-token/
80-request ceiling must fit unused original Luna and global allocations.
The hidden local controller uses no AI polling, performs quota metadata checks
at 30-minute intervals if needed, and exports reports automatically. It does
not retry an old cell, clear uncertain usage or modify the frozen harness.
See [results and controller](../experiments/coding-measurement-20261124/notes.md).

## Commands

From the project root, use fresh output folders for every attempted stage:

```powershell
.venv/Scripts/python.exe -m ai4swe coding-study probe --output experiments/luna-baseline-v2-20261124/probe-09
.venv/Scripts/python.exe -m ai4swe coding-study calibrate --admission experiments/luna-baseline-v2-20261124/probe-09 --output experiments/luna-baseline-v2-20261124/calibration-03
.venv/Scripts/python.exe -m ai4swe coding-study prepare --baseline experiments/luna-baseline-v2-20261124/calibration-03 --output experiments/coding-measurement-20261124 --deadline 2026-11-24T16:00:00+00:00
.venv/Scripts/python.exe -m ai4swe coding-study run --output experiments/coding-measurement-20261124
.venv/Scripts/python.exe -m ai4swe coding-study status --output experiments/coding-measurement-20261124
.venv/Scripts/python.exe -m ai4swe coding-study stop --output experiments/coding-measurement-20261124
```

For the reviewed November 24 calibration, the readiness receipt was produced
without additional inference by calling
`ai4swe.coding_study.assess_baseline(baseline_path, admission_path)` before
preparing the measurement plan. See the receipt for the retained strict-gate
failure and the exact coordinator-only source change.

`plan.json` is the frozen design. `state.json` is live progress; `results.json`
contains available outcomes. `completion.json` records the final coverage and
account charges. Each `cells/` folder has its own frozen manifest, selected row,
permit, ledger, trajectory and report. Raw `cli/` envelopes and canary replies
are private ignored evidence and must not be published with the data.

After completion, export the public data with:

```powershell
.venv/Scripts/python.exe tools/report_coding_study.py experiments/coding-measurement-20261124
```

The exporter verifies plan/row identity, reconciles account usage independently
from cell ledgers, and writes `per-trial.csv`, `per-model.csv`, `calls.csv`,
`summary.json`, `review.md` and `public-artifacts.json`. A live export requires
`--snapshot` and is explicitly provisional.
