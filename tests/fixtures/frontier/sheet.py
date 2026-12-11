"""Reference solution for the frontier sheet family: Kosaraju for cycles, iterative evaluation order."""

PARSE, CYCLE, DIV = "#PARSE!", "#CYCLE!", "#DIV/0!"
FUNCS = ("SUM", "MIN", "MAX")


def _valid_cell(word):
    return (len(word) >= 2 and "A" <= word[0] <= "Z" and word[1] in "123456789" and len(word) <= 4
            and all(ch in "0123456789" for ch in word[1:]))


def _rc(name):
    return int(name[1:]), ord(name[0]) - ord("A")


def _tokens(src):
    out, i = [], 0
    while i < len(src):
        ch = src[i]
        if ch == " ":
            i += 1
        elif ch in "0123456789":
            j = i
            while j < len(src) and src[j] in "0123456789":
                j += 1
            out.append(("num", int(src[i:j])))
            i = j
        elif ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            j = i
            while j < len(src) and (("A" <= src[j] <= "Z") or ("a" <= src[j] <= "z") or src[j] in "0123456789"):
                j += 1
            word = src[i:j]
            if _valid_cell(word):
                out.append(("cell", word))
            elif word in FUNCS and j < len(src) and src[j] == "(":
                out.append(("func", word))
            else:
                raise ValueError(word)
            i = j
        elif ch in "+-*/(),:":
            out.append((ch, ch))
            i += 1
        else:
            raise ValueError(ch)
    out.append(("end", None))
    return out


def _compile(formula):
    """Return (tree, refs) where refs lists single cells and (corner, corner) ranges."""
    if formula[:1] != "=":
        body = formula[1:] if formula[:1] == "-" else formula
        if body and all(ch in "0123456789" for ch in body):
            return ("lit", int(formula)), []
        raise ValueError("literal")
    toks = _tokens(formula[1:])
    refs = []
    at = [0]

    def kind(k=0):
        return toks[min(at[0] + k, len(toks) - 1)][0]

    def take():
        tok = toks[at[0]]
        at[0] += 1
        return tok

    def additive():
        node = multiplicative()
        while kind() in ("+", "-"):
            op = take()[0]
            node = ("op", op, node, multiplicative())
        return node

    def multiplicative():
        node = negation()
        while kind() in ("*", "/"):
            op = take()[0]
            node = ("op", op, node, negation())
        return node

    def negation():
        if kind() == "-":
            take()
            return ("neg", negation())
        return primary()

    def primary():
        k = kind()
        if k == "num":
            return ("lit", take()[1])
        if k == "cell":
            name = take()[1]
            refs.append(name)
            return ("cell", name)
        if k == "(":
            take()
            node = additive()
            if take()[0] != ")":
                raise ValueError(")")
            return node
        if k == "func":
            name = take()[1]
            take()  # "("
            args = []
            while True:
                if kind() == "cell" and kind(1) == ":":
                    a = take()[1]
                    take()
                    if kind() != "cell":
                        raise ValueError("range")
                    b = take()[1]
                    if kind() not in (",", ")"):
                        raise ValueError("range")
                    refs.append((a, b))
                    args.append(("range", a, b))
                else:
                    args.append(additive())
                if kind() == ",":
                    take()
                    continue
                if take()[0] != ")":
                    raise ValueError("call")
                break
            return ("call", name, args)
        raise ValueError("operand")

    tree = additive()
    if kind() != "end":
        raise ValueError("trailing")
    return tree, refs


def evaluate(cells):
    order = list(cells)
    at = {_rc(name): name for name in order}

    def expand(a, b):
        (r1, c1), (r2, c2) = _rc(a), _rc(b)
        found = []
        for r in range(min(r1, r2), max(r1, r2) + 1):
            for c in range(min(c1, c2), max(c1, c2) + 1):
                name = at.get((r, c))
                if name is not None:
                    found.append(name)
        return found

    trees, graph = {}, {}
    for name in order:
        try:
            tree, refs = _compile(cells[name])
        except ValueError:
            trees[name] = None
            graph[name] = set()
            continue
        trees[name] = tree
        deps = set()
        for ref in refs:
            if isinstance(ref, tuple):
                deps.update(expand(*ref))
            elif ref in cells:
                deps.add(ref)
        graph[name] = deps
    # Kosaraju: finishing order on the graph, then components on the reversed graph.
    seen, finish = set(), []
    for root in order:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(sorted(graph[root])))]
        while stack:
            node, it = stack[-1]
            for child in it:
                if child not in seen:
                    seen.add(child)
                    stack.append((child, iter(sorted(graph[child]))))
                    break
            else:
                stack.pop()
                finish.append(node)
    reverse = {name: [] for name in order}
    for name in order:
        for d in graph[name]:
            reverse[d].append(name)
    comp, cyclic = {}, set()
    for root in reversed(finish):
        if root in comp:
            continue
        members, todo = [root], [root]
        comp[root] = root
        while todo:
            node = todo.pop()
            for nb in reverse[node]:
                if nb not in comp:
                    comp[nb] = root
                    members.append(nb)
                    todo.append(nb)
        if len(members) > 1 or root in graph[root]:
            cyclic.update(members)
    value = {}
    for name in order:
        if name in cyclic:
            value[name] = CYCLE
        elif trees[name] is None:
            value[name] = PARSE

    def calc(node):
        tag = node[0]
        if tag == "lit":
            return node[1]
        if tag == "cell":
            return value[node[1]] if node[1] in cells else 0
        if tag == "neg":
            x = calc(node[1])
            return x if isinstance(x, str) else -x
        if tag == "op":
            a, b = calc(node[2]), calc(node[3])
            for x in (a, b):
                if isinstance(x, str):
                    return x
            if node[1] == "+":
                return a + b
            if node[1] == "-":
                return a - b
            if node[1] == "*":
                return a * b
            if b == 0:
                return DIV
            q = abs(a) // abs(b)
            return -q if (a < 0) != (b < 0) else q
        vals = []
        for arg in node[2]:
            if arg[0] == "range":
                vals.extend(value[x] for x in expand(arg[1], arg[2]))
            else:
                vals.append(calc(arg))
        errors = [v for v in vals if isinstance(v, str)]
        if errors:
            return errors[0]
        if not vals:
            return 0
        return {"SUM": sum, "MIN": min, "MAX": max}[node[1]](vals)

    # Kahn's algorithm over the acyclic remainder.
    pending = {n: len([d for d in graph[n] if d not in value]) for n in order if n not in value}
    users = {n: [] for n in order}
    for n in pending:
        for d in graph[n]:
            if d not in value:
                users[d].append(n)
    ready = [n for n, c in pending.items() if c == 0]
    while ready:
        n = ready.pop()
        value[n] = calc(trees[n])
        for u in users[n]:
            pending[u] -= 1
            if pending[u] == 0:
                ready.append(u)
    return {n: value[n] for n in order}
