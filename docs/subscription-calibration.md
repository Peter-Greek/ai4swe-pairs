# Subscription-only calibration

The November 16 user-directed pilot uses installed account clients, low effort,
serial calls and the same fixed-role controller/WASI task environments. It does
not load local models. The completed overnight cold-load dataset is preserved.

| Route | Requested model | Access policy |
| --- | --- | --- |
| Claude Code | `claude-haiku-5-5`, low | `claude.ai` subscription; extra usage must be organization-disabled |
| Google Antigravity | `gemini-4-hydrogen-low` | Signed-in native client; `useG1Credits:false` session override |
| Codex | `gpt-6.1-terra`, low | ChatGPT personal subscription; no credit balance and at least 20% quota headroom |

Hydrogen is Google's current fast family following Flash. The initial npm Codex
0.150.1 client rejected Terra and listed only older models. The desktop-bundled
0.169.0-alpha.11.1 client lists GPT-6.1 Terra for the same signed-in account.
The adapter now prefers that active desktop runtime; the earlier account-wide
unavailability diagnosis was incorrect. Catalog/auth checks and 119 focused
tests passed at that metadata-only stage. Subsequent real Terra tests passed
all six workflows across four coding tasks; the repeated-task mean was 49.49 s.
See the [Terra review](../experiments/subscription-terra-coverage-20261116/review.md).
There is no model substitution or API fallback. Claude initially needed the user to
sign in with `claude auth login`; its subsequent smoke attested Haiku 5.5.
See the [runtime correction evidence](../experiments/codex-runtime-correction-20261116/verification.json).

## Commands

Use the project's `.venv\Scripts\python.exe` from the project directory:

```powershell
# Metadata, binary/auth/routing checks and a frozen plan. Sends no inference.
.venv\Scripts\python.exe -m ai4swe calibrate prepare --output experiments/NEW_SESSION --providers haiku hydrogen --tasks code-clamp code-intervals --repeats 2

# Explicitly run a smoke and four solo trials per provider, serially.
.venv\Scripts\python.exe -m ai4swe calibrate run --output experiments/NEW_SESSION

# Another terminal can observe or stop the same execution.
.venv\Scripts\python.exe -m ai4swe calibrate status --output experiments/NEW_SESSION
.venv\Scripts\python.exe -m ai4swe calibrate stop --output experiments/NEW_SESSION
.venv\Scripts\python.exe -m ai4swe calibrate report --output experiments/NEW_SESSION
```

`calibrate smoke` runs only the startup smoke in a fresh prepared session.
Execution is single-use: it never resubmits an attempted session. Use a separate
cohort for a reviewed implementation change, retaining the original evidence.
`prepare --prior DIR1 DIR2 ...` carries terminal diagnostic submissions and
conservative unknown-call charges into the new route budget. It requires revoked
parent permits, de-duplicates ancestor ledgers, counts only each cohort's new
submissions, preserves missing native usage and records parent ledger hashes.

Add `--design matrix` to prepare every solo and ordered leader/worker pair for
the selected providers. For two models, one task and one repeat this is four
trials. The [November 16 matrix plan](../experiments/subscription-matrix-20261116/plan.json)
uses that bounded design and includes the earlier calibration's usage history.

For a small time-boxed sample, use `--sampling small-matrix --repeats 1` with
`--design matrix`. Every condition receives the first task as a common anchor;
remaining tasks rotate across solos and are interleaved early. Three models and
four tasks produce twelve trials rather than thirty-six. `--seconds` sets the
shared per-trial ceiling including verification; `--deadline` freezes an absolute
timezone-aware stop time in permits and the native watcher. An expired plan
cannot start. See the [completed three-model sample](../experiments/three-model-mini-20261116/review.md).

The standard frozen batches under `batches/PROVIDER` can also be loaded through
the existing command backend with `app inspect PATH`, then `app results`. See
[application control](application-control.md). Generated reports and CSVs require
no GUI interaction. Preparing a plan does not arm a permit or schedule a run.

Future configurations are saved in [the two-provider pilot](../configs/subscription-matrix-pilot.json)
and [the three-family pilot](../configs/subscription-three-family-pilot.json).
These plan 16 and 36 coding trials respectively, with one repeat, four coding
tasks, shared 16-turn/12-tool budgets, 900 seconds and a 30-second verification
reserve. They are unarmed. The mini-study passed all solos and ordered pairings
on a common task; broader task coverage and repeats remain pending.
`calibrate prepare --turns N` freezes a
different turn allowance before any execution; it never rewrites prior results.

## Boundaries enforced by the implementation

- API keys, custom endpoint/proxy routing and parent Codex tool/session handles
  are removed from child environments. Native clients own account credentials;
  credentials are not copied into the project. No credits or resets are bought,
  enabled or redeemed. Account/billing ambiguity blocks admission.
- Claude uses `--tools ""`, safe mode, restricted mode, an empty strict MCP
  configuration, one native turn and no session persistence. Its permission mode
  is `default`: native plan mode injected instructions that contaminated the
  benchmark, even though the benchmark's edits were only JSON data.
