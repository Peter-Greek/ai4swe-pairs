import heapq


def minimum_trip_cost(graph, prices, capacity, start, end, initial_fuel, coupon):
    first = (start, initial_fuel, coupon)
    distance = {first: 0}
    queue = [(0, *first)]
    while queue:
        cost, node, fuel, credit = heapq.heappop(queue)
        if distance.get((node, fuel, credit)) != cost:
            continue
        if node == end:
            return cost
        choices = [((v, fuel - use, credit), 0) for v, use in graph[node] if use <= fuel]
        if prices[node] is not None:
            if fuel < capacity:
                choices.append(((node, fuel + 1, credit), prices[node]))
            if credit:
                choices.append(((node, capacity, False), 0))
        for state, extra in choices:
            new = cost + extra
            if new < distance.get(state, float('inf')):
                distance[state] = new
                heapq.heappush(queue, (new, *state))
    return None
