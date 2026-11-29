"""Mid-difficulty specification tasks: oracles and seeded cases.

Each oracle is written independently of the trusted reference fixtures in
tests/fixtures/mid; offline tests require the two to agree on every case.
Input sizes are small and stated, so failures reflect the contract rather than
an unstated compute budget.
"""

from __future__ import annotations

import random

LIMIT = 10**18


def case(identifier, args, oracle):
    try:
        return {"id": identifier, "args": args, "expected": oracle(*args)}
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        return {"id": identifier, "args": args, "expected": None, "exception": type(exc).__name__}


# ---------------------------------------------------------------- calc

CALC_SPEC = """
Implement evaluate(expression) in the supplied module. Evaluate an integer arithmetic expression string
and return an int. Tokens are ASCII decimal literals (digits 0-9 only, leading zeros allowed), the
binary operators + - * / % ^, prefix unary - and +, parentheses, and the space character. Any other
character is a syntax error.

Precedence from tightest to loosest: parentheses; prefix unary - and + (which may repeat, so "--3" is 3);
^ (exponentiation, right-associative); * / % (left-associative); + - (left-associative). Unary binds
tighter than ^, so "-2^2" is 4 and "2^-1" has exponent -1. Implicit multiplication such as "2(3)" or
"(1)(2)" and adjacent literals such as "1 2" are syntax errors, as are empty input, unbalanced
parentheses, empty parentheses and missing operands.

/ is integer division truncating toward zero ("-7/2" is -3). % is the remainder with the sign of the
dividend, so a == (a/b)*b + a%b ("-7%2" is -1, "7%-2" is 1). 0^0 is 1.

Errors: validate the syntax of the whole string before evaluating anything; a syntax error raises
ValueError. Then evaluate operands left before right and raise the first error encountered: division or
remainder by zero raises ZeroDivisionError; a negative exponent raises ValueError; any literal or
intermediate or final result whose absolute value exceeds 10**18 raises OverflowError.
Inputs are strings of at most 200 characters with parenthesis depth at most 30. Do not use eval, exec,
compile or ast. Use only the Python standard library. Hidden checks include precedence, associativity,
unary chains, division/remainder signs, every error class and error ordering.
"""


def _tokens(text):
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch == " ":
            i += 1
        elif "0" <= ch <= "9":
            j = i
            while j < len(text) and "0" <= text[j] <= "9":
                j += 1
            out.append(("n", int(text[i:j])))
            i = j
        elif ch in "+-*/%^()":
            out.append(("o", ch))
            i += 1
        else:
            raise ValueError("bad character")
    return out


def _parse(tokens):
    """Precedence climbing to a tuple AST; a separate design from the fixture's recursive descent."""
    position = 0

    def peek():
        return tokens[position] if position < len(tokens) else None

    def take():
        nonlocal position
        position += 1
        return tokens[position - 1]

    def primary():
        token = peek()
        if token is None:
            raise ValueError("missing operand")
        if token == ("o", "-") or token == ("o", "+"):
            take()
            return ("u" + token[1], primary())
        if token[0] == "n":
            take()
            return ("num", token[1])
        if token == ("o", "("):
            take()
            inner = climb(1)
            if peek() != ("o", ")"):
                raise ValueError("unbalanced")
            take()
            return inner
        raise ValueError("unexpected token")

    levels = {"+": 1, "-": 1, "*": 2, "/": 2, "%": 2, "^": 3}

    def climb(minimum):
        left = primary()
        while True:
            token = peek()
            if token is None or token[0] != "o" or token[1] not in levels or levels[token[1]] < minimum:
                return left
            op = take()[1]
            level = levels[op]
            right = climb(level if op == "^" else level + 1)
            left = (op, left, right)

    tree = climb(1)
    if position != len(tokens):
        raise ValueError("trailing tokens")
    return tree


def _check(value):
    if abs(value) > LIMIT:
        raise OverflowError("magnitude")
    return value


