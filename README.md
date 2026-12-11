# ai4swe-pairs: does a second model help? Leader/worker LLM pairs on coding and browser tasks

CSCI 680 (AI for Software Engineering), William & Mary, Fall 2026. Term project by
Panagiotis Hairatidis.

* Final report (IEEE format): [`report/Hairatidis-CSCI680-Final-Report.pdf`](report/Hairatidis-CSCI680-Final-Report.pdf)
* Plain-language findings summary: [`report/Hairatidis-CSCI680-Findings-Summary.pdf`](report/Hairatidis-CSCI680-Findings-Summary.pdf)

This repository contains the automated harness, the exact prompts and task definitions, the model requests
and responses, the pre-registrations, and the data and analysis behind the report.

## Research questions

Agent frameworks often split work between a **leader** model that plans or directs and a **worker** model
that writes the code or operates the browser. Given the same task, limits and grader:

1. Does a pair of small models succeed more often than the worker alone (solo)?
2. Which role matters more for success, the planner or the coder?
3. Is a plan worth its cost compared with a single direct call?
4. Does a much stronger leader (Claude Opus 5.5) help on tasks the small models usually fail?

## The study in one table

Ten campaigns ran between November 24 and December 8, 2026: 1,696 workflows, 1,678 valid, 1,435 passed and
92.0 million known tokens. Seven designs were pre-registered by hash before their first model call.

| campaign | dates | domain | workflows | valid | passed | folder |
| --- | --- | --- | ---: | ---: | ---: | --- |
| Repair tier | Nov 24-28 | coding | 432 | 432 | 401 | `data/compact-measurement-20261124-v2` |
| Implementation tier | Nov 28 | coding | 288 | 288 | 239 | `data/compact-implement-measurement-20261128-v2` |
| Mid tier (pre-registered) | Nov 28 | coding | 240 | 240 | 235 | `data/compact-mid-measurement-20261128` |
| Browser measurement (UI-2) | Dec 4 | browser | 80 | 77 | 71 | `experiments/ui-browser-measurement-20261204` |
| Opus-planner coding tier | Dec 4 | coding | 256 | 256 | 230 | `experiments/coding-opus-tier-20261204` |
| Coding frontier 1 (screen) | Dec 6 | coding | 126 | 123 | 95 | `experiments/coding-frontier-tier-20261205` |
| Coding frontier 2 (screen + re-screen) | Dec 6-7 | coding | 120 | 117 | 56 | `experiments/coding-frontier2-tier-20261206` |
| Coding frontier 2 (measurement) | Dec 7 | coding | 64 | 64 | 30 | `experiments/coding-frontier2-tier-20261206` |
| Browser frontier UI-3 (screen) | Dec 7-8 | browser | 45 | 45 | 44 | `experiments/browser-frontier-tier-20261207` |
| Browser frontier UI-4 (screen) | Dec 8 | browser | 45 | 36 | 34 | `experiments/browser-frontier-ui4-20261208` |

Every number in the report and in this README comes from [`report/study_numbers.py`](report/study_numbers.py),
which names the analysis file each value was read from.

## Headline results

Intervals are 95% percentile bootstrap intervals over task instances (the independent unit; 4,000 seeded
resamples, stratified by tier when pooled). "Pair vs. solo" compares each pair with the same worker alone on
the same task instance.

| contrast | where | estimate | 95% CI | instances |
| --- | --- | ---: | --- | ---: |
| Small planner, small coder (pre-registered primary) | coding, 3 tiers, 960 workflows | +1.9 pp | [-3.2, +7.4] | 36 |
| Small planner, small coder | harder coding (Opus tier) | -2.1 pp | [-7.3, +4.2] | 16 |
| Small or Opus leader, small worker (pre-registered) | browser forms (UI-2) | -8.3 pp | [-18.8, 0.0] | 16 |
| Opus planner, small coder (pre-registered) | harder coding (Opus tier) | -4.2 pp | [-14.6, +6.2] | 16 |
| Opus planner, small coder (pre-registered) | frontier coding, SQL engine family | +25.0 pp | [+8.3, +33.3] | 4 |
| All small pairs, pooled | coding and browser | 0.0 pp | [-4.6, +4.7] | 52 |

