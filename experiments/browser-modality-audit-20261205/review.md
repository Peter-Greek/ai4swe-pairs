# Browser modality audit (Dec 5, 2026)

Question from the Dec 4/5 meeting with the professor: does the browser measurement run headless, and is it a
fair test of real browser use (screenshots) or does the model navigate through developer tools? Answered by
reading the frozen source used for the UI-2 measurement. No model calls.

## Verified from the code

- **Not headless.** The guest starts a virtual X display (`Xvfb :99`, 1920x1080) and launches Playwright
  Chromium with `headless=False` in `--kiosk` mode on that display, with a 1920x1080 viewport
  ([vm-ui2-worker.py:563](../../src/ai4swe/assets/vm-ui2-worker.py), Xvfb at line 880, size at line 26).
  The browser really renders the page; nobody watches the display.
- **The model never sees pixels.** Browser tasks use the modality `browser-semantic`
  ([vm_ui2.py:43](../../src/ai4swe/vm_ui2.py)). Each observation takes a `scrot` screenshot, but the host
  keeps it only as evidence with `image_input: false` (vm_ui2.py:142-152). Images are attached to the model
  message only when `image_input` is true, which is only for desktop tasks
  ([vm_ui.py:195-204](../../src/ai4swe/vm_ui.py)). The saved PNGs (for example 21 in
  `ui-browser-measurement-20261204/runs/w01/batch/attempts/0000-b2-tickets-2-solo-haiku-low-r1/screens/`)
  were never sent to a model.
- **What the model does see.** A JavaScript extractor runs in the page (`EXTRACT`, vm-ui2-worker.py:489) and
  returns: (1) the text of headings, paragraphs, list items and table rows inside `<main>` (table cells
  joined with `|`), capped at 6,000 characters; (2) up to 120 interactive elements that carry a `data-id`
  attribute, each with its kind (link, button, text field, select, checkbox, radio), label, current value,
  select options or checked state; (3) the current page path and an observation ID.
- **How the model acts.** Three tools only: `browser.observe`, `browser.click(target)` and
  `browser.fill(field, value)`, where `target`/`field` must be an element ID from the latest observation
  ([vm_ui2.py:46-52](../../src/ai4swe/vm_ui2.py)). Playwright then performs a real click, fill or option
  select on that element in the rendered page (vm-ui2-worker.py:592-618). There are no coordinates, no
  scrolling, no keyboard shortcuts, no typed URLs, no back button, no tabs and no JavaScript access for the
  model.
- **The site.** A synthetic, server-rendered multi-page site on guest loopback with no client-side
  JavaScript (CSP `default-src 'none'`), no pop-ups, no network access beyond itself, and a `data-id` on every
  control. Grading reads the site's saved state on the host.

## What this means for fairness

It is a fair test of a **semantic (DOM / accessibility-tree) browser agent**: multi-step navigation, reading
tables across pages, filling forms and following business rules. This is how DOM-based agents and
accessibility-snapshot tools work. It is **not** a test of screenshot-based computer use: there is no visual
grounding, no locating controls by pixels, no scrolling to find content and no messy real-world pages. Because
every control has a clean ID and the text is pre-extracted, it is easier than a real browser. The results
should be described as "semantic browser use on synthetic sites", not "real browser use".

## Option for a closer test (not built)

The guest already has a screenshot-and-coordinates path for the desktop tasks: Xvfb, `scrot`, `xdotool`
clicks, typing, keys and scrolling, with native image input to the model (`desktop-visual`). The same
browser sites could be run in that modality: the model gets only the screenshot and acts by coordinates on
the real Chromium window. The desktop pilot (0/6 delivered workflows passed) suggests pixel-only tasks are
much harder for these small models, so this would need its own pilot first.

## Update, Dec 6

The user chose to add the screenshot-only pilot. It is staged (not merged, no model calls) as the
`ui-2-visual` twins of the same sites: see [browser-visual-pilot-20261206](../browser-visual-pilot-20261206/README.md).
