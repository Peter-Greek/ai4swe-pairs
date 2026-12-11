import copy, importlib.util, json, random, sys, time
sys.path.insert(0, "src")
from ai4swe import frontier_cases as fc, compact_tasks

def load(name):
    spec = importlib.util.spec_from_file_location(name, f"tests/fixtures/frontier/{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def run(fn, args):
    before = json.dumps(args, sort_keys=True)
    try:
        out = {"value": fn(*copy.deepcopy(args)), "exception": None}
    except Exception as e:
        out = {"value": None, "exception": type(e).__name__}
    return out

def expect(c):
    return {"value": c.get("expected"), "exception": c.get("exception")}

total_bad = 0
for name, (ep, _, _, factory) in fc.FAMILIES.items():
    if len(sys.argv) > 1 and name not in sys.argv[1:]:
        continue
    fn = getattr(load(name), ep)
    bad = n = 0
    t = time.time()
    for cal in (False, True):
        for repeat in range(1, 7):
            task = compact_tasks.build_frontier(name, repeat, cal)
            groups = {"public": task.public_cases, **task.private_cases}
            for key, cases in groups.items():
                for c in cases:
                    n += 1
                    got = run(fn, c["args"])
                    if json.dumps(got, sort_keys=True) != json.dumps(expect(c), sort_keys=True):
                        bad += 1
                        if bad <= 4:
                            print("  MISMATCH", name, repeat, cal, key, c["id"], str(c["args"])[:150], "\n    want", str(expect(c))[:200], "\n    got ", str(got)[:200])
    # extra random inputs from the generators
    rng = random.Random(99)
    extra = []
    if name == "regexcount":
        pats = [p for p in (fc._rx_random(rng) for _ in range(900)) if len(p) <= 24 and len(fc._rx_dfa(p)[0]) <= 40][:400]
        extra = [[p, rng.choice([0, 1, 5, 17, 400, 401] + ([10**18 - rng.randint(0, 99)] if len(fc._rx_dfa(p)[0]) <= 14 else []))] for p in pats]
    elif name == "kcover":
        extra = [[fc._kcover_random(rng, rng.randint(0, 60), 80, rng.choice([2, 9, 30]), 50), rng.randint(0, 5)] for _ in range(300)]
    elif name == "transit":
        extra = []
        for _ in range(300):
            nn = rng.randint(2, 15)
            extra.append([nn, fc._transit_random(rng, nn, rng.randint(1, 50), 80), rng.randrange(nn), rng.randrange(nn), rng.randrange(60)])
    elif name == "polynorm":
        extra = [[fc._poly_random(rng)] for _ in range(600)]
    elif name == "sheet":
        extra = [[fc._sheet_random(rng, rng.randint(1, 8), rng.randint(1, 5), rng.randint(1, 30))] for _ in range(600)]
    elif name == "cron":
        extra = [[fc._cron_random(rng), f"{rng.randint(1900, 2399)}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:{rng.randint(0,59):02d}", rng.randint(1, 50)] for _ in range(300)]
    for args in extra:
        n += 1
        c = fc.case("x", args, getattr(fc, name + "_oracle"))
        got = run(fn, args)
        if json.dumps(got, sort_keys=True) != json.dumps(expect(c), sort_keys=True):
            bad += 1
            if bad <= 6:
                print("  EXTRA MISMATCH", name, str(args)[:200], "\n    want", str(expect(c))[:200], "\n    got ", str(got)[:200])
    total_bad += bad
    print(f"{name:11s} compared {n} cases, mismatches {bad}, {time.time()-t:.1f}s")
print("TOTAL mismatches", total_bad)
