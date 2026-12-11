"""Reference solution for the frontier regexcount family (independent of the oracle)."""

MOD = 1_000_000_007
ALPHABET = "abc"


class _Parser:
    def __init__(self, text):
        if not isinstance(text, str):
            raise ValueError("pattern must be a string")
        self.text, self.i = text, 0
        self.edges, self.eps = [], []

    def new(self):
        self.edges.append([])
        self.eps.append([])
        return len(self.eps) - 1

    def look(self):
        return self.text[self.i] if self.i < len(self.text) else ""

    # Each parse method returns (enter, leave) of a freshly built NFA fragment, or a builder for repetition.
    def parse(self):
        build = self.alternation()
        if self.i != len(self.text):
            raise ValueError("unexpected text")
        return build

    def alternation(self):
        branches = [self.sequence()]
        while self.look() == "|":
            self.i += 1
            branches.append(self.sequence())
        if len(branches) == 1:
            return branches[0]

        def build():
            s, e = self.new(), self.new()
            for branch in branches:
                a, b = build_of(branch)
                self.eps[s].append(a)
                self.eps[b].append(e)
            return s, e
        return build

    def sequence(self):
        parts = []
        while self.look() not in ("", "|", ")"):
            parts.append(self.repeated())

        def build():
            s = cur = self.new()
            for part in parts:
                a, b = build_of(part)
                self.eps[cur].append(a)
                cur = b
            return s, cur
        return build

    def repeated(self):
        build = self.atom()
        while self.look() in ("*", "+", "?", "{"):
            ch = self.look()
            self.i += 1
            if ch == "*":
                lo, hi = 0, None
            elif ch == "+":
                lo, hi = 1, None
            elif ch == "?":
                lo, hi = 0, 1
            else:
                t, j = self.text, self.i
                if j < len(t) and t[j] in "0123456789":
                    lo = int(t[j])
                    j += 1
                    if j < len(t) and t[j] == "}":
                        hi = lo
                        j += 1
                    elif j + 2 < len(t) and t[j] == "," and t[j + 1] in "0123456789" and t[j + 2] == "}":
                        hi = int(t[j + 1])
                        j += 3
                    else:
                        raise ValueError("bad braces")
                else:
                    raise ValueError("bad braces")
                if lo > hi:
                    raise ValueError("bad braces")
                self.i = j
            build = _repeat(self, build, lo, hi)
        return build

    def atom(self):
        ch = self.look()
        if ch in ("a", "b", "c", "."):
            self.i += 1
            letters = frozenset(ALPHABET if ch == "." else ch)
            return _letters(self, letters)
        if ch == "[":
            close = self.text.find("]", self.i)
            if close < 0:
                raise ValueError("no ]")
            body = self.text[self.i + 1:close]
            neg = body[:1] == "^"
            body = body[1:] if neg else body
            if body == "" or any(c not in ALPHABET for c in body):
                raise ValueError("bad set")
            self.i = close + 1
            letters = frozenset(ALPHABET) - frozenset(body) if neg else frozenset(body)
            return _letters(self, letters)
        if ch == "(":
            self.i += 1
            inner = self.alternation()
            if self.look() != ")":
                raise ValueError("no )")
            self.i += 1
            return inner
        raise ValueError("bad atom")


def build_of(builder):
    return builder()


def _letters(p, letters):
    def build():
        s, e = p.new(), p.new()
        p.edges[s].append((letters, e))
        return s, e
    return build


def _repeat(p, inner, lo, hi):
    def build():
        s = cur = p.new()
        for _ in range(lo):
            a, b = inner()
            p.eps[cur].append(a)
            cur = b
        e = p.new()
        if hi is None:
            a, b = inner()
            p.eps[cur].append(a)
            p.eps[b].append(cur)
            p.eps[cur].append(e)
        else:
            for _ in range(hi - lo):
                p.eps[cur].append(e)
                a, b = inner()
                p.eps[cur].append(a)
                cur = b
            p.eps[cur].append(e)
        return s, e
    return build


def _dfa(pattern):
    p = _Parser(pattern)
    start, accept = p.parse()()

    def close(states):
        out, todo = set(states), list(states)
        while todo:
            for t in p.eps[todo.pop()]:
                if t not in out:
                    out.add(t)
                    todo.append(t)
        return frozenset(out)

    first = close({start})
    ids, subsets, table = {first: 0}, [first], []
    k = 0
    while k < len(subsets):
        row = []
        for letter in ALPHABET:
            nxt = close({t for s in subsets[k] for letters, t in p.edges[s] if letter in letters})
            if nxt not in ids:
                ids[nxt] = len(subsets)
                subsets.append(nxt)
            row.append(ids[nxt])
        table.append(row)
        k += 1
    final = [accept in s for s in subsets]
    # Moore minimisation keeps the matrix small.
    block = [int(f) for f in final]
    while True:
        signature = {}
        new_block = []
        for s in range(len(table)):
            key = (block[s], tuple(block[t] for t in table[s]))
            new_block.append(signature.setdefault(key, len(signature)))
        stable = len(signature) == len(set(block))
        block = new_block  # always keep the compact 0..size-1 numbering
        if stable:
            break
    size = len(set(block))
    mini = [[0] * 3 for _ in range(size)]
    accepting = [False] * size
    for s in range(len(table)):
        for c in range(3):
            mini[block[s]][c] = block[table[s][c]]
        accepting[block[s]] = final[s]
    return mini, accepting, block[0]


def count_matches(pattern, n):
    table, accepting, start = _dfa(pattern)
    size = len(table)
    matrix = [[0] * size for _ in range(size)]
    for s in range(size):
        for t in table[s]:
            matrix[s][t] += 1

    def multiply(x, y):
        res = []
        cols = list(zip(*y, strict=True))
        for row in x:
            res.append([sum(a * b for a, b in zip(row, col, strict=True)) % MOD for col in cols])
        return res

    vector = [[1 if s == start else 0 for s in range(size)]]
    while n:
        if n & 1:
            vector = multiply(vector, matrix)
        n >>= 1
        if n:
            matrix = multiply(matrix, matrix)
    return sum(v for v, ok in zip(vector[0], accepting, strict=True) if ok) % MOD
