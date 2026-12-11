# Raw model outputs

One gzip-compressed JSON Lines file per final campaign. Each line is one planned workflow,
in plan order, with everything the models were sent and returned:

| file | workflows | native calls | graded modules | plans |
| --- | ---: | ---: | ---: | ---: |
| `compact-measurement-20261124-v2.jsonl.gz` (repair) | 432 | 863 | 407 | 431 |
| `compact-implement-measurement-20261128-v2.jsonl.gz` (implementation) | 288 | 576 | 282 | 288 |
| `compact-mid-measurement-20261128.jsonl.gz` (mid) | 240 | 432 | 240 | 192 |
| `compact-calibration-20261124-v2.jsonl.gz` | 6 | 12 | 6 | 6 |
| `compact-implement-calibration-20261128-v2.jsonl.gz` | 6 | 12 | 6 | 6 |
| `compact-mid-calibration-20261128.jsonl.gz` | 3 | 6 | 3 | 3 |

December coding campaigns, one file per stage (`<campaign>__<stage>.jsonl.gz`, built by
`tools/export_december.py` with the same record fields):

| file | workflows | native calls | graded modules | plans |
| --- | ---: | ---: | ---: | ---: |
| `coding-opus-tier-20261204__measurement.jsonl.gz` | 256 | 464 | 254 | 208 |
| `coding-opus-tier-20261204__calibration.jsonl.gz` | 14 | 28 | 13 | 14 |
| `coding-frontier-tier-20261205__screen.jsonl.gz` | 126 | 252 | 111 | 126 |
| `coding-frontier2-tier-20261206__screen.jsonl.gz` | 105 | 207 | 72 | 102 |
| `coding-frontier2-tier-20261206__rescreen.jsonl.gz` (Haiku at 128K) | 15 | 30 | 15 | 15 |
| `coding-frontier2-tier-20261206__measurement-medium.jsonl.gz` | 64 | 116 | 63 | 52 |
| `haiku-probe-20261207__full.jsonl.gz` (exploratory) | 4 | 8 | 4 | 4 |
| `haiku-probe-20261207__nothink.jsonl.gz` (exploratory) | 4 | 8 | 4 | 4 |

December stage entries carry `"outcome_file"` (whether the call's `outcome.json` existed). In the frontier 1
screen it is `false` for the coding calls of three workflows that ended as `interrupted_native_call` (an
interrupted session, `0024`, `0056` and `0070`); they are infrastructure losses, not failures. Browser campaigns are not in `outputs/`: their requests, actions and replies are in the run transcripts
(`experiments/<campaign>/**/runs.tar.gz`).

November measured total: 960 workflows, 1,871 native calls. Repair has 863 calls because one planning
call ended with unknown usage and its workflow never reached the coding stage. The mid tier has
48 direct workflows (one call, no plan). Workflows without a graded module ended with an
output-limit, output-format or unknown failure; their `stages` still hold the returned text
where the CLI returned any.

Built by `tools/export_from_runtime.py` from the runtime folders
(`attempts/<id>/{packet.json, outcome.json, cli/*/request.json}`, `workspaces/<job>/solution.py`
and the queue database). Not included: raw CLI event streams (`native.json`, which carry session
ids), worker stdout/stderr, permits (nonces), ledgers and the SQLite databases.

## Record fields

| field | meaning |
| --- | --- |
| `campaign`, `tier`, `data_role` | Campaign folder name, `repair` / `implement` / `mid`, `prospective-measurement` or `calibration`. |
| `job_id`, `task`, `family`, `repeat`, `condition`, `planner`, `coder` | As in `trials.csv`. |
| `role` | `solo`, `same-model-mixed-effort`, `cross-model`, `direct`, `solo-rerun`. |
| `state` | `done` for every final workflow. |
| `plan_phase_state`, `code_phase_state` | Queue phase states: `complete`, `failed`, `skipped` (direct), `pending` (never reached). |
| `plan_text` | The plan the coder received (the decoded `plan` field, cut to at most 1,200 characters by `compact_protocol.decode`). `null` for direct workflows and failed plans. |
| `candidate_source` | The returned module source that was saved and graded. |
| `candidate_graded` | Whether the module was graded (false when no module was produced). |
| `result` | The final workflow result, identical to `data/<campaign>/results/<job_id>.json`. |
| `stages` | One entry per native call, in order (below). |

### `stages[]`

| field | meaning |
| --- | --- |
| `stage` | `plan` or `code`. |
| `attempt_id`, `attempt_folder` | Queue attempt id (= `calls.csv` `id`) and the runtime folder name. |
| `provider`, `model_id` | Subscription CLI and configuration id (e.g. `haiku-low`). |
| `attempt_state`, `started`, `finished` | Queue state (`settled`) and UTC timestamps. |
| `reservation`, `charge`, `requests`, `known_tokens`, `unknown` | Budget accounting, as in `calls.csv`. |
| `request.messages` | Exactly what the controller sent: `[system prompt + response_schema, user JSON packet]`. Identical to the CLI-side `request.json` (checked during export). |
| `request.max_output`, `request.reservation`, `request.seed`, `request.not_before`, `request.not_after` | Output ceiling (6,144 repair; 8,192 implementation/mid), token reservation, seed field, permit window. |
| `request.source_hash`, `request.sandbox_hash` | Frozen harness source and WASI runtime hashes. |
| `request.model` | Model spec (requested model, effort, declared context 65,536, provider). |
| `request.identity` | CLI attestation at call time: executable path in the guest, executable SHA-256, CLI version, account type/billing attestation (subscription only, no paid overflow), guest worker hash, `tools: disabled/denied`. The VM session id was removed. |
| `outcome` | Worker outcome: `status`, `error`, `error_kind`, `security_event` (when checked), `value` (decoded plan/module), `known_tokens`, `charge`, `requests`, `unknown`, `seconds`, `finished_at`, `permit_revoked`. |
| `reply` | Parsed CLI reply: `text` (the raw JSON string returned), `input_tokens`, `output_tokens`, `cache_tokens`, `native_turns`, `native_service_seconds`, `native_turn_seconds`, `native_input_tokens`, `seconds`, `model`, `requested_model`, `effort`, `transport`. `null` if the CLI returned nothing parseable. The vendor session/request id was removed. |

## Reading the files

```python
import gzip, json
with gzip.open("outputs/compact-mid-measurement-20261128.jsonl.gz", "rt", encoding="utf-8") as f:
    records = [json.loads(line) for line in f]
```

Or unpack one campaign into browsable folders (`<job_id>/plan.txt`, `candidate.py`, `meta.json`):

```
python scripts/extract_outputs.py compact-mid-measurement-20261128 --out extracted/
```
