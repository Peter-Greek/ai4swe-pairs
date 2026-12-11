"""Reference solution for the frontier kcover family: min-cost flow with Dijkstra and potentials."""

import heapq


def best_schedule(intervals, k):
    if k <= 0 or not intervals:
        return 0
    xs = sorted({p for s, e, _ in intervals for p in (s, e)})
    pos = {x: i for i, x in enumerate(xs)}
    n = len(xs)
    to, cap, cost, head, nxt = [], [], [], [-1] * n, []

    def edge(u, v, c, w):
        for a, b, cc, ww in ((u, v, c, w), (v, u, 0, -w)):
            to.append(b)
            cap.append(cc)
            cost.append(ww)
            nxt.append(head[a])
            head[a] = len(to) - 1

    for i in range(n - 1):
        edge(i, i + 1, k, 0)
    for s, e, w in intervals:
        edge(pos[s], pos[e], 1, -w)
    # Initial potentials: shortest distances in the DAG (all edges point to larger positions).
    inf = float("inf")
    pot = [inf] * n
    pot[0] = 0
    for u in range(n):
        if pot[u] == inf:
            continue
        j = head[u]
        while j != -1:
            if cap[j] > 0 and pot[u] + cost[j] < pot[to[j]]:
                pot[to[j]] = pot[u] + cost[j]
            j = nxt[j]
    total = 0
    for _ in range(k):
        dist = [inf] * n
        prev = [-1] * n
        dist[0] = 0
        heap = [(0, 0)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue
            j = head[u]
            while j != -1:
                v = to[j]
                if cap[j] > 0:
                    nd = d + cost[j] + pot[u] - pot[v]
                    if nd < dist[v]:
                        dist[v] = nd
                        prev[v] = j
                        heapq.heappush(heap, (nd, v))
                j = nxt[j]
        if dist[n - 1] == inf:
            break
        for v in range(n):
            if dist[v] < inf:
                pot[v] += dist[v]
        path_cost = pot[n - 1] - pot[0]
        if path_cost >= 0:
            break
        v = n - 1
        while v != 0:
            j = prev[v]
            cap[j] -= 1
            cap[j ^ 1] += 1
            v = to[j ^ 1]
        total -= path_cost
    return total
