"""Moderate repair tasks: curated faulty baselines, fresh seeded grading per repeat."""

from __future__ import annotations

import json
import random
import zlib
from dataclasses import replace

from . import measurement_tasks, mid_cases
from . import reasoning_cases as cases
from .tasks import TASKS, Task

VERSION = "compact-repair-1"
NAMES = ("portfolio", "route", "ledger", "packages")
SEED = 261124930
HARD_VERSION = "compact-implement-1"
HARD_SEED = 261128450
MID_VERSION = "compact-mid-1"
MID_NAMES = tuple(mid_cases.FAMILIES)
MID_SEED = 261128900
# Opus-planner tier (Dec 2026): implementation families, fresh seeds, compute budget stated up front.
OPUS_VERSION = "compact-implement-2"
OPUS_SEED = 261204300
# Frontier tiers (Dec 2026): much harder families (frontier_cases), two calibrated bands, longer plans.
FRONTIER_VERSION = "compact-frontier-1"
FRONTIER_SEED = 261205100
# Second frontier tier (Dec 6): harder families (frontier2_cases) after the first screen found most too easy.
FRONTIER2_VERSION = "compact-frontier-2"
FRONTIER2_SEED = 261206100
BUDGET_NOTE = (
    "\nCompute budget: each group of private tests runs in one deterministic WebAssembly CPython interpreter "
    "limited to 10 billion WebAssembly instructions, and the largest stated input sizes occur. A group that "
    "exceeds the budget fails as a whole. Plain enumeration of every subset or ordering at the largest size "
    "does not fit; prune infeasible branches, memoize, or use an algorithm that scales to the stated sizes.\n"
)

