import itertools, random, sys
sys.path.insert(0, "src")
from ai4swe import frontier_cases as fc

def ends(node, s, i):
    k = node[0]
    if k == "set":
        return {i + 1} if i < len(s) and s[i] in node[1] else set()
    if k == "cat":
        cur = {i}
        for item in node[1]:
            cur = set().union(*[ends(item, s, p) for p in cur]) if cur else set()
        return cur
    if k == "alt":
        return set().union(*[ends(b, s, i) for b in node[1]])
    _, inner, lo, hi = node
    step = lambda ps: set().union(*[ends(inner, s, p) for p in ps]) if ps else set()
    cur = {i}
    for _ in range(lo):
        cur = step(cur)
    if hi is None:
        reach, todo = set(cur), set(cur)
        while todo:
            todo = step(todo) - reach
            reach |= todo
        return reach
    out = set(cur)
    for _ in range(hi - lo):
        cur = step(cur)
        out |= cur
    return out

rng = random.Random(11)
words = {n: ["".join(w) for w in itertools.product("abc", repeat=n)] for n in range(7)}
pats = [p for p in (fc._rx_random(rng) for _ in range(700)) if len(fc._rx_dfa(p)[0]) <= 80][:400]
pats += [p for p, _ in fc.REGEX_EDGE if "exception" not in fc.case("x", [p, 0], fc.regexcount_oracle)]
bad = 0
for pat in pats:
    tree = fc._rx_parse(pat)
    for n in range(7):
        want = sum(1 for w in words[n] if n in ends(tree, w, 0))
        if fc.regexcount_oracle(pat, n) != want:
            bad += 1
            print("MISMATCH", pat, n, want, fc.regexcount_oracle(pat, n))
print("regex patterns", len(pats), "x lengths 0-6, mismatches", bad)
