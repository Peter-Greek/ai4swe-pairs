# Deadline study: compact coding repairs

Revised November 24, 2026. Target: complete collection by **December 2, 11AM
Eastern**, leaving December 2–4 for analysis, report and a reproducible submission.
The primary study is coding. The existing isolated browser/desktop harness stays
available as a separate demonstration; the larger-model and three-domain
factorials are deferred.

## Question and fixed design

Does splitting planning and implementation between small model configurations
improve correctness for a given amount of context and active time? Does the
planner's effort change that result?

Use Luna, Haiku and Hydrogen, each at low and medium effort. The complete 6×6
planner/coder matrix has 36 conditions: six same-configuration solo diagonals,
six same-model mixed-effort controls, and 24 ordered cross-model combinations.
Four task families produce **144 workflows for one complete pass**. Three
prespecified faulty variants per family give **432 workflows**, at most **864
native completions**. Reversing roles is a separate condition. Prioritize
first-pass queued stages; unavailable accounts can leave gaps while other
accounts progress to later variants. Preserve incomplete data at the
fixed deadline instead of implying full coverage.

Each workflow has the same two stages and no repair loop:

1. The planner receives the contract, complete faulty module and public examples,
   and returns a short implementation plan as JSON.
2. The coder receives the same task and that trial's plan, and returns the complete
   repaired module as JSON. The trusted controller saves it and grades it in WASI.

The same model performs both stages for a solo. Failed planning ends a workflow;
it is not resampled. Failed grading stays a failure. Planning messages are short
decisions, not requested private chains of thought. Every external completion
and internal CLI formatting turn is counted.

## Tasks and fair comparisons

The four repair families are portfolio selection, fuel/coupon routing, an
idempotent transfer ledger and package dependency resolution. Each starts from
a trusted fixture with deliberately introduced semantic bugs. This is a smaller
repair task than the previous blank-module algorithm implementation, while
retaining constraints, interactions and edge cases that need reasoning.

There are three distinct faulty modules per family. Every condition in a repeat
gets the same faulty module and matched private cases. All reference repairs
pass and all faulty variants fail the real WASI grader in offline validation.
Calibration uses a separate six-solo routing set and different private seed.
Calibration outcomes are not pooled with measurement and algorithmic success
is not an admission gate. A verified code response and safety checks establish
that the pipeline can run; incorrect model answers remain observable.

Reports compare each condition against the coder's matched solo and, for
cross-model planners, the coder's own planner at the same planner effort. The
mixed-effort controls distinguish a planner-identity change from an effort
change. Match by task/variant, retain failures, and report coverage beside
success, time and context. The automatic paired differences are descriptive.
There are only four task families; hidden cases and variants are not independent
research samples. Avoid strong significance or general benchmark claims.

The native CLI wrappers are fixed within the study, but differ across vendors.
This measures model-plus-CLI configurations, not unconfounded raw models.
Effort names and tokenizers are not equivalent across providers; aliases may
also move. Record requested model, effort, executable/version/bridge hashes,
native turns, reported input/output/cache counters and current host hardware.
Use success and active time alongside normalized context, not a single token
ranking. Subscription usage has no attributable per-call dollar cost.

## Automatic execution and accounting

The local `compact` runner owns a durable SQLite queue outside OneDrive. Each
stage is atomically claimed and settled once. A saved plan is reused only for
its own unfinished coding stage. A terminal native envelope can be recovered
without inference; the original ledger is preserved and a recovery receipt is
written. An uncertain dispatched request is never replayed and keeps its full
token reservation. After verified unit cleanup, the first transport uncertainty
defers that account for an hour and allows only fresh cells; a second requires
attention. This prospective policy does not reset any historical unknown usage.

There are at most two concurrent native calls globally and one per provider
account. Daily caps are 90 requests/2M normalized tokens per provider; campaign
caps are 300 requests/8M per provider. Full worst-case reservations are required
before a call. Codex stops admitting work at 80% reported used quota; all clients
must attest subscription-only routing and disabled paid overflow. Quota or
authentication unavailability defers metadata checks for at least 30 minutes.
No language model supervises a finished workflow or polls the queue.

The initial bounded window runs immediately. Subsequent collection is **3–11AM
Eastern** through the December 2 cutoff. A hidden finite daemon keeps the host
system awake while leaving the display free to sleep; it stops idle owned VMs.
A limited-user Windows task, when registration succeeds, adds daily wake and
logon recovery. It requires the user to remain logged into Windows. It cannot
power on a shut-down PC. Source changes, billing ambiguity, runtime drift or an
unverified execution event block further delivery. Automatic report export runs
locally every 30 seconds; account metadata checks use 30-minute or reset-based
backoff. These intervals consume no supervising AI tokens.

## Isolation and limits

Native CLIs execute only in the existing accelerated account VM. They receive
fresh isolated homes, memory off, inline current-task data, no other attempt
files and no native file/shell/browser tools. The sole allowed Claude tool is
its in-memory structured-output formatter. An exact attested permission denial
is a failed trial; successful or unverified native execution halts collection.
No candidate code is imported by host Python. The controller grades in WASI
without network access or writable host mounts. Existing VM host/LAN controls
and host-boot ownership checks remain in force. This is layered containment,
not a claim that a networked credential-bearing VM is invulnerable.

Each stage has a 240-second native runtime limit; each workflow has 480 seconds
active time and 300K observed normalized tokens. Shared declared context is
65,536 and both planning/coding output allowances are 6,144 tokens. CLI formatting can
consume up to three native turns; conservative reservation includes each turn's
context, output and 32,768 overhead. Candidates receive controller-owned public
and private grading even if the model would not ask for tests. No loop or
per-task harness adjustment is allowed after measurement starts.

## Delivery plan and operations

- November 24–25: freeze protocol, run six separate calibration solos, start the
  first balanced pass; verify automatic saving and quota deferral.
- November 25–29: unattended collection, first 144 workflows before later
  variants; inspect only meaningful failures or a report, without an LLM call
  on every completion.
- November 30–December 1: continue bounded collection, draft methods and threats,
  review coverage and descriptive matched results.
- December 2, 11AM: hard collection cutoff; preserve missing cells and unknown
  usage; finalize data tables and reproducibility checks.
- December 2–4: write results/discussion, package source snapshots, data dictionary,
  sandbox evidence and commands; validate the submission artifacts.

From the project directory, replace the example output with the actual frozen
campaign directory:

```powershell
.venv/Scripts/python.exe -m ai4swe compact status --output experiments/compact-measurement-20261124-v2
.venv/Scripts/python.exe -m ai4swe compact report --output experiments/compact-measurement-20261124-v2
.venv/Scripts/python.exe -m ai4swe compact stop --output experiments/compact-measurement-20261124-v2
```

`status` is read-only; `report` exports CSV, JSON, matched contrasts and Markdown.
`stop` sets a persistent STOP file. Do not remove it and retry uncertain calls.
The local daemon or `compact auto` resumes only untouched stages under the same
frozen source. The [previous coding protocol](prospective-coding-study.md), its
15 completed holdout workflows and earlier pilots remain separate cohorts.

Official transport references: [Claude headless](https://code.claude.com/docs/en/headless)
(bare mode is unsuitable for this subscription-authenticated path),
[Antigravity headless](https://antigravity.google/docs/cli/headless/), and
[Python IANA time zones](https://docs.python.org/3/library/zoneinfo.html)
(Windows uses the pinned `tzdata` package).
