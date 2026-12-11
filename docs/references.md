# Implementation references

Official sources checked November 11, 2026. These support implementation
choices, not experimental performance claims. The proposal's literature
review remains in [related-work.md](../../../../context/education/fall-2026-agent-orchestration/related-work.md).

- [Ollama chat API](https://docs.ollama.com/api/chat): chat messages, JSON/schema
  response format, generation options, keep-alive behavior and native usage
  fields. Used for the local model adapter. Thinking output is not logged.
- [Ollama installed model inventory](https://docs.ollama.com/api/tags) and
  [model information](https://docs.ollama.com/api/show): installed model
  digests, architecture metadata, quantization and capabilities.
- [OpenAI Responses create API](https://developers.openai.com/api/reference/resources/responses/methods/create):
  stateless input messages, generated output messages, output-token limits,
  native usage and storage controls. The adapter sends explicit history and
  `store: false`; it does not use a hidden provider-side conversation.
- [OpenAI token accounting](https://developers.openai.com/api/docs/guides/token-counting):
  output usage can include non-visible generated tokens. The experiment uses
  native counters, not visible-text length, as the final token measure.
- [Anthropic API primer](https://platform.claude.com/docs/en/claude_api_primer):
  Messages request shape, system instructions, explicit conversational history
  and response usage fields. Hosted access is still unverified locally.
- [Playwright Python locators](https://playwright.dev/python/docs/locators)
  and [locator API](https://playwright.dev/python/docs/api/class-locator):
  semantic role/name controls, fill/click actions and accessibility snapshots.
  The fixture uses browser actions rather than direct state-file writes.
- [Pywinauto UIA controls](https://pywinauto.readthedocs.io/en/latest/code/pywinauto.controls.uia_controls.html):
  native edit-value and invoke control patterns for the Windows fixture.
- [Microsoft UI Automation threading](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-threading):
  MTA workers and keeping accessibility calls away from the application's UI
  thread. See the qualified local COM diagnostic discussion in development.md.

No current hosted prices were assumed, and no published benchmark result was
reproduced as part of this implementation pass. The hosted model IDs in the
example config are proposal targets; their accessibility through the user's
accounts must be verified when that pilot is run.
