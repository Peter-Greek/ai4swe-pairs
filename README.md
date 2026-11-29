# ai4swe-pairs: do planner/coder pairs of small LLMs beat one model working alone?

CSCI 680 (AI for Software Engineering), William & Mary, Fall 2026. Term project by
Panagiotis Hairatidis. Report: [`report/final-report.pdf`](report/final-report.pdf).

This repository contains the automated harness, the exact prompts and task definitions, every
model request and response, and the data and analysis behind the report.

## Research question

When a coding task is split between two small LLM configurations, a **planner** that writes
a short plan and a **coder** that writes the module from it, is the result more often correct
than when **one configuration does both** (solo)? Does it beat a **single unplanned call**
(direct)? And does the planner's model or reasoning effort matter, for the same amount of
context and time?

## Design

* **Configurations.** Three subscription models through their native CLIs, each at `low` and
  `medium` reasoning effort: GPT-6 Luna (`gpt-6-luna`, Codex CLI 0.169.0), Claude Haiku 5.5
  (`claude-haiku-5-5`, Claude Code 2.1.326), Gemini 4 Hydrogen (`gemini-4-hydrogen`,
  Antigravity CLI 1.5.9). These are model-plus-CLI configurations behind mutable aliases, not
  raw models.
* **Factorial.** Every ordered planner x coder combination of the 6 configurations: 36
  conditions, made up of 6 solos (same configuration plans and codes), 6 same-model
  mixed-effort controls and 24 cross-model pairs. Role reversal is a separate condition.
* **Pipeline.** Exactly two native completions per workflow and no repair loop: (1) the
  planner gets the contract, the module and public examples and returns a JSON plan (at most
  1,200 characters are passed on); (2) the coder gets the same packet plus that plan and returns
  the complete module as JSON. A failed stage ends the workflow, and nothing is resampled.
* **Tiers** (each with its own separate calibration):
  * *Repair* (432 workflows): 4 families (portfolio selection, fuel/coupon routing, idempotent
    ledger, package resolution) x 3 seeded faulty variants x 36 conditions. Output allowance
    6,144 tokens per stage.
  * *Implementation (hard)* (288): the same families from an empty stub under the full original
    contracts, every private group plus a fresh full-size instance, 2 instances x 36 conditions.
    Allowance 8,192.
  * *Mid, pre-registered* (240): 4 new specification-heavy families (expression evaluator,
    timed inventory holds, text justification, LFU cache with decay) x 4 instances, low effort
    only, 15 conditions: 3 **direct** (one coding call, no plan), 3 solo, 3 independent solo
    **re-runs** (noise floor) and 6 cross-model pairs. Analysis rules fixed in advance in
    [`docs/mid-tier-preregistration.md`](docs/mid-tier-preregistration.md), whose SHA-256 was
    recorded before the first mid-tier call.
* **Isolation.** The CLIs run inside an Ubuntu VM with a fresh home directory per call, memory
  off, inline task data only, and native file/shell/browser tools disabled or denied (Claude's
  only allowed tool is its in-memory structured-output formatter). A native tool execution would
  halt the campaign. Returned code is never imported by host Python: the controller grades it in
  a read-only WASI sandbox (CPython 3.15.2 for WASI in Wasmtime 50.0.1, no network, no writable
  mounts, fixed fuel/memory/output limits) against public examples and hidden private cases.
* **Accounting and scheduling.** A durable SQLite queue claims and settles each stage once,
  enforces at most 2 concurrent calls (1 per provider), per-provider daily and campaign
  request/token caps with full worst-case reservations, a Codex quota ceiling, and per-workflow
  limits (300K tokens, 480 s active time, 240 s per call). A call without terminal usage
  counters is never replayed and keeps its full reservation. Every internal CLI formatting turn
  is counted. No LLM supervised the runs; reports (CSV/JSON/Markdown) are exported locally.

Details: [`docs/compact-study-plan.md`](docs/compact-study-plan.md) (written for the repair
tier) and the per-campaign `notes.md` in [`data/`](data/README.md).

## Headline results

