"""Differential check of the rrule oracle (claude4 session).

1. Random near-dtstart cases: oracle vs python-dateutil 2.8.1 (Anaconda; dateutil's rrulestr + xafter).
2. Far cases: dateutil cannot skip ahead, so each rule is re-anchored at the start of the grid-aligned period
   just before `after`, with dtstart's defaults (BYMONTH/BYMONTHDAY/BYDAY/BYHOUR/BYMINUTE/BYSECOND) written out
   explicitly; the re-anchoring is itself checked against the oracle on near cases.
3. BYWEEKNO with WKST=MO, including 52, 53, -52 and -53: brute force from date.isocalendar().
Known dateutil deviations, avoided in parts 1-2: plain and ordinal BYDAY items are intersected (RFC: union),
and BYWEEKNO near year ends uses an incomplete week count (its own TODO). Mixed BYDAY is hand-checked in the
edge cases instead.
Usage: PYTHONPATH=src python check_rrule.py [count] [seed]
"""

from __future__ import annotations

import datetime as dt
import json
import random
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ai4swe import frontier2_cases as f

ANACONDA = r"%USERPROFILE%\anaconda3\python.exe"
HERE = Path(__file__).resolve().parent


def dateutil_values(cases):
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in.json", Path(d) / "out.json"
        src.write_text(json.dumps(cases), encoding="utf-8")
        subprocess.run([ANACONDA, str(HERE / "rrule_dateutil_side.py"), str(src), str(dst)], check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=3000)
        return {r["id"]: r for r in json.loads(dst.read_text(encoding="utf-8"))}


def reanchor(rule, dtstart, after):
    """Same occurrences >= after, from a dtstart near after (rules without COUNT only)."""
    r = f._rr_parse(rule)
    engine = f._RRule(r, f._rr_moment(f._RR_STAMP, dtstart))
    k = max(0, engine.first_period(f._rr_moment(f._RR_STAMP, after)) - 1)
    if k == 0:
        return rule, dtstart
    first, _days, hour = engine.period(k)
    parts = dict(p.split("=", 1) for p in rule.split(";"))
    fx = engine.f
    if fx["freq"] == 0 and "BYMONTHDAY" not in parts and fx["bymonthday"] is not None and not any(
            key in parts for key in ("BYWEEKNO", "BYYEARDAY", "BYDAY")):
        parts["BYMONTHDAY"] = str(engine.day0)
        parts.setdefault("BYMONTH", str(engine.mo0))
    if fx["freq"] == 1 and fx["bymonthday"] is not None and "BYMONTHDAY" not in parts and "BYDAY" not in parts:
        parts["BYMONTHDAY"] = str(engine.day0)
    if fx["freq"] == 2 and "BYDAY" not in parts:
        parts["BYDAY"] = f._RR_DAYS[(engine.d0 + 6) % 7]
    if fx["freq"] != 4:
        parts.setdefault("BYHOUR", str(engine.h0))
    parts.setdefault("BYMINUTE", str(engine.m0))
    parts["BYSECOND"] = str(engine.s0)  # dateutil-only part: the second always comes from dtstart
    y, m, d = f._rr_civil(first)
    start = f"{y:04d}-{m:02d}-{d:02d}T{(hour or 0):02d}:00:00"
    return ";".join(f"{k}={v}" for k, v in parts.items()), start


def full_week(job):
    """dateutil starts its first WEEKLY period at dtstart's day, so BYSETPOS sees a partial week. Anchor at the
    WKST week start instead (defaults explicit, COUNT removed), then apply dtstart, COUNT, after and n here."""
    parts = dict(p.split("=", 1) for p in job["rule"].split(";"))
    count = int(parts.pop("COUNT")) if "COUNT" in parts else None
    engine = f._RRule(f._rr_parse(job["rule"]), f._rr_moment(f._RR_STAMP, job["dtstart"]))
    parts.setdefault("BYDAY", f._RR_DAYS[(engine.d0 + 6) % 7])
    parts.setdefault("BYHOUR", str(engine.h0))
    parts.setdefault("BYMINUTE", str(engine.m0))
    parts["BYSECOND"] = str(engine.s0)
    y, m, d = f._rr_civil(engine.week_start0)
    anchor = f"{y:04d}-{m:02d}-{d:02d}T00:00:00"
    low = anchor if count is not None else max(anchor, job["after"])
    return {"id": job["id"], "rule": ";".join(f"{k}={v}" for k, v in parts.items()), "dtstart": anchor,
            "after": low, "n": (count or 0) + job["n"] + 60, "post": [job["dtstart"], count, job["after"], job["n"]]}