def _eval(node):
    kind = node[0]
    if kind == "num":
        return _check(node[1])
    if kind in {"u-", "u+"}:
        value = _eval(node[1])
        return -value if kind == "u-" else value
    a, b = _eval(node[1]), _eval(node[2])
    if kind == "+":
        return _check(a + b)
    if kind == "-":
        return _check(a - b)
    if kind == "*":
        return _check(a * b)
    if kind in {"/", "%"}:
        if b == 0:
            raise ZeroDivisionError("zero")
        q = abs(a) // abs(b)
        q = -q if (a < 0) != (b < 0) else q
        return _check(q) if kind == "/" else _check(a - q * b)
    if b < 0:
        raise ValueError("negative exponent")
    if abs(a) >= 2 and b >= 64:
        raise OverflowError("magnitude")
    return _check(a**b)


def calc_oracle(expression):
    return _eval(_parse(_tokens(expression)))


def _render(node, rng):
    """Return (text, level) with the minimum parentheses the contract requires, plus random redundancy."""
    kind = node[0]
    if kind == "num":
        text, level = str(node[1]), 5
    elif kind in {"u-", "u+"}:
        inner, inner_level = _render(node[1], rng)
        text, level = kind[1] + (inner if inner_level >= 4 else "(" + inner + ")"), 4
    else:
        level = {"+": 1, "-": 1, "*": 2, "/": 2, "%": 2, "^": 3}[kind]
        left, left_level = _render(node[1], rng)
        right, right_level = _render(node[2], rng)
        need_left = left_level < (4 if kind == "^" else level)
        need_right = right_level < (3 if kind == "^" else level + 1)
        left = "(" + left + ")" if need_left else left
        right = "(" + right + ")" if need_right else right
        gap = " " if rng.random() < 0.5 else ""
        text = left + gap + kind + gap + right
    if rng.random() < 0.12:
        text, level = "(" + text + ")", 5
    return text, level


def _tree(rng, depth):
    if depth == 0 or rng.random() < 0.25:
        return ("num", rng.choice([0, 1, 2, 3, 7, 10, rng.randrange(1000), rng.randrange(10**6)]))
    if rng.random() < 0.18:
        return (rng.choice(["u-", "u-", "u+"]), _tree(rng, depth - 1))
    op = rng.choice(["+", "-", "*", "/", "%", "^", "+", "-", "*"])
    if op == "^":
        return (op, _tree(rng, depth - 1), ("num", rng.randrange(0, 4)) if rng.random() < 0.8 else _tree(rng, 1))
    return (op, _tree(rng, depth - 1), _tree(rng, depth - 1))


def calc_cases(seed):
    rng = random.Random(seed)
    public = (
        case("precedence", ["1 + 2 * 3 ^ 2"], calc_oracle),
        case("unary-power", ["-2^2 - (7 / -2)"], calc_oracle),
        case("zero-division", ["4 % (2 - 2)"], calc_oracle),
    )
    edge = [
        "2^3^2", "(2^3)^2", "--3", "-+-3", "2^-1", "-7/2", "7/-2", "-7%2", "7%-2", "-8%-3", "0^0",
        "1000000000000000000", "1000000000000000001", "999999999999999999 + 2", "2^62", "2^59*2",
        "(-2)^63", "-2^63", "10^18 / 0", "1/0 + (", "2(3)", "(1)(2)", "1 2", "", "   ", "()", "(1",
        "1)", "1 +", "* 2", "3 ^ ^ 2", "4 / 0 * 10^30", "10^30 * (4/0)", "2 ^ 1 ^ 0 ^ 7", "1_000",
        "1 + 2\t", "007 * 3", "-(2^2)", "-(-(-(5)))", "6 / 4 * 4", "6 * 4 / 4", "-5 % 3 + -5 / 3",
    ]
    edge_cases = tuple(case(f"edge-{i}", [text], calc_oracle) for i, text in enumerate(edge))
    seeded = []
    while len(seeded) < 40:
        text = _render(_tree(rng, rng.randrange(2, 6)), rng)[0]
        if len(text) > 200:
            continue
        if rng.random() < 0.15:
            spot = rng.randrange(len(text) + 1)
            text = text[:spot] + rng.choice([" (", ")", " 2 3 ", "+*", "x"]) + text[spot:]
        seeded.append(case(f"seeded-{len(seeded)}", [text], calc_oracle))
    return public, {"rules-and-errors": edge_cases, "seeded-expressions": tuple(seeded)}


