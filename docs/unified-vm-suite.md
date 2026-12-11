# One entry point for all three test domains

Use `python -m ai4swe suite` from the project `.venv`. It prepares, checks, runs,
stops and reports the same controller protocol for coding, browser semantic
actions and screenshot-driven native desktop actions. Results use the existing
batch/trajectory format and can be inspected through the console's command API.
The [November 17 verification](../experiments/unified-vm-suite-20261117/review.md)
separates scripted infrastructure checks from real model pilots.

## Operating sequence

These commands are explicit actions; preparation never sends a model request.
Choose fresh output names. No model delivery or incomplete attempt is silently
retried, and no run is scheduled automatically.

```powershell
# Read account/catalog readiness; never starts a VM or model.
.venv\Scripts\python.exe -m ai4swe suite doctor

# Real VM UI actions driven by scripted fixture solvers; zero inference.
.venv\Scripts\python.exe -m ai4swe suite self-test --output runs/all-types-self-test

# Prepare all 12 tasks for one available subscription model, low effort.
.venv\Scripts\python.exe -m ai4swe suite prepare --output experiments/all-types-plan --models haiku --efforts low --pairing solo

# Explicit finite run. The account VM starts headlessly if it is stopped.
$suiteDeadline = (Get-Date).ToUniversalTime().AddMinutes(30).ToString('o')
.venv\Scripts\python.exe -m ai4swe suite run --plan experiments/all-types-plan --output runs/all-types-live --deadline $suiteDeadline --max-trials 12 --max-requests 128 --max-tokens 1500000

.venv\Scripts\python.exe -m ai4swe suite status --output runs/all-types-live
.venv\Scripts\python.exe -m ai4swe suite stop --output runs/all-types-live
.venv\Scripts\python.exe -m ai4swe suite report --output runs/all-types-live

# In a running console/backend, load these same saved results:
.venv\Scripts\python.exe -m ai4swe app inspect runs/all-types-live/batch
```

`suite stop` prevents another model admission; an already submitted native call
is limited independently to 180 seconds. Each action VM has its own cgroup and
VM deadline. The supervisor cleans up only its bound action VM after a crash.
Permits are revoked on exit. An account VM created by the run is stopped;
an existing manually opened account workstation is preserved.

Select `--domains coding browser desktop`, `--tasks TASK...`, `--models MODEL...`,
`--efforts low medium high`, `--repeats N` and `--pairing solo|cross-model|all-configs`
at preparation. Each ordered role pair keeps its model and effort throughout.
All roles share the per-trial and overall budgets. Each default trial allows
600 seconds, including 40 seconds reserved for verification, 200,000 native
tokens, 32 model responses and 28 actions, with an 8,192-token requested output
ceiling. The overall command also requires explicit trial/request/token caps
and an aware deadline within eight hours. Native token counters determine actual
compliance; requested output limits and model aliases are not uniform guarantees.

## UI-2 tasks (December 2026)

`ui-2` is a separate, newer task version with seeded multi-page browser and multi-view desktop
families (`b2-<family>-<cal|1..4>`, `d2-<family>-<cal|1..4>`). It has its own guest worker
(`assets/vm-ui2-worker.py`), host oracle/grader (`ui2_oracle.py`) and frozen limits (900 s, 44 turns,
36 tool calls). Prepare ui-2 tasks in their own plan with `--tasks`. `self-test --solver wrong` runs
deliberately wrong policies that must fail. `run --select RUN_ID...` restricts a run to frozen rows,
and `--model-requests`/`--model-tokens` set per-model caps (for example `luna-low=60`). The `ui-1`
tasks and worker below are unchanged. See
[validation and pilot](../experiments/ui-tasks-v2-20261202/review.md).

Run controls added on December 4 for the [browser measurement](../experiments/ui-browser-measurement-20261204/review.md):
selected rows run in the order given to `--select`; a workflow starts only if the run's window still holds
its full time limit plus 120 s; admission probes and calls cover only the models in the selected rows. A Claude
reply with the exact zero-usage HTTP 429 `usage_limit_reached` shape keeps its reservation charged, pauses only
the Claude provider for the rest of the run (`provider-pauses.json`), marks the workflow
`infrastructure_interrupted` and leaves that provider's later rows unattempted (`batch/skipped-paused.json`);
other providers continue. An operator can write a soft pause entry (`"soft": true`) that stops new rows for a
provider without interrupting a running workflow. A tool-disabled Claude reply that took exactly 2 native turns
(no denial, no error) is charged but not executed; the engine logs `protocol_error` and asks for a valid action.
Any other refusal or turn shape keeps the earlier conservative stop.

## Tasks and modalities

| Domain | Four versioned tasks | Observation and action path |
| --- | --- | --- |
| Coding (`reasoning-1`) | Portfolio, fuel/coupon route, reversible ledger, package resolution | Public file tools; candidate source executes only in read-only, networkless WASI |
| Browser (`ui-1`) | Invoice revisions, constrained cart, scheduling, ticket history | Playwright DOM text and fixed field/button targets in a real guest Chromium browser |
| Desktop (`ui-1`) | Approved file versions, CSV transfers, memo revisions, consistent exports | PNGs of a real native GTK application; coordinates, text and a short key allowlist on a private guest X display |

