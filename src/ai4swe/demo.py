"""Scripted fixture solutions. Synthetic evidence only; never a model benchmark."""
from __future__ import annotations

import json

from .providers import Reply
from .schema import Batch, Model, canonical
from .tasks import SUITE_VERSION, TASKS

SOLUTIONS = {
    "code-clamp": "def clamp(value, lower, upper):\n    if lower > upper:\n        raise ValueError('invalid bounds')\n    return max(lower, min(value, upper))\n",
    "code-slug": "import re\ndef slugify(text):\n    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')\n",
    "code-intervals": "def merge_intervals(intervals):\n    result = []\n    for start, end in sorted(intervals):\n        if result and start <= result[-1][1]:\n            result[-1][1] = max(result[-1][1], end)\n        else:\n            result.append([start, end])\n    return result\n",
    "code-csv": "import csv\nimport io\ndef parse_csv_line(line):\n    return next(csv.reader(io.StringIO(line)), [])\n",
}


class ScriptedProvider:
    def __init__(self, model):
        self.spec = model
        self.position = 0

    def complete(self, messages, max_output, timeout, seed):
        packet = json.loads(messages[1]["content"])
        task = TASKS[packet["task_id"]]
        role_prompt = messages[0]["content"]
        if "You are the leader." in role_prompt:
            if any('"type":"report"' in m["content"] for m in messages[2:] if m["role"] == "user"):
                action = {"type": "done", "summary": "Reviewed worker evidence."}
            else:
                action = {"type": "delegate", "instruction": task.goal}
        else:
            end = "report" if "You are the worker." in role_prompt else "done"
            if task.domain == "coding":
                actions = [{"type": "tool", "name": "files.read", "arguments": {"path": "solution.py"}},
                           {"type": "tool", "name": "files.write", "arguments": {"path": "solution.py", "content": SOLUTIONS[task.id]}},
                           {"type": "tool", "name": "code.test", "arguments": {}}]
            else:
                prefix = "browser" if task.domain == "browser" else "desktop"
                actions = [{"type": "tool", "name": prefix + ".observe", "arguments": {}}]
                actions += [{"type": "tool", "name": prefix + ".fill", "arguments": {"field": k, "value": str(v)}}
                            for k, v in task.expected.items()]
                actions += [{"type": "tool", "name": prefix + ".click", "arguments": {"name": "Save"}},
                            {"type": "tool", "name": prefix + ".observe", "arguments": {}}]
            actions.append({"type": end, "summary": "Scripted fixture solution executed; synthetic evidence."})
            action = actions[min(self.position, len(actions) - 1)]
            self.position += 1
        text = canonical(action)
        # Synthetic counters are deliberately identified by evidence_kind, not native model tokens.
        return Reply(text, sum(len(m["content"]) for m in messages) // 4, max(1, len(text) // 4),
                     seconds=0, model=self.spec.model)


def demo_batch(repeats=5, backend="simulated", task_ids=None):
    return Batch("synthetic-demo", (Model("a", "scripted", "fixture-a", "fixture-a", context=65536),
                                     Model("b", "scripted", "fixture-b", "fixture-b", context=65536)),
                 tuple(task_ids or (t.id for t in TASKS.values() if t.suite == SUITE_VERSION)),
                 repeats=repeats, mode="synthetic", backend=backend)
