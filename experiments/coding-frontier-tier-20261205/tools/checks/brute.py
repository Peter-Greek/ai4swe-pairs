import itertools, random, re, sys, datetime as dt
sys.path.insert(0, "src")
from ai4swe import frontier_cases as fc

rng = random.Random(7)

def regex():
    def to_py(node):
        k = node[0]
        if k == "set":
            return "[" + "".join(sorted(node[1])) + "]" if node[1] else "(?!)"
        if k == "cat":
            return "(?:" + "".join(to_py(x) for x in node[1]) + ")"
        if k == "alt":
            return "(?:" + "|".join(to_py(x) for x in node[1]) + ")"
        _, inner, lo, hi = node
        return "(?:" + to_py(inner) + ")" + ("{%d,}" % lo if hi is None else "{%d,%d}" % (lo, hi))
    words = {n: ["".join(w) for w in itertools.product("abc", repeat=n)] for n in range(7)}
    bad = 0
    pats = [p for p in (fc._rx_random(rng) for _ in range(500)) if len(fc._rx_dfa(p)[0]) <= 60][:300]
    pats += [p for p, _ in fc.REGEX_EDGE if fc.case("x", [p, 0], fc.regexcount_oracle).get("exception") is None]
    for pat in pats:
        rx = re.compile(to_py(fc._rx_parse(pat)))
        for n in range(7):
            want = sum(1 for w in words[n] if rx.fullmatch(w))
            if fc.regexcount_oracle(pat, n) != want:
                bad += 1; print("REGEX MISMATCH", pat, n)
    for pat in pats[:60]:
        delta, acc = fc._rx_dfa(pat)
        for n in (401, 437):
            vec = [0]*len(delta); vec[0] = 1
            for _ in range(n):
                nx = [0]*len(delta)
                for s, c in enumerate(vec):
                    for t in delta[s]: nx[t] = (nx[t] + c) % fc.MOD
                vec = nx
            want = sum(c for c, a in zip(vec, acc) if a) % fc.MOD
            if fc.regexcount_oracle(pat, n) != want:
                bad += 1; print("MATPOW MISMATCH", pat, n)
    print("regexcount patterns", len(pats), "mismatches", bad)

def kcover():
    bad = 0
    for trial in range(300):
        n = rng.randint(0, 11); k = rng.randint(0, 4)
        iv = fc._kcover_random(rng, n, 20, rng.choice([2, 5, 12]), 9)
        best = 0
        for mask in range(1 << n):
            chosen = [iv[i] for i in range(n) if mask >> i & 1]
            if all(sum(1 for s, e, w in chosen if s <= x < e) <= k for x in {s for s, _, _ in chosen}):
                best = max(best, sum(w for _, _, w in chosen))
        if fc.kcover_oracle(iv, k) != best:
            bad += 1; print("KCOVER MISMATCH", iv, k, best, fc.kcover_oracle(iv, k))
    for iv, k in fc.KCOVER_EDGE:
        n = len(iv)
        if n > 12: continue
        best = 0
        for mask in range(1 << n):
            chosen = [iv[i] for i in range(n) if mask >> i & 1]
            if all(sum(1 for s, e, w in chosen if s <= x < e) <= k for x in {s for s, _, _ in chosen}):
                best = max(best, sum(w for _, _, w in chosen))
        if fc.kcover_oracle([list(x) for x in iv], k) != best:
            bad += 1; print("KCOVER EDGE MISMATCH", iv, k)
    print("kcover mismatches", bad)

def transit():
    def brute(n, routes, s, t, start):
        if s == t: return [start, 0]
        best = None
        def dfs(node, time, legs, seen):
            nonlocal best
            if node == t:
                if best is None or (time, legs) < best: best = (time, legs)
                return
            for r in routes:
                if r[0] != node or r[1] in seen: continue
                dep = r[2]
                while dep < time: dep += r[3]
                if dep <= r[4]:
                    dfs(r[1], dep + r[5], legs + 1, seen | {r[1]})
        dfs(s, start, 0, {s})
        return None if best is None else list(best)
    bad = 0
    for trial in range(800):
        n = rng.randint(2, 7)
        args = [n, fc._transit_random(rng, n, rng.randint(1, 12), 30), rng.randrange(n), rng.randrange(n), rng.randrange(0, 25)]
        if fc.transit_oracle(*args) != brute(*args):
            bad += 1; print("TRANSIT MISMATCH", args, fc.transit_oracle(*args), brute(*args))
    for i, a in enumerate(fc.TRANSIT_EDGE):
        a = [a[0], [list(r) for r in a[1]], *a[2:]]
        o, b = fc.transit_oracle(*a), brute(*a)
        print("  edge", i, o, "ok" if o == b else f"MISMATCH brute={b}")
        bad += o != b
    print("transit mismatches", bad)

def poly():
    def py_eval(text, env):
        t = re.sub(r"(?<![0-9])0+([0-9])", r"\1", text).replace("^", "**")
        return eval(t, {"__builtins__": {}}, env)
    bad = checked = 0
    for text in [fc._poly_random(rng) for _ in range(1500)] + fc.POLY_EDGE:
        try:
            out = fc.polynorm_oracle(text)
        except ValueError:
            continue
        checked += 1
        for _ in range(3):
            env = {v: rng.randint(-5, 5) for v in "abcdefghijklmnopqrstuvwxyz"}
            if py_eval(text, env) != py_eval(out, env):
                bad += 1; print("POLY VALUE MISMATCH", text, out); break
        if not re.search(r"\^(2[1-9]|[3-9][0-9])", out) and fc.polynorm_oracle(out) != out:
            bad += 1; print("POLY NOT IDEMPOTENT", text, out)
    print("polynorm checked", checked, "mismatches", bad)
    for t in fc.POLY_EDGE:
        print("   ", repr(t), "->", fc.case("x", [t], fc.polynorm_oracle).get("expected") or fc.case("x", [t], fc.polynorm_oracle).get("exception"))

def cron():
    def brute(expr, start, count):
        f = expr.split()
        sets = [fc._cron_field(x, i) for i, x in enumerate(f)]
        s0 = dt.datetime.strptime(start, "%Y-%m-%d %H:%M")
        t = s0 + dt.timedelta(minutes=1)
        out = []
        while len(out) < count and (t - s0).days < 70:
            dom = t.day in sets[2]; dow = t.isoweekday() % 7 in sets[4]
            a, b = f[2] == "*", f[4] == "*"
            day = True if (a and b) else dow if a else dom if b else (dom or dow)
            if t.minute in sets[0] and t.hour in sets[1] and t.month in sets[3] and day:
                out.append(t.strftime("%Y-%m-%d %H:%M"))
            t += dt.timedelta(minutes=1)
        return out
    bad = checked = 0
    for trial in range(250):
        expr = fc._cron_random(rng)
        start = f"{rng.randint(1999, 2101)}-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:{rng.randint(0,59):02d}"
        try:
            want = fc.cron_oracle(expr, start, 5)
        except ValueError:
            continue
        b = brute(expr, start, 5)
        checked += 1
        if b != want[:len(b)]:
            bad += 1; print("CRON MISMATCH", expr, start, want, b)
    print("cron checked", checked, "mismatches", bad)

for name in sys.argv[1:] or ["regex", "kcover", "transit", "poly", "cron"]:
    globals()[name]()
