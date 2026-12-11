# Architecture and boundaries

Both the CLI and Tk console call the same batch engine. Task actions are
ordinary JSON objects interpreted by the controller; models never receive
direct access to the controller's Python objects.

```mermaid
flowchart TD
    Interfaces[CLI or experiment console] --> Batch[Frozen batch and shuffled plan]
    Batch --> Watchdog[Native run supervisor]
    Watchdog --> Controller[Fixed-role controller and shared limits]
    Controller --> Solo[Solo model]
    Controller --> Leader[Leader model]
    Leader -->|instruction| Worker[Assigned worker model]
    Worker -->|report and observations| Leader
    Solo --> Tools[Domain tools]
    Worker --> Tools
    Tools --> Env[Fresh task environment]
    Env --> Verifier[Controller-owned final verification]
    Controller --> Log[JSONL trajectory and result]
    Verifier --> Log
    Log --> Analysis[Coverage, comparisons, cost and exports]
```

## Modules

| Module | Responsibility |
| --- | --- |
| `schema.py` | Validated immutable config, canonical hashes and balanced seeded run plans |
| `tasks.py` | Public goals, resets and final check definitions |
| `prompts.py` | Consistent solo/leader/worker role instructions |
| `providers.py` | Explicit HTTP adapters, local output schema, native usage and missingness |
| `environments.py` | Domain-specific tools and final verification |
| `sandbox.py`, `sandbox_worker.py` | Read-only WASI candidate execution, pinned guest/runtime and resource guards |
| `safety.py`, `overnight.py` | Fail-closed inference gate, unarmed plans, shared accounting, owned model service and deadline/resource stop monitor |
| `assets/desktop.ps1` | Native WinForms document fixture |
| `assets/desktop.swift` | Native AppKit fixture for macOS verification |
| `engine.py` | Role state machine, batch persistence, resource sampling and provenance |
| `supervisor.py` | Separate native run process, deadline watchdog and crash results |
| `analysis.py` | Per-task coverage, matched comparisons, whole-task bootstrap and summaries |
| `billing.py` | Operator-supplied actual hosted charge reconciliation |
| `dataset.py` | Scored-only observed outcome export with stable task grouping |
| `demo.py` | Explicitly synthetic scripted solutions, isolated from live providers |
| `ui.py`, `cli.py`, `doctor.py` | Interfaces and read-only setup inspection |

## Fixed-role protocol

A solo model can emit `tool` or `done`. A leader can emit `delegate` or
`done`; it cannot execute task tools. A worker can emit `tool` or `report`;
it cannot finish the overall run. The controller checks exact object keys,
argument types, role authorization, domain tools and remaining limits before
performing an action.

The leader and worker have separate fresh conversation histories. The worker
receives the public task and each leader assignment. Tool observations are
also copied to the leader for evidence-based review. A worker report returns
control to its original leader, which can request corrections from the same
worker. Model identity and role never change after failure.

All history resent to a provider is counted through that provider's native
usage counters. We do not log hidden model reasoning. Ollama decoding uses a
role- and tool-specific JSON schema after the first bring-up pilot revealed
invalid JSON/action output. The versioned source snapshot identifies that
protocol revision. Hosted adapters use the same explicit JSON action prompts;
their provider-specific structured-output support is not yet implemented.

## Environment isolation

- **Coding:** agents list/read workspace files and replace only `solution.py`.
  Candidate and controller checks execute in WASI CPython with only read-only
  temporary input and standard-library mounts. Host Python never imports the
  candidate. Network, inherited environment, process creation and host UI are
  unavailable. Memory, fuel, output and deadlines are bounded. Windows Job
  Objects constrain the trusted worker's resources and descendants.
- **Browser/desktop:** historical native fixtures remain as reference code.
  Current engine and environment entry points block real host UI execution;
  enabling them requires a disposable VM implementation and separate validation.
- **Synthetic:** separate simulated controls and scripted solutions, always
  labeled synthetic. The same final verification and analysis path is used.

The [overnight safety guide](overnight-run.md) describes the verified capability
boundary, supply-chain pins, residual trusted-native-runtime risk and blocked
coverage. Final checks are withheld from model packets but exist inside the
guest during verification. This is not cryptographic anti-cheating protection
against a deliberately adversarial candidate inspecting its own guest process.

## Persistence and failures

The manifest pins config, complete model inventory/digests, source hash,
task hash, role prompts, OS, hardware, package versions and shuffled run order.
New batches copy the exact source, task definitions and role prompts. Runtime
artifacts stay in unique run directories. Final JSON writes use a temporary
file and atomic replacement.

WASI and historical native batches run each trial in a fresh spawned process. After the declared
deadline, a ten-second grace permits verification/cleanup and delayed usage
capture. An over-deadline run cannot count as success. A hung worker and its
child processes are terminated, partial trajectories are retained and usage
is marked incomplete. The overnight coordinator owns a separate Ollama service
and Windows job, which its independent monitor closes on deadline, stop or
resource failure. An unrelated user's Ollama service is never killed. An
uncertain request is not silently retried and blocks further overnight inference.

Resume verifies the manifest, source, config and OS. Source hashes are also
checked before each new trial, so an edit during a batch stops further runs.
Ctrl+C preserves the active attempt and stops the batch; interrupted usage
and charges remain unknown. Completed failures are
skipped along with successes. An incomplete attempt blocks resume until it
has been investigated. A per-batch PID lock prevents concurrent writers.
Source hashes detect accidental drift, not malicious evidence tampering.

## Credentials and transport

Config files contain environment-variable names, never credential values.
Non-loopback HTTP is rejected; hosted endpoints need HTTPS. Embedded URL
credentials, queries and fragments are rejected. HTTP redirects and automatic
inference retries and proxy inheritance are disabled. Live hosted execution is
currently locked by policy; adapters remain wire-tested. Provider error bodies and headers are omitted
because gateways can echo credentials. No credentials are included in the
environment passed to candidate test processes.
