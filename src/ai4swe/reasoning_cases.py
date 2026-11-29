"""Private deterministic input generators and independent, controller-only oracles.

Never send this module, expected answers, or the reference fixtures to a provider.
Candidate implementations are evaluated only in WASI.
"""
from __future__ import annotations

import itertools
import random


def portfolio_oracle(projects, budget):
    best = (0, 0, ())
    answer = {"ids": [], "cost": 0, "value": 0}
    for bits in itertools.product((False, True), repeat=len(projects)):
        selected = [p for p, take in zip(projects, bits, strict=True) if take]
        ids = {p["id"] for p in selected}
        cost = sum(p["cost"] for p in selected)
        if cost > budget or any(set(p["requires"]) - ids or set(p["conflicts"]) & ids for p in selected):
            continue
        value = sum(p["value"] for p in selected)
        key = (-value, cost, tuple(sorted(ids)))
        if key < best:
            best = key
            answer = {"ids": sorted(ids), "cost": cost, "value": value}
    return answer


def route_oracle(graph, prices, capacity, start, end, initial_fuel, coupon):
    # Independent finite-state Bellman-Ford oracle, rather than the reference's heap search.
    states = list(itertools.product(range(len(graph)), range(capacity + 1), (False, True)))
    distances = {(start, initial_fuel, coupon): 0}
    for _ in states:
        changed = False
        for node, fuel, credit in states:
            state = (node, fuel, credit)
            if state not in distances:
                continue
            transitions = [((v, fuel - used, credit), 0) for v, used in graph[node] if used <= fuel]
            if prices[node] is not None:
                if fuel < capacity:
                    transitions.append(((node, fuel + 1, credit), prices[node]))
                if credit:
                    transitions.append(((node, capacity, False), 0))
            for target, price in transitions:
                value = distances[state] + price
                if value < distances.get(target, float("inf")):
                    distances[target] = value
                    changed = True
        if not changed:
            break
    return min((v for (node, _, _), v in distances.items() if node == end), default=None)


def ledger_oracle(balances, events):
    balance = dict(balances)
    seen, applied, undone, statuses = set(), {}, set(), []
    for event in sorted(events, key=lambda e: (e["seq"], e["id"])):
        identifier = event["id"]
        if identifier in seen:
            statuses.append("duplicate")
            continue
        seen.add(identifier)
        if event["kind"] == "transfer":
            src, dst, amount = event["src"], event["dst"], event["amount"]
            valid = src in balance and dst in balance and src != dst and amount > 0 and balance[src] >= amount
            if valid:
                balance[src] -= amount
                balance[dst] += amount
                applied[identifier] = (src, dst, amount)
        else:
            target = event["target"]
            transfer = applied.get(target)
            valid = transfer is not None and target not in undone
            if valid:
                src, dst, amount = transfer
                valid = balance[dst] >= amount
            if valid:
                balance[dst] -= amount
                balance[src] += amount
                undone.add(target)
        statuses.append("applied" if valid else "rejected")
    return {"balances": balance, "statuses": statuses}


def packages_oracle(catalog, roots):
    # Enumerate complete assignments, then enforce reachability. Independent of
    # the reference solver's constraint propagation/backtracking on pending needs.
    names = sorted(catalog)
    best_key, best = None, None
    for versions in itertools.product(*[[0] + [v["version"] for v in catalog[n]] for n in names]):
        chosen = dict(zip(names, versions, strict=True))
        reached, pending, valid = set(), list(roots), True
        while pending and valid:
            name, lower, upper = pending.pop()
            version = chosen.get(name, 0)
            if not lower <= version <= upper or version == 0:
                valid = False
            elif name not in reached:
                reached.add(name)
                record = next(v for v in catalog[name] if v["version"] == version)
                pending.extend(record["deps"])
        if valid and reached == {n for n, v in chosen.items() if v}:
            key = (len(reached), tuple(-v for v in versions))
            if best_key is None or key < best_key:
                best_key = key
                best = {n: chosen[n] for n in names if chosen[n]}
    return best


def case(identifier, args, oracle):
    return {"id": identifier, "args": args, "expected": oracle(*args)}


