import heapq


def process(stock, events):
    available = dict(stock)
    held = {sku: 0 for sku in stock}
    holds = {}
    reserved = set()
    expiries = []
    results = [None] * len(events)
    order = sorted(range(len(events)), key=lambda i: (events[i]["t"], i))
    for counter, index in enumerate(order):
        event = events[index]
        now = event["t"]
        while expiries and expiries[0][0] <= now:
            _, _, hold_id = heapq.heappop(expiries)
            record = holds[hold_id]
            if record["state"] == "active":
                record["state"] = "expired"
                available[record["sku"]] += record["qty"]
                held[record["sku"]] -= record["qty"]
        op = event["op"]
        if op == "hold":
            hold_id = event["id"]
            if hold_id in reserved:
                results[index] = "duplicate"
                continue
            reserved.add(hold_id)
            sku, qty, ttl = event["sku"], event["qty"], event["ttl"]
            if sku not in available or qty < 1 or ttl < 1 or available[sku] < qty:
                results[index] = "rejected"
                continue
            available[sku] -= qty
            held[sku] += qty
            holds[hold_id] = {"sku": sku, "qty": qty, "state": "active"}
            heapq.heappush(expiries, (now + ttl, counter, hold_id))
            results[index] = "held"
        elif op in ("confirm", "release"):
            record = holds.get(event["id"])
            if record is None or record["state"] != "active":
                results[index] = "rejected"
                continue
            record["state"] = op
            held[record["sku"]] -= record["qty"]
            if op == "release":
                available[record["sku"]] += record["qty"]
            results[index] = "confirmed" if op == "confirm" else "released"
        else:
            if event["qty"] < 1:
                results[index] = "rejected"
                continue
            available[event["sku"]] = available.get(event["sku"], 0) + event["qty"]
            held.setdefault(event["sku"], 0)
            results[index] = "restocked"
    return {"available": available, "held": held, "results": results}