# Controlled mutations of trusted benchmark reference fixtures, never prior agent attempts.
STARTERS = {
    "portfolio": (
        "def choose_projects(projects, budget):\n    n = len(projects)\n    position = {p['id']: i for i, p in enumerate(projects)}\n    requires = [sum(1 << position[x] for x in set(p['requires'])) for p in projects]\n    conflicts = [sum(1 << position[x] for x in set(p['conflicts'])) for p in projects]\n    best = (0, 0, ())\n    answer = {'ids': [], 'cost': 0, 'value': 0}\n    upper = [0] * (n + 1)\n    for i in range(n - 1, -1, -1):\n        upper[i] = upper[i + 1] + max(0, projects[i]['value'])\n\n    def visit(index, mask, cost, value):\n        nonlocal best, answer\n        if cost > budget or value + upper[index] < -best[0]:\n            return\n        if index == n:\n            ids = []\n            for i in range(n):\n                if mask & (1 << i):\n                    if requires[i] & mask != requires[i]:\n                        return\n                    ids.append(projects[i]['id'])\n            ids.sort()\n            key = (-value, -cost, tuple(ids))\n            if key < best:\n                best = key\n                answer = {'ids': ids, 'cost': cost, 'value': value}\n            return\n        project = projects[index]\n        visit(index + 1, mask | (1 << index), cost + project['cost'], value + project['value'])\n        visit(index + 1, mask, cost, value)\n\n    visit(0, 0, 0, 0)\n    return answer\n",
        "def choose_projects(projects, budget):\n    n = len(projects)\n    position = {p['id']: i for i, p in enumerate(projects)}\n    requires = [sum(1 << position[x] for x in set(p['requires'])) for p in projects]\n    conflicts = [sum(1 << position[x] for x in set(p['conflicts'])) for p in projects]\n    best = (0, 0, ())\n    answer = {'ids': [], 'cost': 0, 'value': 0}\n    upper = [0] * (n + 1)\n    for i in range(n - 1, -1, -1):\n        upper[i] = upper[i + 1] + max(0, projects[i]['value'])\n\n    def visit(index, mask, cost, value):\n        nonlocal best, answer\n        if cost > budget or value + upper[index] < -best[0]:\n            return\n        if index == n:\n            ids = []\n            for i in range(n):\n                if mask & (1 << i):\n                    if requires[i] & mask != requires[i] or conflicts[i] & mask:\n                        return\n                    ids.append(projects[i]['id'])\n            ids.sort(reverse=True)\n            key = (-value, -cost, tuple(ids))\n            if key < best:\n                best = key\n                answer = {'ids': ids, 'cost': cost, 'value': value}\n            return\n        project = projects[index]\n        visit(index + 1, mask | (1 << index), cost + project['cost'], value + project['value'])\n        visit(index + 1, mask, cost, value)\n\n    visit(0, 0, 0, 0)\n    return answer\n",
        "def choose_projects(projects, budget):\n    n = len(projects)\n    position = {p['id']: i for i, p in enumerate(projects)}\n    requires = [sum(1 << position[x] for x in set(p['requires'])) for p in projects]\n    conflicts = [sum(1 << position[x] for x in set(p['conflicts'])) for p in projects]\n    best = (0, 0, ())\n    answer = {'ids': [], 'cost': 0, 'value': 0}\n    upper = [0] * (n + 1)\n    for i in range(n - 1, -1, -1):\n        upper[i] = upper[i + 1] + max(0, projects[i]['value'])\n\n    def visit(index, mask, cost, value):\n        nonlocal best, answer\n        if cost > budget or value + upper[index] < -best[0]:\n            return\n        if index == n:\n            ids = []\n            for i in range(n):\n                if mask & (1 << i):\n                    if requires[i] & mask != requires[i]:\n                        return\n                    ids.append(projects[i]['id'])\n            ids.sort(reverse=True)\n            key = (-value, cost, tuple(ids))\n            if key < best:\n                best = key\n                answer = {'ids': ids, 'cost': cost, 'value': value}\n            return\n        project = projects[index]\n        visit(index + 1, mask | (1 << index), cost + project['cost'], value + project['value'])\n        visit(index + 1, mask, cost, value)\n\n    visit(0, 0, 0, 0)\n    return answer\n",
    ),
    "route": (
        "import heapq\n\n\ndef minimum_trip_cost(graph, prices, capacity, start, end, initial_fuel, coupon):\n    first = (start, 0, coupon)\n    distance = {first: 0}\n    queue = [(0, *first)]\n    while queue:\n        cost, node, fuel, credit = heapq.heappop(queue)\n        if distance.get((node, fuel, credit)) != cost:\n            continue\n        if node == end:\n            return cost\n        choices = [((v, fuel - use, credit), 0) for v, use in graph[node] if use < fuel]\n        if prices[node] is not None:\n            if fuel < capacity:\n                choices.append(((node, fuel + 1, credit), prices[node]))\n            if credit:\n                choices.append(((node, capacity, False), 0))\n        for state, extra in choices:\n            new = cost + extra\n            if new < distance.get(state, float('inf')):\n                distance[state] = new\n                heapq.heappush(queue, (new, *state))\n    return None\n",
        "import heapq\n\n\ndef minimum_trip_cost(graph, prices, capacity, start, end, initial_fuel, coupon):\n    first = (start, initial_fuel, coupon)\n    distance = {first: 0}\n    queue = [(0, *first)]\n    while queue:\n        cost, node, fuel, credit = heapq.heappop(queue)\n        if distance.get((node, fuel, credit)) != cost:\n            continue\n        if node == end:\n            return cost\n        choices = [((v, fuel - use, credit), 0) for v, use in graph[node] if use < fuel]\n        if prices[node] is not None:\n            if fuel < capacity:\n                choices.append(((node, fuel + 1, credit), prices[node]))\n            if credit:\n                choices.append(((node, capacity, True), 0))\n        for state, extra in choices:\n            new = cost + extra\n            if new < distance.get(state, float('inf')):\n                distance[state] = new\n                heapq.heappush(queue, (new, *state))\n    return None\n",
        "import heapq\n\n\ndef minimum_trip_cost(graph, prices, capacity, start, end, initial_fuel, coupon):\n    first = (start, 0, coupon)\n    distance = {first: 0}\n    queue = [(0, *first)]\n    while queue:\n        cost, node, fuel, credit = heapq.heappop(queue)\n        if distance.get((node, fuel, credit)) != cost:\n            continue\n        if node == end:\n            return cost\n        choices = [((v, fuel - use, credit), 0) for v, use in graph[node] if use <= fuel]\n        if prices[node] is not None:\n            if fuel < capacity:\n                choices.append(((node, fuel + 1, credit), prices[node]))\n            if credit:\n                choices.append(((node, capacity, True), 0))\n        for state, extra in choices:\n            new = cost + extra\n            if new < distance.get(state, float('inf')):\n                distance[state] = new\n                heapq.heappush(queue, (new, *state))\n    return None\n",
    ),
    "ledger": (
        "def replay_ledger(balances, events):\n    accounts = balances.copy()\n    records = {}\n    statuses = []\n    for event in sorted(events, key=lambda item: (item['id'], item['seq'])):\n        key = event['id']\n        if key in records:\n            statuses.append('duplicate')\n            continue\n        # rejected IDs are not reserved\n        if event['kind'] == 'transfer':\n            src, dst, amount = event['src'], event['dst'], event['amount']\n            ok = src in accounts and dst in accounts and src != dst and amount > 0 and accounts[src] >= amount\n            if ok:\n                accounts[src] -= amount\n                accounts[dst] += amount\n                records[key] = [src, dst, amount, False]\n        else:\n            previous = records.get(event['target'])\n            ok = previous is not None and not previous[3] and accounts[previous[1]] >= previous[2]\n            if ok:\n                src, dst, amount, _ = previous\n                accounts[src] += amount\n                accounts[dst] -= amount\n                previous[3] = True\n        statuses.append('applied' if ok else 'rejected')\n    return {'balances': accounts, 'statuses': statuses}\n",
        "def replay_ledger(balances, events):\n    accounts = balances.copy()\n    records = {}\n    statuses = []\n    for event in sorted(events, key=lambda item: (item['seq'], item['id'])):\n        key = event['id']\n        if key in records:\n            statuses.append('duplicate')\n            continue\n        # rejected IDs are not reserved\n        if event['kind'] == 'transfer':\n            src, dst, amount = event['src'], event['dst'], event['amount']\n            ok = src in accounts and dst in accounts and src != dst and amount > 0 and accounts[src] >= amount\n            if ok:\n                accounts[src] -= amount\n                accounts[dst] += amount\n                records[key] = [src, dst, amount, False]\n        else:\n            previous = records.get(event['target'])\n            ok = previous is not None and not previous[3] and accounts[previous[1]] >= previous[2]\n            if ok:\n                src, dst, amount, _ = previous\n                accounts[src] += amount\n                accounts[dst] -= amount\n                previous[3] = False\n        statuses.append('applied' if ok else 'rejected')\n    return {'balances': accounts, 'statuses': statuses}\n",
        "def replay_ledger(balances, events):\n    accounts = balances.copy()\n    records = {}\n    statuses = []\n    for event in sorted(events, key=lambda item: (item['id'], item['seq'])):\n        key = event['id']\n        if key in records:\n            statuses.append('duplicate')\n            continue\n        records[key] = None\n        if event['kind'] == 'transfer':\n            src, dst, amount = event['src'], event['dst'], event['amount']\n            ok = src in accounts and dst in accounts and src != dst and amount > 0 and accounts[src] >= amount\n            if ok:\n                accounts[src] -= amount\n                accounts[dst] += amount\n                records[key] = [src, dst, amount, False]\n        else:\n            previous = records.get(event['target'])\n            ok = previous is not None and not previous[3] and accounts[previous[1]] >= previous[2]\n            if ok:\n                src, dst, amount, _ = previous\n                accounts[src] += amount\n                accounts[dst] -= amount\n                previous[3] = False\n        statuses.append('applied' if ok else 'rejected')\n    return {'balances': accounts, 'statuses': statuses}\n",
    ),
    "packages": (
        "def resolve_packages(catalog, roots):\n    names = sorted(catalog)\n    best_key, best = None, None\n\n    def visit(chosen, pending):\n        nonlocal best_key, best\n        while pending:\n            name, lower, upper = pending[-1]\n            pending = pending[:-1]\n            if name in chosen:\n                if False:\n                    return\n                continue\n            if name not in catalog:\n                return\n            for item in catalog[name]:\n                version = item['version']\n                if lower <= version <= upper:\n                    visit({**chosen, name: version}, pending + item['deps'])\n            return\n        key = (len(chosen), tuple(-chosen.get(name, 0) for name in names))\n        if best_key is None or key < best_key:\n            best_key, best = key, chosen\n\n    visit({}, list(roots))\n    return best\n",
        "def resolve_packages(catalog, roots):\n    names = sorted(catalog)\n    best_key, best = None, None\n\n    def visit(chosen, pending):\n        nonlocal best_key, best\n        while pending:\n            name, lower, upper = pending[-1]\n            pending = pending[:-1]\n            if name in chosen:\n                if not lower <= chosen[name] <= upper:\n                    return\n                continue\n            if name not in catalog:\n                return\n            for item in catalog[name]:\n                version = item['version']\n                if lower <= version <= upper:\n                    visit({**chosen, name: version}, pending + item['deps'])\n            return\n        key = (-len(chosen), tuple(chosen.get(name, 0) for name in names))\n        if best_key is None or key < best_key:\n            best_key, best = key, chosen\n\n    visit({}, list(roots))\n    return best\n",
        "def resolve_packages(catalog, roots):\n    names = sorted(catalog)\n    best_key, best = None, None\n\n    def visit(chosen, pending):\n        nonlocal best_key, best\n        while pending:\n            name, lower, upper = pending[-1]\n            pending = pending[:-1]\n            if name in chosen:\n                if False:\n                    return\n                continue\n            if name not in catalog:\n                return\n            for item in catalog[name]:\n                version = item['version']\n                if lower <= version <= upper:\n                    visit({**chosen, name: version}, pending + item['deps'])\n            return\n        key = (-len(chosen), tuple(chosen.get(name, 0) for name in names))\n        if best_key is None or key < best_key:\n            best_key, best = key, chosen\n\n    visit({}, list(roots))\n    return best\n",
    ),
}
CALIBRATION_STARTERS = {
    "portfolio": "def choose_projects(projects, budget):\n    n = len(projects)\n    position = {p['id']: i for i, p in enumerate(projects)}\n    requires = [sum(1 << position[x] for x in set(p['requires'])) for p in projects]\n    conflicts = [sum(1 << position[x] for x in set(p['conflicts'])) for p in projects]\n    best = (0, 0, ())\n    answer = {'ids': [], 'cost': 0, 'value': 0}\n    upper = [0] * (n + 1)\n    for i in range(n - 1, -1, -1):\n        upper[i] = upper[i + 1] + max(0, projects[i]['value'])\n\n    def visit(index, mask, cost, value):\n        nonlocal best, answer\n        if cost > budget or value + upper[index] < -best[0]:\n            return\n        if index == n:\n            ids = []\n            for i in range(n):\n                if mask & (1 << i):\n                    if requires[i] & mask != requires[i]:\n                        return\n                    ids.append(projects[i]['id'])\n            ids.sort(reverse=True)\n            key = (-value, -cost, tuple(ids))\n            if key < best:\n                best = key\n                answer = {'ids': ids, 'cost': cost, 'value': value}\n            return\n        project = projects[index]\n        visit(index + 1, mask | (1 << index), cost + project['cost'], value + project['value'])\n        visit(index + 1, mask, cost, value)\n\n    visit(0, 0, 0, 0)\n    return answer\n",
    "route": "import heapq\n\n\ndef minimum_trip_cost(graph, prices, capacity, start, end, initial_fuel, coupon):\n    first = (start, 0, coupon)\n    distance = {first: 0}\n    queue = [(0, *first)]\n    while queue:\n        cost, node, fuel, credit = heapq.heappop(queue)\n        if distance.get((node, fuel, credit)) != cost:\n            continue\n        if node == end:\n            return cost\n        choices = [((v, fuel - use, credit), 0) for v, use in graph[node] if use < fuel]\n        if prices[node] is not None:\n            if fuel < capacity:\n                choices.append(((node, fuel + 1, credit), prices[node]))\n            if credit:\n                choices.append(((node, capacity, True), 0))\n        for state, extra in choices:\n            new = cost + extra\n            if new < distance.get(state, float('inf')):\n                distance[state] = new\n                heapq.heappush(queue, (new, *state))\n    return None\n",
    "ledger": "def replay_ledger(balances, events):\n    accounts = balances.copy()\n    records = {}\n    statuses = []\n    for event in sorted(events, key=lambda item: (item['id'], item['seq'])):\n        key = event['id']\n        if key in records:\n            statuses.append('duplicate')\n            continue\n        # rejected IDs are not reserved\n        if event['kind'] == 'transfer':\n            src, dst, amount = event['src'], event['dst'], event['amount']\n            ok = src in accounts and dst in accounts and src != dst and amount > 0 and accounts[src] >= amount\n            if ok:\n                accounts[src] -= amount\n                accounts[dst] += amount\n                records[key] = [src, dst, amount, False]\n        else:\n            previous = records.get(event['target'])\n            ok = previous is not None and not previous[3] and accounts[previous[1]] >= previous[2]\n            if ok:\n                src, dst, amount, _ = previous\n                accounts[src] += amount\n                accounts[dst] -= amount\n                previous[3] = False\n        statuses.append('applied' if ok else 'rejected')\n    return {'balances': accounts, 'statuses': statuses}\n",
    "packages": "def resolve_packages(catalog, roots):\n    names = sorted(catalog)\n    best_key, best = None, None\n\n    def visit(chosen, pending):\n        nonlocal best_key, best\n        while pending:\n            name, lower, upper = pending[-1]\n            pending = pending[:-1]\n            if name in chosen:\n                if False:\n                    return\n                continue\n            if name not in catalog:\n                return\n            for item in catalog[name]:\n                version = item['version']\n                if lower <= version <= upper:\n                    visit({**chosen, name: version}, pending + item['deps'])\n            return\n        key = (-len(chosen), tuple(chosen.get(name, 0) for name in names))\n        if best_key is None or key < best_key:\n            best_key, best = key, chosen\n\n    visit({}, list(roots))\n    return best\n",
}