All numbers are copied from
[`data/compact-mid-measurement-20261128/analysis-all-tiers.md`](data/compact-mid-measurement-20261128/analysis-all-tiers.md)
and the campaign notes, which `scripts/analyze_compact.py` regenerates exactly. Intervals are
percentile bootstraps over task instances (the independent unit; 4,000 resamples, seeded),
stratified by tier when pooled. Pair vs. solo compares each pair with the matched coder's
solo on the same task instance.

| tier | workflows | passed | mean private-case credit | pair vs. coder's solo (success) |
| --- | ---: | ---: | ---: | --- |
| repair | 432 | 401 (92.8%) | 93.4% | +3.1 pp [-1.4, +8.3] |
| implementation (hard) | 288 | 239 (83.0%) | 96.5% | -0.4 pp [-5.4, +7.1] |
| mid (pre-registered) | 240 | 235 (97.9%) | 99.0% | +0.0 pp [-3.1, +3.1] |
| pooled | 960 | 875 (91.1%) | 95.7% | +1.4 pp [-1.6, +5.2] (696 matched pairs) |

* **Pre-registered primary (pooled, 36 task instances, low-effort cross-model pairs vs.
  low-effort coder solo):** +1.9 pp, 95% CI [-3.2, +7.4], 90% CI [-2.3, +6.5]. The one-sided 95%
  upper bound, +6.5 pp, is below the +10 pp margin, so "pairing helps by at least 10 pp" is
  rejected, and pair and solo are equivalent within +/-10 pp. No pair-vs-solo or
  cross-vs-own-planner contrast excludes zero in any tier.
* **Noise floor (mid):** an identical solo re-run differs from the solo by -2.1 pp (0 better / 1
  worse); pair vs. solo is 0.0 pp (2 better / 2 worse).
* **Planning cost (mid):** direct, unplanned calls passed 48/48, with median 10,564 tokens and
  14.6 s per workflow, versus solo 20,862 tokens / 23.0 s and cross-model pairs 17,609 / 23.7 s:
  10.63 successes per 100K tokens versus 4.68 (solo) and 4.90 (pairs). Solo vs. direct -2.1 pp,
  pair vs. direct -2.1 pp.
* **Planner effort:** medium vs. low planner effort, pooled over repair and implementation,
  +2.8 pp [+0.6, +5.0] (20 instances; repair alone +3.2 pp [+0.5, +6.0]). This is the only
  contrast whose interval excludes zero (for success and for partial credit); it is small and
  reported descriptively.
* **Where failures came from:** medium-effort output limits, above all Hydrogen-medium as coder
  (72.2% success on repair vs. 94-99% for every other coder; it accounts for all 20 repair and 5
  implementation output-limit failures), and on the
  hard tier one family: portfolio passed 31/72, mostly unpruned search that exceeded the fixed
  WASI fuel (34 of 43 incorrect hard-tier candidates pass with 10x fuel; sensitivity only, the
  frozen grades stand).
* **Usage:** 1,871 native calls across the three measured tiers (repair: Codex 288, Claude 287,
  Google 288; implementation: 192 each; mid: 144 each). One repair-tier Claude call ended without
  usage counters and keeps its full reservation; all other usage is known.

What the data does not show is that pairing hurts: every interval includes zero or small
positive values. The supported statement is that pairing gives no meaningful benefit (upper
bound +6.5 pp), and that on easy-to-mid tasks one unplanned call was as accurate at about half
the tokens.

## Repository layout

```
README.md                 this file
CHANGES_FROM_ORIGINAL.md  what differs from the original working copy and why
pyproject.toml            package metadata and pinned dependencies
requirements-lock.txt     exact environment used for the clean-clone check
src/ai4swe/               the harness (compact plan/code campaign and its dependencies)
  compact_campaign.py       plan, queue runner, grading, export (CLI: python -m ai4swe compact ...)
  compact_store.py          SQLite queue: claims, settlement, budgets, concurrency
  compact_worker.py         one native call per process, permit and ledger
  compact_daemon.py         finite background loop for the daily window
  compact_protocol.py       system prompts, JSON schemas, decoding (the experiment prompts)
  compact_tasks.py          repair / implementation / mid task builders
  mid_cases.py, reasoning_cases.py, measurement_tasks.py   oracles and case generators
  compact_audit.py          native-event audit (denied vs. executed tool use)
  compact_analysis.py       matched contrasts written by the runner
  sandbox.py, sandbox_worker.py, grading.py   read-only WASI grading
  subscriptions.py, vm_clients.py, vm*.py, assets/   CLI adapters and the account VM
prompts/                  exact system prompts, schemas, CLI argv, real example requests
tasks/                    every graded task definition (incl. private cases)
data/                     per-campaign plans, CSVs, results, notes, analyses (+ data dictionary)
outputs/                  every request, plan, module and usage counter (JSONL.gz per campaign)
docs/                     study plan, mid-tier pre-registration, VM setup notes
scripts/                  analysis, re-grading, prompt generation, output extraction
tools/                    the one-off export from the raw runtime folders (provenance)
tests/                    offline tests (queue, budgets, tasks, prompts, data, WASI grading)
report/                   final report (LaTeX and PDF)
```

