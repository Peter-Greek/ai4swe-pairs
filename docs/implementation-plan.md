# Implementation and research plan

Started November 11, 2026 from the October 27 fixed-pair proposal. The project
is standalone. Earlier switching experiments and BlaineDeck integration are
historical context, not implementation requirements.

## Research questions

1. When does a fixed leader/worker pair improve completion, efficiency or cost
   relative to both constituent models working alone under shared limits?
2. How does reversing model roles affect the result within each task domain?

The system measures complete workflows. Without homogeneous A/A and B/B pair
controls, observed benefits cannot be attributed specifically to model diversity.
No model switching, routing policy or reinforcement learning is needed for the
core study.

## Implemented foundation

| Work item | Implementation | Verification |
| --- | --- | --- |
| Reproducible plan | Seeded shuffled m² conditions; five repeats; task/domain validation | Matrix and configuration tests |
| Shared controller | Solo, leader and worker state machine; fixed assignments; shared usage and limits | Role, protocol, budget and false-completion tests |
| Native local inference | Ollama chat, installed digest checks, native usage, constrained JSON | Local pilot; transport tests |
| Hosted adapters | OpenAI Responses and Anthropic Messages; environment credentials; no retries | Local HTTP protocol tests; live hosted calls pending |
| Coding environment | Four small bugs/features; scoped files; fixed public and controller checks | Bug-fails/solution-passes checks |
| Browser environment | Resettable local forms; semantic browser tools; origin-limited context | All four real Chromium fixtures |
| Desktop environment | Native WinForms and AppKit fixtures; Windows UIA/macOS System Events | All four Windows fixtures; macOS pending |
| Experiment console | Tk UI using the same engine; configuration, progress, results and stop | UI visual/behavior checks; see progress |
| Persistence | Hashes, source snapshots, per-run trajectories, safe resume and process watchdog | Manifest/resume tests and native smoke |
| Analysis | All-attempt cost/resource ratios; whole-task uncertainty; paired role comparisons | Statistical edge-case tests |
| Billing and exports | Actual hosted-charge CSV reconciliation; scored-only task-grouped outcomes | Matching, missingness and leakage tests |

## Next research steps

1. Finish protocol-feasibility pilots. Determine whether the installed low-bit
   Qwen3-Coder-Next can follow the same action protocol as the general model.
   Freeze the output schema and review cold-load versus warm-model policy.
2. Create a dedicated pilot task set and revise the final 12 tasks. Starter
   tasks already exercised during bring-up are not an untouched evaluation
   holdout. Add tasks with enough planning/review difficulty to make RQ1/RQ2
   informative; the present document forms are intentionally small.
3. Verify macOS end to end. Do not combine macOS and Windows outcomes in a
   single model comparison. Pin hardware, runtime, browser, model digests,
   quantization, context and effort separately for each machine.
4. Freeze task definitions, final checks, prompts, limits, model pool and
   failure handling before running the scored matrix. Start a new batch for
   every change. Confirm current course submission requirements separately.
5. Run the 240 initial trials on the chosen platform. Inspect coverage and
   instrumentation failures; retain all attempts. Add hosted models in later
   pinned batches with the same protocol and actual billing evidence.
6. Write the report around per-task successes out of five, paired condition
   differences and quality/resource tradeoffs. Explain the small task sample,
   quantization effects, protocol failures and adapter differences.

## Later extensions

- Homogeneous A/A and B/B role controls to separate review structure from
  heterogeneity; ablations of observation sharing and leader review prompts.
- Larger tasks or external benchmarks using their actual reset and scoring
  protocols, without calling this custom suite OSWorld/WebArena/SWE-bench.
- A pre-task configuration selector trained only after matched outcomes exist.
  All repeats/prefixes of each task remain in the same split. Exported outcomes
  are observations, not automatically optimal configuration labels.
- Strong OS/container sandboxing before admitting untrusted repositories,
  arbitrary code, external browser sites or third-party desktop applications.

The term-project deliverable can be useful even if pairs lose: reliable
negative findings and explicit resource costs answer the stated questions.