- Codex uses a read-only sandbox, ignores user configuration/rules, disables
  command, browser, image, app, hook, plugin and multi-agent features, and uses
  an ephemeral session. Unexpected native tools/items fail closed. Selection now
  prefers the active desktop runtime over the shadowing npm installation.
  Desktop catalog admission, smoke and six solo workflows passed. The newer CLI's
  exact pre-turn disabled-code-host diagnostic is retained as `transport_warning`;
  other error/tool events still stop. The execution host stays disabled.
- Google denies all command, read/write file, URL, MCP and unsandboxed actions
  with namespace-wide deny rules. Global startup hooks, plugins, MCP and custom
  API/Cloud routing block launch. Slash expansion is disabled. Global settings
  are not changed; session settings select the default mode and deny tools.
- The initial process is created suspended, attached to an owned Windows Job,
  then resumed: kill on close, 2 GiB aggregate memory, six processes and
  15% CPU. Admission also requires 8 GiB available RAM and 20 GiB free disk.
  A request has a 600-second ceiling and 2 MB combined stdout/stderr bound.
  The bootstrap then waits for the controller's command packet. A real process
  test verifies descendant termination when the Job closes.
- Only the controller applies returned actions. Only `solution.py` is editable;
  generated Python runs inside the existing WASI runtime with no host process,
  network or environment access. Host browser/desktop trials remain blocked.
- Each route admits at most 40 CLI submissions and 800,000 budget tokens,
  including carried diagnostic charges. Native usage is charged after each
  response; unknown delivery/usage stops that route. There are no harness
  retries. A matrix shares one cap of 100 submissions and two million budget
  tokens across both roles, including prior submissions. Internal CLI retries
  are not fully observable.
- Trials have a 900-second ceiling with 30 seconds reserved for controller
  verification. Verification shares an aggregate deadline. The full session
  expires after three hours and revokes permits on exit. The current task follows
  execution directly; it creates no recurring job tracker or overnight schedule.

The requested output allowance is 1,600 tokens, but these CLIs do not consistently
expose a hard output-token ceiling, deterministic seed or temperature control.
The controller detects native budget overruns and stops further admission. This
is a feasibility pilot with wrapper overhead, not a pure model/API comparison.

Windows Jobs limit resources and descendants; they are not filesystem/network
sandboxes. Native clients remain trusted account/network programs, and their
host-action restrictions are CLI permission policies. Generated Python has the
separate WASI capability boundary. Untrusted host/UI agents still require a VM.

## Evidence and interpretation

Each session retains hardware/OS, CLI versions and executable hashes, account
routing metadata, task/role/source snapshots, native responses, JSONL controller
trajectories, results, ledgers, a summary, report and model-call CSV. Actual
resolved model IDs remain absent when a client does not report them. In
particular, Google's JSON envelope reports conversation, status, turns, usage and
duration, but no resolved model identity. Requested model IDs remain distinct.

Wall time includes this PC's client startup, account checks, network, remote
inference and sandbox execution. Claude's native API duration and Google's
native turn duration are retained separately. Subtracting either from transport
wall time measures time outside that native duration; it does not isolate
network or hardware time. Controller verification is measured separately.
Subscription allowance and API list-price estimates are different quantities:
API-price numbers emitted by native clients are not recorded as actual spend.

The original [diagnostic cohort](../experiments/subscription-pilot-20261116/report.md)
contains plan-mode contamination and a reviewed stop, including an interrupted
Google call with unknown native usage. It is excluded from successful timing
averages. The [revised cohort](../experiments/subscription-pilot-20261116-v2/plan.json)
uses a new source hash and carries that prior usage conservatively.
It passed all eight solo workflows. Its first CLI resource bootstrap still had
a Windows venv redirector race: a child could start before Job assignment. Model
tools were disabled/denied and generated code remained in WASI, but the CLI Job
limits were not proven for that cohort. The matrix uses the corrected suspended
startup under a separate source hash; do not merge its timing averages with the
earlier cohort. The WASI worker already used the real base interpreter, and now
also uses suspended startup. All ten real WASI probes passed after this change.

The matrix completed three of four workflows. The Haiku-led pair passed all five
artifact checks but exhausted the original ten-turn budget during further review;
it remains a workflow failure. The future sixteen-turn configuration is a new
protocol proposal, not a rerun or retroactive promotion of that result.

## Primary references checked November 16, 2026

- [Claude CLI reference](https://code.claude.com/docs/en/cli-reference)
- [Claude account/API-key precedence](https://support.claude.com/en/articles/12304248-manage-api-key-environment-variables-in-claude-code)
- [Claude usage credits](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans)
- [Google Hydrogen announcement](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-hydrogen/)
- [Antigravity permission rules](https://antigravity.google/docs/permissions/)
- [Antigravity settings schema](https://antigravity.google/schemas/v1/settings.json)
- [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)
- [Codex account/quota RPCs](https://learn.chatgpt.com/docs/app-server)
- [Windows suspended process creation](https://learn.microsoft.com/en-us/windows/win32/procthread/process-creation-flags)
- [Windows ResumeThread](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-resumethread)

CLI help and actual account/catalog/error evidence take precedence over model
availability inferred from public documentation or a cached model listing.