The desktop application is a controlled native fixture, not Microsoft Office,
LibreOffice or the user's normal desktop. Its source tables are read-only and
all records are synthetic. Browser semantic and visual desktop outcomes remain
separate; DOM text is never described as a visual observation.

Models see public goals and observations. Expected values, oracle code and
references stay on the controller. A Save label or guest success boolean cannot
award credit: the host compares final/saved values, source integrity and CSV/text
exports independently. Incorrect values, unsaved changes and inconsistent exports
fail. Screenshots, action sequences, final exports, native context/cache counters,
model latency, setup time and grading time are retained. Subscription dollar
charges are unavailable; native list-price estimates are not invoices.

## Isolation and reset

The signed-in clients remain in the persistent account VM. Every browser or
desktop trial boots a new overlay of the sealed, account-free baseline in a
separate `ui` slot. This trial has **restricted inbound loopback SSH control only,
no provider tunnel and no outbound network**. Fixture HTTP traffic stays on guest
loopback; Playwright admits only the exact fixture origin/paths, blocks workers,
downloads, popups and external navigation. Host shares, clipboard, device/raw-disk
passthrough and host input APIs remain absent.

The private 1920×1080 Xvfb display inside the action VM contains only the synthetic
application. Images and `xdotool` target that display, never the account VM or
physical Windows mouse/keyboard. Native model tools, rules/hooks/plugins/MCP,
memory and session persistence remain disabled. Authentication stays in place
inside the account VM; no host credentials are copied. Each client has a new
home/cwd/temp. Only the current row's conversation and latest PNG are delivered.

The root-owned guest worker validates the trial nonce, strictly increasing
sequence, current observation ID, geometry, key/text limits and fixed action
schema. Models cannot submit shell commands, JavaScript, URLs, filenames or
controller credentials. Export retrieval is a controller operation. Every trial
receives a fresh VM and fresh browser storage; another trial's files, images,
answers and account state are excluded.

Action VMs use WHPX, four vCPUs, four GiB guest RAM and a 20% host CPU ceiling;
the account workstation uses its existing power profile. Both retain the same
host reserve checks and Windows Jobs. Eight small GTK dependency packages are
pinned to SHA-256 values from the signed Ubuntu APT index and extracted only
inside each disposable overlay. The original sealed baseline is never modified.
No Windows feature, firewall rule, driver or host restart is part of this command.

## Model readiness and full matrix

Before any real trial each selected configuration must pass two fresh-session
memory nonce probes and, for desktop, a native PNG input probe whose random code
is absent from the text prompt. Claude uses stream input image blocks; Codex uses
its native `--image` attachment. Native usage and exact requested model checks
remain mandatory. Unsupported or unavailable routes stop admission rather than
silently changing model, effort, modality or billing.

The default Codex quota ceiling is 80% used in either native window. The explicit
`--codex-quota-ceiling 95` option retains at least 5% for a limited remaining-usage
cohort; it cannot bypass an already exhausted reserve. Paid credits and API keys
remain excluded. Claude extra paid usage must be disabled.

```powershell
# Structural six-model/three-effort plan, unarmed; no inference:
.venv\Scripts\python.exe -m ai4swe suite prepare --output experiments/full-effort-plan --models luna sol haiku opus hydrogen argon --efforts low medium high --repeats 1 --pairing cross-model
```

This creates 18 solo configurations plus 270 ordered cross-model/effort pairs
per task, **3,456 rows across twelve tasks**. `all-configs` adds same-model role
controls, for 4,104 rows. These are pilot aliases and structural plans, not a
completed or immutable-model scored study. Current source/tasks/baseline hashes
must still match at execution. Freeze a fresh plan after implementation changes.

New default plans use Luna in the former Terra slot as of November 24. The six-model
counts are unchanged; Terra remains selectable for legacy comparisons. This is
an explicit model-selection change, not permission for a runtime fallback.

The user completed Google AI Pro sign-in on November 17; the native catalog now
lists the selected Hydrogen/Argon aliases. Its coding/browser route still requires
fresh included-subscription and session-isolation probes. Its documented headless stream accepts
text blocks only. Consequently **Google visual desktop rows remain unsupported**,
and a plan containing them is blocked before inference. Signing in alone does
not remove that transport limitation. A separate native image-and-usage adapter
must be verified before admitting those cells; no OCR/text substitution is used.
Claude/Codex can run the full three-domain suite once their admission gates pass.
In the [three-provider 1080p diagnostic](../experiments/three-provider-vm-20261117/review.md),
all eight supported low-effort workflows passed. The Google guest client uses
`GODEBUG=http2client=0` for the restricted CONNECT proxy and links only native
login files into each disposable home; saved history/settings/memory are excluded.
Native catalog authentication is checked under this same fresh profile before
inference. CLI 1.5.9's unsupported `enableTelemetry` setting is omitted; this does
not claim to disable provider-side retention. The Google visual gate remains.

Primary references: [Playwright routing](https://playwright.dev/python/docs/network),
[Claude CLI input formats](https://code.claude.com/docs/en/cli-reference),
[Google headless content-block limits](https://antigravity.google/docs/cli/headless/).