* **Pairs of small models matched the worker alone but did not beat it.** The pre-registered coding upper
  bound (+6.5 pp, one-sided 95%) is below the +10 pp margin, so a useful benefit is ruled out. On browser
  forms the pairs were worse.
* **The coder matters more than the planner.** The coder explained 77% (repair) and 36% (implementation) of
  the variance in success between the 36 model combinations; the planner explained 4% and 17%.
* **A plan costs about twice the tokens and bought nothing on the mid tier.** Direct single calls passed 48/48
  with a median of 10,564 tokens per workflow, against 97.9% at 20,862 (solo plan + code) and 17,609 (pairs).
* **A strong leader helped in one place only.** Opus as planner helped on the hard SQL engine family
  (frontier 2), and plans written by the other small models helped there about as much.
* **Hard browser tasks were hard to build.** Two frontier browser designs (UI-3, UI-4) could not be made hard
  enough for the fast models to fail, so no browser family qualified for a frontier measurement.

## Harness and design (short)

* **Subject configurations.** GPT-6 Luna (`gpt-6-luna`, Codex CLI), Claude Haiku 5.5 (`claude-haiku-5-5`,
  Claude Code) and Gemini 4 Hydrogen (`gemini-4-hydrogen`, Antigravity CLI) as the small models, at low and
  medium reasoning effort; Claude Opus 5.5 (`claude-opus-5-5`, Claude Code) as the strong leader from
  December 4. These are model-plus-CLI configurations behind subscription aliases, not raw models.
* **Coding pipeline.** Exactly two native completions per workflow and no repair loop: the planner returns a
  JSON plan (at most 1,200 characters are passed on), the coder returns the complete module as JSON. Direct
  workflows make one coding call without a plan.
* **Browser pipeline.** Tasks run on a synthetic multi-page business site in a fresh VM with no internet.
  Chromium renders the page, and the model sees a semantic view (page text and up to 120 labelled controls)
  and acts with three JSON actions (observe, click, fill). In a pair the leader instructs, the worker acts
  and reports, and the leader decides when the task is done. An oracle on the host reads the site's saved
  state and checks every required field.
* **Isolation.** The CLIs run inside an Ubuntu VM with a fresh home directory per call, memory off, inline task
  data only and native file/shell tools disabled or denied for coding. Returned code is never imported by
  host Python: it is graded in a read-only WASI sandbox (CPython 3.15.2 for WASI in Wasmtime 50.0.1, no
  network, no writable mounts, fixed fuel/memory/output limits) against public examples and hidden cases.
* **Accounting.** A durable SQLite queue claims and settles each stage once, enforces concurrency and
  per-provider request/token caps with worst-case reservations, and never replays a call without terminal
  usage counters. No LLM supervised or graded the runs.
* **Frontier procedure.** A screen on calibration instances sorts task families into bands with a rule fixed
  in advance: families Opus fails entirely are dropped, and the fast models' passes (out of 9 for coding, 6
  for browser) mark a family as too easy, medium or hard. Only medium and hard families are measured on new
  instances.

Designs and pre-registrations: [`docs/compact-study-plan.md`](docs/compact-study-plan.md),
[`docs/mid-tier-preregistration.md`](docs/mid-tier-preregistration.md),
[`docs/ui2-browser-preregistration.md`](docs/ui2-browser-preregistration.md),
[`docs/opus-tier-preregistration.md`](docs/opus-tier-preregistration.md),
[`docs/frontier-tier-preregistration.md`](docs/frontier-tier-preregistration.md),
[`docs/frontier2-preregistration.md`](docs/frontier2-preregistration.md) (with
[`docs/frontier2-amendment-1.md`](docs/frontier2-amendment-1.md)),
[`docs/browser-frontier-preregistration.md`](docs/browser-frontier-preregistration.md) and
[`docs/browser-frontier-ui4-preregistration.md`](docs/browser-frontier-ui4-preregistration.md).
Each campaign folder has a `review.md` or `README.md` written during the run.

## Repository layout