# ---------------------------------------------------------------- holds

HOLDS_SPEC = """
Implement process(stock, events) in the supplied module. Simulate timed inventory holds. stock maps SKU
strings to nonnegative integer available quantities. Each event is a dict with integer "t" and string
"op", one of:
  hold:    also "id" (string), "sku" (string), "qty" (int), "ttl" (int)
  confirm: also "id"
  release: also "id"
  restock: also "sku", "qty"
Process events in ascending t; events with equal t keep their input order.

Before processing each event at time t, every active hold whose expiry time is <= t expires: its
quantity returns to available stock. A hold created at time t with ttl k expires at t + k. Nothing
expires after the last event.

hold: the first hold event carrying a given id reserves that id, even if it is rejected; any later hold
with the same id has status "duplicate" and no effect. Otherwise the hold is "held" only if the SKU
exists, qty >= 1, ttl >= 1 and available stock >= qty; it moves qty from available to held. Otherwise
"rejected".
confirm: if id names an active hold (held, not expired, released or confirmed), the held quantity is
consumed permanently, status "confirmed". Otherwise "rejected".
release: if id names an active hold, its quantity returns to available, status "released". Otherwise
"rejected". confirm and release never reserve ids.
restock: if qty >= 1, add qty to available (creating the SKU with zero held if new), status "restocked".
Otherwise "rejected".

Return {"available": {sku: qty}, "held": {sku: currently held qty}, "results": [...]}, where both maps
contain every SKU from stock plus every SKU created by restock, and results[i] is the status of
events[i] (input order, not processing order). Do not mutate the inputs. At most 300 events, 20 SKUs.
Use only the Python standard library. Hidden checks cover expiry at exactly t, id reservation, tie order,
result alignment, new SKUs and seeded random traces.
"""


def holds_oracle(stock, events):
    available = {k: v for k, v in stock.items()}
    held = {k: 0 for k in stock}
    records = []  # [id, sku, qty, expiry, state]
    reserved = set()
    results = [""] * len(events)
    for index in sorted(range(len(events)), key=lambda i: (events[i]["t"], i)):
        event = events[index]
        t = event["t"]
        for record in records:
            if record[4] == "active" and record[3] <= t:
                record[4] = "expired"
                available[record[1]] += record[2]
                held[record[1]] -= record[2]
        op = event["op"]
        active = next((r for r in records if r[0] == event.get("id") and r[4] == "active"), None)
        if op == "hold":
            if event["id"] in reserved:
                status = "duplicate"
            else:
                reserved.add(event["id"])
                sku, qty, ttl = event["sku"], event["qty"], event["ttl"]
                if sku in available and qty >= 1 and ttl >= 1 and available[sku] >= qty:
                    available[sku] -= qty
                    held[sku] += qty
                    records.append([event["id"], sku, qty, t + ttl, "active"])
                    status = "held"
                else:
                    status = "rejected"
        elif op in {"confirm", "release"}:
            if active is None:
                status = "rejected"
            else:
                held[active[1]] -= active[2]
                if op == "release":
                    available[active[1]] += active[2]
                active[4] = "closed"
                status = "confirmed" if op == "confirm" else "released"
        else:
            if event["qty"] >= 1:
                available[event["sku"]] = available.get(event["sku"], 0) + event["qty"]
                held.setdefault(event["sku"], 0)
                status = "restocked"
            else:
                status = "rejected"
        results[index] = status
    return {"available": available, "held": held, "results": results}


def _hold_trace(rng, count, skus):
    events, ids = [], []
    for _ in range(count):
        t = rng.randrange(0, 40)
        roll = rng.random()
        if roll < 0.45 or not ids:
            identifier = rng.choice(ids) if ids and rng.random() < 0.12 else f"h{len(ids)}"
            ids.append(identifier)
            events.append({"t": t, "op": "hold", "id": identifier, "sku": rng.choice(skus + ["zz"]),
                           "qty": rng.randrange(-1, 6), "ttl": rng.randrange(0, 9)})
        elif roll < 0.65:
            events.append({"t": t, "op": "confirm", "id": rng.choice(ids + ["nope"])})
        elif roll < 0.85:
            events.append({"t": t, "op": "release", "id": rng.choice(ids + ["nope"])})
        else:
            events.append({"t": t, "op": "restock", "sku": rng.choice(skus + ["new1", "new2"]),
                           "qty": rng.randrange(-1, 5)})
    return events


