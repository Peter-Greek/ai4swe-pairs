# Application command backend

**November 15 safety update:** synthetic demos and metadata/inspection commands
remain available. Live Start is locked behind the time-gated overnight runner;
the UI cannot arm it. Real host browser/desktop actions are blocked pending a
disposable VM. Read [the launch and stop guide](overnight-run.md) for the prepared
03:00–11:00 EST window and resource checks.

Added November 14, 2026 after the initial console proved too limited to use.
The console and command clients now call the same authenticated local API.
You can configure and operate the running application without clicking its UI
or modifying widgets from an external automation tool.

## Start and use the console

From the project directory:

```powershell
.venv\Scripts\python.exe -m ai4swe ui
```

The Setup tab includes Quick demo, Local coding pilot and Study draft presets;
model names; task checkboxes; repeats and limits; and an explicit output folder.
Start run uses that folder automatically and opens the live results tab.
Connection checks and model inventory refresh are read-only and issue no inference.
Select a result row to see final checks, model actions and saved artifacts.
Refresh/Open saved run loads earlier batches, including failures.

The quick demo defaults to one coding task, two scripted models, four conditions
and one repeat: four runs. It needs no credentials, browser, desktop automation
or installed model. Local coding pilot can be configured and its metadata
checked here; launch live work through the guarded overnight command.

The console saves its current configuration in `.runtime/configuration.json`.
Relative config/output paths resolve against the project root, independent of
the terminal's working directory. File dialogs have the console as their parent;
starting a default run does not require a file dialog.

## Operate the running application

These commands connect to the existing console; they do not start a second
experiment engine. Run them with the project environment's Python interpreter:

```powershell
# Inspect the backend and whether the console has rendered its latest state.
.venv\Scripts\python.exe -m ai4swe app health
.venv\Scripts\python.exe -m ai4swe app status

# Configure and execute a bounded scripted test.
.venv\Scripts\python.exe -m ai4swe app configure --preset quick-demo --tasks code-clamp --repeats 1
.venv\Scripts\python.exe -m ai4swe app start --wait
.venv\Scripts\python.exe -m ai4swe app results

# Discover installed models, select the general model alone and check access.
.venv\Scripts\python.exe -m ai4swe app models --refresh
.venv\Scripts\python.exe -m ai4swe app configure --preset local-pilot --models qwen-general --tasks code-clamp --repeats 1
.venv\Scripts\python.exe -m ai4swe app check --wait
.venv\Scripts\python.exe -m ai4swe app status

# Stop, inspect previous runs, and get a specific run's checks/actions.
.venv\Scripts\python.exe -m ai4swe app stop
.venv\Scripts\python.exe -m ai4swe app history
.venv\Scripts\python.exe -m ai4swe app inspect runs/EXISTING_BATCH
.venv\Scripts\python.exe -m ai4swe app results --run RUN_ID
.venv\Scripts\python.exe -m ai4swe app events --after 0
```

`app configure` accepts `--config`, `--models` (IDs to retain), `--model-names`,
`--tasks`, `--repeats`, `--seconds`, `--tokens`, `--turns`, `--tool-calls` and
`--output-tokens`. Presets and JSON configs are mutually exclusive. Changing
an Ollama name uses its refreshed installed digest where available.

`app start --resume --output EXACT_BATCH_PATH` loads the original config and
uses the engine's existing source/config integrity checks. Historical batches
can always be viewed without requiring their old source to be active; resuming
them requires the exact frozen source. Completed failures are not rerun.

`app start` is asynchronous unless `--wait` is supplied. `app stop` is cooperative;
it waits for an in-flight provider call to return or time out. Configuration and
shutdown are rejected while an operation is active, rather than silently changing
a running experiment. A failing request prints a useful error and exits nonzero.

For a command-only process:

```powershell
.venv\Scripts\python.exe -m ai4swe app serve
```

The GUI can attach to an already-running command backend. `app shutdown` stops
an idle backend. Each command accepts `--project` and `--state` for another
explicitly selected project/connection file.

## API contract

The connection descriptor is `.runtime/application.json`. It contains an
ephemeral loopback URL and private token. Command clients read it automatically;
do not copy its token into documentation, logs, version control or tool output.
The backend binds only to `127.0.0.1`. Auth uses `X-AI4SWE-Token`; browser-origin
requests, CORS, redirects and unauthenticated requests are rejected.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/v1/health` | PID, revision, phase and recent GUI render acknowledgement |
| GET | `/v1/state` | Configuration, progress, live action, results and errors |
| GET | `/v1/models` | Last refreshed installed model inventory |
| GET | `/v1/history` | Saved batches under the project's runs folder |
| GET | `/v1/results?run_id=...` | Final checks, visible model outputs, actions and artifact paths |
| GET | `/v1/events?after=N` | Application events after a sequence number |
| POST | `/v1/configure` | Apply validated configuration/preset/limits |
| POST | `/v1/check` | Async connection or inventory check, no inference |
| POST | `/v1/start` | Start or explicitly resume a batch |
| POST | `/v1/stop` | Request cooperative cancellation |
| POST | `/v1/inspect` | Load saved results into the application |
| POST | `/v1/heartbeat` | GUI render acknowledgement; not an input automation API |
| POST | `/v1/shutdown` | Request idle application shutdown |

POST bodies are JSON objects, limited to 2 MB. `X-Request-Id` deduplicates the
last 32 successful command intents. Reusing an ID with different input returns
409. Clients do not automatically retry uncertain commands. The health/state
responses never contain the connection token or environment credential values.

Python callers can use the same transport without constructing HTTP requests:

```python
from ai4swe.control import Client

app = Client(root="path/to/project")
app.request("configure", {"preset": "quick-demo", "task_ids": ["code-clamp"]})
app.request("start", {}, request_id="my-one-intended-run")
finished = app.wait(timeout=120)
print(finished["phase"], finished["completed"], finished["successes"])
```

## Observability and testing

`.runtime/application.log` records application actions and callback exceptions
with rotation. UI validation errors remain visible instead of disappearing on
the next refresh. Each active run writes a small controller-owned `live.json`,
so clients can show model/tool activity while inference is pending. The full
trajectory remains authoritative. Windows sharing violations during atomic
snapshot replacement are retried; an optional live display write cannot fail
an otherwise correct run.

The default pytest command excludes the eight browser/desktop integration
tests. Agent-driven computer use requires the user's specific permission.
The command backend tests use simulated controls and real coding verification.
The legacy `scripts/ui-smoke.py` name now runs a command-only smoke test;
it does not launch or automate a GUI.

The November 14 verification tests cross-process commands, persistence, live
actions, cancellation, duplicate protection, connection errors, saved-result
inspection, token/origin handling and the GUI view-data contract. A GUI heartbeat
confirms that its event loop has rendered a revision; it is not a screenshot or
proof that every physical click has been tested.
