# Task definitions

The exact task objects the controller graded, copied from each runtime campaign's `tasks/`
folder (`Task.frozen()` written as JSON). `plan.json` `task_hashes` holds the SHA-256 of the
canonical JSON of each file, and `tests/test_committed_data.py` checks that the builders in
`src/ai4swe/compact_tasks.py` regenerate every file exactly.

| folder | builder | instances | contents |
| --- | --- | --- | --- |
| `repair/` | `compact_tasks.build(name, repeat, calibration)` | `repair-{portfolio,route,ledger,packages}-r{1,2,3}` + `repair-route-cal1` | Faulty module (`files["solution.py"]`), full contract with stated bounds (`goal`), public examples, private groups `fresh-seeded` (16 cases) and `bounded-scale` (1 case). |
| `implement/` | `compact_tasks.build_hard(...)` | `implement-{...}-r{1,2}` + `implement-route-cal1` | Empty stub, full original contract (up to 18 projects, 60 nodes, 2,000 events, 8 packages), public examples, every private group of the original task plus a fresh full-size `holdout-scale` instance. |
| `mid/` | `compact_tasks.build_mid(...)` | `mid-{calc,holds,justify,lfu}-r{1..4}` + `mid-calc-cal1` | Empty stub, specification-heavy contract, 3 public examples, 38-82 private cases (calc 82, justify 43, holds 40, lfu 38). |

Fields: `id`, `domain`, `goal` (contract shown to the models as `contract`), `files`
(`solution.py`, shown as `module`), `entrypoint`, `public_cases` (shown as `examples`),
`private_cases` (never shown; `{group: [{id, args, expected | exception}]}`), `suite`, and
unused legacy fields. Expected values come from controller-side oracles
(`src/ai4swe/reasoning_cases.py` for repair/implementation, `src/ai4swe/mid_cases.py` for mid;
the mid oracles were written independently of the reference solutions).

Trusted reference solutions: `tests/fixtures/reasoning/{portfolio,route,ledger,packages}.py`
(repair and implementation) and `tests/fixtures/mid/{calc,holds,justify,lfu}.py`. The WASI
tests check that every faulty module or stub fails and every reference passes all groups.

What a model saw for a task is `compact_tasks.public_packet(task)`:
`{"task", "contract", "module", "examples"}` plus `"mode": "implement"` for the
implementation and mid tiers. See `prompts/examples/` for real requests.
