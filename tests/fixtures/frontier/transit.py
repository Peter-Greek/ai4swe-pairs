"""Reference solution for the frontier transit family: Pareto labels of (arrival time, legs)."""

from collections import deque


def plan(n, routes, source, target, start):
    if source == target:
        return [start, 0]
    outgoing = [[] for _ in range(n)]
    for u, v, first, period, last, duration in routes:
        outgoing[u].append((v, first, period, last, duration))
    labels = [[] for _ in range(n)]  # non-dominated (time, legs), sorted by time
    labels[source] = [(start, 0)]
    queue = deque([(source, start, 0)])

    def insert(v, time, legs):
        current = labels[v]
        for t, n_legs in current:
            if t <= time and n_legs <= legs:
                return False
        labels[v] = [(t, n_legs) for t, n_legs in current if not (time <= t and legs <= n_legs)] + [(time, legs)]
        labels[v].sort()
        return True

    while queue:
        u, time, legs = queue.popleft()
        if (time, legs) not in labels[u]:
            continue
        for v, first, period, last, duration in outgoing[u]:
            if time <= first:
                dep = first
            else:
                steps = (time - first + period - 1) // period
                dep = first + steps * period
            if dep > last:
                continue
            arrival = dep + duration
            if insert(v, arrival, legs + 1):
                queue.append((v, arrival, legs + 1))
    if not labels[target]:
        return None
    best_time = min(t for t, _ in labels[target])
    return [best_time, min(n_legs for t, n_legs in labels[target] if t == best_time)]
