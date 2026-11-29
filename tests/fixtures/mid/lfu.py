import heapq


def simulate(capacity, ops):
    # Lazy-deletion heap keyed by (count, last_use); stale entries are skipped on eviction.
    values, counts, last_use = {}, {}, {}
    heap = []
    results = []
    for clock, op in enumerate(ops):
        kind = op[0]
        if kind == "get":
            key = op[1]
            if key not in values:
                results.append(None)
                continue
            counts[key] += 1
            last_use[key] = clock
            heapq.heappush(heap, (counts[key], clock, key))
            results.append(values[key])
        elif kind == "put":
            key, value = op[1], op[2]
            if key in values:
                values[key] = value
                counts[key] += 1
                last_use[key] = clock
                heapq.heappush(heap, (counts[key], clock, key))
                results.append(None)
                continue
            if capacity == 0:
                results.append(None)
                continue
            evicted = None
            if len(values) >= capacity:
                while True:
                    count, used, candidate = heapq.heappop(heap)
                    if candidate in values and counts[candidate] == count and last_use[candidate] == used:
                        break
                evicted = candidate
                del values[evicted], counts[evicted], last_use[evicted]
            values[key], counts[key], last_use[key] = value, 1, clock
            heapq.heappush(heap, (1, clock, key))
            results.append(evicted)
        elif kind == "del":
            key = op[1]
            if key in values:
                del values[key], counts[key], last_use[key]
                results.append(True)
            else:
                results.append(False)
        else:
            for key in counts:
                counts[key] = max(1, counts[key] // 2)
            heap = [(counts[k], last_use[k], k) for k in values]
            heapq.heapify(heap)
            results.append(None)
    return results
