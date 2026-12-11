# Reasoning tasks, memory controls and independent effort pairs

The November 16 mini-study saturated at 12/12 workflows and 60/60 checks. Its
four small tasks establish transport feasibility, with little evidence about
reasoning differences. The separate `reasoning-1` suite adds exact optimization,
stateful graph search, ordered transactional replay and global constraint solving.
Historical results and frozen sources stay separate from this new cohort.

This extension covers coding. Browser and computer-use trials need the separate
[VM isolation implementation and admission gates](ui-isolation-plan.md); host UI
execution remains blocked.

The user's confirmed design is **six models × three efforts**, with effort
chosen independently for leader and worker. The prepared factorial plans remain
unarmed. A later [bounded VM diagnostic](../experiments/vm-budgeted-reasoning-20261117/review.md)
tested four low-effort solos and one ordered pair; it is a separate two-response
protocol, not execution of those factorial plans. The following preparation notes
describe the November 16 work.
No local model, hosted model, paid API, UI automation or scheduled job was started
to develop or validate this extension. Native authentication/catalog probes are
metadata calls, and candidate/reference implementations run in WASI.

## Tasks and correctness

| Task | Reasoning required | Private traps |
| --- | --- | --- |
| `reason-portfolio` | Exact project selection under budget, prerequisite closure and conflicts | Cycles, negative prerequisites, asymmetric conflicts, lexicographic ties, greedy failures |
| `reason-route` | Minimum-cost travel over location, fuel and one optional refill coupon | Saving a coupon, revisiting states, unreachable stations, zero-cost cycles |
| `reason-ledger` | Stable replay, idempotency, atomic transfers and reversible history | Rejected IDs remain reserved, insufficient-funds reversals can be retried, future targets, duplicates |
| `reason-packages` | One globally consistent version assignment with cyclic dependencies | Conflicting transitive bounds, missing dependencies, backtracking, minimizing closure before maximizing versions |

Full contracts and public examples are in the task packets, `README.txt` and
`test_public.py`. The latter contains public JSON examples; `code.test` calls
the controller's function-call grader. Agents edit only `solution.py`.

Private groups contain hand-selected cases, fixed-seed independent small-instance
oracles and larger instances with known answers. Candidate source, entrypoint
and **input arguments only** enter the read-only guest. Expected outputs and
oracle code stay with the trusted host controller. The guest returns bounded
JSON values; the host compares them, checks reported input preservation, and
rejects malformed output, traps, timeouts and early exits. A success marker or
candidate-reported grade cannot award credit. This stricter grading path applies
to the new suite; historical starter grades retain their original definitions.

Reference source lives in `tests/fixtures/reasoning/`, outside every attempt.
References execute in WASI, never by importing candidate source in host Python.
Independent exhaustive/finite-state oracles generate expected outputs in the
controller. Regression tests reject four plausible faulty implementations.

These tasks have more interacting constraints than the starter suite. Their
actual solve rates and solve durations were **unmeasured at preparation**. The
later sparse diagnostic supplies initial observations, not ranking estimates.
Pilot more configurations before
calling them difficult enough for a scored study. Tuning after seeing pilot
failures requires a new version and a separate holdout; keep the pilot evidence.

## Matrix

November 24 selection update: **Luna replaces Terra in new default coding plans**.
The native VM catalog includes `gpt-6-luna`; its focused/high-volume positioning
is a closer match for the Haiku/Hydrogen cohort. This is product-tier matching,
not evidence of equal capability or reasoning compute, and does not establish
Terra as equivalent to Sonnet. Terra remains an explicitly selectable legacy
baseline; old manifests and results are unchanged. The current bounded block is
[recorded here](../experiments/luna-coding-matrix-20261124/cohort.json).

| Physical model label | Requested native alias | Efforts |
| --- | --- | --- |
| Luna | `gpt-6-luna` | low, medium, high |
| Sol | `gpt-6.1-sol` | low, medium, high |
| Haiku | `claude-haiku-5-5` | low, medium, high |
| Opus | `claude-opus-5-5` | low, medium, high |
| Hydrogen | `gemini-4-hydrogen` | low, medium, high |
| Argon | `gemini-4-argon` | low, medium, high |

