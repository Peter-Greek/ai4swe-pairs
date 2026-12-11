"""Reference solution for the frontier polynorm family. Monomials are sorted (variable, exponent) tuples."""


def _lex(text):
    if not isinstance(text, str) or text.strip() == "":
        raise ValueError("empty")
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c == " ":
            i += 1
            continue
        if c in "0123456789":
            j = i + 1
            while j < len(text) and text[j] in "0123456789":
                j += 1
            out.append(("n", int(text[i:j])))
            i = j
            continue
        if c in "abcdefghijklmnopqrstuvwxyz":
            out.append(("v", c))
        elif c in "+-*^()":
            out.append((c, None))
        else:
            raise ValueError("bad character")
        i += 1
    out.append(("end", None))
    return out


def _times(p, q):
    r = {}
    for m1, c1 in p.items():
        for m2, c2 in q.items():
            merged = dict(m1)
            for v, e in m2:
                merged[v] = merged.get(v, 0) + e
            key = tuple(sorted(merged.items()))
            r[key] = r.get(key, 0) + c1 * c2
    return {k: c for k, c in r.items() if c != 0}


def _plus(p, q, sign):
    r = dict(p)
    for k, c in q.items():
        r[k] = r.get(k, 0) + sign * c
    return {k: c for k, c in r.items() if c != 0}


class _P:
    def __init__(self, text):
        self.t = _lex(text)
        self.i = 0

    def kind(self):
        return self.t[self.i][0]

    def sum_(self):
        acc = self.prod()
        while self.kind() in "+-" and self.kind() != "end":
            sign = 1 if self.kind() == "+" else -1
            self.i += 1
            acc = _plus(acc, self.prod(), sign)
        return acc

    def prod(self):
        acc = self.neg()
        while self.kind() == "*":
            self.i += 1
            acc = _times(acc, self.neg())
        return acc

    def neg(self):
        if self.kind() == "-":
            self.i += 1
            return {k: -c for k, c in self.neg().items()}
        base = self.atom()
        if self.kind() == "^":
            self.i += 1
            if self.kind() != "n" or self.t[self.i][1] > 20:
                raise ValueError("bad exponent")
            e = self.t[self.i][1]
            self.i += 1
            if self.kind() == "^":
                raise ValueError("chained power")
            result = {(): 1}
            while e:
                if e & 1:
                    result = _times(result, base)
                e >>= 1
                if e:
                    base = _times(base, base)
            return result
        return base

    def atom(self):
        k, val = self.t[self.i]
        if k == "n":
            self.i += 1
            return {(): val} if val else {}
        if k == "v":
            self.i += 1
            return {((val, 1),): 1}
        if k == "(":
            self.i += 1
            inside = self.sum_()
            if self.kind() != ")":
                raise ValueError("missing )")
            self.i += 1
            return inside
        raise ValueError("missing operand")


def normalize(expression):
    parser = _P(expression)
    poly = parser.sum_()
    if parser.kind() != "end":
        raise ValueError("unexpected token")
    if not poly:
        return "0"

    def key(mono):
        exps = dict(mono)
        return (-sum(exps.values()), [-exps.get(v, 0) for v in "abcdefghijklmnopqrstuvwxyz"])

    text = ""
    for idx, mono in enumerate(sorted(poly, key=key)):
        c = poly[mono]
        body = "*".join(v if e == 1 else v + "^" + str(e) for v, e in mono)
        if not body:
            body = str(abs(c))
        elif abs(c) != 1:
            body = str(abs(c)) + "*" + body
        if idx == 0:
            text = ("-" if c < 0 else "") + body
        else:
            text += (" - " if c < 0 else " + ") + body
    return text