def build(name, repeat=1, calibration=False):
    if name not in NAMES or not 1 <= repeat <= 10:
        raise ValueError("Unknown compact repair task/repeat")
    seed = SEED + repeat * 1009 + NAMES.index(name) * 10007 + (700001 if calibration else 0)
    factory = getattr(
        cases,
        {
            "portfolio": "portfolio_cases",
            "route": "route_cases",
            "ledger": "ledger_cases",
            "packages": "package_cases",
        }[name],
    )
    public, private = factory(seed)
    seeded = next(group for key, group in private.items() if key.startswith("seeded-"))
    rng = random.Random(seed + 1)
    if name == "portfolio":
        projects = [
            {
                "id": f"p{i:02}",
                "cost": rng.randrange(5),
                "value": rng.randrange(-3, 18),
                "requires": ([f"p{i - 1:02}"] if i and rng.random() < 0.35 else []),
                "conflicts": ([f"p{i - 2:02}"] if i > 1 and rng.random() < 0.3 else []),
            }
            for i in range(12)
        ]
        rng.shuffle(projects)
        scale = cases.case("bounded-scale", [projects, 17], cases.portfolio_oracle)
        bound = "At most 12 projects are required in this repair track."
    elif name == "route":
        graph = [
            ([[i + 1, rng.randrange(1, 4)]] if i < 11 else [])
            + [[rng.randrange(12), rng.randrange(5)] for _ in range(2)]
            for i in range(12)
        ]
        scale = cases.case(
            "bounded-scale",
            [graph, [rng.randrange(7) for _ in range(12)], 8, 0, 11, 2, True],
            cases.route_oracle,
        )
        bound = "At most 12 nodes and fuel capacity 8 are required in this repair track."
    elif name == "ledger":
        events = []
        for _i in range(160):
            e = {"id": f"e{rng.randrange(100):03}", "seq": rng.randrange(90)}
            if rng.random() < 0.3:
                e.update(kind="reverse", target=f"e{rng.randrange(100):03}")
            else:
                e.update(
                    kind="transfer",
                    src=rng.choice("abcd"),
                    dst=rng.choice("abcd"),
                    amount=rng.randrange(-1, 20),
                )
            events.append(e)
        scale = cases.case("bounded-scale", [{n: 40 for n in "abcd"}, events], cases.ledger_oracle)
        bound = "At most 160 events and six accounts are required in this repair track."
    else:
        names = [f"p{i}" for i in range(6)]
        rng.shuffle(names)
        catalog = {
            n: [{"version": v, "deps": [[names[(i + 1) % 6], v, v]]} for v in (1, 2, 3)]
            for i, n in enumerate(names)
        }
        scale = cases.case("bounded-scale", [catalog, [[names[0], 2, 3]]], cases.packages_oracle)
        bound = "At most six packages and three versions per package are required in this repair track."
    original = TASKS["reason-" + name]
    contract = original.goal.replace("in solution.py", "in the supplied module")
    identifier = f"repair-{name}-{'cal' if calibration else 'r'}{repeat}"
    return replace(
        original,
        id=identifier,
        suite=VERSION,
        goal="Repair the supplied faulty module. " + contract + "\n" + bound,
        files={
            "solution.py": CALIBRATION_STARTERS[name] if calibration else STARTERS[name][(repeat - 1) % 3]
        },
        public_cases=public,
        public_tests=json.dumps(public),
        private_cases={"fresh-seeded": tuple(seeded[:16]), "bounded-scale": (scale,)},
    )