def holds_cases(seed):
    rng = random.Random(seed)

    def h(t, i, sku, qty, ttl):
        return {"t": t, "op": "hold", "id": i, "sku": sku, "qty": qty, "ttl": ttl}

    def c(t, op, i):
        return {"t": t, "op": op, "id": i}

    def r(t, sku, qty):
        return {"t": t, "op": "restock", "sku": sku, "qty": qty}

    public = (
        case("basic", [{"a": 5}, [h(0, "x", "a", 3, 5), c(2, "confirm", "x"), h(3, "y", "a", 3, 1)]], holds_oracle),
        case("expiry", [{"a": 2}, [h(0, "x", "a", 2, 4), h(3, "y", "a", 1, 1), c(4, "confirm", "x")]], holds_oracle),
        case("unsorted", [{"a": 1}, [h(5, "late", "a", 1, 2), h(1, "early", "a", 1, 2)]], holds_oracle),
    )
    edge_traces = [
        ({"a": 1}, [h(0, "x", "a", 1, 3), h(3, "y", "a", 1, 3)]),
        ({"a": 1}, [h(0, "x", "a", 1, 3), c(3, "confirm", "x")]),
        ({"a": 1}, [h(0, "x", "a", 1, 3), c(3, "release", "x"), h(3, "y", "a", 1, 1)]),
        ({"a": 0}, [h(0, "x", "a", 1, 3), r(1, "a", 1), h(2, "x", "a", 1, 3)]),
        ({"a": 4}, [h(0, "x", "a", 2, 9), c(1, "release", "x"), h(2, "x", "a", 2, 9), c(3, "release", "x")]),
        ({"a": 4}, [h(0, "x", "a", 0, 3), h(0, "y", "a", 2, 0), h(0, "z", "b", 1, 1), r(0, "a", 0), r(0, "b", -2)]),
        ({}, [r(2, "n", 3), h(1, "x", "n", 1, 5), h(3, "y", "n", 2, 1), c(4, "confirm", "y")]),
        ({"a": 3}, [h(4, "x", "a", 3, 1), c(4, "confirm", "x"), h(4, "y", "a", 1, 1)]),
        ({"a": 3, "b": 1}, [c(0, "confirm", "ghost"), h(1, "q", "b", 1, 2), c(1, "confirm", "q"), c(2, "confirm", "q")]),
        ({"a": 5}, [h(9, "m", "a", 5, 1), h(0, "k", "a", 5, 10), h(10, "m2", "a", 5, 1)]),
    ]
    edge = tuple(case(f"edge-{i}", [s, e], holds_oracle) for i, (s, e) in enumerate(edge_traces))
    seeded = []
    for i in range(30):
        skus = [f"s{k}" for k in range(rng.randrange(1, 5))]
        stock = {s: rng.randrange(0, 8) for s in skus}
        seeded.append(case(f"seeded-{i}", [stock, _hold_trace(rng, rng.randrange(5, 60), skus)], holds_oracle))
    return public, {"rules": edge, "seeded-traces": tuple(seeded)}


# ---------------------------------------------------------------- justify

JUSTIFY_SPEC = """
Implement justify(words, width) in the supplied module. Return the list of output lines, each exactly
width characters long. words is a list of strings without spaces; the empty string "" is a paragraph
break. width is an integer >= 2.

First, every word longer than width is split into pieces: while the remaining text is longer than
width, emit its first width-1 characters followed by "-"; the remaining text (1..width characters) is
the final piece. Pieces are then treated as ordinary words.

Within each paragraph, fill lines greedily: put as many words on a line as fit when separated by single
spaces. Every line except the last line of a paragraph is fully justified: distribute the extra spaces
between words as evenly as possible, giving the leftmost gaps one more space when they cannot be equal.
A line with a single word, and the last line of each paragraph, is left-justified with single spaces and
padded with trailing spaces to width.

A paragraph break ends the current paragraph. Empty paragraphs (leading, trailing or consecutive breaks)
produce no lines; words == [] returns []. Do not mutate the inputs. At most 400 words, width at most 80.
Use only the Python standard library. Hidden checks cover uneven gaps, single-word lines, hyphen splits,
exact-width words, paragraph breaks and seeded random texts.
"""


