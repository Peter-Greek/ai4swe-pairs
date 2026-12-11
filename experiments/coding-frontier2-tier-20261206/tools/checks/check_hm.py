"""Independent check of the hm oracle (claude4 session).

A second, separately written engine: regex tokenizer, Pratt parser, typing by let-expansion (each use of a
let-bound name re-types its definition in the defining environment; let rec f = e as let f = fix (fun f -> e)
with the polymorphic constant fix : ('a -> 'a) -> 'a), Robinson unification over a substitution dict with
occurs check, and a precedence-number printer. It shares no code with ai4swe.frontier2_cases. For closed
definitions (no lambda-bound variable in scope) the re-typed result is cached and renamed, which keeps long
let-chains tractable without using generalization logic.
Compared: HM_EDGE, random type-directed programs, built cases of three instances, and token-level mutations
of valid programs (both engines must reject, or both accept with the same type).
Usage: PYTHONPATH=src python check_hm.py [count] [seed]
"""

from __future__ import annotations

import itertools
import json
import random
import re
import sys
from collections import Counter

from ai4swe import compact_tasks
from ai4swe import frontier2_cases as f

TOKEN = re.compile(r"\s*(?:(?P<int>[0-9]+)(?![A-Za-z_'])|(?P<id>[a-z_][A-Za-z0-9_']*)|(?P<sym>->|::|&&|\|\||[()\[\],;+\-*<=]))")
KEYWORDS = {"let", "rec", "in", "fun", "if", "then", "else", "true", "false"}


class Bad(Exception):
    pass


def lex(text):
    out, pos = [], 0
    text = text.rstrip(" \t\n")
    while pos < len(text):
        if text[pos] not in " \t\n" and not re.match(r"[0-9a-z_()\[\],;+\-*<=&|:]", text[pos]):
            raise Bad("char")
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise Bad("lex")
        kind = m.lastgroup
        val = m.group(kind)
        if kind == "id" and val in KEYWORDS:
            kind = val
        out.append((kind, val))
        pos = m.end()
    if any(t[0] == "int" for t in out):
        # a literal glued to a letter, _ or ' is an error even across the regex's lookahead
        for m in re.finditer(r"[0-9]+(?=[A-Za-z_'])", text):
            start = m.start()
            if start == 0 or not re.match(r"[A-Za-z0-9_']", text[start - 1]):
                raise Bad("literal")
    return out + [("eof", None)]


BIN = {"||": (10, "l"), "&&": (20, "l"), "<": (30, "n"), "=": (30, "n"), "::": (40, "r"), "+": (50, "l"),
       "-": (50, "l"), "*": (60, "l")}


class Pratt:
    def __init__(self, toks):
        self.t, self.k = toks, 0

    def look(self):
        return self.t[self.k]

    def eat(self, kind, val=None):
        tok = self.t[self.k]
        if tok[0] != kind or (val is not None and tok[1] != val):
            raise Bad("expected " + kind)
        self.k += 1
        return tok[1]

    def top(self):
        e = self.full()
        self.eat("eof")
        return e

    def names(self):
        out = []
        while self.look()[0] == "id":
            out.append(self.eat("id"))
        if len(out) != len(set(out)):
            raise Bad("dup")
        return out

    def full(self):
        kind = self.look()[0]
        if kind == "let":
            self.k += 1
            rec = False
            if self.look()[0] == "rec":
                self.k += 1
                rec = True
            name = self.eat("id")
            ps = self.names()
            if rec and not ps:
                raise Bad("rec")
            self.eat("sym", "=")
            e1 = self.full()
            self.eat("in")
            e2 = self.full()
            for q in reversed(ps):
                e1 = {"k": "lam", "x": q, "b": e1}
            return {"k": "letrec" if rec else "let", "x": name, "e1": e1, "e2": e2}
        if kind == "fun":
            self.k += 1
            ps = self.names()
            if not ps:
                raise Bad("fun")
            self.eat("sym", "->")
            body = self.full()
            for q in reversed(ps):
                body = {"k": "lam", "x": q, "b": body}
            return body
        if kind == "if":
            self.k += 1
            c = self.full()
            self.eat("then")
            a = self.full()
            self.eat("else")
            return {"k": "if", "c": c, "a": a, "b": self.full()}
        return self.ops(0)

    def ops(self, floor):
        left = self.apps()
        last_cmp = None
        while True:
            tok = self.look()
            if tok[0] != "sym" or tok[1] not in BIN:
                return left
            prec, assoc = BIN[tok[1]]
            if prec < floor:
                return left
            if assoc == "n" and last_cmp is not None:
                raise Bad("non-assoc")
            self.k += 1
            right = self.ops(prec if assoc == "r" else prec + 1)
            left = {"k": "op", "op": tok[1], "a": left, "b": right}
            last_cmp = prec if assoc == "n" else None
            if assoc == "n":
                nxt = self.look()
                if nxt[0] == "sym" and nxt[1] in BIN and BIN[nxt[1]][1] == "n" and BIN[nxt[1]][0] >= floor:
                    raise Bad("non-assoc")

    def is_atom(self):
        kind, val = self.look()
        return kind in ("int", "id", "true", "false") or (kind == "sym" and val in ("(", "["))

    def apps(self):
        e = self.atom()
        while self.is_atom():
            e = {"k": "app", "f": e, "a": self.atom()}
        return e

    def atom(self):
        kind, val = self.look()
        self.k += 1
        if kind == "int":
            return {"k": "int"}
        if kind in ("true", "false"):
            return {"k": "bool"}
        if kind == "id":
            return {"k": "var", "x": val}
        if (kind, val) == ("sym", "("):
            if self.look() == ("sym", ")"):
                self.k += 1
                return {"k": "unit"}
            a = self.full()
            if self.look() == ("sym", ","):
                self.k += 1
                b = self.full()
                self.eat("sym", ")")
                return {"k": "pair", "a": a, "b": b}
            self.eat("sym", ")")
            return a
        if (kind, val) == ("sym", "["):
            if self.look() == ("sym", "]"):
                self.k += 1
                return {"k": "nil"}
            items = [self.full()]
            while self.look() == ("sym", ";"):
                self.k += 1
                items.append(self.full())
            self.eat("sym", "]")
            return {"k": "list", "xs": items}
        raise Bad("atom")


