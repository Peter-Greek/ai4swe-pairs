"""Recognize proven permission denials, never successful or ambiguous native execution."""

from __future__ import annotations

import json
from pathlib import Path


def denied_only(provider, stdout):
    try:
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        if provider == "claude-subscription":
            starts = [e for e in events if e.get("type") == "system" and e.get("subtype") == "init"]
            if (
                len(starts) != 1
                or starts[0].get("tools") != ["StructuredOutput"]
                or starts[0].get("mcp_servers")
            ):
                return False
            calls, responses = {}, {}
            for event in events:
                for block in (event.get("message") or {}).get("content", []):
                    if block.get("type") == "tool_use" and block.get("name") != "StructuredOutput":
                        calls[block["id"]] = block["name"]
                    elif block.get("type") == "tool_result":
                        responses[block["tool_use_id"]] = block
            if not calls:
                return False
            for key, name in calls.items():
                response = responses.get(key, {})
                expected = f"<tool_use_error>Error: No such tool available: {name}</tool_use_error>"
                if response.get("is_error") not in (True, None) or response.get("content") != expected:
                    return False
            return True
        if provider == "google-subscription":
            tools = {}
            for event in events:
                if event.get("event") != "step_update":
                    continue
                step = event["step_update"]
                if step.get("step_type") == "tool":
                    tools[step["step_index"]] = step
                elif step.get("tool_info") or step.get("subagent_info"):
                    return False
            if not tools:
                return False
            for step in tools.values():
                error = (step.get("tool_info") or {}).get("error") or {}
                message = error.get("message", "")
                if (
                    step.get("state") != "ERROR"
                    or error.get("type") != "TOOL_ERROR"
                    or "Permission denied" not in message
                    or "Matches user-configured deny rule." not in message
                ):
                    return False
            return True
        return False
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def latest_denial(folder, provider):
    files = sorted(Path(folder).glob("cli/*/native.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        return False
    return denied_only(provider, json.loads(files[-1].read_text())["stdout"])


def text_only(provider, stdout):
    """Known format errors can fail a trial without retiring a healthy account."""
    try:
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        if provider == "google-subscription":
            return all(
                e.get("event") in {"init", "result"}
                or e.get("event") == "step_update"
                and e["step_update"].get("step_type")
                in {"user_input", "agent_response", "checkpoint", "thinking", "reasoning", "finish"}
                and not any(e["step_update"].get(k) for k in ("tool_info", "subagent_info"))
                for e in events
            )
        if provider == "claude-subscription":
            starts = [e for e in events if e.get("type") == "system" and e.get("subtype") == "init"]
            if (
                len(starts) != 1
                or starts[0].get("tools") != ["StructuredOutput"]
                or starts[0].get("mcp_servers")
            ):
                return False
            return all(
                block.get("type") in {"text", "thinking", "redacted_thinking", "tool_result"}
                or block.get("type") == "tool_use"
                and block.get("name") == "StructuredOutput"
                for e in events
                for block in (e.get("message") or {}).get("content", [])
            )
        if provider == "codex-subscription":
            from .subscriptions import CODE_MODE_DISABLED_WARNING

            return all(
                not e.get("item")
                or e["item"].get("type") in {"agent_message", "reasoning"}
                or e["item"].get("type") == "error"
                and e["item"].get("message") == CODE_MODE_DISABLED_WARNING
                for e in events
            )
    except (ValueError, TypeError, AttributeError):
        pass
    return False


def executed_native(provider, stdout):
    try:
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        if provider == "google-subscription":
            return any(
                e.get("event") == "step_update"
                and e["step_update"].get("step_type") == "tool"
                and e["step_update"].get("state") == "DONE"
                for e in events
            )
        if provider == "codex-subscription":
            return any(
                (e.get("item") or {}).get("type") in {"command_execution", "mcp_tool_call", "web_search"}
                for e in events
            )
        if provider == "claude-subscription":
            calls = {
                b["id"]
                for e in events
                for b in (e.get("message") or {}).get("content", [])
                if b.get("type") == "tool_use" and b.get("name") != "StructuredOutput"
            }
            return any(
                b.get("type") == "tool_result"
                and b.get("tool_use_id") in calls
                and not b.get("is_error")
                and not (
                    isinstance(b.get("content"), str)
                    and b["content"].startswith("<tool_use_error>Error: No such tool available: ")
                    and b["content"].endswith("</tool_use_error>")
                )
                for e in events
                for b in (e.get("message") or {}).get("content", [])
            )
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return False