Aliases are explicit selections, not immutable model snapshots. Native account
availability and included subscription allowance must pass admission. In
particular, an authenticated Claude client does not prove Opus availability.
Unavailable selections block; the harness never substitutes another model,
effort or separately billed API. Low/medium/high are provider-specific controls;
equal labels do not imply equal reasoning compute.

| Stage | Conditions per task/repeat | Four tasks, one repeat | Five repeats |
| --- | ---: | ---: | ---: |
| Pilot: six medium-effort solos | 6 | 24 | 120 |
| Effort screen: all solos | 18 | 72 | 360 |
| Core factorial | 18 solos + 6×5×3×3 pairs = 288 | 1,152 | 5,760 |
| Factorial with same-model controls | 18 solos + 6×6×3×3 pairs = 342 | 1,368 | 6,840 |

Every ordered physical-model pair has nine effort combinations, including
leader-low/worker-high and leader-high/worker-low. Luna/Sol and Haiku/Opus
remain different models despite shared families. Same-model controls include
two independent roles at the exact same model/effort. Existing starter plans
retain their original distinct-configuration pairing default.

Plans freeze a seeded row order, models, effort choices, task hash, source hash,
runtime hash, machine metadata and limits. CSVs expose both role efforts. Use
stages in order, calibrate hardness with the medium solos, then estimate quota
and time from observed native usage before expanding. Small or incomplete
samples must be labelled as such; a matrix cell is a task/condition/repeat,
not a whole-model ranking.

## Memory and separation between attempts

1. Each trial starts with new leader and worker conversation histories. The
   controller keeps only that trial's active conversation. Delegated work and
   its observations are shared within that fixed pair, as required by the
   experiment; previous trials and other agents' solutions are excluded.
2. Every action launches a new native CLI process in an empty temporary working
   directory outside the project, with a fresh temporary home and temp directory.
   No resume/conversation ID is passed. The controller explicitly serializes
   only the current role's conversation into the request. CLI evidence is saved
   separately and never exposed as a task file.
3. Codex uses `--ephemeral`, ignores user configuration/rules, sets project
   instruction bytes to zero, disables memory use/generation and external agent
   memory import, and disables conversation-history tools and history persistence.
   Its existing `CODEX_HOME` is used in place for native authentication.