def justify_oracle(words, width):
    paragraphs, current = [], []
    for word in words:
        if word == "":
            paragraphs.append(current)
            current = []
            continue
        while len(word) > width:
            current.append(word[: width - 1] + "-")
            word = word[width - 1 :]
        current.append(word)
    paragraphs.append(current)
    lines = []
    for paragraph in paragraphs:
        groups, group = [], []
        for word in paragraph:
            if group and len(" ".join(group + [word])) > width:
                groups.append(group)
                group = []
            group.append(word)
        if group:
            groups.append(group)
        for number, group in enumerate(groups):
            if number == len(groups) - 1 or len(group) == 1:
                lines.append(" ".join(group).ljust(width))
                continue
            gaps = [" "] * (len(group) - 1)
            spare = width - len(" ".join(group))
            g = 0
            while spare:
                gaps[g] += " "
                spare -= 1
                g = (g + 1) % len(gaps)
            lines.append("".join(w + s for w, s in zip(group, gaps + [""], strict=True)))
    return lines


def justify_cases(seed):
    rng = random.Random(seed)
    public = (
        case("basic", [["This", "is", "an", "example", "of", "text"], 16], justify_oracle),
        case("hyphen", [["a", "abcdefghij", "b"], 5], justify_oracle),
        case("paragraphs", [["one", "two", "", "three"], 9], justify_oracle),
    )
    edge_inputs = [
        ([], 5), ([""], 5), (["", "", "a", "", "", "b", ""], 4), (["abcde"], 5), (["abcdef"], 5),
        (["abcdefghi"], 5), (["ab", "cd", "ef", "gh"], 7), (["a", "b", "c", "d", "e"], 10),
        (["word"], 2), (["xy", "z"], 2), (["aaa", "bb", "c", "dddd", "e"], 8),
        (["justify", "the", "left", "gaps", "first", "please"], 20), (["a"] * 9, 6),
    ]
    edge = tuple(case(f"edge-{i}", [w, n], justify_oracle) for i, (w, n) in enumerate(edge_inputs))
    seeded = []
    for i in range(30):
        width = rng.randrange(2, 31)
        words = []
        for _ in range(rng.randrange(0, 60)):
            if rng.random() < 0.08:
                words.append("")
            else:
                size = rng.choice([1, 2, 3, 4, 5, 6, 8, width, width + 1, 2 * width + 3])
                words.append("".join(rng.choice("abcdefghijklmnopqrstuvwxyz.,") for _ in range(max(1, size))))
        seeded.append(case(f"seeded-{i}", [words, width], justify_oracle))
    return public, {"layout-rules": edge, "seeded-texts": tuple(seeded)}


# ---------------------------------------------------------------- lfu

LFU_SPEC = """
Implement simulate(capacity, ops) in the supplied module. Simulate a least-frequently-used cache and
return one result per operation. capacity is an integer >= 0. Each op is a list:
  ["get", key]        -> the stored value, or None on a miss
  ["put", key, value] -> the evicted key, or None if nothing was evicted
  ["del", key]        -> True if the key was present and removed, else False
  ["decay"]           -> None
Keys are strings and values are integers.

Every key has a use count and a last-use time; there is one logical clock that advances on every
operation. A get hit and a put of an existing key each count as one use: increment the count, record
the last-use time and (for put) replace the value. A get miss changes nothing. A put of a new key with
capacity 0 stores nothing and returns None. Otherwise, if the cache is full, first evict the key with the
smallest use count, breaking ties by the earliest last-use time; then insert the new key with count 1
and the current last-use time. del removes the key and forgets its count. decay halves every stored
count with integer division but never below 1; it does not change last-use times.

Do not mutate the inputs. At most 400 operations, capacity at most 50. Use only the Python standard
library. Hidden checks cover tie-breaking, updates of existing keys, capacity 0 and 1, deletion, decay and
seeded random traces.
"""