class Typer:
    def __init__(self):
        self.sub, self.count, self.cache = {}, itertools.count(), {}

    def new(self):
        return ("v", next(self.count))

    def walk(self, t):
        while t[0] == "v" and t in self.sub:
            t = self.sub[t]
        return t

    def full(self, t):
        t = self.walk(t)
        if t[0] == "v" or t[0] in ("int", "bool", "unit"):
            return t
        return (t[0],) + tuple(self.full(x) for x in t[1:])

    def occurs(self, v, t):
        t = self.walk(t)
        return t == v or (t[0] not in ("v", "int", "bool", "unit") and any(self.occurs(v, x) for x in t[1:]))

    def unify(self, a, b):
        a, b = self.walk(a), self.walk(b)
        if a == b:
            return
        if a[0] == "v":
            if self.occurs(a, b):
                raise Bad("occurs")
            self.sub[a] = b
        elif b[0] == "v":
            self.unify(b, a)
        elif a[0] != b[0] or len(a) != len(b):
            raise Bad("clash")
        else:
            for x, y in zip(a[1:], b[1:], strict=True):
                self.unify(x, y)

    def rename(self, t, table):
        t = self.walk(t)
        if t[0] == "v":
            return table.setdefault(t, self.new())
        if t[0] in ("int", "bool", "unit"):
            return t
        return (t[0],) + tuple(self.rename(x, table) for x in t[1:])

    def const(self, name):
        a, b = self.new(), self.new()
        return {"fst": ("fn", ("pr", a, b), a), "snd": ("fn", ("pr", a, b), b), "hd": ("fn", ("ls", a), a),
                "tl": ("fn", ("ls", a), ("ls", a)), "null": ("fn", ("ls", a), ("bool",)),
                "fix": ("fn", ("fn", a, a), a)}[name]

    def type(self, e, env):
        k = e["k"]
        if k == "int":
            return ("int",)
        if k == "bool":
            return ("bool",)
        if k == "unit":
            return ("unit",)
        if k == "nil":
            return ("ls", self.new())
        if k == "var":
            entry = env.get(e["x"])
            if entry is None:
                if e["x"] in ("fst", "snd", "hd", "tl", "null"):
                    return self.const(e["x"])
                raise Bad("unbound")
            if entry[0] == "mono":
                return entry[1]
            _tag, defn, denv, key = entry
            if key is not None:
                return self.rename(self.cache[key], {})
            return self.type(defn, denv)
        if k == "lam":
            v = self.new()
            return ("fn", v, self.type(e["b"], {**env, e["x"]: ("mono", v)}))
        if k == "app":
            r = self.new()
            self.unify(self.type(e["f"], env), ("fn", self.type(e["a"], env), r))
            return r
        if k in ("let", "letrec"):
            defn = e["e1"] if k == "let" else {"k": "app", "f": {"k": "var", "x": "\0fix"},
                                                  "a": {"k": "lam", "x": e["x"], "b": e["e1"]}}
            t1 = self.type(defn, env)  # the definition must be typable even if unused
            closed = all(v[0] != "mono" for v in env.values())
            key = None
            if closed:
                key = id(e)
                self.cache[key] = self.full(t1)
            return self.type(e["e2"], {**env, e["x"]: ("let", defn, env, key)})
        if k == "if":
            self.unify(self.type(e["c"], env), ("bool",))
            a = self.type(e["a"], env)
            self.unify(a, self.type(e["b"], env))
            return a
        if k == "pair":
            return ("pr", self.type(e["a"], env), self.type(e["b"], env))
        if k == "list":
            v = self.new()
            for x in e["xs"]:
                self.unify(v, self.type(x, env))
            return ("ls", v)
        a, b, op = self.type(e["a"], env), self.type(e["b"], env), e["op"]
        if op == "::":
            self.unify(("ls", a), b)
            return b
        want = ("bool",) if op in ("&&", "||") else ("int",)
        self.unify(a, want)
        self.unify(b, want)
        return ("bool",) if op in ("&&", "||", "<", "=") else ("int",)


