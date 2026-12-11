# Guarded overnight preparation

**November 16 outcome:** this window has finished. The
[morning report](../experiments/overnight-conductor-20261116/morning-summary.md)
contains the 92 recorded trials and stop verification. No current inference or
new scheduled Codex session remains. Historical preparation instructions follow.

Initially prepared November 15, 2026 for **November 16, 03:00–11:00 EST**
(`08:00–16:00 UTC`). On November 16 the user explicitly requested an automatic
conductor session while asleep. The [current conductor guide](overnight-conductor.md)
and [scheduling record](../experiments/overnight-conductor-20261116/scheduling.json)
supersede the original manual-start arrangement. The run is not armed now;
one AI session is scheduled for 03:00 with independent Windows wake/stop tasks.
No local inference was used during preparation or scheduling. Metadata requests and
scripted tests are recorded separately from live model trials.

The reviewed artifact is
[the supervised plan](../experiments/overnight-conductor-20261116/prepared-30min/plan.json).
It contains two coding pilot batches, each with four tasks, two solo conditions,
both ordered leader/worker conditions and five repeats: **80 + 80 = 160 planned
trials**. The baseline runs first. The extended context/budget batch uses only
the remaining window. This is an upper bound on work, not a promise of 160
completed trials in eight hours. Conditions and failures keep their original
identities; stopped/incomplete trials are retained and never silently retried.

## Launch later

The scheduled conductor launches after 03:00; the user need not wake up. For
the trusted conductor, these are the explicit commands from the project directory:

```powershell
.venv\Scripts\python.exe -m ai4swe conductor heartbeat --plan experiments/overnight-conductor-20261116/prepared-30min/plan.json
.venv\Scripts\python.exe -m ai4swe overnight run --plan experiments/overnight-conductor-20261116/prepared-30min/plan.json --confirm START_OVERNIGHT
```

The equivalent [start script](../scripts/start-overnight.ps1) resolves the
project directory automatically. The [stop script](../scripts/stop-overnight.ps1)
sets the same persistent stop switch. Start also requires a fresh explicit
conductor check-in; the check-in must not be renewed by an automatic loop.
Neither start/stop script has been launched during preparation.

The command refuses an early/late launch, a changed plan/source/runtime, a set
stop switch, a concurrent run, an occupied dedicated port, or insufficient
resources. The runner itself does not register a scheduled task. The separate
user-authorized conductor scheduling setup requests OS wake at 02:58 and keeps
the PC out of idle sleep until 11:00 without changing the global power plan.
If the PC sleeps, the next request after waking must still pass the clock gate.

Startup needs **32 GiB available RAM and 20 GiB free disk**. The preparation
inventory had roughly 21 GiB available RAM while the PC was in use. Close
unneeded apps before bed; the runner never closes unrelated applications.
If the normal Ollama service already has resident models, launch is refused
without unloading them. The runner uses a separate owned server at
`127.0.0.1:11580`; it never takes over port 11434 or downloads a replacement.

Stop from another terminal:

```powershell
.venv\Scripts\python.exe -m ai4swe overnight stop
```

This sets `.runtime/overnight.stop`. The monitor closes the owned model job
and requests batch cancellation. The stop switch persists; remove that exact
file manually only after reviewing why the previous run stopped. Ctrl+C also
stops the coordinator and revokes its permit. Restarting is an explicit new
run, not an automatic retry of uncertain requests.

Read progress without clicking the UI:

```powershell
.venv\Scripts\python.exe -m ai4swe overnight status --output runs/overnight-RUN_TIMESTAMP
```

The launch prints the actual output path. Each batch has its own manifest,
source snapshot, model identities, trajectories, saved candidate files,
native token counters, timings, memory peaks, final checks and analysis report.
The parent run records its usage ledger, server log and final stop reason,
plus five-second RAM, disk, CPU, owned-model RSS and available NVIDIA telemetry
(utilization, VRAM, temperature, power). GPU query failures remain missing
diagnostics and cannot block the independent safety monitor.
Use `app inspect PATH_TO_BATCH` in a running console to view the saved results.
Ordinary GUI/API Start remains locked for live models; it cannot bypass the
overnight coordinator or time window. Synthetic quick demos remain usable.

## Boundaries implemented

| Component | Capability and limit |
| --- | --- |
| Candidate Python | CPython 3.15.2 compiled to WASI inside Wasmtime 50.0.1; never imported/executed by host Python |
| Guest files | Only pinned standard library and temporary candidate/check inputs, both read-only; no host home, drives, project tree, SSH files or model store mounted |
| Guest capabilities | No inherited environment, network, sockets, process creation, desktop, clipboard or arbitrary shell tool |
| Guest resources | 256 MiB linear memory, 10 billion fuel units, epoch deadline, combined 64 KiB output; supervisor hard timeout |
| Trusted worker | Private temporary input, stripped environment, Windows Job Object: 1 process, 1.5 GiB total commit limit, 5% machine CPU cap, kill on last job handle close |
| Model service | Installed pinned executable and two pinned installed models; private home; no inherited credentials; local-only/cloud disabled; one loaded model, one parallel request, no pruning |
| Owned model job | 24 GiB total commit limit, at most 4 processes, 25% machine CPU cap; kill on job close includes its model runners |
| Run-wide limits | At most 160 trials, 3,000 model requests, 4 million native tokens with context/output reservation before each call, 8 GiB artifacts |
| Stop conditions | Window ends, stop file, available RAM below 8 GiB, disk below 20 GiB, usage missing/uncertain, budget reached, monitor unavailable |

