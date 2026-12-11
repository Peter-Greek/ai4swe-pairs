import json, sys, time, tempfile
from pathlib import Path
sys.path.insert(0, "src")
from ai4swe import compact_tasks, frontier_cases as fc
from ai4swe.grading import check_cases
names = sys.argv[1].split(",") if len(sys.argv) > 1 else list(fc.FAMILIES)
repeats = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2 else [1]
cal = len(sys.argv) > 3 and sys.argv[3] == "cal"
worst = {}
for name in names:
    for repeat in repeats:
        task = compact_tasks.build_frontier(name, repeat, cal)
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "candidate"; ws.mkdir()
            (ws / "solution.py").write_text(Path(f"tests/fixtures/frontier/{name}.py").read_text(), encoding="utf-8")
            for key, cases in {"public": task.public_cases, **task.private_cases}.items():
                t = time.time()
                r = check_cases(ws, task.entrypoint, list(cases), timeout=15)
                dt = time.time() - t
                fuel = r.get("fuel_used")
                worst[(name, key)] = max(worst.get((name, key), 0), fuel or 0)
                flag = "" if r["passed"] else f"  FAIL {r.get('error')} {str(r.get('failures'))[:200]} trap={str(r.get('trap'))[:200]}"
                print(f"{name:10s} r{repeat}{'c' if cal else ''} {key:22s} {r['passed_cases']}/{r['cases']} fuel={fuel/1e9 if fuel else 0:.2f}e9 wall={dt:.1f}s{flag}", flush=True)
print("WORST fuel by group:")
for k, v in sorted(worst.items()):
    print(f"  {k[0]:10s} {k[1]:22s} {v/1e9:.2f}e9")
