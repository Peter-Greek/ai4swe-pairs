"""dateutil side of the rrule check; runs under Anaconda Python 3.8 with python-dateutil 2.8.1 (claude4 session)."""
import json
import sys
from datetime import datetime

from dateutil.rrule import rrulestr


def main():
    cases = json.load(open(sys.argv[1], encoding="utf-8"))
    out = []
    for c in cases:
        start = datetime.strptime(c["dtstart"], "%Y-%m-%dT%H:%M:%S")
        after = datetime.strptime(c["after"], "%Y-%m-%dT%H:%M:%S")
        try:
            rule = rrulestr(c["rule"], dtstart=start)
            got = [d.strftime("%Y-%m-%dT%H:%M:%S") for d in rule.xafter(after, count=c["n"], inc=True)]
            out.append({"id": c["id"], "value": got})
        except Exception as exc:  # report, do not hide
            out.append({"id": c["id"], "error": f"{type(exc).__name__}: {exc}"})
    json.dump(out, open(sys.argv[2], "w", encoding="utf-8"))


if __name__ == "__main__":
    main()