## Reproduce from a clean clone

Requires Python 3.11 or newer. No model, VM or account is needed for anything in this section.

**Windows (PowerShell)**

```powershell
git clone https://github.com/Peter-Greek/ai4swe-pairs
cd ai4swe-pairs
py -3.12 -m venv .venv            # or: C:\path\to\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[sandbox,dev]"
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe scripts\analyze_compact.py data\compact-mid-measurement-20261128 data\compact-implement-measurement-20261128-v2 data\compact-measurement-20261124-v2 --out .
```

**macOS / Linux**

```sh
git clone https://github.com/Peter-Greek/ai4swe-pairs
cd ai4swe-pairs
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[sandbox,dev]"
.venv/bin/python -m pytest
.venv/bin/python scripts/analyze_compact.py data/compact-mid-measurement-20261128 \
    data/compact-implement-measurement-20261128-v2 data/compact-measurement-20261124-v2 --out .
```

What this does:

* `pytest` runs the offline tests: queue, budget and quota invariants, recovery without replay,
  task builders vs. the committed task files, prompts vs. code, data consistency, and the
  regeneration of the published analysis. Tests marked `wasi` (task self-checks and re-grading in
  the sandbox) are **skipped with a reason** until the sandbox is prepared.
* `analyze_compact.py` writes `analysis.md` / `analysis.json`. `analysis.md` is identical to
  `data/compact-mid-measurement-20261128/analysis-all-tiers.md` (a test checks this).

**Grading sandbox (optional, needs internet once).** Downloads the pinned CPython-WASI build
(about 15 MB, from GitHub, SHA-256 checked) into `~/.cache/ai4swe-sandbox` and compiles it with
the pinned Wasmtime. After that the `wasi` tests run, and stored candidates can be re-graded:

```sh
python -m ai4swe sandbox prepare
python -m ai4swe sandbox self-test                              # isolation probes, no model
python -m pytest                                                # now includes the WASI tests
python scripts/regrade.py data/compact-mid-measurement-20261128 --first 5
python scripts/regrade.py data/compact-implement-measurement-20261128-v2 --failed
python scripts/regrade_fuel.py data/compact-implement-measurement-20261128-v2 --multiplier 10 --out fuel.json
```

`regrade.py` grades the stored module exactly as the controller did and compares each group's
pass/fail and passed-case count with the frozen result (exit 1 on any difference). The
Wasmtime fuel count varies by about 0.1% between runs, so it is reported, not compared. The
sandbox's resource job limits are Windows-specific; on macOS/Linux the WASI limits still apply,
but this path was only exercised on Windows.

Other scripts: `python scripts/generate_prompts.py --check` (prompts match the code) and
`python scripts/extract_outputs.py <campaign> --out extracted/` (one folder per workflow).

## Live campaigns (not reproducible from a clone)

Collecting new data needs the prepared Ubuntu account VM (`python -m ai4swe vm ...`, see
[`docs/vm-setup.md`](docs/vm-setup.md)) with signed-in Codex, Claude Code and Antigravity CLIs on
their subscriptions, plus the WASI sandbox. The runtime state goes to
`~/AppData/Local/AI4SWE/campaigns/` (also on non-Windows systems). Each measured campaign was
run with a separate calibration; commands as reconstructed from the frozen plans (`repeats`,
`tier`, `data_role`, initial window); the daemon command line is the one recorded in
`windows-task.json`:

```sh
python -m ai4swe compact prepare --output experiments/compact-calibration-20261124-v2 --calibration --repeats 1 --tier repair
python -m ai4swe compact prepare --output experiments/compact-measurement-20261124-v2 --repeats 3 --tier repair
python -m ai4swe compact prepare --output experiments/compact-implement-calibration-20261128-v2 --calibration --repeats 1 --tier implement --initial-minutes 60
python -m ai4swe compact prepare --output experiments/compact-implement-measurement-20261128-v2 --repeats 2 --tier implement --initial-minutes 480
python -m ai4swe compact prepare --output experiments/compact-mid-calibration-20261128 --calibration --repeats 1 --tier mid --initial-minutes 60
python -m ai4swe compact prepare --output experiments/compact-mid-measurement-20261128 --repeats 4 --tier mid --initial-minutes 480

# run the calibration, then the measurement, inside the allowed windows (finite; exits when done):
python -m ai4swe compact daemon --output experiments/<measurement> --calibration-output experiments/<calibration>
python -m ai4swe compact status --output experiments/<campaign>    # read-only
python -m ai4swe compact report --output experiments/<campaign>    # export CSV/JSON/Markdown
python -m ai4swe compact stop   --output experiments/<campaign>    # persistent STOP file
```

The default deadline in `compact_campaign.prepare` is the study's cutoff (2026-12-02 16:00 UTC).
A new campaign must pass `--deadline` (timezone-aware, at most 11 days ahead). The trimmed
package also has a different source hash from the frozen campaigns (see
`CHANGES_FROM_ORIGINAL.md`). The committed data cannot be resumed; it is the record of what ran.

## Data and outputs

* [`data/README.md`](data/README.md): campaign folders and the columns of `trials.csv` and
  `calls.csv`, result JSON fields, statuses and failure kinds, and what `known_tokens`,
  `active_seconds`, `usage_complete` and `charge` mean.
* [`outputs/README.md`](outputs/README.md): one JSONL.gz record per workflow (960 measured plus
  15 calibration) with both requests (system prompt plus user packet), the returned plan and
  module, raw reply text, native usage counters (input/output/cache tokens, turns, seconds),
  requested model and effort, CLI attestation and the outcome.
* [`prompts/README.md`](prompts/README.md) and [`tasks/README.md`](tasks/README.md).

## Limitations

* Small task space: 4 families per tier and 36 task instances in total. Hidden cases within an
  instance and conditions sharing an instance are not independent samples.
* The repair and mid tiers are near ceiling, which limits their power. The pooled
  pre-registered test is the primary claim; the repair and implementation analyses were not
  pre-registered.
* Model-plus-CLI configurations behind mutable subscription aliases: wrappers, effort names,
  tokenizers and hidden sampling settings differ across vendors and may change. Results are not
  rankings of raw models.
* The planner sees the same contract as the coder; plans are capped at 1,200 characters. Other
  pairing protocols (iteration, review, tests) were not studied.
* Hard-tier portfolio results depend on the fixed WASI compute budget, which the contract did
  not state; strict and 10x-fuel outcomes are reported separately.
* One machine (Windows 10, Ubuntu VM), one collection window per tier, no dollar costs
  (subscriptions), one unknown-usage call.

## AI disclosure

Course policy requires naming the AI tools, models and prompts used.

* **Development.** The harness, tests, analysis scripts and documentation were developed with AI
  coding agents: OpenAI Codex and Anthropic Claude Code, directed and reviewed by the author.
  This repository (code selection, data export, data dictionary, clean-clone checks and this
  README) was assembled by Claude Opus 5.5 in Claude Code from the original working copy. The
  study design decisions, the pre-registration and the interpretation are the author's.
* **Subject models.** GPT-6 Luna (`gpt-6-luna`, Codex CLI), Claude Haiku 5.5
  (`claude-haiku-5-5`, Claude Code CLI) and Gemini 4 Hydrogen (`gemini-4-hydrogen`, Antigravity
  CLI), at low and medium effort, used through personal subscriptions.
* **Experiment prompts.** The exact system prompts, schemas and CLI invocations are in
  [`prompts/`](prompts/README.md), and every request actually sent is in `outputs/`.
* No model supervised or graded the runs. Grading is deterministic (oracle-checked cases in WASI).