def build_hard(name, repeat=1, calibration=False, *, base=HARD_SEED, suite=HARD_VERSION, prefix="implement",
               note=""):
    """Full original contract from an empty stub: all private groups plus a fresh full-size instance."""
    if name not in NAMES or not 1 <= repeat <= 10:
        raise ValueError("Unknown compact implementation task/repeat")
    seed = base + repeat * 1009 + NAMES.index(name) * 10007 + (700001 if calibration else 0)
    factory = getattr(cases, {"packages": "package_cases"}.get(name, name + "_cases"))
    public, private = factory(seed)
    scale = measurement_tasks.holdout_scale(name, random.Random(seed + 1))
    original = TASKS["reason-" + name]
    identifier = f"{prefix}-{name}-{'cal' if calibration else 'r'}{repeat}"
    return replace(
        original,
        id=identifier,
        suite=suite,
        goal=original.goal.replace("in solution.py", "in the supplied module") + note,
        public_cases=public,
        public_tests=json.dumps(public),
        private_cases={**private, "holdout-scale": (scale,)},
    )


def build_opus(name, repeat=1, calibration=False):
    """Implementation families on fresh seeds with the grading compute budget stated in the contract."""
    return build_hard(name, repeat, calibration, base=OPUS_SEED, suite=OPUS_VERSION, prefix="implement2",
                      note=BUDGET_NOTE)


