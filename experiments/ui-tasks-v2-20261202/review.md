# UI-2 browser/desktop tasks, readiness and partial pilot (Dec 2-3, 2026)

Goal: extend the pair-vs-solo study from coding to browser use and computer (desktop) use with
Luna, Haiku and Hydrogen at low effort. This folder holds the readiness checks, the new `ui-2` task
version, its validation and a partial pilot. **No measurement campaign was launched.**

## Verified

### Readiness (zero inference)

- Before starting: no QEMU or AI4SWE process was running and both VMs were stopped. The four compact
  campaign tasks were already disabled. Two expired November 16 one-shot tasks (`AI4SWE-20261116-Stop`,
  `-Wake`) were still enabled with no next run time; I disabled them. No AI4SWE scheduled task is enabled.
- `suite doctor` works ([VM stopped](readiness/doctor-vm-stopped.json); with the account VM, all six
  Luna/Haiku/Hydrogen low/medium routes verified: [doctor](readiness/doctor-account-vm.json)).
  CLI versions are unchanged: Codex 0.169.0, Claude Code 2.1.326, Antigravity 1.5.9.
- `suite self-test` on the existing 12 tasks passed **12/12** on real action VMs with 0 model calls
  ([log](readiness/self-test-ui1.log)). The `ui-1` worker and task definitions are byte-identical to the
  November 17 frozen copies.

### New task version `ui-2` (40 instances)

Four families per domain, each with one calibration instance (`-cal`, pilot only) and four measurement
instances (`-1`..`-4`, never run with a model). Generators are seeded per family and instance.

| Domain | Family | What the model must do | Graded state |
| --- | --- | --- | --- |
| Browser | invoices | filter a paginated list, open each invoice's revision history, apply approval/void rules, submit | last reconciliation submission |
| Browser | shop | pick a monitor (stock/rating/budget, detail page), a compatible cable, the best eligible coupon, check out | exactly one order: items, coupon, shipping |
| Browser | calendar | read 3 people's busy blocks and room bookings, find the earliest feasible slot/room, fill the booking form | exactly one booking: title, day, start, duration, room, attendees |
| Browser | tickets | find open/pending tickets whose latest message is an outage, set P1 and today's on-call engineer, save | every ticket's priority/assignee/status (12 checks) |
| Desktop | release | tick the right file per document in a scrolling list using withdrawal/approval notes, publish | last publish + no unsaved changes |
| Desktop | ledger | replay transfers (duplicates, insufficient funds, reversals) from a scrolling table, post balances | last post + no unsaved changes |
| Desktop | memo | apply approved change requests to entries, radios and checkboxes, save | last save + no unsaved changes |
| Desktop | export | set region/columns/total/formats/file name, type the checked total, export | options + exported CSV/text files |

- Browser: a server-rendered multi-page site on guest loopback; the model sees page text plus element
  IDs and can only `observe`, `click(target id)` and `fill(field id, value)`. Desktop: a multi-tab GTK app
  on the private Xvfb display; the model sees PNG screenshots and can `click`, `type`, `key` (allowlist)
  and `scroll`. Isolation is unchanged: fresh no-egress action VM per trial, no host shares/clipboard,
  no host input.
- Models receive only the public goal and their observations. Expected states come from
  `ui2_oracle.py`, which applies the rules directly to the raw data; grading compares the saved state
  and exports on the host and never trusts guest success flags or guest-computed totals.

### Validation (zero inference)

- Reference solvers (`tests/fixtures/ui2_reference.py`) read only goals and observations for browser
  tasks (and the rendered layout/data for desktop) and use logic written separately from the oracle.
  Each family also has a deliberately wrong policy (latest revision, first eligible coupon, ignoring room
  bookings, any-message outage, ignoring notes, applying duplicates, appending text, no total row).
- Offline (`tests/test_ui2_tasks.py`, 61 tests): reference passes and wrong policy fails on all 40
  instances and on 30 extra seeds per family (240 more instances); doing nothing, malformed exports,
  duplicate orders/bookings, wrong shipping, status changes, unsaved edits and forged data hashes all fail;
  invalid element IDs, stale observations, URLs and out-of-range coordinates are rejected before reaching
  the guest; screenshot paths/hashes are stripped from model messages.
- Real VMs: reference solver **40/40 passed** ([log](readiness/ui2-self-test-reference.log); median
  80 s browser / 59 s desktop, ~37 s VM setup). Wrong policy on the 8 calibration instances: **0/8 passed**,
  each failing exactly its intended check ([log](readiness/ui2-self-test-wrong.log)). Real Chromium
  observations matched the offline parser exactly (15/15).