`OLLAMA_GPU_OVERHEAD=2 GiB` is a scheduling hint, **not a hard VRAM cap**.
GPU/driver failures and native runtime vulnerabilities remain possible. The
trusted host controller and existing Ollama binary still run as the user.
No sandbox can establish zero risk; these controls confine generated Python
through the reviewed runtime and keep model text behind narrowly validated tools.
The Windows job provides resource/descendant controls; filesystem isolation
comes from WASI capabilities, not from the job or Python's `-I` flag.

Requests have no automatic retries. Transport failure or missing/invalid usage
halts subsequent inference. Each request rechecks the window, stop file,
model/configuration allowlist and implementation/runtime hashes. The runtime
fails closed if it is missing or modified. There is no native Python fallback.
Only the coordinator and its children inherit the active permit; the WASI guest
and separately launched model server do not receive it.

## What remains blocked

This PC is Windows 10 Home 22H2. Microsoft does not support Windows Sandbox on
Home. No installed Docker/Hyper-V/WSL/third-party VM runtime was available;
virtualization features were not enabled or changed. See
[Microsoft's Windows Sandbox requirements](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/).

The real browser/desktop environments are explicitly blocked at both engine
and environment entry points. The full twelve-task scored study requires a
separate disposable guest that contains the fixture, browser and action worker,
with no host writable shares, clipboard, credentials or host control endpoint.
Prepare and verify that guest before enabling these domains. The current
160-trial workload is **coding pilot evidence**, not the proposed 240-trial
three-domain scored study. Its WASI results must not be pooled with historical
native Python results. The four starter tasks were already used in development.

## Research and supply chain

Wasmtime exposes guest I/O through explicitly linked interfaces and
capability-scoped filesystem access. Its security documentation also describes
residual runtime risk and terminal-output hazards; candidate output stays in
JSON/log values and is never interpreted as shell commands.
[Wasmtime security model](https://docs.wasmtime.dev/security.html),
[Python embedding API](https://bytecodealliance.github.io/wasmtime-py/).

The read-only filesystem truncation advisory was reviewed; the pinned runtime
is newer than its patched releases.
[Wasmtime advisory GHSA-2r75-cxrj-cmph](https://github.com/bytecodealliance/wasmtime/security/advisories/GHSA-2r75-cxrj-cmph).
The guest is a **community CPython WASI build**, not an official Python binary.
The downloaded ZIP and Windows runtime wheel were SHA-256 checked before use;
the extracted standard library and locally compiled module are also pinned.
[Guest build source](https://github.com/brettcannon/cpython-wasi-build),
[CPython WASI development documentation](https://devguide.python.org/getting-started/setup-building/#wasi).

| Download | SHA-256 |
| --- | --- |
| `python-3.15.2-wasi_sdk-33.zip` | `b8a63559c56760bbdc310dedb74fd69d10bcbafae26b705bea0ad353ad256888` |
| `wasmtime-50.0.1-py3-none-win_amd64.whl` | `a8999581230471f4ff62073b1111eff3a01d45ccec0a908da3f2ae3a499d459c` |

The cache is under the user's `.cache/ai4swe-sandbox`, outside OneDrive. Only
project dependencies and that runtime cache were installed. No local model,
Windows feature, reboot, global environment, security policy or startup task
was added or changed.
[Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects),
[Ollama configuration](https://docs.ollama.com/faq),
[Ollama environment variable definitions](https://github.com/ollama/ollama/blob/main/envconfig/config.go).

## Verification and refresh

The [sandbox probes](../experiments/overnight-conductor-20261116/prepared-30min/sandbox-probes.json)
exercise correct code, standard library support, blocked host read/write/delete,
parent traversal, read-only truncation, secret inheritance, a real listening
localhost port, subprocess creation, fake early exit, output flood, memory
exhaustion and an infinite loop. Host canary and runtime integrity are checked
afterward. These are real sandbox executions with **zero model requests**.
Regression counts and provenance are in the
[conductor verification](../experiments/overnight-conductor-20261116/scheduling.json).

The dedicated Ollama service and live GPU model loading have deliberately not
been smoke-tested during preparation. Coordinator lifecycle tests use fake
services; real Windows resource jobs were exercised by the WASI workers.
Private-home/server/model-job compatibility is therefore checked at tonight's
explicit startup. Any failure stops with retained logs and no fallback to an
unconstrained service. This preparation does not claim a completed live night run.

To prepare a fresh plan after source/runtime changes:

```powershell
.venv\Scripts\python.exe -m ai4swe sandbox check
.venv\Scripts\python.exe -m ai4swe overnight prepare --require-conductor --output experiments/my-fresh-overnight-plan
```

Preparation runs the harmless adversarial probes and reads installed-model
metadata. It never starts inference. Preserve old evidence, use a new output
directory, and update the explicit run command to the new plan. The default
window is this specific November 16 window; a different night requires a
reviewed new window, not removal of the clock checks.
