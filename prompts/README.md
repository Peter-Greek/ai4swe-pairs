# Experiment prompts

Everything in this folder except `examples/` is generated from the harness code by
`python scripts/generate_prompts.py` (`--check` verifies it, and so does the test suite), so
the published text cannot drift from `src/ai4swe/compact_protocol.py`. Protocol version:
`plan-code-v4`.

## System prompts

| file | used for |
| --- | --- |
| `repair-plan.system.txt` | repair tier, planner stage |
| `repair-code.system.txt` | repair tier, coder stage (receives the plan) |
| `implement-plan.system.txt` | implementation and mid tiers, planner stage |
| `implement-code.system.txt` | implementation and mid tiers, coder stage (receives the plan) |
| `implement-code-direct.system.txt` | mid tier `direct-*` control: one coding call, no plan |

All five start with the same seven-line preamble (stateless component, no files, commands,
browsing, tools or agents; only the in-memory JSON formatter; return exactly the schema object).
A solo workflow uses the same model/effort for both stages; a pair uses different
configurations. The repair prompts and packets were kept byte-identical when the other tiers
were added.

## Response schemas

`schemas/plan.schema.json` (`{"plan": string}`) and `schemas/code.schema.json`
(`{"source": string}`), passed to each CLI's structured-output option. A returned plan is
cut to its first 1,200 characters before the coder sees it; plans over 6,000 bytes or modules
over 80,000 bytes are rejected as format failures.

## User message

The user message is the compact JSON of `compact_tasks.public_packet(task)`:
`{"task", "contract", "module", "examples"}`, plus `"mode": "implement"` for the implementation
and mid tiers, plus `"implementation_plan"` (this trial's plan) for planned coding stages.
Private test cases are never sent.

## How the request reached each CLI

`compact_protocol.render(messages, max_output)` concatenates the system prompt, the line
`Requested total native output ceiling: <N> tokens.` and `USER:` + the packet; that text is the
CLI prompt. `cli-invocations.json` shows the exact argument vectors built by
`subscriptions.command()` for one real request (Codex `exec` with features, memory, web
search and shell disabled; Claude `--print` with no tools except the structured-output
formatter, which also appends one sentence to the system prompt; Antigravity with deny rules for
command, file, URL, MCP and unsandboxed actions and `--json-schema`). Calls ran inside the Ubuntu account VM with a fresh home
directory per call.

## Real requests (`examples/`)

`examples/<tier>/<family>.<plan|code|direct>.json`: the first measured request of each kind
per task family, copied from the runtime `attempts/<id>/packet.json` (`source` names the
campaign, job and attempt folder). 28 files: repair and implementation 4 families x
{plan, code}; mid 4 families x {plan, code, direct}. Every request of every workflow is in
`outputs/`.