def month_ordinals(job):
    """dateutil raises IndexError for a month-scoped BYDAY ordinal beyond 5, which can never match; drop those
    items (same occurrences) or return None if nothing would remain."""
    parts = dict(p.split("=", 1) for p in job["rule"].split(";"))
    if "BYDAY" not in parts or not (parts["FREQ"] == "MONTHLY" or (parts["FREQ"] == "YEARLY" and "BYMONTH" in parts)):
        return job
    keep = [item for item in parts["BYDAY"].split(",") if item[:-2] in ("", "+", "-") or abs(int(item[:-2])) <= 5]
    if len(keep) == len(parts["BYDAY"].split(",")):
        return job
    if not keep:
        return None
    parts["BYDAY"] = ",".join(keep)
    return {**job, "rule": ";".join(f"{k}={v}" for k, v in parts.items())}


def finish(values, post):
    dtstart, count, after, n = post
    kept = [v for v in values if v >= dtstart]
    if count is not None:
        kept = kept[:count]
    return [v for v in kept if v >= after][:n]


def iso_weeks(rule, dtstart, after, n):
    """Brute force for FREQ=YEARLY;BYWEEKNO=...;WKST=MO[;BYDAY=...] with no other parts."""
    parts = dict(p.split("=", 1) for p in rule.split(";"))
    nums = {int(x) for x in parts["BYWEEKNO"].split(",")}
    days = {f._RR_DAYS.index(x) for x in parts["BYDAY"].split(",")} if "BYDAY" in parts else None
    start = dt.datetime.strptime(dtstart, "%Y-%m-%dT%H:%M:%S")
    low = max(start, dt.datetime.strptime(after, "%Y-%m-%dT%H:%M:%S"))
    out, day = [], start.date()
    while len(out) < n and day.year < 9999:
        iy, w, wd = day.isocalendar()
        weeks = dt.date(iy, 12, 28).isocalendar()[1]
        if (w in nums or w - weeks - 1 in nums) and (days is None or wd - 1 in days):
            moment = dt.datetime.combine(day, start.time())
            if moment >= low:
                out.append(moment.strftime("%Y-%m-%dT%H:%M:%S"))
        day += dt.timedelta(days=1)
    return out


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 680)
    near, far, anchors = [], [], Counter()
    for i in range(count):
        rule, dtstart, after, n = f._rr_random_case(rng)
        near.append({"id": f"near-{i}", "rule": rule, "dtstart": dtstart, "after": after, "n": n})
    for i in range(count // 6):
        rule, dtstart, after, n = f._rr_random_case(rng, far=True)
        r2, s2 = reanchor(rule, dtstart, after)
        far.append({"id": f"far-{i}", "rule": r2, "dtstart": s2, "after": after, "n": n, "orig": [rule, dtstart]})
    # Re-anchoring sanity: near cases without COUNT, re-anchored, must still match the oracle's original answer.
    anchored = []
    for c in near[:800]:
        if "COUNT=" in c["rule"]:
            continue
        r2, s2 = reanchor(c["rule"], c["dtstart"], c["after"])
        anchors["same-rule" if r2 == c["rule"] else "reanchored"] += 1
        if r2 != c["rule"]:
            anchored.append({"id": "anchor-" + c["id"], "rule": r2, "dtstart": s2, "after": c["after"], "n": c["n"],
                             "orig": [c["rule"], c["dtstart"]]})
    # Built cases of three task instances.
    built = []
    for seed in ("r1", "r2", "cal1"):
        from ai4swe import compact_tasks
        task = compact_tasks.build_frontier2("rrule", int(seed[-1]), seed.startswith("cal"))
        for group, cases in task.private_cases.items():
            for c in cases:
                if c.get("exception"):
                    continue
                rule, dtstart, after, n = c["args"]
                built.append({"id": f"{seed}-{c['id']}", "group": group, "rule": rule, "dtstart": dtstart,
                              "after": after, "n": n, "expected": c["expected"]})
    jobs = near + far + anchored
    tally = Counter()
    for b in built:
        mixed = "BYDAY=" in b["rule"] and any(ch.isdigit() for ch in b["rule"].split("BYDAY=")[1].split(";")[0]) \
            and any(not ch[0].isdigit() and ch[0] not in "+-" for ch in b["rule"].split("BYDAY=")[1].split(";")[0].split(","))
        if b["group"] == "holdout-far" or (b["group"] != "holdout-weeks" and not mixed and "COUNT=" not in b["rule"]):
            r2, s2 = reanchor(b["rule"], b["dtstart"], b["after"])
            jobs.append({"id": b["id"], "rule": r2, "dtstart": s2, "after": b["after"], "n": b["n"]})
        elif b["group"] != "holdout-weeks" and not mixed:
            jobs.append({"id": b["id"], "rule": b["rule"], "dtstart": b["dtstart"], "after": b["after"], "n": b["n"]})
    routed = []
    for job in jobs:
        reduced = month_ordinals(job)
        if reduced is None:
            tally["skipped:only-impossible-ordinals"] += 1
            continue
        if reduced is not job:
            tally["month-ordinals:impossible-items-dropped"] += 1
            job = reduced
        if "FREQ=WEEKLY" in job["rule"] and "BYSETPOS" in job["rule"] and "BYSECOND" not in job["rule"]:
            routed.append(full_week(job))
        elif job["dtstart"] >= "9999":
            tally["skipped:year-9999 (hand-checked)"] += 1
        else:
            routed.append(job)
    jobs = routed
    theirs = dateutil_values(jobs)
    for job in jobs:
        if "post" in job and "value" in theirs[job["id"]]:
            theirs[job["id"]]["value"] = finish(theirs[job["id"]]["value"], job["post"])
            tally["weekly-setpos:full-week-anchored"] += 1
    shown = Counter()
    expected = {c["id"]: f.rrule_oracle(c["rule"], c["dtstart"], c["after"], c["n"]) for c in near}
    expected.update({c["id"]: f.rrule_oracle(*c["orig"], c["after"], c["n"]) for c in far + anchored})
    expected.update({b["id"]: b["expected"] for b in built})
    for job in jobs:
        got = theirs[job["id"]]
        kind = job["id"].split("-")[0] if job["id"].startswith(("near", "far", "anchor")) else "built"
        verdict = "error" if "error" in got else ("ok" if got["value"] == expected[job["id"]] else "mismatch")
        tally[f"{kind}:{verdict}"] += 1
        if verdict != "ok" and shown[kind] < 6:
            shown[kind] += 1
            print(f"--- {job['id']} {verdict}: {job['rule']} start={job['dtstart']} after={job['after']} n={job['n']}")
            print("   oracle  :", expected[job["id"]][:8])
            print("   dateutil:", got.get("value", got.get("error"))[:8] if "value" in got else got["error"])
    # Week numbers against isocalendar.
    weeks = Counter()
    wrng = random.Random(5)
    for _ in range(300):
        nums = wrng.sample([1, 2, 3, 26, 51, 52, 53, -1, -2, -51, -52, -53], k=wrng.randint(1, 3))
        rule = f"FREQ=YEARLY;BYWEEKNO={','.join(map(str, nums))};WKST=MO"
        if wrng.random() < 0.6:
            rule += ";BYDAY=" + ",".join(wrng.sample(f._RR_DAYS, k=wrng.randint(1, 3)))
        start = f"{wrng.randint(1900, 2300)}-{wrng.randint(1, 12):02d}-0{wrng.randint(1, 9)}T07:30:00"
        n = wrng.randint(5, 40)
        weeks["ok" if f.rrule_oracle(rule, start, start, n) == iso_weeks(rule, start, start, n) else "mismatch"] += 1
    for b in built:
        if b["group"] == "holdout-weeks" and "WKST=MO" in b["rule"] and "INTERVAL" not in b["rule"]:
            weeks["built-ok" if b["expected"] == iso_weeks(b["rule"], b["dtstart"], b["after"], b["n"]) else "built-mismatch"] += 1
    print(json.dumps({"dateutil": dict(tally), "reanchor": dict(anchors), "isocalendar": dict(weeks)}, indent=1))
    return 0 if not any(k.endswith((":mismatch", ":error")) for k in tally) and set(weeks) <= {"ok", "built-ok"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
