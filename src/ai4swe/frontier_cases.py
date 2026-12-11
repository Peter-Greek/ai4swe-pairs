"""Frontier-tier coding families (Dec 2026): contracts, oracles and seeded cases.

Written by the claude4 session. Each family pairs a precise contract with an algorithm that its largest
stated inputs force. The oracles are checked offline against brute force on small inputs and against the
independent reference solutions in tests/fixtures/frontier, which also prove that every private group fits
the WASI compute budget and the 64 KB guest output limit. Screening calibration picks the medium and hard
bands from these families.
"""

from __future__ import annotations

import datetime as _dt
import random
import re

MOD = 1_000_000_007


def case(identifier, args, oracle):
    try:
        return {"id": identifier, "args": args, "expected": oracle(*args)}
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        return {"id": identifier, "args": args, "expected": None, "exception": type(exc).__name__}


# ================================================================ regexcount

REGEXCOUNT_SPEC = """
Implement count_matches(pattern, n) in the supplied module. Return the number of strings of length exactly
n over the alphabet {a, b, c} that the whole pattern matches, modulo 1_000_000_007. 0 <= n <= 10**18 and the
pattern has at most 24 characters.

Pattern syntax (no other characters are allowed, including spaces):
- a, b or c matches that letter; . matches any one letter.
- [set] matches one letter from the set and [^set] one letter not in the set. A set holds only the letters
  a, b and c (duplicates allowed) after the optional leading ^ and must not be empty. [^abc] is valid and
  matches nothing.
- (R) groups R. R may be empty: () matches only the empty string.
- R1|R2 is alternation, with the lowest precedence. Either side may be empty, so a| matches "a" or "".
- Postfix operators apply to the preceding atom (a letter, ., a set or a group): * (zero or more), + (one or
  more), ? (zero or one), {m} (exactly m) and {m,k} (m to k times, inclusive). m and k are single decimal
  digits 0-9 with m <= k. Postfix operators may be stacked, each applying to the result of the previous one:
  a{2}{3} matches exactly six a, and a*? means (a*)?.
- Concatenation binds tighter than | and looser than postfix operators.

Raise ValueError for any invalid pattern, whatever n is: an unknown character, unbalanced parentheses or
brackets, an empty set [] or [^], a postfix operator with no atom before it (at the start, after ( or after
|), malformed braces such as {}, {,2}, {2,}, {10} or {3,2}, or a ] or } outside its construct.
The empty pattern matches only the empty string. Use only the Python standard library. Hidden checks cover
every syntax rule, empty alternatives, stacked operators, n = 0 and n up to 10**18.
"""

_LETTERS = "abc"


def _rx_parse(pattern):
    if not isinstance(pattern, str):
        raise ValueError("pattern must be a string")
    p, pos = pattern, 0

    def peek():
        return p[pos] if pos < len(p) else None

    def alternation():
        nonlocal pos
        branches = [concatenation()]
        while peek() == "|":
            pos += 1
            branches.append(concatenation())
        return ("alt", branches) if len(branches) > 1 else branches[0]

    def concatenation():
        items = []
        while peek() is not None and peek() not in "|)":
            items.append(postfix())
        return ("cat", items)

    def postfix():
        nonlocal pos
        node = atom()
        while peek() is not None and peek() in "*+?{":
            ch = p[pos]
            pos += 1
            if ch == "*":
                node = ("rep", node, 0, None)
            elif ch == "+":
                node = ("rep", node, 1, None)
            elif ch == "?":
                node = ("rep", node, 0, 1)
            else:
                m = re.match(r"([0-9])(?:,([0-9]))?\}", p[pos:])
                if not m:
                    raise ValueError("malformed braces")
                lo = int(m.group(1))
                hi = int(m.group(2)) if m.group(2) is not None else lo
                if lo > hi:
                    raise ValueError("bad repeat range")
                pos += m.end()
                node = ("rep", node, lo, hi)
        return node

    def atom():
        nonlocal pos
        ch = peek()
        if ch is None:
            raise ValueError("missing atom")
        if ch in _LETTERS:
            pos += 1
            return ("set", frozenset(ch))
        if ch == ".":
            pos += 1
            return ("set", frozenset(_LETTERS))
        if ch == "[":
            end = p.find("]", pos + 1)
            if end < 0:
                raise ValueError("unbalanced bracket")
            body = p[pos + 1:end]
            negate = body.startswith("^")
            if negate:
                body = body[1:]
            if not body or any(c not in _LETTERS for c in body):
                raise ValueError("bad set")
            pos = end + 1
            chosen = frozenset(body)
            return ("set", frozenset(_LETTERS) - chosen if negate else chosen)
        if ch == "(":
            pos += 1
            inner = alternation()
            if peek() != ")":
                raise ValueError("unbalanced parenthesis")
            pos += 1
            return inner
        raise ValueError("unexpected character")

    tree = alternation()
    if pos != len(p):
        raise ValueError("unexpected character")
    return tree


class _Nfa:
    def __init__(self):
        self.eps, self.moves = [], []

    def state(self):
        self.eps.append([])
        self.moves.append([])
        return len(self.eps) - 1

    def build(self, node):
        kind = node[0]
        start, end = self.state(), self.state()
        if kind == "set":
            self.moves[start].append((node[1], end))
        elif kind == "cat":
            current = start
            for item in node[1]:
                s, e = self.build(item)
                self.eps[current].append(s)
                current = e
            self.eps[current].append(end)
        elif kind == "alt":
            for branch in node[1]:
                s, e = self.build(branch)
                self.eps[start].append(s)
                self.eps[e].append(end)
        else:
            _, inner, lo, hi = node
            current = start
            for _ in range(lo):
                s, e = self.build(inner)
                self.eps[current].append(s)
                current = e
            if hi is None:
                hub = self.state()
                self.eps[current].append(hub)
                s, e = self.build(inner)
                self.eps[hub].append(s)
                self.eps[e].append(hub)
                self.eps[hub].append(end)
            else:
                for _ in range(hi - lo):
                    s, e = self.build(inner)
                    self.eps[current].append(s)
                    self.eps[current].append(end)
                    current = e
                self.eps[current].append(end)
        return start, end