4. Claude uses safe/restricted mode, empty native tools/MCP, no setting sources,
   no session persistence, no prompt snapshots, `autoMemoryEnabled=false` and
   `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. Existing `CLAUDE_CONFIG_DIR` provides auth.
5. Google uses its fresh home for local `.gemini` history/knowledge/customizations,
   denies all native file/command/URL/MCP actions and disallows nonworkspace access.
   History size zero applies **only to this disposable profile**. Real user
   history/settings are never cleared or changed. One NDJSON prompt plus EOF
   avoids Windows' command-line size limit for long conversations; the parser
   rejects tool/subagent steps, extra turns and model-selection changes.
6. API keys, endpoint/proxy overrides and inherited parent-agent capabilities
   are excluded from the child environment. Credentials are neither extracted
   nor copied. Native clients use existing account/OS stores; real Windows
   APPDATA paths remain available for authentication/runtime requirements.
7. `files.list/read/write` expose only the current task's declared public files.
   Absolute escapes, other-attempt paths, foreign files, symlinks outside the
   workspace and hardlinks are rejected. Candidate WASI mounts include only
   the submitted source, call inputs and pinned standard library. No other
   workspace, oracle, reference implementation or result directory is mounted.
8. Before a future reasoning run admits task trials, each active model/effort
   configuration gets two separately budgeted sessions: A receives a disposable
   nonce; B must report that no previous nonce is available. Unexpected recall,
   missing native usage, a tool event or a failed response stops admission.

The profile and flags are mechanically tested. November 16 metadata probes
confirmed all three native clients still authenticate/discover models under
these fresh profiles, without inference or credential copies. Google listed
both models at all three efforts. **Live nonce probes remain pending** until a
later explicitly started run. A passing nonce probe tests one boundary; it does
not prove provider retention policy or rule out every possible source of leakage.

The trusted CLI processes themselves do **not** have an OS filesystem sandbox.
Their native tools are disabled/denied; generated code has the separate enforced
WASI boundary. Codex/Claude native authentication stores remain accessible to
their clients. These controls do not establish uniform provider-side zero
retention, disable provider prompt caches, or make the three native system
prompts identical. Record cache tokens and describe results as model-plus-CLI
comparisons. Use a dedicated VM/user account if a future study requires an OS
boundary around the native clients themselves.

## Budgets and execution

Each trial has a shared **20-minute total**, including a 90-second final-check
reserve, 48 model responses, 32 harness tool actions and 500,000 accounted native
tokens. The requested per-response output is 6,144 tokens. A single CLI delivery
has an additional ten-minute ceiling. Solos and pairs share these total limits;
roles do not get separate quotas. CLI output/context ceilings are not uniformly
enforceable, so unexpected/unknown usage stops the session and is not retried.

Execution is serial. Existing Windows Job limits bound trusted CLI descendants;
WASI keeps its 256 MiB memory, instruction fuel, output and epoch/watchdog
limits. The larger portfolio reference was improved to fit that fuel limit;
the sandbox limit was not relaxed. No generated Python executes on the host.

The core matrix has a **384-hour serial ceiling** at twenty minutes per trial;
with controls it is 456 hours. These ceilings exclude preflight/probes and are
not duration estimates. Five repeats multiply them by five. Do not infer
reasoning-task runtime from the small clamp pilot. Measure completed pilot
durations, censor timeouts, record native request/context/cache usage, correctness
by private group and workflow completion, and separate subscription usage from
money. There is no defensible per-call dollar charge for included subscriptions.

Preparation commands (no inference):

```powershell
.venv\Scripts\python.exe -m ai4swe reasoning doctor --output experiments\reasoning-profiles.json
.venv\Scripts\python.exe -m ai4swe reasoning prepare --stage pilot --output experiments\reasoning-pilot-new
.venv\Scripts\python.exe -m ai4swe reasoning prepare --stage effort-screen --output experiments\reasoning-efforts-new
.venv\Scripts\python.exe -m ai4swe reasoning prepare --output experiments\reasoning-factorial-new
# Optional independent roles using the same physical model:
.venv\Scripts\python.exe -m ai4swe reasoning prepare --same-model-controls --output experiments\reasoning-controls-new
```

A later `reasoning start` command requires `--plan PREPARED_DIR --output FRESH_DIR`,
an aware absolute `--deadline` within eight hours, and explicit `--max-trials`,
`--max-requests` and `--max-tokens`. It takes the frozen row prefix up to that
trial cap, probes only configurations used by that prefix, and records the
actual sample. Caps include all isolation submissions. Requests are bounded
at 500 and tokens at 10,000,000 per session; quota admission may stop earlier.
The run uses the existing kill-on-close jobs, fixed deadline watcher, STOP file,
unknown-usage stop, source/runtime binding and revoked permits on exit. Reusing
an attempted execution directory is forbidden; interrupted delivery is never
silently resubmitted. No automation was created for these plans.

## References and verification scope

- [Codex memory controls](https://learn.chatgpt.com/docs/customization/memories)
- [Claude Code memory controls](https://code.claude.com/docs/en/memory)
- [Google customization discovery](https://antigravity.google/docs/customization-discovery/)
- [Google settings schema](https://antigravity.google/schemas/v1/settings.json)
- [Google one-message stdin protocol and stateless headless sessions](https://antigravity.google/docs/cli/headless/)

Installed CLI help/catalog metadata was also checked. Official controls and
configuration tests are distinct from pending behavioral evidence. See the
[experiment preparation record](../experiments/reasoning-preparation-20261116/review.md)
for generated plans, exact test totals and metadata evidence.
