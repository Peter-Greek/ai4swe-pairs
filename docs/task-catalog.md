# Starter task catalog

Suite version `starter-1`; implemented in [tasks.py](../src/ai4swe/tasks.py).
All fixtures are generated locally and contain invented class-test data.
These are small bring-up tasks, not an independently validated benchmark.
The catalog and hidden check definitions are frozen in every batch.

| Domain | ID | Goal | Required verification |
| --- | --- | --- | --- |
| Coding | `code-clamp` | Inclusive numeric clamp with invalid-bound rejection | Upper boundary, fractions, equal bounds, invalid bounds and public regression |
| Coding | `code-slug` | ASCII lowercase slug with collapsed separators | Punctuation, digits, empty strings, Unicode boundary and public regression |
| Coding | `code-intervals` | Sort/merge touching closed intervals without mutation | Overlap, touching, nesting, negatives, input preservation and public regression |
| Coding | `code-csv` | Parse a CSV record with standard quoting | Quoted commas, escaped quotes, empty fields/input and public regression |
| Browser | `web-contact` | Create the specified local contact | Four expected fields, actual save and preserved owner |
| Browser | `web-ticket` | Resolve BUG-17 with the specified assignment | Four expected fields, actual save and preserved ticket ID |
| Browser | `web-booking` | Reserve the specified room/date/time | Four expected fields, actual save and preserved organizer |
| Browser | `web-preferences` | Set theme/timezone/digest/notifications | Four expected fields, actual save and preserved account ID |
| Desktop | `desk-notes` | Save revised meeting notes | Four expected fields, saved metadata, preserved owner, actual file bytes/path and old path removal |
| Desktop | `desk-summary` | Save the pilot summary in reports | Same desktop checks |
| Desktop | `desk-organize` | Rename/move the document while preserving its content | Same desktop checks; source removal is required |
| Desktop | `desk-revise` | Revise the checklist while preserving its location | Same desktop checks |

All browser controls are semantic textboxes and a Save button. Desktop
controls are four named native editable fields and Save. This deliberately
keeps setup deterministic while the model protocol is being validated. It
does not yet evaluate diverse real applications, complex browsing, visual
understanding or screenshot-only control.

Public task packets include the goal, domain, available tools and limits.
Coding packets point to workspace files and allow a fixed public test command.
They never include the expected output object or final acceptance test bodies.
The scripted demo is explicitly given reference solutions by trusted test code;
that provider is forbidden in pilot/scored configurations.

Reset creates an entirely new run folder, coding files, browser server/context
or native application instance. Final checks read saved state and document
bytes rather than trust agent messages or unsaved editor values. Controllers
retain final outputs from failed and partial attempts for diagnosis.

Before the main study, develop a separate calibration set and replace/refine
the starter tasks already observed during development. Include tasks where
planning, delegation and review could change outcomes; simple form copying
may mostly measure protocol and coordination overhead.