```
README.md                 this file
CHANGES_FROM_ORIGINAL.md  what differs from the original working copy and why
pyproject.toml            package metadata, pinned dependencies and extras
requirements-lock.txt     exact environment of the November clean-clone check
src/ai4swe/               the harness: coding campaigns, browser tasks and graders, VM, sandbox, CLI adapters
prompts/                  exact system prompts, schemas, CLI argv, real example requests (coding tiers)
tasks/                    every graded coding task definition, incl. private cases
                            repair/ implement/ mid/ (November), opus/ frontier1/ frontier2/ (December)
data/                     November coding campaigns: plans, CSVs, results, notes, analyses (+ data dictionary)
experiments/              December campaigns (one folder each, see below)
outputs/                  every coding request, plan, module and usage counter (JSONL.gz per campaign stage)
docs/                     study plans, pre-registrations, amendments, VM setup and design notes
scripts/                  analysis, re-grading, prompt generation, output extraction
tools/                    exports that built data/, experiments/ and outputs/ (provenance), follow-up reports
tests/                    offline tests and reference solutions (fixtures/)
configs/                  example study configurations of the earlier batch harness
report/                   final report and summary: PDFs, LaTeX, numbers, figure and table scripts
```

### `experiments/` (December)

| folder | what it holds |
| --- | --- |
| `ui-tasks-v2-20261202` | Browser task redesign (UI-2), pilot runs (`pilot.tar.gz`), readiness self-tests |
| `ui-browser-measurement-20261204` | UI-2 measurement: plan, pre-registration, `trials.csv`, `analysis.md`, `review.md`, run transcripts (`runs.tar.gz`) |
| `coding-opus-tier-20261204` | Opus-planner tier: calibration and measurement (plan, results, `trials.csv`, `calls.csv`, analysis, review) |
| `browser-modality-audit-20261205` | Audit of how the browser worker observed pages |
| `coding-frontier-tier-20261205` | Frontier 1 screen: results, band decision, screen analysis, review |
| `results-analysis-20261205` | Exploratory cross-campaign analysis (item analysis, correlations, figures) |
| `coding-frontier2-tier-20261206` | Frontier 2 screen, Haiku re-screen, measurement on the SQL engine family, amendment, review |
| `browser-visual-pilot-20261206` | Pilot of the screenshot-based browser view |
| `haiku-probe-20261207` | Exploratory probe of Haiku's output allowance (chose the frontier 2 measurement cap) |
| `browser-frontier-tier-20261207` | UI-3 browser frontier screen and band decision |
| `browser-frontier-ui4-20261208` | UI-4 (harder redesign) screen and band decision |

Packing: browser run folders (`runs/`, `pilot/`, `readiness/self-test*/`) are stored as `.tar.gz` archives
whose member paths start at the campaign folder, so every archive unpacks with
`tar -xzf <archive> -C <campaign folder>`. Each stage's frozen package snapshot (`protocol/source/`) is
stored once per campaign as `frozen-sources/<hash>.tar.gz`; the stage keeps a `protocol/source.txt` pointer.
Browser screenshots and queue databases are not published (see "What is not here").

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

* `pytest` runs the offline tests: queue, budget and quota invariants, recovery without replay, task builders
  and oracles vs. reference solutions, browser task generators and graders, prompts vs. code, committed-data
  consistency, and the regeneration of the published November analysis. Tests that execute code in the WASI
  sandbox are **skipped with a reason** until the sandbox is prepared (below). Tests marked `integration`
  (live VM, browsers) are deselected by default. Checked on a fresh clone (Windows 10, Python 3.12, clean
  home directory, Dec 11, 2026): 743 passed and 148 skipped in about 5 minutes without the sandbox; with
  the sandbox prepared, 889 passed in about 17 minutes, and the remaining 2 are skipped until the `vm`
  extra is installed and the UI-4 run archive is unpacked.
* `analyze_compact.py` writes `analysis.md` / `analysis.json`. `analysis.md` is identical to
  `data/compact-mid-measurement-20261128/analysis-all-tiers.md` (a test checks this).

**December analyses.** These rewrite the committed analysis files in place; `git diff` shows any difference.

