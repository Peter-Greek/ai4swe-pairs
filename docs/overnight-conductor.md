# Unattended conductor: November 16

**Completed:** the [morning report](../experiments/overnight-conductor-20261116/morning-summary.md)
records 92 trials, five workflow successes and all retained limitations. The
owned model job stopped at the deadline, cleanup finished at 11:00:08 EST,
and the one-time Codex automation was deleted. Instructions below describe the
completed run; they do not authorize another night or a new launch.

The user explicitly requested automatic start and active AI supervision while
asleep, superseding the earlier prepare-only/manual-start instruction. The
window remains **November 16, 2026, 03:00–11:00 EST**. No local inference is
authorized before 03:00. No deadline, isolation or resource guard was relaxed.

The current plan is
[the supervised plan](../experiments/overnight-conductor-20261116/prepared-30min/plan.json).
It supersedes the earlier preparation plan because adding the conductor changes
the source hash. All previous plans and evidence remain preserved. Schedule IDs,
actual next-run times and verification are recorded in
[scheduling.json](../experiments/overnight-conductor-20261116/scheduling.json).

## Scheduled execution

One Codex heartbeat launches this conductor session in the same chat at 03:00,
once. It performs the work and follows the owned run directly; it is not a
recurring job-completion poller. The conductor must remain active while the run
is live, inspecting results, logs, budgets, agents and infrastructure errors.
The complete user-visible scheduled instruction is retained as
[conductor-prompt.txt](../experiments/overnight-conductor-20261116/conductor-prompt.txt).

Two one-time Windows tasks provide OS-level support under the current logged-in
user at limited privilege:

| Time, EST | Task | Behavior |
| --- | --- | --- |
| 02:58 | `AI4SWE-20261116-Wake` | Request wake; temporarily prevent idle sleep through 11:00 without forcing the display on |
| 11:00 | `AI4SWE-20261116-Stop` | Set project stop switch; if necessary terminate only the verified owned night coordinator, closing its kill-on-close model job |

Neither Windows helper starts inference, performs repairs or renews the AI
lease. No passwords, SYSTEM account or elevated execution are used. Tasks do
not recur. Their definitions and dry-run evidence are retained with scheduling
verification. Existing applications and unrelated scheduled tasks are preserved.

Windows supports a task wake request, but the PC must remain powered on and the
user signed in, with Codex open and connected. Shutdown, sign-out, unavailable
Codex service/account capacity or unsupported wake policy can prevent the AI
session from starting. The lease guard then prevents an unattended model run.
[Windows task wake behavior](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-waketorun),
[temporary execution-state requests](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate).
This does not change the machine's global power plan or prevent explicit sleep.

## Explicit conductor lease

The supervised plan requires a check-in tied to its exact plan and source
hashes. At the user's request, deliberate AI reviews occur every **30 minutes**
and each check-in expires within **60 minutes**, never after 11:00. This replaces
the original three-minute lease and avoids frequent Codex usage. The native
resource/deadline watchdog still checks locally without invoking Codex.
It cannot be issued outside the approved window or override the stop file.
The runner checks the lease before startup and on every monitor tick; providers
also check before sending a request. Missing, expired, malformed or mismatched
leases stop live work. The experiment runner never renews its own lease.

Run from the project directory, using the prepared interpreter:

```powershell
# Read-only; works now without loading models.
.venv\Scripts\python.exe -m ai4swe conductor status --plan experiments/overnight-conductor-20261116/prepared-30min/plan.json

# After 03:00, when actively reviewing the run. Never automate this in a loop.
.venv\Scripts\python.exe -m ai4swe conductor heartbeat --plan experiments/overnight-conductor-20261116/prepared-30min/plan.json

# Start only after preflight and the explicit heartbeat.
.venv\Scripts\python.exe -m ai4swe overnight run --plan experiments/overnight-conductor-20261116/prepared-30min/plan.json --confirm START_OVERNIGHT

# Stop at any time; lease renewal cannot clear this switch.
.venv\Scripts\python.exe -m ai4swe overnight stop
```

The conductor reviews approximately every 30 minutes, renews explicitly,
reads status/telemetry/current actions/results, and records decisions under
the experiment directory. It keeps the run in an owned exec session and waits
quietly between reviews, avoiding minute-by-minute tool polling or analysis.
It does not return a final answer while work is live.
If a resource preflight fails, it waits and rechecks without closing user apps
or lowering the 32 GiB free RAM requirement.

## Repairs and evidence

Safe startup/infrastructure issues may be corrected before any request is sent,
followed by meaningful tests and a new versioned plan/proof. Live frozen batches
and prior evidence remain unchanged. Model protocol failures, loops and wrong
answers are experimental outcomes; they are not permission to insert reference
solutions or tune the scored task during a run.

Unknown request delivery/usage blocks retries. The current runner creates a
fresh ledger per explicit launch, so restarting after inference requires proof
that global budgets, remaining trials and uncertain-attempt exclusions remain
intact. If that cannot be established, stop live work and document the problem.
No repeated fresh starts, budget resets, safety bypasses or host UI fallback.

At completion or 11:00, revoke the permit, verify the owned model tree stopped,
generate reports from saved results, and produce the morning summary. Keep
coding pilot evidence separate from historical native runs, synthetic tests
and the unimplemented VM-based three-domain scored study.