def portfolio_cases(seed=680101):
    def p(name, cost, value, requires=(), conflicts=()):
        return {"id": name, "cost": cost, "value": value,
                "requires": list(requires), "conflicts": list(conflicts)}
    public = (
        case("basic", [[p("a", 3, 4), p("b", 2, 3)], 5], portfolio_oracle),
        case("prerequisite", [[p("base", 2, -1), p("feature", 2, 9, ["base"])], 4], portfolio_oracle),
        case("tie", [[p("b", 1, 3), p("a", 1, 3)], 1], portfolio_oracle),
    )
    edge = [
        [[p("a", 2, 8, ["b"]), p("b", 2, 7, ["a"])], 4],
        [[p("a", 0, 0), p("b", 0, 0), p("c", 0, 1)], 0],
        [[p("a", 1, 5, conflicts=["b"]), p("b", 1, 6)], 2],
        [[p("a", 1, 10, ["b"], ["b"]), p("b", 0, -1)], 3],
        [[p("a", 4, 8), p("b", 3, 7), p("c", 3, 7)], 6],
        [[], 0], [[p("loss", 0, -2)], 0],
    ]
    rng = random.Random(seed)
    generated = []
    for i in range(32):
        names = [f"p{k:02}" for k in range(rng.randint(4, 10))]
        projects = [p(n, rng.randrange(6), rng.randrange(-4, 15),
                      [v for v in names if v != n and rng.random() < .12],
                      [v for v in names if v != n and rng.random() < .08]) for n in names]
        rng.shuffle(projects)
        generated.append(case(f"seeded-{i}", [projects, rng.randrange(16)], portfolio_oracle))
    # A larger positive instance has an independently obvious optimum.
    scale = {"id": "scale-18", "args": [[p(f"p{i:02}", 1, i + 1) for i in range(18)], 18],
             "expected": {"ids": [f"p{i:02}" for i in range(18)], "cost": 18, "value": 171}}
    return public, {"closure-conflicts-ties": tuple(case(f"edge-{i}", a, portfolio_oracle) for i, a in enumerate(edge)),
                    "seeded-exact-oracle": tuple(generated), "scale": (scale,)}


def route_cases(seed=680102):
    public_args = [
        [[[[1, 2]], []], [3, None], 3, 0, 1, 0, False],
        [[[[1, 2]], [[2, 2]], []], [5, 1, None], 2, 0, 2, 0, True],
        [[[], []], [None, None], 2, 0, 1, 0, False],
    ]
    edges = [
        [[[[1, 0]], [[0, 0], [2, 2]], []], [None, 2, None], 2, 0, 2, 0, True],
        [[[[1, 2], [2, 3]], [[2, 2]], [[3, 3]], []], [10, 1, 20, None], 4, 0, 3, 0, True],
        [[[[1, 3]], []], [None, 0], 2, 0, 1, 2, True],
        [[[]], [None], 0, 0, 0, 0, True],
        [[[[1, 1]], [[2, 1]], []], [0, None, None], 2, 0, 2, 0, False],
    ]
    rng, generated = random.Random(seed), []
    for i in range(42):
        n, capacity = rng.randrange(2, 6), rng.randrange(1, 5)
        graph = [[[v, rng.randrange(capacity + 2)] for v in range(n) if v != u and rng.random() < .4]
                 for u in range(n)]
        prices = [None if rng.random() < .3 else rng.randrange(7) for _ in range(n)]
        args = [graph, prices, capacity, 0, n - 1, rng.randrange(capacity + 1), bool(i % 2)]
        generated.append(case(f"seeded-{i}", args, route_oracle))
    graph = [[[i + 1, 1]] if i < 59 else [] for i in range(60)]
    scale = {"id": "scale-60", "args": [graph, [2] * 60, 25, 0, 59, 0, True], "expected": 68}
    return tuple(case(f"public-{i}", a, route_oracle) for i, a in enumerate(public_args)), {
        "state-and-coupon": tuple(case(f"edge-{i}", a, route_oracle) for i, a in enumerate(edges)),
        "seeded-state-oracle": tuple(generated), "scale": (scale,)}


