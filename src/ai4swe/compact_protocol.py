"""Two bounded text completions; no agent-controlled file or test actions."""

from __future__ import annotations

import json

VERSION = "plan-code-v4"
# Frontier tiers (Dec 2026) allow longer plans; everything else in the protocol is unchanged.
FRONTIER_VERSION = "plan-code-v5"
PLAN_CHARS = 1200
FRONTIER_PLAN_CHARS = 4000
# Second frontier tier (Dec 6): same prompts and 4,000-character plans; the coding call may use up to 16,384
# output tokens (thinking included) instead of 8,192, with a longer native call limit to match.
FRONTIER2_VERSION = "plan-code-v6"


def schema(stage):
    if stage not in {"plan", "code"}:
        raise ValueError("Unknown completion stage")
    key = "plan" if stage == "plan" else "source"
    return {
        "type": "object",
        "properties": {key: {"type": "string"}},
        "required": [key],
        "additionalProperties": False,
    }


def schemas():
    return [schema(stage) for stage in ("plan", "code")]


def prompt(stage, mode="repair", direct=False, plan_chars=PLAN_CHARS):
    common = """You are a stateless text-completion component in a controlled coding study.
All information is supplied inline below. There is no repository to explore.
Do not read files, run commands, browse, invoke execution tools, or request agents.
Only the native in-memory JSON formatter, if available, may be used.
The controller alone saves the returned module and runs its tests in a sandbox.
Do not refer to prior tasks, conversations, account memory or other solutions.
Return exactly the object required by the supplied JSON schema, without Markdown.
"""
    if mode not in {"repair", "implement"}:
        raise ValueError("Unknown completion mode")
    if mode == "implement":
        if stage == "plan":
            return common + (
                f"Return a concise implementation plan in the plan field (at most {plan_chars} characters). "
                "Identify the algorithm, required state, edge cases and tie-breaking decisions. "
                "Do not return code.\n"
            )
        return common + (
            "Implement the entire supplied Python module and return it in the source field. "
            + ("Follow the complete contract. " if direct
               else "Follow the complete contract and consider the supplied plan critically. ")
            + "Use only the Python standard library. Return the full module, no explanations.\n"
        )
    if stage == "plan":
        return common + (
            "Return a concise implementation plan in the plan field (at most 1200 characters). "
            "Identify the likely defects and the key implementation decisions. Do not return code.\n"
        )
    return common + (
        "Repair the entire supplied Python module and return it in the source field. "
        "Follow the complete contract and consider the supplied plan critically. "
        "Use only the Python standard library. Return the full module, no explanations.\n"
    )


def messages(stage, public, plan=None, direct=False, plan_chars=PLAN_CHARS):
    if direct and (stage != "code" or plan is not None or public.get("mode") != "implement"):
        raise ValueError("A direct workflow has one implementation stage and no plan")
    if stage == "code" and not direct and not isinstance(plan, str):
        raise ValueError("Implementation requires this trial's completed plan")
    packet = {**public, **({"implementation_plan": plan} if stage == "code" and not direct else {})}
    return [
        {
            "role": "system",
            "content": prompt(stage, public.get("mode", "repair"), direct, plan_chars),
            "response_schema": schema(stage),
        },
        {"role": "user", "content": json.dumps(packet, ensure_ascii=False, separators=(",", ":"))},
    ]


def decode(text, stage, plan_chars=PLAN_CHARS):
    data = json.loads(text)
    key = "plan" if stage == "plan" else "source"
    if not isinstance(data, dict) or set(data) != {key} or not isinstance(data[key], str):
        raise ValueError("Exactly one completion field is required")
    value = data[key]
    plan_bytes = 6000 if plan_chars == PLAN_CHARS else 4 * plan_chars
    if not value.strip() or len(value.encode("utf-8")) > (plan_bytes if stage == "plan" else 80000):
        raise ValueError("Empty or oversized completion")
    # A long plan cannot silently increase the next stage's context allowance.
    return value[:plan_chars] if stage == "plan" else value


def render(messages, maximum):
    return (
        messages[0]["content"]
        + f"\nRequested total native output ceiling: {maximum} tokens.\n"
        + "\n\n".join(m["role"].upper() + ":\n" + m["content"] for m in messages[1:])
    )
