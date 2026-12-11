# Experiment protocol

This is the implementation's draft procedure. No scored study was performed
during initialization. The October 27 research questions and fixed model
assignments remain the study's source of scope.

## Conditions and coverage

For m models, enumerate m solos and m(m−1) ordered heterogeneous pairs: m²
conditions. For 12 tasks and five repeats, this is 60m² runs, initially 240.
Every task/condition cell has five independent fresh sessions. A seeded random
shuffle mixes conditions, tasks and repeat IDs. The same repeat ID uses the
same generation seed where the provider supports it; determinism is not
assumed. OpenAI and Anthropic adapters do not currently send a seed.

The initial config uses installed Ollama tags with digest prefixes. Freeze
records full installed digests, actual model metadata and quantization.
Tags can be operator-created aliases: for example, the installed `qwen3.8:27b`
tag reports `qwen35` in its model details. Use the recorded metadata/digest
when describing the tested model, rather than inferring architecture from a
friendly tag. Different context aliases or quantizations of the same underlying
model do not establish a heterogeneous-model comparison.

## Pilot and freeze

1. Run `doctor`; verify actual inference and action-protocol support separately.
2. Pilot dedicated calibration tasks on the intended study machine. Establish
   viable model quantization, context, native control support and fair limits.
3. Replace or clearly account for starter tasks already seen during bring-up.
   Freeze the final 12 goals, resets, checklists and final checks before scored
   outcome inspection. Keep pilot results out of scored analysis/exports.
4. Copy `study-draft.json` to a named study config; set confirmed model
   identities, five repeats, exact tasks and limits. Freeze into a new directory:

   ```powershell
   .venv\Scripts\python.exe -m ai4swe freeze --config configs/my-study.local.json --output runs/my-study
   .venv\Scripts\python.exe -m ai4swe run --config configs/my-study.local.json --output runs/my-study --resume
   ```

5. Hold OS, hardware, runtime, prompts, context and quantization fixed within
   the comparison. Record interventions and competing GPU workloads. Run a
   separate batch after any change. Preserve the frozen source to reproduce
   the implementation associated with each result.

## Limits

The example limits are provisional: 240 seconds, 24,000 combined native tokens,
40 model turns, 30 tool actions and 2,048 output tokens per call. The short pilot
uses 20 turns, 12 tool actions and 1,024 output tokens. All pair limits cover
both agents' full planning, repeated context, execution, review and communication.

A conservative UTF-8 byte reservation checks incoming context and reserves
the next output allowance. It can stop earlier than a native tokenizer would;
it is explicitly recorded as `input_reservation_limit`. Native returned usage
determines final token compliance. Delayed usage can reveal an overrun; that
run fails and no subsequent task tool is executed. Missing counters halt the
run and remain missing in aggregate metrics.

Time starts before task setup and includes model loading, execution and final
checks. Native supervisor time also includes worker spawn/cleanup overhead;
the worker-only time is saved separately. Cleanup is separately recorded in
direct runs. The outer watchdog is a backstop, not an extra successful-task
allowance. All overrun statuses count as failures.

**Current Ollama load policy:** `keep_alive: 0` unloads after every generation.
This makes per-call cold loading explicit and bounds resident model overlap,
but can impose a large coordination penalty. The pilot measured this policy;
it should be reviewed before the scored study. A warm-model policy would be
a different frozen protocol and must not be mixed into the same comparison.

## Verification and metrics

| Metric | Definition |
| --- | --- |
| Complete success | Agent emitted final completion; every required acceptance/regression check passed; limits respected |
| Quality | Fraction of the fixed final checklist passing, alongside complete success |
| Elapsed time | Setup through final verification, plus supervisor overhead for native batch runs |
| Native tokens | Sum of all provider-reported input/output tokens for all calls; missing if incomplete |
| Cache tokens | Reported separately; OpenAI/Ollama cache reads are subsets of input; Anthropic read/create input is added to its uncached input count |
| Coordination | Leader/worker message count, leader tokens and per-role model call time; full messages retained |
| Tool use | Every attempted action counts, including a tool error |
| Local memory | Sampled peak harness/child RSS and Ollama-service RSS, separately; not GPU-memory measurements |
| Actual hosted cost | Matched operator-supplied per-response charges; unavailable until reconciled |
| Estimated hosted cost | Optional operator-configured input/output rates; no default current-market prices |
| Per-success resources | Sum across all attempts, including failures, divided by complete successes; undefined for zero successes |

Return code/agent claims never override final checks. Local runtime and memory
are not assigned a dollar cost. Estimated prices currently do not model cache
discount tiers, provider credits or subscription allowances. Record those
limitations when using an estimate.

Reconcile actual hosted response charges from a CSV with exactly
`request_id,actual_usd` columns:

```powershell
.venv\Scripts\python.exe -m ai4swe reconcile runs/my-hosted-pilot --csv path/to/billing.csv
```

Unknown IDs, negative charges and duplicate rows fail validation. Any hosted
request lacking a corresponding response/charge keeps that run's actual cost
missing. The CSV is operator-provided billing evidence, not independently
authenticated by this tool. Local monetary cost remains separate.

## Analysis and later learning

Report successes out of five for every task/condition. Analyze each domain
separately. Compare each ordered pair with both constituent solo baselines and
the reverse pair on matched task/repeat cells. Resample whole task clusters
with 2,000 deterministic bootstrap draws; never treat the five repeats as five
new independent tasks. Four tasks per domain provide limited uncertainty
estimates. Missing cells are reported and unmatched trials are counted.

Use performance, time, tokens and actual/estimated cost side by side. The report
does not choose a universal winner or invent a utility score. State exactly
which configurations were tested in additional-model batches.

`export` accepts only scored evidence and emits observed outcomes, task IDs and
stable whole-task train/validation/test membership. It omits prompts, verifier
contents and hidden reasoning. Small hash-based splits may be empty; choose a
larger held-out task design before training a selector. Observations do not
provide missing counterfactual outcomes or prove an optimal action label.