```sh
# Opus-planner tier (pre-registered primary and secondaries)
python scripts/analyze_opus_tier.py experiments/coding-opus-tier-20261204/measurement

# Browser campaigns: unpack the run transcripts, then analyze
tar -xzf experiments/ui-browser-measurement-20261204/runs.tar.gz -C experiments/ui-browser-measurement-20261204
python experiments/ui-browser-measurement-20261204/tools/analyze.py
tar -xzf experiments/browser-frontier-tier-20261207/screen/runs.tar.gz -C experiments/browser-frontier-tier-20261207
python experiments/browser-frontier-tier-20261207/tools/analyze.py screen
tar -xzf experiments/browser-frontier-ui4-20261208/screen/runs.tar.gz -C experiments/browser-frontier-ui4-20261208
python experiments/browser-frontier-ui4-20261208/tools/analyze.py screen
```

* The Opus-tier analysis and the UI-4 screen analysis reproduce the committed files exactly.
* UI-2: `trials.csv` and the browser estimates reproduce exactly; the pooled coding-and-browser estimate
  needs the coding queue databases, which are not published, so the rerun writes `pooled_error` in its
  place. The committed `analysis.json` keeps the original value (0.0 pp [-4.6, +4.7]).
* UI-3 never had a committed `analysis.json` (its band decision is `bands.json`); the rerun gives the screen
  table of the report (Hydrogen 15/15, Haiku 14/15, Opus 15/15).
* The frontier coding screen and measurement analyses (`screen-analysis/`, `measurement-analysis/`) read the
  raw CLI event streams to separate output-allowance failures, and those streams are not published, so
  their committed outputs are kept as produced. Their inputs (`trials.csv`, `results/`, `outputs/`) are all
  here.

**Report figures and tables.**

```sh
python -m pip install "matplotlib==3.11.2"
python report/make_figures.py      # writes report/figures/*.pdf and *.png from report/study_numbers.py
python report/make_tables.py       # writes the campaign table for both LaTeX documents
```

The rebuilt PNGs are identical to the committed ones; the figure PDFs differ only in their creation date.
The LaTeX sources are `report/ieee/paper.tex` (IEEEtran) and `report/summary/summary.tex`; any TeX
distribution with IEEEtran builds them (the PDFs here were built with Tectonic). The figures use Arial and
fall back to another sans-serif font where Arial is missing.

**Grading sandbox (optional, needs internet once).** Downloads the pinned CPython-WASI build (about 15 MB,
from GitHub, SHA-256 checked) into `~/.cache/ai4swe-sandbox` and compiles it with the pinned Wasmtime. After
that the sandbox tests run, and stored candidates can be re-graded:

```sh
python -m ai4swe sandbox prepare
python -m ai4swe sandbox self-test                              # isolation probes, no model
python -m pytest                                                # now includes the sandbox tests
python scripts/regrade.py data/compact-mid-measurement-20261128 --first 5
python scripts/regrade.py data/compact-implement-measurement-20261128-v2 --failed
python scripts/regrade_fuel.py data/compact-implement-measurement-20261128-v2 --multiplier 10 --out fuel.json
```

`regrade.py` grades the stored module exactly as the controller did and compares each group's pass/fail and
passed-case count with the frozen result (exit 1 on any difference). The Wasmtime fuel count varies by about
0.1% between runs, so it is reported, not compared. The sandbox's resource job limits are Windows-specific;
on macOS/Linux the WASI limits still apply, but this path was only exercised on Windows.

Other scripts: `python scripts/generate_prompts.py --check` (prompts match the code) and
`python scripts/extract_outputs.py <campaign> --out extracted/` (one folder per workflow).

## Live campaigns (not reproducible from a clone)

Collecting new data needs the prepared Ubuntu account VM (`python -m ai4swe vm ...`, see
[`docs/vm-setup.md`](docs/vm-setup.md)) with signed-in Codex, Claude Code and Antigravity CLIs on their
subscriptions, the WASI sandbox, and for browser campaigns the `tools` extra (Playwright). The runtime state
goes to `~/AppData/Local/AI4SWE/campaigns/` (also on non-Windows systems).

November coding tiers, as reconstructed from the frozen plans:

```sh
python -m ai4swe compact prepare --output experiments/compact-measurement-20261124-v2 --repeats 3 --tier repair
python -m ai4swe compact prepare --output experiments/compact-implement-measurement-20261128-v2 --repeats 2 --tier implement --initial-minutes 480
python -m ai4swe compact prepare --output experiments/compact-mid-measurement-20261128 --repeats 4 --tier mid --initial-minutes 480
python -m ai4swe compact daemon --output experiments/<measurement> --calibration-output experiments/<calibration>
python -m ai4swe compact status --output experiments/<campaign>    # read-only
python -m ai4swe compact report --output experiments/<campaign>    # export CSV/JSON/Markdown
python -m ai4swe compact stop   --output experiments/<campaign>    # persistent STOP file
```

December campaigns were driven by the per-campaign `tools/` folders (for example
`experiments/browser-frontier-ui4-20261208/tools/pipeline.py`) and the recorded `*-driver.out` /
`*-driver-log.jsonl` files show every step. A new campaign must pass `--deadline` (timezone-aware, at most 11
days ahead), and the package's source hash differs from the frozen campaigns (see
`CHANGES_FROM_ORIGINAL.md`). The committed data cannot be resumed; it is the record of what ran.

## Data and outputs

* [`data/README.md`](data/README.md): November campaign folders and the columns of `trials.csv` and
  `calls.csv`, result JSON fields, statuses and failure kinds, and what `known_tokens`, `active_seconds`,
  `usage_complete` and `charge` mean. The December coding campaigns use the same files and columns.
* [`outputs/README.md`](outputs/README.md): one JSONL.gz record per workflow with both requests (system prompt
  plus user packet), the returned plan and module, raw reply text, native usage counters, requested model
  and effort, CLI attestation and the outcome.
* [`prompts/README.md`](prompts/README.md) and [`tasks/README.md`](tasks/README.md).

### What is not here

* SQLite queue databases, permits (nonces), raw CLI event streams (`native.json`, which carry session ids),
  worker stdout/stderr and Windows task definitions (machine and account names).
* Browser screenshots (`screens/` folders). The browser transcripts, actions, grades and ledgers are kept.
* Absolute paths of the author's machine were replaced by `<project>`, `<course-folder>`, `%LOCALAPPDATA%`,
  `%USERPROFILE%` or `pytest-of-<user>`. This changes the bytes of a few hashed plan files, so their
  recorded `plan_hash` no longer verifies; all other content is unchanged.

## Limitations

* Small task spaces: 4 families per early tier and 4 instances per measured family later. Hidden cases within
  an instance and conditions sharing an instance are not independent samples.
* The early tiers and both browser frontier designs are near ceiling, which limits their power. The frontier
  SQL engine result rests on one family and 4 instances.
* Model-plus-CLI configurations behind mutable subscription aliases: wrappers, effort names, tokenizers and
  hidden sampling settings differ across vendors and may change. Results are not rankings of raw models.
* The planner sees the same contract as the coder and plans are capped. Iteration, review and tests between
  the roles were not studied.
* One machine (Windows 10 host, Ubuntu VM), one collection window per campaign, no dollar costs
  (subscriptions). Google quota exhaustion removed 9 Hydrogen rows from UI-4.

## AI disclosure

Course policy requires naming the AI tools, models and prompts used.

* **Development.** The harness, tests, analysis scripts and documentation were developed with AI coding agents:
  OpenAI Codex and Anthropic Claude Code (Claude Opus 5.5), directed and reviewed by the author. The December
  campaigns, their analysis, the report figures and this repository's export were done with Claude Code
  (Claude Opus 5.5) on the author's instructions. The study questions, the decisions recorded in the
  pre-registrations and the interpretation are the author's.
* **Report.** Claude Code (Claude Opus 5.5) helped draft the report and summary from the stored analyses and
  made the figures; the author's prompts are quoted in the report's AI disclosure section.
* **Subject models.** GPT-6 Luna, Claude Haiku 5.5, Gemini 4 Hydrogen and Claude Opus 5.5 through their
  native CLIs on subscriptions.
* **Experiment prompts.** The coding plan and code prompts are in `src/ai4swe/compact_protocol.py` (rendered
  with schemas and CLI invocations in [`prompts/`](prompts/README.md)); the browser leader and worker prompts
  are in `src/ai4swe/prompts.py`. Every coding request actually sent is in `outputs/`, and the browser
  requests are in the run transcripts.
* No model supervised or graded the runs. Grading is deterministic (oracle-checked cases in WASI, saved site
  state for browser tasks).
