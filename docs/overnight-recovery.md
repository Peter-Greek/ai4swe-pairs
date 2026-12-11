# Explicit recovery without retrying an uncertain attempt

At 03:05 EST on November 16, the first coding trial timed out. The owned model
job was stopped, its permit revoked and its incomplete native token usage left
missing. The 03:32 conductor review observed the stop. The original trial is
retained as a failed workflow; it is never rerun or promoted to success.

Three responses reported 2,243 native tokens. The fourth request timed out
without complete usage. Repeated cold loads cost 41.0, 32.0 and 27.6 seconds in
the three completed calls, contributing to exhaustion of the frozen 240-second
trial budget. The budget, keep-alive policy, prompts, model identities and tools
remain unchanged for continued trials. This is pilot feasibility evidence.

`scripts/recover-overnight.py` is a separately hashed operational adapter. It
uses the unchanged frozen engine's existing `resume=True` API. Before resuming:

- The exact original plan, source/config/manifest hashes and terminal parent
  state must match; the previous permit must be revoked, coordinator lock
  absent and dedicated model port unoccupied.
- Every recognized prior attempt needs its terminal result. Incomplete or
  unrecognized attempts block continuation, rather than being repeated.
- Original batch artifacts are copied unchanged into a fresh epoch. The engine
  skips completed failures and successes. The original directory remains intact.
- Every historical model request is charged its full configured context plus
  maximum output envelope for admission accounting (or a larger observed native
  count). For the first epoch this is **4 requests and 36,864 budget tokens**.
  Actual known native tokens remain 2,243; the missing response stays missing.
  The conservative charge is not reported as actual model usage.
- The new ledger starts with those charges, not zero. Caps remain 160 trial
  identities, 3,000 requests and four million budget tokens across the history.
  Subsequent snapshots recount their complete copied trajectories once, avoiding
  double-counting inherited artifacts. Artifact caps include earlier epochs.
- A new unknown request still stops the entire epoch and its owned model job.
  A deliberate conductor invocation can authorize a bounded sequence of up to
  160 epochs covering different remaining trial identities. Local progression
  is allowed only for a terminal timeout at the original time budget, after
  quiescence, renewed aggregate accounting and proof of a newly completed
  identity. Other transport failures, ambiguous state or no progress require
  another review. There is no retry of the uncertain request or failed trial.
  The one-hour AI lease, 30-minute review cadence, original resource caps and
  11:00 deadline continue to gate every request and epoch. The local adapter
  cannot renew that lease or clear the stop switch.

Ollama documents `num_ctx` as context size and `num_predict` as the maximum
generated tokens; both are explicitly bounded in every original provider call.
[Ollama parameter reference](https://docs.ollama.com/modelfile#valid-parameters-and-values).
Recovery refuses missing request envelopes or requests absent from trajectories.

The original engine/sandbox source remains pinned. Each recovery directory saves
the operational adapter source, its hash, parent evidence hashes and accounting
audit. The monitor stops if that adapter changes. The 11:00 Windows stop helper
also recognizes only the exact recovery launcher with matching hashes in the
active-pointer and permit records, in the correct project and time window.

The review cadence remains 30 minutes with a one-hour lease. This adapter only
enables a proven continuation of remaining trial identities; it does not make
the timed-out request billable usage known or rewrite the failed trial.
