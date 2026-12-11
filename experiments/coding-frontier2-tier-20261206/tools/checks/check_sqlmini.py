"""Differential check of the sqlmini oracle against the host's sqlite3 (written by the claude4 session).

Random well-typed queries from the case generator run through sqlmini_oracle and through sqlite3 on the same
tables (columns without declared type, so no affinity conversion). Rows must match exactly when the
generator made ORDER BY total over the output, else as multisets. Output names are compared separately
(sqlite names an expression by its source span too, so a difference there is reported, not fatal).
Usage: PYTHONPATH=src python check_sqlmini.py [count] [seed]
"""

from __future__ import annotations

import json
import random
import sqlite3
import sys
from collections import Counter

from ai4swe import frontier2_cases as f


def load(tables):
    db = sqlite3.connect(":memory:")
    for name, table in tables.items():
        db.execute(f"CREATE TABLE {name} ({', '.join(table['columns'])})")
        db.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(table['columns']))})", table["rows"])
    return db


def sqlite_run(db, sql):
    cur = db.execute(sql)
    return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchall()]}


def bag(rows):
    return Counter(json.dumps(r) for r in rows)


def compare(tables, sql, total, db=None):
    db = db or load(tables)
    try:
        mine = f.sqlmini_oracle(tables, sql)
    except ValueError as exc:
        mine = exc
    try:
        theirs = sqlite_run(db, sql)
    except sqlite3.Error as exc:
        theirs = exc
    if isinstance(mine, Exception) or isinstance(theirs, Exception):
        return ("oracle-error" if isinstance(mine, Exception) else "sqlite-error"), mine, theirs
    if len(mine["columns"]) != len(theirs["columns"]):
        return "width", mine, theirs
    same = mine["rows"] == theirs["rows"] if total else bag(mine["rows"]) == bag(theirs["rows"])
    if not same:
        return "rows", mine, theirs
    if mine["columns"] != theirs["columns"]:
        return "names", mine, theirs
    return "ok", mine, theirs


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 680)
    tally, shown = Counter(), Counter()
    nonempty = 0
    for _ in range(count):
        tables = f._sql_db(rng)
        sql, total = f._sql_random_query(rng, depth=rng.randint(1, 3))
        verdict, mine, theirs = compare(tables, sql, total)
        tally[verdict] += 1
        if verdict == "ok" and mine["rows"]:
            nonempty += 1
        if verdict != "ok" and shown[verdict] < 4:
            shown[verdict] += 1
            print(f"--- {verdict}: {sql}")
            print("  oracle:", str(mine)[:400])
            print("  sqlite:", str(theirs)[:400])
    print(json.dumps({"queries": count, "verdicts": dict(tally), "ok_nonempty": nonempty}, indent=1))
    # The fixed cases of one build: valid edge, seeded and scale cases must agree with sqlite.
    public, private = f.sqlmini_cases(261206100)
    fixed = Counter()
    for c in [*public, *[c for group in private.values() for c in group]]:
        tables, sql = c["args"]
        total = " ORDER BY " in sql.upper().replace("\n", " ")
        verdict, mine, theirs = compare(tables, sql, total)
        fixed[verdict] += 1
        if verdict not in {"ok", "names"} and not (verdict == "oracle-error" and c["id"].startswith(("edge", "invalid"))):
            print(f"--- fixed {c['id']} {verdict}: {sql[:200]}")
            print("  oracle:", str(mine)[:300])
            print("  sqlite:", str(theirs)[:300])
    print(json.dumps({"fixed_cases": dict(fixed)}))
    return 0 if set(tally) <= {"ok", "names"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