- Full non-UI suite: **517 passed, 12 failed** ([output](readiness/pytest-full-after-reservation-fix.txt)).
  All 12 failures are compact-campaign tests whose default deadline is the closed Dec 2 16:00 UTC cutoff;
  with that clock pinned to Dec 1 (test-only plugin `tools/pin_compact_clock.py`, no source change) all 54
  compact tests pass. Ruff passed. Source hashes: [source-hashes.json](source-hashes.json).

### Source changes (all additive; `ui-1` behavior unchanged)

New: `ui2_tasks.py`, `ui2_oracle.py`, `vm_ui2.py`, `assets/vm-ui2-worker.py`, `tests/test_ui2_tasks.py`,
`tests/fixtures/ui2_reference.py`. Edited: `tasks.py` (register ui-2), `environments.py`, `safety.py`,
`schema.py` (admit ui-2 only on the VM backend), `vm_ui.py` (strip `_evidence` from model messages; ui-1
messages are identical), `suite.py`/`cli.py` (ui-2 limits, `--select`, per-model `--model-requests` and
`--model-tokens` caps, `self-test --solver reference|wrong`, and the reservation fix below).

**Fix found by the pilot:** `suite run` reserved only context + output (73,728 tokens) per call. Codex
sometimes issues several internal model requests in one native turn (one Luna call reported 105,993
input tokens), which correctly tripped the unknown-usage stop. The suite permit now uses the same
conservative reservation as `coding_study` and the compact campaign: (context + output + 32,768) x 3.

## Pilot (partial; calibration instances only)

Plan and caps were written before the first call: [pilot-plan.md](pilot/pilot-plan.md). First model call
06:36 UTC, last workflow finished 07:07 UTC. Accounting: [pilot-summary.csv](pilot/pilot-summary.csv),
[pilot-summary.json](pilot/pilot-summary.json).

| Workflow (browser, low) | Result | Calls | Tool calls | Native tokens | Seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| invoices, Luna solo | fail (token cap, no submission, wrong rule use) | 24 | 17 | 617,108 | 279 |
| invoices, Hydrogen solo | pass | 15 | 14 | 194,276 | 177 |
| shop, Hydrogen solo | pass | 15 | 14 | 192,263 | 176 |
| calendar, Hydrogen solo | pass | 19 | 18 | 277,842 | 238 |
| tickets, Hydrogen solo | pass | 20 | 19 | 288,865 | 208 |
| tickets, Luna leads Hydrogen | pass | 22 (2 leader) | 19 | 318,346 | 232 |

Totals (conservative charge): Luna 32 requests / 699,507 tokens; Haiku 1 / 65,664; Hydrogen 93 /
1,284,347. 6 of the allowed 40 workflows. No call was replayed.

Observed failure modes and costs:
- **Claude was unavailable:** Haiku's first call (a memory probe, before any Haiku task) returned HTTP 429
  `usage_limit_reached`, "You've hit your 5-hour limit · resets 9:30am (UTC)", with 0 input/0 output tokens.
  The window was exhausted by other use of the same account before the pilot. The guard stopped that run
  and kept the full 65,664-token reservation. I did not admit Haiku again.
- **Luna/Codex token overhead:** about 9.3K tokens per call before any task text, and many calls were
  2-7x the expected input because Codex made several internal requests per turn. Luna exceeded the
  600K per-trial cap on the shortest browser family. Codex quota moved only from 1% to 2% (5-hour
  window) and stayed at 23% weekly over those 28 calls, so this is a budget/limit problem, not quota.
- **Luna protocol errors:** six replies contained two JSON actions and one began with prose; each costs a
  turn under the unchanged one-action protocol.
- **Pair protocol works:** the leader delegated once and closed once; leader overhead was 2 calls and
  26.5K tokens (about 8% of the workflow).
- **Hydrogen browser looks near ceiling:** 4/4 calibration families on the first attempt with 14-19 tool
  calls (about 13-15K tokens per call). One instance per family is not enough to conclude this.

## Pilot window 2 (Dec 4, approved; calibration instances only)

The user approved one more window inside the remaining pilot budget and asked that all further Claude
testing use the professor's team plan. Changes made before its first call:
- **Claude route switched to the team plan.** The guest bridge (`assets/vm-study-client.py`) now uses the
  `~/.claude2` profile. `vm_clients.identity` additionally requires profile `.claude2` and subscription
  type `team`, together with the existing claude.ai / first-party / `stripe_subscription` / extra-usage-off
  checks, so a call cannot fall back to the personal Pro sign-in. A metadata-only check verified team
  seat tier `team_labs_premium`, extra usage disabled ([identity](readiness/team-profile-identity.txt)).