def ledger_cases(seed=680103):
    def t(identifier, seq, src, dst, amount):
        return {"id": identifier, "seq": seq, "kind": "transfer", "src": src, "dst": dst, "amount": amount}
    def r(identifier, seq, target):
        return {"id": identifier, "seq": seq, "kind": "reverse", "target": target}
    public_args = [
        [{"a": 10, "b": 0}, [t("x", 1, "a", "b", 4), r("undo", 2, "x")]],
        [{"a": 10, "b": 0}, [t("x", 1, "a", "b", 4), t("x", 2, "a", "b", 4)]],
    ]
    edges = [
        [{"a": 8, "b": 0, "c": 0}, [t("x", 1, "a", "b", 8), t("y", 2, "b", "c", 8),
                                     r("u", 3, "x"), r("v", 4, "y"), r("w", 5, "x")]],
        [{"a": 3, "b": 0}, [t("x", 2, "a", "b", 2), r("early", 1, "x"), r("later", 3, "x"), r("twice", 4, "x")]],
        [{"a": 3, "b": 0}, [t("x", 1, "a", "b", 5), t("x", 2, "a", "b", 1), r("u", 3, "x")]],
        [{"a": 3, "b": 0}, [t("z", 1, "a", "b", 3), t("a", 1, "a", "b", 2)]],
        [{"a": 3, "b": 0}, [t("bad", 1, "a", "a", 1), t("unknown", 2, "z", "b", 1),
                              t("zero", 3, "a", "b", 0), r("u", 4, "bad")]],
        [{}, []],
    ]
    rng, generated = random.Random(seed), []
    for i in range(32):
        events = []
        for _j in range(22):
            identifier, seq = f"e{rng.randrange(16):02}", rng.randrange(12)
            if rng.random() < .35:
                events.append(r(identifier, seq, f"e{rng.randrange(16):02}"))
            else:
                events.append(t(identifier, seq, rng.choice("abcd"), rng.choice("abcd"), rng.randrange(-1, 12)))
        rng.shuffle(events)
        generated.append(case(f"seeded-{i}", [{"a": 12, "b": 8, "c": 3}, events], ledger_oracle))
    events = [t(f"t{i:04}", i, "a" if i % 2 == 0 else "b", "b" if i % 2 == 0 else "a", 1)
              for i in range(600)]
    scale = case("scale-600", [{"a": 1, "b": 0}, list(reversed(events))], ledger_oracle)
    return tuple(case(f"public-{i}", a, ledger_oracle) for i, a in enumerate(public_args)), {
        "atomicity-order-idempotency": tuple(case(f"edge-{i}", a, ledger_oracle) for i, a in enumerate(edges)),
        "seeded-replay-oracle": tuple(generated), "scale": (scale,)}


def package_cases(seed=680104):
    def v(version, deps=()):
        return {"version": version, "deps": list(deps)}
    public_args = [
        [{"a": [v(1), v(2)]}, [["a", 1, 2]]],
        [{"a": [v(1, [["b", 1, 1]]), v(2, [["b", 2, 2]])], "b": [v(1)]}, [["a", 1, 2]]],
        [{"a": [v(1, [["b", 1, 1]])], "b": [v(1, [["a", 1, 1]])]}, [["a", 1, 1]]],
    ]
    edges = [
        [{"a": [v(1), v(2, [["b", 1, 2]])], "b": [v(1), v(2)]}, [["a", 1, 2]]],
        [{"a": [v(1, [["c", 1, 1]])], "b": [v(1, [["c", 2, 2]])], "c": [v(1), v(2)]},
         [["a", 1, 1], ["b", 1, 1]]],
        [{"a": [v(1)], "unused": [v(8)]}, []],
        [{"a": [v(1, [["missing", 1, 3]])]}, [["a", 1, 1]]],
        [{"a": [v(1, [["a", 2, 2]]), v(2, [["a", 1, 1]])]}, [["a", 1, 2]]],
        [{"a": [v(1), v(3)], "b": [v(1)]}, [["a", 1, 3], ["a", 2, 2]]],
    ]
    rng, generated = random.Random(seed), []
    for i in range(30):
        names = list("abcde")
        catalog = {n: [v(k, [[rng.choice(names + ["missing"]), rng.randrange(1, 3), 3]
                              for _ in range(rng.randrange(3))]) for k in (1, 2, 3)] for n in names}
        roots = [[rng.choice(names), rng.randrange(1, 3), 3] for _ in range(rng.randrange(1, 4))]
        generated.append(case(f"seeded-{i}", [catalog, roots], packages_oracle))
    catalog = {f"p{i}": [v(k, [[f"p{i+1}", k, k]] if i < 7 else []) for k in (1, 2, 3, 4)]
               for i in range(8)}
    scale = {"id": "scale-chain", "args": [catalog, [["p0", 1, 4]]],
             "expected": {f"p{i}": 4 for i in range(8)}}
    return tuple(case(f"public-{i}", a, packages_oracle) for i, a in enumerate(public_args)), {
        "global-constraints-cycles-ties": tuple(case(f"edge-{i}", a, packages_oracle) for i, a in enumerate(edges)),
        "seeded-assignment-oracle": tuple(generated), "scale": (scale,)}