def build_mid(name, repeat=1, calibration=False):
    """New specification-heavy families: empty stub, stated small bounds, oracle-checked cases."""
    if name not in MID_NAMES or not 1 <= repeat <= 10:
        raise ValueError("Unknown compact mid task/repeat")
    entrypoint, args, specification, factory = mid_cases.FAMILIES[name]
    seed = MID_SEED + repeat * 1009 + MID_NAMES.index(name) * 10007 + (700001 if calibration else 0)
    public, private = factory(seed)
    return Task(
        f"mid-{name}-{'cal' if calibration else 'r'}{repeat}",
        "coding",
        specification.strip(),
        {},
        {},
        files={"solution.py": f"def {entrypoint}({args}):\n    raise NotImplementedError('implement the contract')\n"},
        public_tests=json.dumps(public),
        suite=MID_VERSION,
        entrypoint=entrypoint,
        public_cases=public,
        private_cases=private,
    )


def build_frontier(name, repeat=1, calibration=False):
    """Frontier families: empty stub, complete contract, the grading compute budget stated."""
    from . import frontier_cases  # imported lazily so earlier tiers never depend on this module

    names = tuple(frontier_cases.FAMILIES)
    if name not in names or not 1 <= repeat <= 10:
        raise ValueError("Unknown frontier task/repeat")
    entrypoint, args, specification, factory = frontier_cases.FAMILIES[name]
    # A stable per-family offset, so instances do not move if calibration drops a family.
    offset = zlib.crc32(name.encode("utf-8")) % 100003
    seed = FRONTIER_SEED + repeat * 1009 + offset * 10007 + (700001 if calibration else 0)
    public, private = factory(seed)
    return Task(
        f"frontier-{name}-{'cal' if calibration else 'r'}{repeat}",
        "coding",
        specification.strip() + "\n" + BUDGET_NOTE,
        {},
        {},
        files={"solution.py": f"def {entrypoint}({args}):\n    raise NotImplementedError('implement the contract')\n"},
        public_tests=json.dumps(public),
        suite=FRONTIER_VERSION,
        entrypoint=entrypoint,
        public_cases=public,
        private_cases=private,
    )