def _rx_dfa(pattern):
    nfa = _Nfa()
    start, accept = nfa.build(_rx_parse(pattern))

    def closure(states):
        stack, seen = list(states), set(states)
        while stack:
            for nxt in nfa.eps[stack.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return frozenset(seen)

    first = closure([start])
    index, order, delta = {first: 0}, [first], []
    i = 0
    while i < len(order):
        row = []
        for letter in _LETTERS:
            target = closure([t for s in order[i] for allowed, t in nfa.moves[s] if letter in allowed])
            if target not in index:
                index[target] = len(order)
                order.append(target)
            row.append(index[target])
        delta.append(row)
        i += 1
    accepting = [accept in subset for subset in order]
    return delta, accepting


def _mat_mul(x, y):
    size = len(x)
    out = []
    for i in range(size):
        xi, row = x[i], [0] * size
        for k in range(size):
            v = xi[k]
            if v:
                yk = y[k]
                for j in range(size):
                    row[j] += v * yk[j]
        out.append([v % MOD for v in row])
    return out


def regexcount_oracle(pattern, n):
    delta, accepting = _rx_dfa(pattern)
    size = len(delta)
    if n <= 400:
        vec = [0] * size
        vec[0] = 1
        for _ in range(n):
            nxt = [0] * size
            for s, count in enumerate(vec):
                if count:
                    for t in delta[s]:
                        nxt[t] = (nxt[t] + count) % MOD
            vec = nxt
        return sum(c for c, ok in zip(vec, accepting, strict=True) if ok) % MOD
    step = [[0] * size for _ in range(size)]
    for s in range(size):
        for t in delta[s]:
            step[s][t] += 1
    result = [[int(i == j) for j in range(size)] for i in range(size)]
    power = step
    while n:
        if n & 1:
            result = _mat_mul(result, power)
        n >>= 1
        if n:
            power = _mat_mul(power, power)
    return sum(result[0][t] for t in range(size) if accepting[t]) % MOD


def _rx_random(rng):
    """Random valid pattern text: an alternation of concatenations of postfix atoms."""
    def atom(depth):
        roll = rng.random()
        if roll < 0.40:
            text = rng.choice(_LETTERS)
        elif roll < 0.52:
            text = "."
        elif roll < 0.70:
            body = "".join(rng.sample(_LETTERS, rng.randint(1, 2)))
            text = ("[^" if rng.random() < 0.4 else "[") + body + "]"
        elif depth < 2:
            text = "(" + alternation(depth + 1) + ")"
        else:
            text = rng.choice(_LETTERS)
        while rng.random() < 0.35:
            op = rng.choice(["*", "+", "?", "{m}", "{m,k}"])
            if op == "{m}":
                op = "{" + str(rng.randint(0, 3)) + "}"
            elif op == "{m,k}":
                lo = rng.randint(0, 2)
                op = "{" + str(lo) + "," + str(rng.randint(lo, 3)) + "}"
            text += op
        return text

    def concatenation(depth):
        if rng.random() < 0.06:
            return ""
        return "".join(atom(depth) for _ in range(rng.randint(1, 3)))

    def alternation(depth):
        return "|".join(concatenation(depth) for _ in range(rng.choice([1, 1, 2, 2, 3])))

    return alternation(0)


REGEX_EDGE = [
    ("", 0), ("", 3), ("a", 1), (".", 2), ("[ab]c", 2), ("[^a]", 1), ("[^abc]", 1), ("[^abc]*", 0),
    ("a|", 0), ("a|", 1), ("(|b)c", 1), ("()", 0), ("()*", 0), ("a{2}{3}", 6), ("a{2}{3}", 5), ("a{0}", 0),
    ("(ab){1,3}", 4), ("a*?", 3), (".+", 0), ("[aab]", 1), ("(a|b|)*c", 4), ("a{0,0}b", 1), ("((a))+", 3),
    ("[^c]{9}", 9), ("(a|b)*a(a|b){3}", 12), ("a{3,2}", 1), ("*a", 1), ("a|*", 1), ("(+a)", 1), ("(a", 1),
    ("a)", 1), ("[]", 1), ("[^]", 1), ("[ad]", 1), ("a{10}", 1), ("a{,2}", 1), ("a{2,}", 1), ("a{}", 1),
    ("d", 1), ("a b", 2), ("a]", 1), ("a}", 1), ("[a", 1), ("a{2", 0), ("A", 1), ("a**", 2), ("(a)(b)?+", 3),
    ("a{2}{3}", 10**18), ("[^abc]+", 10**17), ("(.)*", 10**18),
]


def regexcount_cases(seed):
    rng = random.Random(seed)
    public = (
        case("letters", ["a.c", 3], regexcount_oracle),
        case("star-alt", ["(a|bc)*", 5], regexcount_oracle),
        case("huge", ["[^c]*c", 10**12], regexcount_oracle),
    )
    edge = tuple(case(f"edge-{i}", list(args), regexcount_oracle) for i, args in enumerate(REGEX_EDGE))
    seeded, huge = [], []
    while len(seeded) < 30:
        pattern = _rx_random(rng)
        if len(pattern) > 24 or len(_rx_dfa(pattern)[0]) > 40:
            continue
        seeded.append(case(f"seeded-{len(seeded)}", [pattern, rng.randint(0, 40)], regexcount_oracle))
    while len(huge) < 6:
        pattern = _rx_random(rng)
        if len(pattern) > 24 or not 4 <= len(_rx_dfa(pattern)[0]) <= 10:
            continue
        huge.append(case(f"huge-{len(huge)}", [pattern, rng.randint(10**15, 10**18)], regexcount_oracle))
    return public, {"syntax-and-semantics": edge, "seeded-small-n": tuple(seeded), "huge-n": tuple(huge)}


# ================================================================ kcover

KCOVER_SPEC = """
Implement best_schedule(intervals, k) in the supplied module. intervals is a list of [start, end, weight]
lists of integers with 0 <= start < end <= 10**9 and 1 <= weight <= 10**6, and k is an integer with
0 <= k <= 5. The interval [start, end) contains the points x with start <= x < end, so [1, 3) and [3, 5) do
not overlap. Choose a subset of the intervals such that no point lies in more than k chosen intervals, and
return the largest possible total weight of the chosen intervals as an int (0 when nothing can be chosen).

There are at most 400 intervals. Intervals may repeat exactly, nest, share endpoints or be disjoint. Do not
modify the input. Use only the Python standard library. Hidden checks include k = 0, k = 1, larger k,
identical and nested intervals, touching endpoints and the largest sizes.
"""


def kcover_oracle(intervals, k):
    if k == 0 or not intervals:
        return 0
    points = sorted({x for s, e, _ in intervals for x in (s, e)})
    where = {x: i for i, x in enumerate(points)}
    size = len(points)
    graph = [[] for _ in range(size)]  # edge: [to, capacity, cost, index of reverse edge]

    def add(u, v, cap, cost):
        graph[u].append([v, cap, cost, len(graph[v])])
        graph[v].append([u, 0, -cost, len(graph[u]) - 1])

    for i in range(size - 1):
        add(i, i + 1, k, 0)
    for s, e, w in intervals:
        add(where[s], where[e], 1, -w)
    total = 0
    for _ in range(k):  # successive shortest paths; Bellman-Ford because costs are negative
        dist = [None] * size
        parent = [None] * size
        dist[0] = 0
        changed = True
        while changed:
            changed = False
            for u in range(size):
                if dist[u] is None:
                    continue
                for idx, (v, cap, cost, _) in enumerate(graph[u]):
                    if cap > 0 and (dist[v] is None or dist[u] + cost < dist[v]):
                        dist[v] = dist[u] + cost
                        parent[v] = (u, idx)
                        changed = True
        if dist[size - 1] is None or dist[size - 1] >= 0:
            break
        v = size - 1
        while v != 0:
            u, idx = parent[v]
            edge = graph[u][idx]
            edge[1] -= 1
            graph[v][edge[3]][1] += 1
            v = u
        total += -dist[size - 1]
    return total


def _kcover_random(rng, n, span, max_len, max_w):
    out = []
    for _ in range(n):
        s = rng.randrange(0, span)
        out.append([s, s + rng.randint(1, max_len), rng.randint(1, max_w)])
    return out


KCOVER_EDGE = [
    ([], 3), ([[0, 1, 7]], 0), ([[0, 10, 5], [0, 10, 5], [0, 10, 5]], 2),
    ([[0, 10, 9], [1, 2, 4], [3, 4, 4], [5, 6, 4]], 1), ([[0, 10, 9], [1, 2, 4], [3, 4, 4], [5, 6, 4]], 2),
    ([[0, 2, 1], [2, 4, 1], [4, 6, 1], [0, 6, 2]], 1),
    ([[0, 5, 10], [1, 6, 10], [2, 7, 10], [3, 8, 10], [4, 9, 10], [5, 10, 10]], 3),
    ([[0, 100, 50], [0, 50, 30], [50, 100, 30], [25, 75, 45]], 2), ([[0, 3, 4], [1, 4, 4], [2, 5, 4], [0, 5, 11]], 2),
    ([[5, 6, 1], [0, 1000000000, 1000000]], 5), ([[0, 4, 5], [1, 2, 3], [2, 3, 3], [3, 4, 3], [1, 3, 4]], 2),
    ([[0, 2, 3], [1, 3, 3], [2, 4, 3]], 1), ([[0, 6, 10], [0, 3, 6], [3, 6, 6], [2, 4, 5]], 1),
    ([[0, 6, 10], [0, 3, 6], [3, 6, 6], [2, 4, 5]], 2), ([[1, 2, 1]] * 7, 5),
]


def kcover_cases(seed):
    rng = random.Random(seed)
    public = (
        case("one-track", [[[0, 3, 5], [2, 6, 4], [6, 8, 3]], 1], kcover_oracle),
        case("two-tracks", [[[0, 4, 3], [1, 5, 3], [2, 6, 3], [5, 9, 1]], 2], kcover_oracle),
        case("touching", [[[1, 3, 2], [3, 5, 2], [1, 5, 3]], 1], kcover_oracle),
    )
    edge = tuple(case(f"edge-{i}", [[list(x) for x in iv], k], kcover_oracle) for i, (iv, k) in enumerate(KCOVER_EDGE))
    seeded = []
    for i in range(24):
        intervals = _kcover_random(rng, rng.randint(1, 40), 60, rng.choice([3, 8, 20]), 30)
        seeded.append(case(f"seeded-{i}", [intervals, rng.randint(1, 4)], kcover_oracle))
    scale = tuple(case(f"scale-{i}", [_kcover_random(rng, 400, 10**9 - 10**8, 10**8, 10**6), k], kcover_oracle)
                  for i, k in enumerate((2, 5)))
    return public, {"structure-rules": edge, "seeded-mixed": tuple(seeded), "holdout-scale": scale}


# ================================================================ transit

TRANSIT_SPEC = """
Implement plan(n, routes, source, target, start) in the supplied module. Stations are 0..n-1. Each route is
a list [u, v, first, period, last, duration] of integers: a train leaves station u at the times first,
first + period, first + 2*period, ... up to and including last, and reaches station v exactly duration later.
first <= last, period >= 1, duration >= 1 and u != v. You are at station source at time start. You may wait
any amount of time at any station, and arriving at a station at time t lets you take a train that leaves it
at time t or later. There is no limit on the number of trains taken.

Return [arrival, legs]: arrival is the earliest time at which you can be at target, and legs is the smallest
number of trains among all journeys that reach target at that earliest time. If source == target return
[start, 0]. If target cannot be reached return None.

Sizes: n <= 300, at most 1500 routes, 0 <= start <= 10**9, and first, last, period and duration are at most
10**9. Do not modify the input. Use only the Python standard library. Hidden checks include journeys where
the earliest way to reach an intermediate station is not part of the journey with the fewest legs, waiting
for later departures, departures exactly at arrival times, last departures, unreachable targets and the
largest sizes.
"""


def _next_departure(route, t):
    _, _, first, period, last, _ = route
    dep = first if t <= first else first + -(-(t - first) // period) * period
    return dep if dep <= last else None


def transit_oracle(n, routes, source, target, start):
    if source == target:
        return [start, 0]
    best = [None] * n  # best[v]: earliest arrival at v using at most `legs` trains
    best[source] = start
    found = None
    for legs in range(1, n):
        nxt = list(best)
        for route in routes:
            t = best[route[0]]
            if t is None:
                continue
            dep = _next_departure(route, t)
            if dep is None:
                continue
            arrive, v = dep + route[5], route[1]
            if nxt[v] is None or arrive < nxt[v]:
                nxt[v] = arrive
        if nxt == best:
            break
        best = nxt
        if best[target] is not None and (found is None or best[target] < found[0]):
            found = [best[target], legs]
    return found


def _transit_random(rng, n, m, horizon):
    routes = []
    for _ in range(m):
        u = rng.randrange(n)
        v = rng.randrange(n - 1)
        v += v >= u
        first = rng.randrange(0, horizon)
        period = rng.randint(1, max(1, horizon // 4))
        last = first + period * rng.randint(0, 6)
        routes.append([u, v, first, period, last, rng.randint(1, max(1, horizon // 5))])
    return routes


TRANSIT_EDGE = [
    # The earliest arrival at station 2 (time 4, two legs) is not on the fewest-leg earliest journey to 4.
    (5, [[0, 1, 0, 1, 100, 2], [1, 2, 0, 1, 100, 2], [2, 4, 10, 10, 10, 5], [0, 3, 8, 1, 8, 1], [3, 2, 9, 1, 9, 1],
         [0, 2, 9, 1, 9, 1]], 0, 4, 0),
    (4, [[0, 1, 0, 1, 50, 1], [1, 2, 1, 1, 50, 1], [2, 3, 2, 10, 2, 8], [0, 2, 5, 10, 5, 1], [2, 3, 10, 10, 10, 1]],
     0, 3, 0),
    (6, [[0, 1, 0, 1, 9, 1], [1, 2, 0, 1, 9, 1], [2, 3, 0, 1, 9, 1], [3, 5, 20, 5, 40, 3], [0, 4, 14, 1, 14, 2],
         [4, 3, 16, 1, 16, 4]], 0, 5, 0),
    (3, [[0, 1, 0, 5, 0, 5], [1, 2, 5, 5, 5, 5]], 0, 2, 0), (3, [[0, 1, 0, 5, 0, 5], [1, 2, 4, 5, 4, 5]], 0, 2, 0),
    (2, [[0, 1, 0, 3, 9, 1]], 0, 1, 10), (2, [[0, 1, 0, 3, 9, 1]], 0, 1, 9), (2, [[0, 1, 0, 3, 9, 1]], 1, 1, 4),
    (2, [[0, 1, 0, 3, 9, 1]], 0, 1, 1), (3, [[0, 1, 0, 2, 4, 1], [1, 0, 0, 2, 10, 1], [0, 2, 7, 1, 7, 1]], 0, 2, 3),
    (4, [[1, 2, 0, 1, 5, 1], [2, 3, 0, 1, 5, 1]], 0, 3, 0),
    (2, [[0, 1, 0, 1000000000, 1000000000, 1000000000]], 0, 1, 1),
    (4, [[0, 1, 0, 1, 0, 1], [1, 2, 1, 1, 1, 1], [2, 3, 2, 1, 2, 1], [0, 3, 0, 1, 0, 3]], 0, 3, 0),
    (3, [[0, 1, 0, 1, 10, 1], [0, 1, 0, 1, 10, 1], [1, 2, 3, 1, 3, 1]], 0, 2, 0),
]


def transit_cases(seed):
    rng = random.Random(seed)
    public = (
        case("direct", [3, [[0, 1, 5, 10, 45, 3], [1, 2, 10, 10, 50, 4]], 0, 2, 0], transit_oracle),
        case("wait", [2, [[0, 1, 0, 7, 70, 2]], 0, 1, 8], transit_oracle),
        case("none", [3, [[0, 1, 0, 5, 20, 1]], 0, 2, 0], transit_oracle),
    )
    edge = tuple(case(f"edge-{i}", [n, [list(r) for r in routes], s, t, st], transit_oracle)
                 for i, (n, routes, s, t, st) in enumerate(TRANSIT_EDGE))
    seeded = []
    for i in range(24):
        n = rng.randint(2, 12)
        routes = _transit_random(rng, n, rng.randint(1, 40), 60)
        seeded.append(case(f"seeded-{i}", [n, routes, rng.randrange(n), rng.randrange(n), rng.randrange(0, 40)],
                           transit_oracle))
    scale = []
    for i in range(2):
        routes = _transit_random(rng, 300, 1500, 10**6)
        scale.append(case(f"scale-{i}", [300, routes, 0, 299, rng.randrange(0, 1000)], transit_oracle))
    return public, {"journey-rules": edge, "seeded-networks": tuple(seeded), "holdout-scale": tuple(scale)}


# ================================================================ polynorm

POLYNORM_SPEC = """
Implement normalize(expression) in the supplied module. The expression is a polynomial with integer
coefficients over the single-letter variables a to z, written with non-negative decimal integer literals
(leading zeros allowed: 007 is 7), variables, binary + - *, prefix unary - (which may repeat), ^,
parentheses and spaces. ^ must be followed (spaces allowed) by an integer literal from 0 to 20; it applies to
the immediately preceding literal, variable or parenthesized group and binds tighter than unary minus, so
-x^2 means -(x^2) and (-x)^2 means x^2. x^0 and 0^0 are 1. Chained powers such as x^2^3 are errors. * binds
tighter than binary + and -, which are left-associative. Implicit multiplication such as 2x, x y or (x)(y) is
an error.

Return the expanded polynomial as a string in canonical form:
- Combine like terms and drop terms whose coefficient is 0. The zero polynomial is "0".
- A monomial lists its variables in alphabetical order joined by "*", each written v or v^e for e >= 2,
  for example "a*b^2*z".
- A term with coefficient 1 is just the monomial and with coefficient -1 it is "-" followed by the
  monomial. Any other coefficient c is written "c*monomial", for example "3*x^2" or "-12*a*b". A constant
  term is just its integer.
- Sort terms by total degree, highest first. Terms of equal degree are ordered by their exponents of a, b,
  ..., z compared in that order, larger exponent first (so a*b comes before b^2, and a^2 before a*b).
- Join the terms with " + " or " - " according to the sign of the next term; only the first term carries a
  leading "-" when it is negative. Example: "x^2 - 2*x*y + 3".

Raise ValueError for an invalid expression: empty or blank input, an unknown character (including uppercase
letters), unbalanced parentheses, a missing operand or operator, implicit multiplication, an exponent that
is not a literal from 0 to 20, or a chained power. Inputs have at most 120 characters, and the expanded
result has at most 400 terms and total degree at most 40. Do not use eval, exec, compile, ast or sympy. Use
only the Python standard library.
"""


def _poly_tokens(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty")
    tokens, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch == " ":
            i += 1
        elif "0" <= ch <= "9":
            j = i
            while j < len(text) and "0" <= text[j] <= "9":
                j += 1
            tokens.append(("num", int(text[i:j])))
            i = j
        elif "a" <= ch <= "z":
            tokens.append(("var", ch))
            i += 1
        elif ch in "+-*^()":
            tokens.append((ch, ch))
            i += 1
        else:
            raise ValueError("unknown character")
    return tokens


def _poly_mul(p, q):
    out = {}
    for m1, c1 in p.items():
        for m2, c2 in q.items():
            m = tuple(a + b for a, b in zip(m1, m2, strict=True))
            out[m] = out.get(m, 0) + c1 * c2
    return {m: c for m, c in out.items() if c}


def _poly_add(p, q, sign=1):
    out = dict(p)
    for m, c in q.items():
        out[m] = out.get(m, 0) + sign * c
    return {m: c for m, c in out.items() if c}


ZERO_EXP = (0,) * 26


def _poly_parse(text):
    tokens = _poly_tokens(text)
    pos = 0

    def peek():
        return tokens[pos][0] if pos < len(tokens) else None

    def expr():
        nonlocal pos
        value = term()
        while peek() in ("+", "-"):
            op = tokens[pos][0]
            pos += 1
            value = _poly_add(value, term(), 1 if op == "+" else -1)
        return value

    def term():
        nonlocal pos
        value = unary()
        while peek() == "*":
            pos += 1
            value = _poly_mul(value, unary())
        return value

    def unary():
        nonlocal pos
        if peek() == "-":
            pos += 1
            return {m: -c for m, c in unary().items()}
        return power()

    def power():
        nonlocal pos
        base = primary()
        if peek() != "^":
            return base
        pos += 1
        if peek() != "num" or tokens[pos][1] > 20:
            raise ValueError("bad exponent")
        e = tokens[pos][1]
        pos += 1
        if peek() == "^":
            raise ValueError("chained power")
        result = {ZERO_EXP: 1}
        for _ in range(e):
            result = _poly_mul(result, base)
        return result

    def primary():
        nonlocal pos
        kind = peek()
        if kind == "num":
            value = tokens[pos][1]
            pos += 1
            return {ZERO_EXP: value} if value else {}
        if kind == "var":
            exp = [0] * 26
            exp[ord(tokens[pos][1]) - 97] = 1
            pos += 1
            return {tuple(exp): 1}
        if kind == "(":
            pos += 1
            value = expr()
            if peek() != ")":
                raise ValueError("unbalanced")
            pos += 1
            return value
        raise ValueError("missing operand")

    value = expr()
    if pos != len(tokens):
        raise ValueError("unexpected token")
    return value


def _poly_render(poly):
    if not poly:
        return "0"
    order = sorted(poly, key=lambda m: (-sum(m), tuple(-e for e in m)))
    parts = []
    for index, m in enumerate(order):
        c = poly[m]
        mono = "*".join(chr(97 + i) + (f"^{e}" if e > 1 else "") for i, e in enumerate(m) if e)
        mag = abs(c)
        body = mono if (mono and mag == 1) else (f"{mag}*{mono}" if mono else str(mag))
        if index == 0:
            parts.append(("-" if c < 0 else "") + body)
        else:
            parts.append((" - " if c < 0 else " + ") + body)
    return "".join(parts)


def polynorm_oracle(expression):
    return _poly_render(_poly_parse(expression))


def _poly_random(rng):
    names = rng.sample("abcxyz", 3)

    def atom(depth):
        roll = rng.random()
        if roll < 0.35:
            text = str(rng.choice([0, 1, 1, 2, 3, 5, 7, 10, 12]))
        elif roll < 0.75 or depth >= 2:
            text = rng.choice(names)
        else:
            text = "(" + total(depth + 1) + ")"
        if rng.random() < 0.25:
            text += "^" + str(rng.choice([0, 1, 2, 2, 3]))
        if rng.random() < 0.15:
            text = "-" + text
        return text

    def product(depth):
        return "*".join(atom(depth) for _ in range(rng.randint(1, 3)))

    def total(depth):
        out = product(depth)
        for _ in range(rng.randint(0, 2)):
            out += rng.choice([" + ", " - ", "+", "-"]) + product(depth)
        return out

    return total(0)


POLY_EDGE = [
    "0", "x - x", "-x^2", "(-x)^2", "x^0", "0^0", "--x", "-(-(x))", "2*3 + 4", "x*y - y*x", "b^2 + a*b",
    "a*b + a^2", "(a + b)^2", "(x - 1)*(x + 1)", "-1*x", "1*x", "x - 2*x", "3 - 5", "(x)", "z*a", "007*x^02",
    "x^20 - x^20 + 1", "(a+b+c)^3 - (a+b+c)^3", "x*x*x", "x^ 2", "- - 3", "-2^2", "2*-x", "2--x", "(x^2)^3",
    "z^2 + a*z + a^2*b - b^3", "2^3^1", "x^21", "x^-1", "x^y", "x^(2)", "2x", "x y", "(x)(y)", "x +", "* x",
    "(x + 1", "x + 1)", "", "   ", "x & y", "X", "x^", "()",
]


def polynorm_cases(seed):
    rng = random.Random(seed)
    public = (
        case("expand", ["(x + 1)^2"], polynorm_oracle),
        case("order", ["y^2 + x*y - 3 + x^2"], polynorm_oracle),
        case("signs", ["-(a - b)*c"], polynorm_oracle),
    )
    edge = tuple(case(f"edge-{i}", [text], polynorm_oracle) for i, text in enumerate(POLY_EDGE))
    seeded = []
    while len(seeded) < 30:
        text = _poly_random(rng)
        if len(text) > 120:
            continue
        try:
            poly = _poly_parse(text)
        except ValueError:
            continue
        if len(poly) > 400 or any(sum(m) > 40 for m in poly):
            continue
        seeded.append(case(f"seeded-{len(seeded)}", [text], polynorm_oracle))
    scale = (
        case("scale-0", ["(a + b + c + 1)^11 - (a - b)^10*(c + 2)^2"], polynorm_oracle),
        case("scale-1", ["((x + y)^4 - (x - y)^4)^5 + (x*y + z)^7"], polynorm_oracle),
        case("scale-2", ["(p - q + 2*r)^9*(p + q)^3 - (2*p)^12"], polynorm_oracle),
    )
    return public, {"syntax-and-format": edge, "seeded-expressions": tuple(seeded), "holdout-scale": scale}


# ================================================================ sheet

SHEET_SPEC = """
Implement evaluate(cells) in the supplied module. cells is a dict that maps cell names to formula strings.
A cell name is one uppercase letter A-Z (the column) followed by a row number from 1 to 999 written without
leading zeros, for example "A1" or "Q250". Every key of cells is a valid cell name. Return a new dict with
the same keys that maps each cell to its value: an int, or one of the error strings "#PARSE!", "#CYCLE!"
and "#DIV/0!".

Formulas:
- A formula that does not start with "=" must be an optional "-" followed by one or more decimal digits and
  nothing else (no spaces); its value is that integer. Anything else that does not start with "=" is
  "#PARSE!".
- A formula "=expr" is evaluated. Spaces may appear between tokens. expr uses non-negative decimal integer
  literals, cell references, binary + - * and /, prefix unary - (which may repeat), parentheses and the
  functions SUM, MIN and MAX. Unary minus binds tighter than every binary operator; * and / bind tighter than
  + and -; all binary operators are left-associative. / is integer division that truncates toward zero
  (-7/2 is -3).
- A function call is NAME(arg, arg, ...) with at least one argument and no space between NAME and "(".
  Each argument is an expression or a range X:Y of two cell names, meaning every cell in the rectangle with
  corners X and Y (in either order). A range may appear only as a whole function argument. SUM adds its
  values, MIN and MAX return the smallest and largest. When there are no values (only ranges that contain
  no cells of the sheet) all three give 0.
- A reference to a cell that is not a key of cells reads 0. Ranges contain only cells that are keys of
  cells; other positions are skipped.
- Any syntax error makes the formula "#PARSE!": an unknown function name or character, lowercase names, an
  invalid cell name such as A0, A1000, A01 or AA1, a range anywhere except as a whole function argument, an
  empty argument list, unbalanced parentheses, or a missing operand or operator.

Cycles: cell X depends on cell Y when Y appears in X's formula, directly or inside a range; only keys of
cells count, and a "#PARSE!" formula has no dependencies. Every cell that lies on a dependency cycle,
including a cell that depends on itself, has the value "#CYCLE!", whatever its formula.

Errors: every operator and function first evaluates all of its operands from left to right (range cells
row by row from the top row down, left to right within a row). If any operand's value is an error string,
the result is the first such error in that order; otherwise / with a zero divisor gives "#DIV/0!". So
errors propagate outward: "=1/0+B1" with B1 = "#CYCLE!" is "#DIV/0!" because its left operand 1/0 is
already "#DIV/0!", while "=B1+1/0" is "#CYCLE!".

Sizes: at most 2000 cells, formulas of at most 200 characters, and dependency chains up to 2000 cells long.
Do not modify the input. Use only the Python standard library and do not use eval or exec. Hidden checks
cover every syntax rule, cycles, error order, truncating division, ranges and the largest chains.
"""

_CELL = re.compile(r"[A-Z][1-9][0-9]{0,2}\Z")
_PARSE, _CYCLE, _DIV = "#PARSE!", "#CYCLE!", "#DIV/0!"


def _cell_pos(name):
    return int(name[1:]), ord(name[0]) - 65


def _sheet_tokens(text):
    tokens, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch == " ":
            i += 1
        elif "0" <= ch <= "9":
            j = i
            while j < len(text) and "0" <= text[j] <= "9":
                j += 1
            tokens.append(("num", int(text[i:j])))
            i = j
        elif ch.isascii() and ch.isalpha():
            j = i
            while j < len(text) and text[j].isascii() and text[j].isalnum():
                j += 1
            word = text[i:j]
            if _CELL.match(word):
                tokens.append(("ref", word))
            elif word in ("SUM", "MIN", "MAX") and j < len(text) and text[j] == "(":
                tokens.append(("fn", word))
            else:
                raise ValueError("bad name")
            i = j
        elif ch in "+-*/(),:":
            tokens.append((ch, ch))
            i += 1
        else:
            raise ValueError("unknown character")
    return tokens


def _sheet_parse(formula):
    """Return an expression tree; raise ValueError on any syntax error."""
    if not formula.startswith("="):
        if re.fullmatch(r"-?[0-9]+", formula):
            return ("num", int(formula))
        raise ValueError("not a formula")
    tokens = _sheet_tokens(formula[1:])
    pos = 0

    def peek(offset=0):
        return tokens[pos + offset][0] if pos + offset < len(tokens) else None

    def expr():
        nonlocal pos
        node = term()
        while peek() in ("+", "-"):
            op = tokens[pos][0]
            pos += 1
            node = ("bin", op, node, term())
        return node

    def term():
        nonlocal pos
        node = unary()
        while peek() in ("*", "/"):
            op = tokens[pos][0]
            pos += 1
            node = ("bin", op, node, unary())
        return node

    def unary():
        nonlocal pos
        if peek() == "-":
            pos += 1
            return ("neg", unary())
        return primary()

    def primary():
        nonlocal pos
        kind = peek()
        if kind == "num":
            pos += 1
            return ("num", tokens[pos - 1][1])
        if kind == "ref":
            pos += 1
            return ("ref", tokens[pos - 1][1])
        if kind == "(":
            pos += 1
            node = expr()
            if peek() != ")":
                raise ValueError("unbalanced")
            pos += 1
            return node
        if kind == "fn":
            name = tokens[pos][1]
            pos += 2  # the name and its "(" (the tokenizer guarantees the parenthesis)
            args = [argument()]
            while peek() == ",":
                pos += 1
                args.append(argument())
            if peek() != ")":
                raise ValueError("unbalanced call")
            pos += 1
            return ("call", name, args)
        raise ValueError("missing operand")

    def argument():
        nonlocal pos
        if peek() == "ref" and peek(1) == ":":
            if peek(2) != "ref" or peek(3) not in (",", ")"):
                raise ValueError("bad range")
            first, second = tokens[pos][1], tokens[pos + 2][1]
            pos += 3
            return ("range", first, second)
        return expr()

    if not tokens:
        raise ValueError("empty")
    node = expr()
    if pos != len(tokens):
        raise ValueError("trailing tokens")
    return node


def _range_cells(first, second, present_by_pos):
    (r1, c1), (r2, c2) = _cell_pos(first), _cell_pos(second)
    r1, r2 = min(r1, r2), max(r1, r2)
    c1, c2 = min(c1, c2), max(c1, c2)
    return [name for (r, c), name in present_by_pos if r1 <= r <= r2 and c1 <= c <= c2]


def sheet_oracle(cells):
    names = list(cells)
    present_by_pos = sorted((_cell_pos(n), n) for n in names)
    trees, deps = {}, {}
    for name in names:
        try:
            trees[name] = _sheet_parse(cells[name])
        except ValueError:
            trees[name] = None
            deps[name] = []
            continue
        found, stack = [], [trees[name]]
        while stack:
            node = stack.pop()
            kind = node[0]
            if kind == "ref":
                if node[1] in cells:
                    found.append(node[1])
            elif kind == "range":
                found.extend(_range_cells(node[1], node[2], present_by_pos))
            elif kind == "neg":
                stack.append(node[1])
            elif kind == "bin":
                stack.extend((node[2], node[3]))
            elif kind == "call":
                stack.extend(node[2])
        deps[name] = sorted(set(found))
    # Tarjan's strongly connected components, iteratively.
    index, low, on_stack, stack, counter, cyclic = {}, {}, set(), [], 0, set()
    for root in names:
        if root in index:
            continue
        work = [(root, 0)]
        while work:
            node, i = work.pop()
            if i == 0:
                index[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            recurse = False
            children = deps[node]
            while i < len(children):
                child = children[i]
                i += 1
                if child not in index:
                    work.append((node, i))
                    work.append((child, 0))
                    recurse = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if recurse:
                continue
            if low[node] == index[node]:
                component = []
                while True:
                    top = stack.pop()
                    on_stack.discard(top)
                    component.append(top)
                    if top == node:
                        break
                if len(component) > 1 or node in deps[node]:
                    cyclic.update(component)
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
    values = {}
    for name in names:
        if name in cyclic:
            values[name] = _CYCLE
        elif trees[name] is None:
            values[name] = _PARSE

    def value_of(node):
        kind = node[0]
        if kind == "num":
            return node[1]
        if kind == "ref":
            return values[node[1]] if node[1] in cells else 0
        if kind == "neg":
            inner = value_of(node[1])
            return inner if isinstance(inner, str) else -inner
        if kind == "bin":
            left, right = value_of(node[2]), value_of(node[3])
            if isinstance(left, str):
                return left
            if isinstance(right, str):
                return right
            op = node[1]
            if op == "+":
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if right == 0:
                return _DIV
            q = abs(left) // abs(right)
            return q if (left >= 0) == (right > 0) else -q
        items = []
        for arg in node[2]:
            if arg[0] == "range":
                items.extend(values[c] for c in _range_cells(arg[1], arg[2], present_by_pos))
            else:
                items.append(value_of(arg))
        for item in items:
            if isinstance(item, str):
                return item
        if not items:
            return 0
        return sum(items) if node[1] == "SUM" else (min(items) if node[1] == "MIN" else max(items))

    # Evaluate the remaining cells after their dependencies (iterative post-order).
    for root in names:
        if root in values:
            continue
        work = [(root, False)]
        while work:
            node, ready = work.pop()
            if node in values:
                continue
            if ready:
                values[node] = value_of(trees[node])
                continue
            work.append((node, True))
            work.extend((d, False) for d in deps[node] if d not in values)
    return {name: values[name] for name in names}


def _col_name(col, row):
    return chr(65 + col) + str(row)


def _sheet_random(rng, rows, cols, size):
    """Random sheet over a small grid: literals, formulas, ranges, cycles, parse errors and division."""
    grid = [_col_name(c, r) for r in range(1, rows + 1) for c in range(cols)]
    chosen = rng.sample(grid, min(size, len(grid)))

    def ref():
        if rng.random() < 0.1:
            return _col_name(rng.randrange(cols), rng.randint(1, rows + 2))  # sometimes absent
        return rng.choice(chosen)

    def operand(depth):
        roll = rng.random()
        if roll < 0.3:
            return str(rng.randint(0, 9))
        if roll < 0.7 or depth > 1:
            return ref()
        if roll < 0.85:
            fn = rng.choice(["SUM", "MIN", "MAX"])
            args = []
            for _ in range(rng.randint(1, 3)):
                if rng.random() < 0.5:
                    args.append(ref() + ":" + ref())
                else:
                    args.append(expression(depth + 1))
            return fn + "(" + rng.choice([",", ", "]).join(args) + ")"
        return "(" + expression(depth + 1) + ")"

    def expression(depth):
        out = ("-" if rng.random() < 0.1 else "") + operand(depth)
        for _ in range(rng.randint(0, 2)):
            out += rng.choice([" + ", "-", " * ", "/", " / "]) + operand(depth)
        return out

    broken = ["=", "=1+", "=SUM()", "=sum(A1)", "=A0", "=A1000", "=AA1", "=A01", "=A1:A2", "=(1", "=1)",
              "=1 2", "=FOO(1)", "=SUM(A1:)", "=A1:B2+1", "=MAX(A1,)", "1 ", "+1", "abc", "", "=#", "=SUM (1)"]
    cells = {}
    for name in chosen:
        roll = rng.random()
        if roll < 0.25:
            cells[name] = str(rng.randint(-20, 20))
        elif roll < 0.31:
            cells[name] = rng.choice(broken)
        else:
            cells[name] = "=" + expression(0)
    return cells


SHEET_EDGE = [
    {"A1": "5", "A2": "=A1*2", "A3": "=A2-A1/2"},
    {"A1": "-7", "B1": "=A1/2", "C1": "=7/-2", "D1": "=-7/-2", "E1": "=0/5", "F1": "=5/0", "G1": "=-0"},
    {"A1": "=A1"},
    {"A1": "=B1", "B1": "=A1", "C1": "=A1+1", "D1": "=C1*0"},
    {"A1": "=1/0+B1", "B1": "=B1", "C1": "=B1+1/0", "D1": "=SUM(A1:C1)", "E1": "=MIN(C1, A1)"},
    {"A1": "1", "B1": "2", "A2": "3", "B2": "4", "C3": "=SUM(B2:A1)", "D3": "=MAX(A1:B1, 10)", "E3": "=MIN(Z9:Z1)"},
    {"A1": "=Z999+1", "B1": "=SUM(Q1:Q9)", "C1": "=MAX(Q1:Q9)", "D1": "=MIN(Q1:Q9, -3)"},
    {"A1": "=", "A2": "=1+", "A3": "=SUM()", "A4": "=sum(A1)", "A5": "=A0", "A6": "=A1000", "A7": "=AA1",
     "A8": "=A01", "A9": "=A1:A2", "B1": "=(1", "B2": "=1)", "B3": "=1 2", "B4": "=FOO(1)", "B5": "=A2:B1+1",
     "B6": "=MAX(1,)", "B7": "1 ", "B8": "+1", "B9": "", "C1": "=  1 +  2 ", "C2": "=--3", "C3": "=-(-(4))",
     "C4": "007", "C5": "-0", "C6": "=A2", "C7": "=SUM(A1:A9)", "C8": "=2*-3", "C9": "=SUM (1)"},
    {"A1": "=A2", "A2": "=A3", "A3": "=A1", "B1": "=SUM(A1:A3)", "B2": "=B1", "B3": "=7"},
    {"A1": "=SUM(A1:B2)", "B2": "3", "C1": "=SUM(A2:B3)", "A2": "=C1"},
    {"A1": "2", "A2": "=A1*A1*A1", "A3": "=(A1+A2)*(A2-A1)", "A4": "=A3/A1/A1", "A5": "=1-2-3", "A6": "=24/2/3"},
    {"B2": "=C3/A1", "C3": "=-9", "A1": "=4-4", "D4": "=B2+C3", "E5": "=C3+B2"},
    {"A1": "=MIN(B1:B3)", "B1": "#CYCLE!", "B2": "=B9", "B3": "=MAX(B2, C1:C2)", "C1": "=1/0", "C2": "=0"},
    {"A1": "=SUM(A2:A3, B1)", "A2": "=MAX(A3)", "A3": "4", "B1": "=MIN(A3:A2)", "C1": "=SUM(C1:C1)"},
]


def sheet_cases(seed):
    rng = random.Random(seed)
    public = (
        case("chain", [{"A1": "4", "A2": "=A1 * 3", "B1": "=SUM(A1:A2) - 1", "B2": "=-7/2"}], sheet_oracle),
        case("cycle", [{"A1": "=B1+1", "B1": "=A1", "C1": "=A1+5", "D1": "=X5+2"}], sheet_oracle),
        case("errors", [{"A1": "=1/0", "A2": "=MAX(A1, 3)", "A3": "=a1", "A4": "12x"}], sheet_oracle),
    )
    edge = tuple(case(f"edge-{i}", [dict(cells)], sheet_oracle) for i, cells in enumerate(SHEET_EDGE))
    seeded = tuple(case(f"seeded-{i}", [_sheet_random(rng, rng.randint(2, 6), rng.randint(1, 4), rng.randint(3, 18))],
                        sheet_oracle) for i in range(20))
    # A 1500-cell dependency chain listed in shuffled order: deep dependencies with modest values.
    order = [_col_name(c, r) for c in range(2) for r in range(1, 751)]
    chain = {order[0]: "3"}
    for i in range(1, len(order)):
        prev = order[i - 1]
        chain[order[i]] = rng.choice([f"={prev}+1", f"= {prev} - 2", f"=SUM({prev}, 1)", f"=MAX({prev}, {i % 50})",
                                      f"=({prev} * 3) / 3", f"=-{prev} + 2*{prev}"])
    keys = list(chain)
    rng.shuffle(keys)
    deep = {k: chain[k] for k in keys}
    # Range-heavy sheet: column blocks summed into later columns, plus one long cycle.
    wide = {}
    for c in range(4):
        for r in range(1, 151):
            if c == 0:
                wide[_col_name(c, r)] = str(rng.randint(-9, 9))
            elif r % 3:
                wide[_col_name(c, r)] = f"=SUM({_col_name(c - 1, 1)}:{_col_name(c - 1, r)}) / {r}"
            else:
                wide[_col_name(c, r)] = f"=MAX({_col_name(c - 1, r)}, 0)"
    for r in range(1, 41):
        wide[_col_name(5, r)] = f"={_col_name(5, r % 40 + 1)}+1"
    wide["G1"] = "=SUM(F1:F40)"
    wide["G2"] = "=SUM(A1:D150)"
    return public, {"syntax-and-errors": edge, "seeded-sheets": seeded,
                    "holdout-chain": (case("chain-0", [deep], sheet_oracle),),
                    "holdout-ranges": (case("ranges-0", [wide], sheet_oracle),)}


# ================================================================ cron

CRON_SPEC = """
Implement next_fires(expression, start, count) in the supplied module. expression is a cron schedule with
exactly five fields separated by one or more spaces (leading and trailing spaces allowed): minute (0-59),
hour (0-23), day of month (1-31), month (1-12) and day of week (0-7, where 0 and 7 both mean Sunday). start
is a string "YYYY-MM-DD HH:MM" (exactly that format, a valid date, year 1900-2399) and count is an int from
1 to 50. Return a list of the first count times, in increasing order, that are strictly later than start and
match the schedule, each formatted "YYYY-MM-DD HH:MM". Only times up to and including 23:59 on December 31
of the year start year + 8 are considered; if fewer than count times match in that window, return the ones
that do. There are no time zones or daylight saving changes.

Field syntax: a field is a comma-separated list of items. An item is *, a value v, a range v-w (v <= w),
or one of *, v and v-w followed by /s with an integer step s >= 1. * means the field's full range. */s and
v-w/s take every s-th value starting from the first value of the range; v/s means v-max/s, where max is
the field's maximum. Values are decimal integers (leading zeros allowed). The month field also accepts the
names JAN-DEC (1-12) and the day-of-week field SUN-SAT (SUN is 0, MON 1, ..., SAT 6), three letters in any
letter case, wherever a value may appear, including in ranges such as MON-FRI (so MON-SUN is a reversed
range).

Day rule: a time matches when its minute, hour and month match and its day matches. If both the
day-of-month and day-of-week fields are exactly *, every day matches. If exactly one of them is exactly *,
the day must match the other field. If neither is exactly *, the day matches when it matches either field
(so "0 0 13 * 5" fires on every 13th and on every Friday).

Raise ValueError for a bad expression (wrong field count, an empty item, a value or name out of range or
not allowed in that field, v > w, a step of 0 or a missing step, or any other text), for a malformed start,
or for count outside 1-50. Use only the Python standard library. Hidden checks include the day rule, Sunday
as 0 and 7, steps, names, leap years including century years, schedules that fire rarely or never in the
window, and year boundaries.
"""

_CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_MONTH_NAMES = {n: i + 1 for i, n in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}
_DAY_NAMES = {n: i for i, n in enumerate("SUN MON TUE WED THU FRI SAT".split())}


def _digits(text):
    return bool(text) and all("0" <= ch <= "9" for ch in text)


def _cron_value(text, field):
    names = _MONTH_NAMES if field == 3 else _DAY_NAMES if field == 4 else {}
    if len(text) == 3 and text.upper() in names:
        return names[text.upper()]
    if not _digits(text):
        raise ValueError("bad value")
    value = int(text)
    lo, hi = _CRON_BOUNDS[field]
    if not lo <= value <= hi:
        raise ValueError("value out of range")
    return value


def _cron_field(text, field):
    lo, hi = _CRON_BOUNDS[field]
    out = set()
    for item in text.split(","):
        base, slash, step_text = item.partition("/")
        step = 1
        if slash:
            if not _digits(step_text) or int(step_text) < 1:
                raise ValueError("bad step")
            step = int(step_text)
        if base == "*":
            a, b = lo, hi
        elif "-" in base:
            left, _, right = base.partition("-")
            a, b = _cron_value(left, field), _cron_value(right, field)
            if a > b:
                raise ValueError("reversed range")
        else:
            a = _cron_value(base, field)
            b = hi if slash else a
        out.update(range(a, b + 1, step))
    if field == 4:
        out = {0 if v == 7 else v for v in out}
    return out


def cron_oracle(expression, start, count):
    if not isinstance(expression, str) or not isinstance(start, str):
        raise ValueError("strings required")
    if any(ch not in " 0123456789,-*/" and not ("A" <= ch <= "Z" or "a" <= ch <= "z") for ch in expression):
        raise ValueError("unexpected character")
    fields = expression.split(" ")
    fields = [f for f in fields if f]
    if len(fields) != 5:
        raise ValueError("five fields required")
    minutes, hours, doms, months, dows = (_cron_field(text, i) for i, text in enumerate(fields))
    dom_star, dow_star = fields[2] == "*", fields[4] == "*"
    m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2}) ([0-9]{2}):([0-9]{2})", start)
    if not m:
        raise ValueError("bad start")
    year, month, day, hour, minute = map(int, m.groups())
    if not 1900 <= year <= 2399 or hour > 23 or minute > 59:
        raise ValueError("bad start")
    day0 = _dt.date(year, month, day)  # raises ValueError for an invalid date
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 50:
        raise ValueError("bad count")
    times = sorted(h * 60 + mi for h in hours for mi in minutes)
    out, current, last = [], day0, _dt.date(year + 8, 12, 31)
    while current <= last and len(out) < count:
        if current.month in months:
            dom_ok = current.day in doms
            dow_ok = (current.weekday() + 1) % 7 in dows
            if dom_star and dow_star:
                ok = True
            elif dom_star:
                ok = dow_ok
            elif dow_star:
                ok = dom_ok
            else:
                ok = dom_ok or dow_ok
            if ok:
                for t in times:
                    if current == day0 and t <= hour * 60 + minute:
                        continue
                    out.append(f"{current.year:04d}-{current.month:02d}-{current.day:02d} {t // 60:02d}:{t % 60:02d}")
                    if len(out) == count:
                        break
        current += _dt.timedelta(days=1)
    return out


CRON_EDGE = [
    ("* * * * *", "2026-12-31 23:58", 3), ("0 0 29 2 *", "2097-01-01 00:00", 3), ("0 0 30 2 *", "2026-01-01 00:00", 5),
    ("0 12 13 * 5", "2026-02-01 00:00", 6), ("0 12 */2 * MON", "2026-03-01 00:00", 8), ("0 12 * * MON", "2026-03-01 00:00", 4),
    ("*/15 9-17/4 * * *", "2026-05-05 12:50", 7), ("5 4 * * 7", "2026-06-01 00:00", 3), ("5 4 * * 0", "2026-06-01 00:00", 3),
    ("5 4 * * 5-7", "2026-06-01 00:00", 6), ("0 0 31 * *", "2026-01-31 00:00", 7), ("10/20 * * * *", "2026-01-01 00:00", 4),
    ("0 0 1 1 *", "2026-01-01 00:00", 2), (" 0  0 * * * ", "2026-01-01 00:00", 2), ("* * * jan-mar mon", "2026-03-30 23:58", 3),
    ("0 0 * FEB,dec Sun", "2026-11-28 00:00", 4), ("59 23 31 12 *", "2399-12-31 23:58", 2), ("0 0 29 2 1", "2099-01-01 00:00", 6),
    ("0 6 1-7 * 1", "2026-01-01 00:00", 9), ("30 2 * * 1-5/2", "2026-07-01 00:00", 5), ("00 007 05 06 *", "2026-01-01 00:00", 2),
    ("* * * * *", "2026-02-28 23:59", 1), ("0 0 * * 7,0", "2026-01-01 00:00", 2), ("0 0 1 */5 *", "2026-01-01 00:00", 4),
    ("0 0 L * *", "2026-01-01 00:00", 1), ("30 25 * * *", "2026-01-01 00:00", 1), ("60 * * * *", "2026-01-01 00:00", 1),
    ("* * 0 * *", "2026-01-01 00:00", 1), ("* * * 13 *", "2026-01-01 00:00", 1), ("* * * * 8", "2026-01-01 00:00", 1),
    ("5-1 * * * *", "2026-01-01 00:00", 1), ("*/0 * * * *", "2026-01-01 00:00", 1), ("* * * *", "2026-01-01 00:00", 1),
    ("* * * * * *", "2026-01-01 00:00", 1), (", * * * *", "2026-01-01 00:00", 1), ("1,,2 * * * *", "2026-01-01 00:00", 1),
    ("* * * JANUARY *", "2026-01-01 00:00", 1), ("* * * * MON-SUN", "2026-01-01 00:00", 1), ("* * * MON *", "2026-01-01 00:00", 1),
    ("5/ * * * *", "2026-01-01 00:00", 1), ("/5 * * * *", "2026-01-01 00:00", 1), ("*-5 * * * *", "2026-01-01 00:00", 1),
    ("* * * * *", "2026-13-01 00:00", 1), ("* * * * *", "2026-02-29 00:00", 1), ("* * * * *", "2026-1-01 00:00", 1),
    ("* * * * *", "2026-01-01 24:00", 1), ("* * * * *", "2026-01-01 00:00", 0), ("* * * * *", "2026-01-01 00:00", 51),
    ("* * * * *", "1899-12-31 23:59", 1), ("1-2-3 * * * *", "2026-01-01 00:00", 1), ("*/2,5 1 1 1 SAT/3", "2026-01-01 00:00", 1),
]


def _cron_random(rng):
    def item(field):
        lo, hi = _CRON_BOUNDS[field]
        roll = rng.random()
        if roll < 0.25:
            text = "*"
        elif roll < 0.6:
            text = str(rng.randint(lo, hi))
        else:
            a = rng.randint(lo, hi)
            text = f"{a}-{rng.randint(a, hi)}"
        if field == 3 and rng.random() < 0.2:
            text = rng.choice(list(_MONTH_NAMES)).title()
        if field == 4 and rng.random() < 0.25:
            text = rng.choice(list(_DAY_NAMES))
        if (rng.random() < 0.25 and text != "*") or rng.random() < 0.15:
            text += "/" + str(rng.randint(1, 9))
        return text

    fields = []
    for field in range(5):
        if field in (2, 4) and rng.random() < 0.45:
            fields.append("*")
            continue
        fields.append(",".join(item(field) for _ in range(rng.choice([1, 1, 1, 2, 3]))))
    return " ".join(fields)


def cron_cases(seed):
    rng = random.Random(seed)
    public = (
        case("hourly", ["30 * * * *", "2026-12-05 10:31", 3], cron_oracle),
        case("weekdays", ["0 9 * * MON-FRI", "2026-12-04 08:00", 3], cron_oracle),
        case("leap", ["0 0 29 2 *", "2026-01-01 00:00", 2], cron_oracle),
    )
    edge = tuple(case(f"edge-{i}", list(args), cron_oracle) for i, args in enumerate(CRON_EDGE))
    seeded = []
    while len(seeded) < 24:
        start = (f"{rng.randint(1990, 2390):04d}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d} "
                 f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}")
        args = [_cron_random(rng), start, rng.randint(1, 12)]
        if "exception" not in case("probe", args, cron_oracle):
            seeded.append(case(f"seeded-{len(seeded)}", args, cron_oracle))
    rare = (
        case("rare-0", ["0 0 29 2 *", "2096-03-01 00:00", 3], cron_oracle),
        case("rare-1", ["0 0 31 4,6,9,11 *", "2026-01-01 00:00", 2], cron_oracle),
        case("rare-2", ["59 23 29 2 1", "2299-06-01 12:00", 4], cron_oracle),
        case("rare-3", ["0 0 30 2 *", "2390-01-01 00:00", 1], cron_oracle),
        case("rare-4", ["*/7 */5 13 * 5", "2026-11-29 00:00", 50], cron_oracle),
    )
    return public, {"syntax-and-day-rule": edge, "seeded-schedules": tuple(seeded), "holdout-rare": rare}


FAMILIES = {
    "regexcount": ("count_matches", "pattern, n", REGEXCOUNT_SPEC, regexcount_cases),
    "kcover": ("best_schedule", "intervals, k", KCOVER_SPEC, kcover_cases),
    "transit": ("plan", "n, routes, source, target, start", TRANSIT_SPEC, transit_cases),
    "polynorm": ("normalize", "expression", POLYNORM_SPEC, polynorm_cases),
    "sheet": ("evaluate", "cells", SHEET_SPEC, sheet_cases),
    "cron": ("next_fires", "expression, start, count", CRON_SPEC, cron_cases),
}
