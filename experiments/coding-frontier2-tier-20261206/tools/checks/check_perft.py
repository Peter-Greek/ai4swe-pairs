"""Differential check of the perft oracle (claude4 session).

1. Published perft tables (chessprogramming.org "Perft Results"), full statistics where published, and the
   same positions colour-mirrored.
2. Random positions from random legal play: oracle vs python-chess 1.11.2 (tmp/chess-check-venv), all seven
   counters.
3. The built cases of three task instances: oracle vs python-chess.
Usage: PYTHONPATH=src python check_perft.py [count] [seed]
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ai4swe import compact_tasks
from ai4swe import frontier2_cases as f

HERE = Path(__file__).resolve().parent
CHESS = HERE.parents[3] / "tmp" / "chess-check-venv" / "Scripts" / "python.exe"
KEYS = ("nodes", "captures", "en_passant", "castles", "promotions", "checks", "checkmates")
PUBLISHED = [
    (0, 3, (8902, 34, 0, 0, 0, 12, 0)), (0, 4, (197281, 1576, 0, 0, 0, 469, 8)),
    (1, 1, (48, 8, 0, 2, 0, 0, 0)), (1, 2, (2039, 351, 1, 91, 0, 3, 0)), (1, 3, (97862, 17102, 45, 3162, 0, 993, 1)),
    (2, 1, (14, 1, 0, 0, 0, 2, 0)), (2, 2, (191, 14, 0, 0, 0, 10, 0)), (2, 3, (2812, 209, 2, 0, 0, 267, 0)),
    (2, 4, (43238, 3348, 123, 0, 0, 1680, 17)),
    (3, 1, (6, 0, 0, 0, 0, 0, 0)), (3, 2, (264, 87, 0, 6, 48, 10, 0)), (3, 3, (9467, 1021, 4, 0, 120, 38, 22)),
    (4, 1, (44,)), (4, 2, (1486,)), (4, 3, (62379,)), (5, 1, (46,)), (5, 2, (2079,)), (5, 3, (89890,)),
]


def chess_values(cases):
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in.json", Path(d) / "out.json"
        src.write_text(json.dumps(cases), encoding="utf-8")
        subprocess.run([str(CHESS), str(HERE / "perft_chess_side.py"), str(src), str(dst)], check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=3000)
        return {r["id"]: r["value"] for r in json.loads(dst.read_text(encoding="utf-8"))}


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 680)
    tally = Counter()
    for base, depth, want in PUBLISHED:
        for label, fen in (("published", f.PERFT_BASES[base]), ("published-mirrored", f._pf_flip(f.PERFT_BASES[base]))):
            got = f.perft_oracle(fen, depth)
            ok = tuple(got[k] for k in KEYS)[:len(want)] == want
            tally[f"{label}:{'ok' if ok else 'mismatch'}"] += 1
            if not ok:
                print("---", label, fen, depth, got, want)
    jobs = []
    for i in range(count):
        fen, depth = f._pf_random(rng, rng.choice([300, 1500, 4000]), 50)
        jobs.append({"id": f"random-{i}", "fen": fen, "depth": depth})
    for name, rep, cal in (("r1", 1, False), ("r2", 2, False), ("cal1", 1, True)):
        task = compact_tasks.build_frontier2("perft", rep, cal)
        for cases in task.private_cases.values():
            for c in cases:
                if not c.get("exception"):
                    jobs.append({"id": f"{name}-{c['id']}", "fen": c["args"][0], "depth": c["args"][1],
                                 "expected": c["expected"]})
    theirs = chess_values(jobs)
    shown = 0
    for job in jobs:
        mine = job.get("expected") or f.perft_oracle(job["fen"], job["depth"])
        kind = "random" if job["id"].startswith("random") else "built"
        ok = mine == theirs[job["id"]]
        tally[f"{kind}:{'ok' if ok else 'mismatch'}"] += 1
        if not ok and shown < 8:
            shown += 1
            print("---", job["id"], job["fen"], job["depth"], "\n   oracle:", mine, "\n   chess :", theirs[job["id"]])
    leaves = sum(theirs[j["id"]]["nodes"] for j in jobs)
    features = Counter(k for j in jobs for k in KEYS[1:] if theirs[j["id"]][k])
    print(json.dumps({"verdicts": dict(tally), "leaves_compared": leaves,
                      "cases_exercising": dict(features)}, indent=1))
    return 0 if not any(k.endswith("mismatch") for k in tally) else 1


if __name__ == "__main__":
    raise SystemExit(main())