def build_frontier2(name, repeat=1, calibration=False):
    """Second frontier tier: same task form as build_frontier, new families and seeds."""
    from . import frontier2_cases  # imported lazily so earlier tiers never depend on this module

    if name not in frontier2_cases.FAMILIES or not 1 <= repeat <= 10:
        raise ValueError("Unknown frontier2 task/repeat")
    entrypoint, args, specification, factory = frontier2_cases.FAMILIES[name]
    offset = zlib.crc32(name.encode("utf-8")) % 100003
    seed = FRONTIER2_SEED + repeat * 1009 + offset * 10007 + (700001 if calibration else 0)
    public, private = factory(seed)
    return Task(
        f"frontier2-{name}-{'cal' if calibration else 'r'}{repeat}",
        "coding",
        specification.strip() + "\n" + BUDGET_NOTE,
        {},
        {},
        files={"solution.py": f"def {entrypoint}({args}):\n    raise NotImplementedError('implement the contract')\n"},
        public_tests=json.dumps(public),
        suite=FRONTIER2_VERSION,
        entrypoint=entrypoint,
        public_cases=public,
        private_cases=private,
    )


def public_packet(task):
    packet = {
        "task": task.id,
        "contract": task.goal,
        "module": task.files["solution.py"],
        "examples": task.public_cases,
    }
    # Only the implementation tier adds a mode, so repair prompts and packets stay byte-identical.
    return {**packet, "mode": "implement"} if task.suite in {HARD_VERSION, MID_VERSION, OPUS_VERSION, FRONTIER_VERSION,
                                                           FRONTIER2_VERSION} else packet


def thaw(data):
    return Task(**data)