def show(t):
    order = []

    def collect(t):
        if t[0] == "v":
            if t not in order:
                order.append(t)
        elif t[0] not in ("int", "bool", "unit"):
            for x in t[1:]:
                collect(x)

    collect(t)
    names = {v: "'" + "abcdefghijklmnopqrstuvwxyz"[i % 26] + ("" if i < 26 else str(i // 26)) for i, v in enumerate(order)}

    def go(t):  # returns (text, precedence): arrow 0, pair 1, list 2, atom 3
        if t[0] == "v":
            return names[t], 3
        if t[0] in ("int", "bool", "unit"):
            return t[0], 3
        if t[0] == "ls":
            s, p = go(t[1])
            return (s if p >= 2 else f"({s})") + " list", 2
        if t[0] == "pr":
            (a, pa), (b, pb) = go(t[1]), go(t[2])
            return f"{a if pa >= 2 else '(' + a + ')'} * {b if pb >= 2 else '(' + b + ')'}", 1
        (a, pa), (b, _pb) = go(t[1]), go(t[2])
        return f"{a if pa >= 1 else '(' + a + ')'} -> {b}", 0

    return go(t)[0]


def check_infer(text):
    typer = Typer()
    tree = Pratt(lex(text)).top()
    original = typer.type

    def with_fix(e, env):  # \0fix (from let rec) is the polymorphic constant fix
        if e["k"] == "var" and e["x"] == "\0fix":
            return typer.const("fix")
        return original(e, env)

    typer.type = with_fix
    return show(typer.full(typer.type(tree, {})))


def mine(text):
    try:
        return f.hm_oracle(text)
    except ValueError:
        return None


def theirs(text):
    try:
        return check_infer(text)
    except (Bad, RecursionError):
        return None


def mutate_tokens(rng, text):
    toks = re.findall(r"->|::|&&|\|\||[()\[\],;+\-*<=]|[A-Za-z0-9_']+", text)
    if not toks:
        return text
    i = rng.randrange(len(toks))
    pool = ["(", ")", "[", "]", ",", ";", "->", "::", "+", "*", "<", "=", "&&", "fun", "let", "in", "if", "then",
            "else", "rec", "x", "1", "true", "()"]
    op = rng.random()
    if op < 0.35:
        del toks[i]
    elif op < 0.7:
        toks.insert(i, rng.choice(pool))
    elif op < 0.85 and len(toks) > 1:
        j = rng.randrange(len(toks))
        toks[i], toks[j] = toks[j], toks[i]
    else:
        toks[i] = rng.choice(pool)
    return " ".join(toks)


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 680)
    programs = [("edge", t) for t in f.HM_EDGE]
    programs += [("random", f._hm_random(rng)) for _ in range(count)]
    for rep, cal in ((1, False), (2, False), (1, True)):
        task = compact_tasks.build_frontier2("hm", rep, cal)
        for cases in task.private_cases.values():
            programs += [("built", c["args"][0]) for c in cases]
    valid = [t for _k, t in programs if mine(t) is not None]
    programs += [("mutation", mutate_tokens(rng, rng.choice(valid))) for _ in range(count)]
    tally, shown, typed = Counter(), Counter(), Counter()
    sys.setrecursionlimit(20000)
    for kind, text in programs:
        a, b = mine(text), theirs(text)
        verdict = "ok" if a == b else "mismatch"
        tally[f"{kind}:{verdict}"] += 1
        typed[f"{kind}:{'typed' if a is not None else 'rejected'}"] += 1
        if verdict != "ok" and shown[kind] < 6:
            shown[kind] += 1
            print(f"--- {kind}: {text[:300]}\n   oracle : {a}\n   checker: {b}")
    print(json.dumps({"verdicts": dict(tally), "oracle_outcomes": dict(typed)}, indent=1))
    return 0 if not any(k.endswith("mismatch") for k in tally) else 1


if __name__ == "__main__":
    raise SystemExit(main())
