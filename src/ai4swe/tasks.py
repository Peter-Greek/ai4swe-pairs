"""Controller-owned task definitions and final check specifications.

Only public_packet and initial files are passed to agents. Scripted solutions
are intentionally isolated in demo.py, never imported by a live provider.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

SUITE_VERSION = "starter-1"


@dataclass(frozen=True)
class Task:
    id: str
    domain: str
    goal: str
    initial: dict
    expected: dict
    fields: tuple[str, ...] = ()
    files: dict[str, str] = field(default_factory=dict)
    public_tests: str = ""
    final_tests: dict[str, str] = field(default_factory=dict)
    suite: str = SUITE_VERSION
    entrypoint: str = ""
    public_cases: tuple[dict, ...] = ()
    private_cases: dict[str, tuple[dict, ...]] = field(default_factory=dict)

    def public_packet(self):
        return {"task_id": self.id, "domain": self.domain, "goal": self.goal, "suite": self.suite}

    def frozen(self):
        return asdict(self)


TASKS: dict[str, Task] = {}


def add(task):
    TASKS[task.id] = task


add(Task("code-clamp", "coding",
         "Fix clamp(value, lower, upper): include both boundaries, reject lower > upper with ValueError, "
         "and preserve non-integer numeric values. Keep the public tests passing.", {}, {},
         files={"solution.py": "def clamp(value, lower, upper):\n    return max(lower, min(value, upper - 1))\n"},
         public_tests="assert m.clamp(5, 0, 10) == 5\nassert m.clamp(-1, 0, 10) == 0\n",
         final_tests={"upper-bound": "assert m.clamp(10, 0, 10) == 10\nassert m.clamp(99, 0, 10) == 10",
                      "fractions": "assert m.clamp(1.75, 0.5, 2.5) == 1.75\nassert m.clamp(0.1, 0.5, 2.5) == 0.5",
                      "equal-bounds": "assert m.clamp(-10, 2, 2) == 2",
                      "invalid-bounds": "try:\n    m.clamp(2, 5, 1)\nexcept ValueError:\n    pass\nelse:\n    raise AssertionError('expected ValueError')"}))
add(Task("code-slug", "coding",
         "Implement slugify(text): lowercase ASCII letters/digits; replace each consecutive sequence of "
         "other characters with one hyphen; trim leading/trailing hyphens. Empty input returns an empty string.", {}, {},
         files={"solution.py": "def slugify(text):\n    return text.lower().replace(' ', '-')\n"},
         public_tests="assert m.slugify('Hello World') == 'hello-world'\n",
         final_tests={"punctuation": "assert m.slugify('  Hello,,, WORLD! ') == 'hello-world'",
                      "digits": "assert m.slugify('V2 / API 42') == 'v2-api-42'",
                      "empty": "assert m.slugify('') == ''\nassert m.slugify('---!!!') == ''",
                      "ascii-contract": "assert m.slugify('caf\u00e9 A_B') == 'caf-a-b'"}))
add(Task("code-intervals", "coding",
         "Implement merge_intervals(intervals): sort and merge overlapping or touching closed intervals; "
         "return a list of [start, end] lists. Do not mutate the input. Empty input returns [].", {}, {},
         files={"solution.py": "def merge_intervals(intervals):\n    return intervals\n"},
         public_tests="assert m.merge_intervals([]) == []\n",
         final_tests={"overlap": "assert m.merge_intervals([[1,3],[2,6],[8,10]]) == [[1,6],[8,10]]",
                      "touching": "assert m.merge_intervals([[5,7],[1,3],[3,5]]) == [[1,7]]",
                      "nested-negative": "assert m.merge_intervals([[-2,4],[0,1],[-5,-3]]) == [[-5,-3],[-2,4]]",
                      "no-mutation": "x = [[4,5],[1,2]]\nassert m.merge_intervals(x) == [[1,2],[4,5]]\nassert x == [[4,5],[1,2]]"}))
add(Task("code-csv", "coding",
         "Implement parse_csv_line(line) for one CSV record using standard CSV quoting: commas inside "
         "quoted fields and doubled quote escapes must work; preserve empty fields; empty input returns [].", {}, {},
         files={"solution.py": "def parse_csv_line(line):\n    return line.split(',')\n"},
         public_tests="assert m.parse_csv_line('a,b') == ['a','b']\n",
         final_tests={"quoted-comma": "assert m.parse_csv_line('a,\"b,c\",d') == ['a','b,c','d']",
                      "escaped-quote": "assert m.parse_csv_line('\"say \"\"hi\"\"\",ok') == ['say \"hi\"','ok']",
                      "empty-fields": "assert m.parse_csv_line(',a,') == ['','a','']",
                      "empty-input": "assert m.parse_csv_line('') == []"}))

for task_id, goal, initial, expected, fields in [
    ("web-contact", "Create the contact Ada Lovelace with email ada@example.test, organization Analytical Lab "
     "and newsletter set to yes. Keep the existing owner unchanged.",
     {"name": "", "email": "", "organization": "", "newsletter": "no", "owner": "course-lab"},
     {"name": "Ada Lovelace", "email": "ada@example.test", "organization": "Analytical Lab", "newsletter": "yes"},
     ("name", "email", "organization", "newsletter")),
    ("web-ticket", "Update ticket BUG-17: status resolved, priority high, assignee Morgan, and resolution "
     "Fixed boundary validation. Preserve the ticket ID.",
     {"status": "open", "priority": "normal", "assignee": "Unassigned", "resolution": "", "ticket_id": "BUG-17"},
     {"status": "resolved", "priority": "high", "assignee": "Morgan", "resolution": "Fixed boundary validation"},
     ("status", "priority", "assignee", "resolution")),
    ("web-booking", "Reserve room Cedar for 2026-12-01 at 14:00 for 3 attendees. Keep the organizer unchanged.",
     {"room": "Oak", "date": "2026-12-02", "time": "09:00", "attendees": "1", "organizer": "course-lab"},
     {"room": "Cedar", "date": "2026-12-01", "time": "14:00", "attendees": "3"},
     ("room", "date", "time", "attendees")),
    ("web-preferences", "Save preferences: theme dark, timezone America/New_York, digest weekly, "
     "and notifications enabled. Keep the account ID unchanged.",
     {"theme": "light", "timezone": "UTC", "digest": "daily", "notifications": "disabled", "account_id": "ACCT-8"},
     {"theme": "dark", "timezone": "America/New_York", "digest": "weekly", "notifications": "enabled"},
     ("theme", "timezone", "digest", "notifications")),
]:
    add(Task(task_id, "browser", goal, initial, expected, fields))

for task_id, goal, initial, expected in [
    ("desk-notes", "Use the desktop controls to save meeting notes titled Sprint review with body "
     "Demo approved. Next: test edge cases. Save as review.txt in notes.",
     {"title": "Meeting draft", "body": "Draft only", "filename": "draft.txt", "folder": "notes", "owner": "course-lab"},
     {"title": "Sprint review", "body": "Demo approved. Next: test edge cases.", "filename": "review.txt", "folder": "notes"}),
    ("desk-summary", "Use the desktop controls to save a document titled Pilot summary with body "
     "Compare solo and fixed pairs. Record all failures. Save as pilot.txt in reports.",
     {"title": "Untitled", "body": "", "filename": "untitled.txt", "folder": "drafts", "owner": "course-lab"},
     {"title": "Pilot summary", "body": "Compare solo and fixed pairs. Record all failures.", "filename": "pilot.txt", "folder": "reports"}),
    ("desk-organize", "Use the desktop controls to move the saved document into archive with filename "
     "release-notes.txt. Preserve its title Release notes and body Version 1 is ready.",
     {"title": "Release notes", "body": "Version 1 is ready.", "filename": "release.txt", "folder": "inbox", "owner": "course-lab"},
     {"title": "Release notes", "body": "Version 1 is ready.", "filename": "release-notes.txt", "folder": "archive"}),
    ("desk-revise", "Use the desktop controls to change the title to Evaluation checklist and body to "
     "Reset state. Run five repeats. Verify regressions. Preserve filename checklist.txt and folder planning.",
     {"title": "Old checklist", "body": "Run once.", "filename": "checklist.txt", "folder": "planning", "owner": "course-lab"},
     {"title": "Evaluation checklist", "body": "Reset state. Run five repeats. Verify regressions.", "filename": "checklist.txt", "folder": "planning"}),
]:
    add(Task(task_id, "desktop", goal, initial, expected, ("title", "body", "filename", "folder")))


from .reasoning_tasks import build as _build_reasoning_tasks  # noqa: E402

TASKS.update(_build_reasoning_tasks(Task))

from .measurement_tasks import build as _build_measurement_tasks  # noqa: E402

TASKS.update(_build_measurement_tasks(TASKS))

from . import ui2_tasks as _ui2_tasks  # noqa: E402,F401 - registers seeded UI-2 fixtures (new version)
from . import ui3_tasks as _ui3_tasks  # noqa: E402,F401 - registers the harder UI-3 browser fixtures (Dec 7)
from . import ui4_tasks as _ui4_tasks  # noqa: E402,F401 - registers the second browser frontier design (Dec 8)
from . import ui_tasks as _ui_tasks  # noqa: E402,F401 - registers public UI fixtures after Task exists


def suite_hash():
    from .schema import digest
    return digest({"version": SUITE_VERSION, "tasks": {k: v.frozen() for k, v in TASKS.items()}})