- After step 2 exposed the desktop memory problem: a controller-local `desktop.note` scratchpad tool (no
  guest action), a desktop goal sentence saying only the newest screenshot is shown, and a goal sentence
  explaining that tools are requested as JSON and run by the controller. Validated offline (88 ui-2/VM tests),
  on real VMs (2/2 scripted) and in the full suite (519 passed; same 12 date-dependent compact failures,
  54/54 with the pinned clock).

| Workflow (low) | Result | Calls | Native tokens | Seconds |
| --- | --- | ---: | ---: | ---: |
| browser invoices, Haiku solo | fail: Claude took 2 native turns (strict transport stop) | 9 | 46,955 | 119 |
| browser tickets, Haiku solo | pass | 23 | 240,306 | 187 |
| browser shop, Haiku solo | pass | 15 | 93,952 | 133 |
| browser calendar, Haiku solo | pass | 19 | 168,067 | 202 |
| browser tickets, Haiku leads Hydrogen | pass | 26 | 378,690 | 284 |
| desktop release, Luna solo | fail: claimed tools unavailable after 1 call | 1 | 19,670 | 50 |
| desktop release, Haiku solo | fail: alternated tabs 28 times, never ticked a file | 32 | 254,725 | 243 |
| desktop export, Luna solo | fail: claimed tools unavailable | 5 | 146,284 | 104 |
| desktop ledger, Luna solo | stopped by `suite stop` before its first call | 1 | 0 | 60 |
| desktop release, Luna solo (with fixes) | fail: used notes, then prose/double-JSON errors and "tools unavailable" | 16 | 335,717 | 211 |
| desktop release, Haiku solo (with fixes) | fail: tool limit; tab switching and scrolling, no ticks | 38 | 340,682 | 325 |
| desktop export, Luna solo (with fixes) | fail: per-workflow token cap | 25 | 618,680 | 326 |
| desktop export, Haiku solo (with fixes) | not run: Haiku pilot request cap reached | 2 | 2,298 | 42 |
| browser shop, Luna solo (with fixes) | fail: "no way to issue those browser actions" | 6 | 95,596 | 117 |

**Pilot totals (both windows): 20 workflows, 9 passed.** Within the brief's caps: Luna 93 requests /
1,994,887 tokens; Haiku 149 / 1,247,707 (one zero-usage 429 kept at its 65,664 reservation); Hydrogen 118 /
1,659,524. No call was replayed. Codex quota ended at 1% (5-hour) and 11% (weekly).

What the pilot established (one calibration instance per family, so these are calibration facts,
not estimates):
- **Browser works for Hydrogen and Haiku** (7/8 solos; the one Haiku failure was a transport stop), and
  both browser pairs passed. Leaders cost about 2-4 calls and roughly 0.03M tokens per workflow. Per-workflow
  cost: Hydrogen 0.19-0.29M, Haiku 0.09-0.24M. Browser solos are close to ceiling.
- **Luna cannot act as an executor through Codex** in this JSON-action protocol: 0/5 executor workflows.
  It repeatedly says the listed tools are unavailable, adds prose or double JSON objects, and its Codex
  overhead (about 9K tokens per call plus internal multi-request turns) reaches the 600K cap. As a
  leader it worked (1/1).
- **Desktop, as designed, is at floor**: 0/6 delivered workflows. The tabbed layout with a scrolling list
  needs memory across screenshots; even with the note tool, Haiku kept switching tabs and scrolling and
  never acted. It needs a single-screen redesign before any measurement.
- **Claude strict-turn rule:** 1 of 5 Haiku browser workflows was stopped because Claude Code reported 2
  native turns with no permission denial and a valid final action (likely a rejected native call to
  `browser.click`). This penalizes Claude specifically; relaxing it needs the user's approval.

## Not done / pending

- Window 1 stopped after 6 workflows when the session paused for about 16 hours, which also closed its
  4-hour window. During that pause the account VM, which I had left running between stages, went down
  with the Windows host before its deadline. Afterwards `qemu-img check` was clean, sign-ins were intact,
  and the VM stopped cleanly. Window 2 then ran with the user's approval.
- The pilot budget is used up for Haiku (149/150 requests). Desktop needs a redesign and a small new
  calibration before it can be measured; that needs approval.
- No measurement call has been made. The measurement design is in
  [measurement-design-proposal.md](measurement-design-proposal.md) and needs the user's approval.
- The account VM the user opened on Dec 4 is stopped at the end of this work; no scheduled task, daemon
  or background process is left.
