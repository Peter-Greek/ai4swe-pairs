# Screenshot-only browser pilot (`ui-2-visual`), staged Dec 6, 2026

Follows the [browser modality audit](../browser-modality-audit-20261205/review.md). That audit found the
browser tasks are semantic (DOM text plus element IDs, no pixels). On Dec 5 the user chose to add a
screenshot-only pilot. Built only by the claude4 session (account rule of Dec 5).

## Status

- **Staged, not merged, no model calls.** The code is in `tmp/browser-visual-staging/` (a copy of `src`,
  `tests`, `configs`, `scripts`, `tools`). `src/` stays frozen until frontier collection ends: the frontier
  campaigns refuse to run if the source hash (`08b9f36d…`) changes, and calibration and measurement must
  share one source.
- Zero-inference tests in staging: `tests/test_browser_visual.py` 29 passed. Full staging suite (all files
  except the unchanged, CPU-heavy `test_frontier_cases.py`): 619 passed, 1 failed. The failure was only the
  missing `experiments/` folder in the staging copy. That test (frozen implementation-tier tasks are
  byte-identical) passes when run from the project root against the staging code. Ruff clean. Log:
  `tmp/browser-visual-staging-pytest.txt`.

## Design

- **Same sites, data and grading.** Each semantic browser task `b2-<family>-<seed>` gets a twin
  `b2v-<family>-<seed>` (16 measurement + 4 calibration). Initial data, expected state and the oracle are
  identical. Only the modality and the instructions change. Semantic task IDs and counts are unchanged.
- **What the model sees:** only a PNG screenshot of the real Chromium window (1920x1080, Xvfb in the
  guest), sent as native image input. No DOM text, no element IDs, no page path.
- **How the model acts:** the desktop tool set (`desktop.observe`, `click(x, y)`, `type`, `key` from a fixed
  list, `scroll`, and `note`, a scratchpad that does nothing on screen). The guest performs these with
  `xdotool`, the same commands the desktop tasks use, then waits for page load and takes a new screenshot.
- **Controller-only view.** The scripted self-test solver cannot read pixels, so during `suite self-test`
  only, the guest adds element boxes (`controller_view`). This is switched on by an environment variable that
  only `self_test` sets. Model runs (`suite run`) refuse to start when it is set. The host raises an error if
  the view ever comes back when not enabled.
- **Admission:** visual tasks must be in their own plan (never mixed with semantic ones), and only Claude
  models (Haiku, Opus) are admitted. Google models are blocked for pixel tasks as before.

## Plan after frontier collection (not yet run)

1. Merge staging into `src`, then run the full test suite.
2. Run the VM self-test with zero inference, using the reference policy (every task must pass) and the wrong
   policy (every task must fail) on all 20 twins.
3. Calibration pilot: Haiku and Opus solo at low effort on the 4 calibration twins, under the account gauge.
4. If step 3 works end to end, run the 16 measurement twins with the same two models. Compare against the
   semantic results on the identical instances. Report delivery failures separately from task failures.

The desktop pilot (0 of 6 delivered workflows passed) suggests pixel-only tasks will be much harder for the
small model, so a low pass rate is a plausible outcome and will be reported as measured.