def lfu_oracle(capacity, ops):
    entries = {}  # key -> [value, count, last]
    results = []
    for clock, op in enumerate(ops):
        kind = op[0]
        if kind == "get":
            entry = entries.get(op[1])
            if entry is None:
                results.append(None)
            else:
                entry[1] += 1
                entry[2] = clock
                results.append(entry[0])
        elif kind == "put":
            key, value = op[1], op[2]
            if key in entries:
                entries[key] = [value, entries[key][1] + 1, clock]
                results.append(None)
            elif capacity == 0:
                results.append(None)
            else:
                evicted = None
                if len(entries) >= capacity:
                    evicted = sorted(entries, key=lambda k: (entries[k][1], entries[k][2]))[0]
                    del entries[evicted]
                entries[key] = [value, 1, clock]
                results.append(evicted)
        elif kind == "del":
            results.append(entries.pop(op[1], None) is not None)
        else:
            for entry in entries.values():
                entry[1] = max(1, entry[1] // 2)
            results.append(None)
    return results


def lfu_cases(seed):
    rng = random.Random(seed)
    public = (
        case("basic", [2, [["put", "a", 1], ["put", "b", 2], ["get", "a"], ["put", "c", 3], ["get", "b"]]], lfu_oracle),
        case("tie", [2, [["put", "a", 1], ["put", "b", 2], ["put", "c", 3]]], lfu_oracle),
        case("decay", [2, [["put", "a", 1], ["get", "a"], ["get", "a"], ["put", "b", 2], ["decay"], ["put", "c", 3]]], lfu_oracle),
    )
    edge_inputs = [
        (0, [["put", "a", 1], ["get", "a"], ["del", "a"]]),
        (1, [["put", "a", 1], ["get", "a"], ["put", "b", 2], ["get", "a"], ["get", "b"]]),
        (2, [["put", "a", 1], ["put", "a", 5], ["put", "b", 2], ["put", "c", 3], ["get", "a"]]),
        (2, [["put", "a", 1], ["put", "b", 2], ["get", "a"], ["get", "b"], ["put", "c", 3]]),
        (2, [["put", "a", 1], ["get", "a"], ["del", "a"], ["put", "a", 7], ["put", "b", 2], ["put", "c", 3], ["get", "a"]]),
        (3, [["get", "x"], ["del", "x"], ["decay"], ["put", "x", 0], ["get", "x"]]),
        (2, [["put", "a", 1], ["get", "a"], ["get", "a"], ["get", "a"], ["put", "b", 2], ["get", "b"], ["decay"],
             ["put", "c", 3], ["get", "a"]]),
        (2, [["put", "a", 1], ["put", "b", 2], ["get", "zz"], ["put", "c", 3], ["get", "a"], ["get", "b"]]),
    ]
    edge = tuple(case(f"edge-{i}", [c, o], lfu_oracle) for i, (c, o) in enumerate(edge_inputs))
    seeded = []
    for i in range(30):
        capacity = rng.choice([0, 1, 2, 3, 4, 6, 10])
        keys = [f"k{j}" for j in range(rng.randrange(2, 14))]
        ops = []
        for _ in range(rng.randrange(5, 120)):
            roll = rng.random()
            if roll < 0.45:
                ops.append(["put", rng.choice(keys), rng.randrange(100)])
            elif roll < 0.85:
                ops.append(["get", rng.choice(keys)])
            elif roll < 0.95:
                ops.append(["del", rng.choice(keys)])
            else:
                ops.append(["decay"])
        seeded.append(case(f"seeded-{i}", [capacity, ops], lfu_oracle))
    return public, {"policy-rules": edge, "seeded-traces": tuple(seeded)}


FAMILIES = {
    "calc": ("evaluate", "expression", CALC_SPEC, calc_cases),
    "holds": ("process", "stock, events", HOLDS_SPEC, holds_cases),
    "justify": ("justify", "words, width", JUSTIFY_SPEC, justify_cases),
    "lfu": ("simulate", "capacity, ops", LFU_SPEC, lfu_cases),
}
