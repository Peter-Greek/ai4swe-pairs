"""Second frontier tier (Dec 6, 2026): harder coding families, contracts, oracles and seeded cases.

Written by the claude4 session after the first frontier screen found five of six families too easy (the fast
models passed more than half of their solo attempts). Every family here is rule-dense and has an independent
validator outside the suite: sqlmini against SQLite (the host's sqlite3 module; the WASI interpreter has no
sqlite3), rrule against python-dateutil, perft against published perft tables and a second move generator,
and hm against a separately written inference engine. The sheet family is carried over unchanged from the
first tier with new seeds.
"""

from __future__ import annotations

import datetime as _dt
import random
import re

from .frontier_cases import SHEET_SPEC, case, sheet_cases

# ================================================================ sqlmini

SQLMINI_SPEC = """
Implement run_query(tables, sql) in the supplied module: a small read-only SQL engine. tables maps a table
name to {"columns": [column names], "rows": [[values], ...]}; every value is an int, a str or None (SQL
NULL). Return {"columns": [output column names], "rows": [[values], ...]} for one SELECT statement, or raise
ValueError if the statement is invalid. Never modify tables.

Lexical rules. Keywords are case-insensitive: SELECT DISTINCT FROM WHERE GROUP BY HAVING ORDER ASC DESC LIMIT
OFFSET AS JOIN LEFT ON AND OR NOT IS NULL IN BETWEEN CASE WHEN THEN ELSE END. A keyword is never an
identifier. Identifiers (tables, columns, aliases) are lowercase: a letter a-z, then a-z, 0-9 or _.
Function names are case-insensitive. Integer literals are digit strings (a digit run directly followed by a
letter or _ is invalid). Text literals use single quotes; '' inside one is a quote. Operators and
punctuation: || * / % + - < <= > >= = == != <> ( ) , . ; and whitespace separates tokens. Anything else is
invalid.

Grammar:
  SELECT [DISTINCT] items FROM source [WHERE e] [GROUP BY column, ...] [HAVING e]
         [ORDER BY key, ...] [LIMIT n [OFFSET m]] [;]
  items:  *   or   item, ...        item: e [AS name]
  source: table [[AS] alias]  then any number of  [LEFT] JOIN table [[AS] alias] ON e
  key:    e [ASC | DESC]            n, m: integer literals
  column: name or range.name, where a range is a table's alias, or its name when it has no alias.
Expressions, from loosest to tightest binding (binary operators are left-associative):
  OR;  AND;  prefix NOT;
  = == != <> IS, IS NOT, [NOT] IN (e, ...), [NOT] BETWEEN b AND b;
  < <= > >=;  + -;  * / %;  ||;  prefix -;
  primary: literal, NULL, column, (e), function call, CASE WHEN e THEN e [WHEN e THEN e ...] [ELSE e] END.
The right operand of IS / IS NOT and the bounds b of BETWEEN are parsed at the < <= > >= level. Functions:
COUNT(*), COUNT([DISTINCT] e), SUM([DISTINCT] e), MIN(e), MAX(e) (aggregates); ABS(e), LENGTH(e),
UPPER(e), LOWER(e), NULLIF(e, e), COALESCE(e, e, ...) with at least two arguments.

Values and operators. Comparisons, IS, IN, BETWEEN, AND, OR and NOT yield the integers 1 or 0, or NULL. An
integer is true when nonzero. Any operand NULL makes a comparison, arithmetic, || or ABS/LENGTH/UPPER/LOWER
NULL. AND, OR and NOT use three-valued logic (NULL AND 0 is 0, NULL OR 1 is 1, NOT NULL is NULL). a IS b is
equality where NULL equals NULL (never NULL itself); IS NOT is its negation. x IN (list) is 1 if x equals an
element; otherwise NULL if x or any element is NULL; otherwise 0. NOT IN negates that. x BETWEEN a AND b means
x >= a AND x <= b. / divides integers truncating toward zero; % is the remainder with the sign of the left
operand; dividing or taking a remainder by zero gives NULL. || concatenates text. Text compares by code
point. CASE yields the first THEN whose WHEN is true, else the ELSE value or NULL. NULLIF(a, b) is NULL when
a = b is true, else a. COALESCE gives its first non-NULL argument (or NULL). Hidden queries are well typed:
arithmetic, unary -, ABS, SUM take integers; ||, LENGTH, UPPER, LOWER take ASCII text; operands that are
compared are of one type. Integer results stay within +-2**62.

Names. Every table must exist and every range name in FROM must be distinct. An unqualified column must exist
in exactly one range (none: unknown, several: ambiguous; both invalid). An ON condition may use only the
ranges joined so far, including its own. Output aliases are visible only to ORDER BY.

Aggregation. A query is an aggregate query if it has GROUP BY or uses an aggregate in its items. HAVING
requires GROUP BY. Aggregates are invalid in WHERE and ON, cannot be nested, and may appear in ORDER BY
only in an aggregate query. In an
aggregate query, * is invalid and every column used outside an aggregate's argument must be one of the GROUP
BY columns (the same resolved column). COUNT(*) counts rows; COUNT(e) counts non-NULL values; SUM, MIN and
MAX ignore NULLs and give NULL when nothing remains; DISTINCT in COUNT and SUM first drops duplicate values
(DISTINCT is invalid in other functions). An aggregate query without GROUP BY yields exactly one row.

Evaluation and output order:
1. FROM: the rows of the first table in order; each JOIN pairs every current row, in order, with the rows of
   the joined table, in order, for which ON is true; a LEFT JOIN adds the current row padded with NULLs when
   none match.
2. WHERE keeps rows whose condition is true.
3. GROUP BY forms groups (NULLs group together) ordered by their first row; HAVING keeps true groups.
4. Items are evaluated per row (per group in an aggregate query); * gives every column of every range in
   FROM order. DISTINCT keeps the first of equal output rows (NULL equals NULL).
5. ORDER BY sorts stably, keys from left to right; NULL is smallest (first for ASC, the default; last for
   DESC). A key that is an integer literal k picks output column k (1-based; out of range is invalid); a key
   that is a bare name equal to an output column name picks the first such column; any other key is an
   expression evaluated like the items. With DISTINCT, every key must pick an output column.
6. OFFSET m skips m rows, then LIMIT n keeps at most n.
Output names: the alias if given; else the column name (without range) for a bare column; else, for *, each
column's name; else the expression's exact source text from its first to its last character.
Use only the Python standard library. Hidden checks cover each rule above, invalid statements, and joins of
tables with thousands of rows.
"""

_KEYWORDS = frozenset("SELECT DISTINCT FROM WHERE GROUP BY HAVING ORDER ASC DESC LIMIT OFFSET AS JOIN LEFT ON AND "
                      "OR NOT IS NULL IN BETWEEN CASE WHEN THEN ELSE END".split())
_AGGREGATES = frozenset({"COUNT", "SUM", "MIN", "MAX"})
_SCALARS = {"ABS": (1, 1), "LENGTH": (1, 1), "UPPER": (1, 1), "LOWER": (1, 1), "NULLIF": (2, 2),
            "COALESCE": (2, None)}
_SYMBOLS = ("||", "<=", ">=", "<>", "!=", "==", "=", "<", ">", "+", "-", "*", "/", "%", "(", ")", ",", ".", ";")


def _sql_tokens(sql):
    if not isinstance(sql, str):
        raise ValueError("sql must be a string")
    tokens, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in " \t\r\n":
            i += 1
        elif ch.isascii() and ch.isdigit():
            j = i
            while j < n and sql[j].isascii() and sql[j].isdigit():
                j += 1
            if j < n and (sql[j].isascii() and (sql[j].isalpha() or sql[j] == "_")):
                raise ValueError("malformed number")
            tokens.append(("int", int(sql[i:j]), i, j))
            i = j
        elif ch == "'":
            j, parts = i + 1, []
            while True:
                if j >= n:
                    raise ValueError("unterminated text")
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        parts.append("'")
                        j += 2
                        continue
                    break
                parts.append(sql[j])
                j += 1
            tokens.append(("str", "".join(parts), i, j + 1))
            i = j + 1
        elif ch.isascii() and (ch.isalpha() or ch == "_"):
            j = i
            while j < n and sql[j].isascii() and (sql[j].isalnum() or sql[j] == "_"):
                j += 1
            word = sql[i:j]
            if word.upper() in _KEYWORDS:
                tokens.append(("kw", word.upper(), i, j))
            else:
                tokens.append(("word", word, i, j))
            i = j
        else:
            for sym in _SYMBOLS:
                if sql.startswith(sym, i):
                    tokens.append(("sym", sym, i, i + len(sym)))
                    i += len(sym)
                    break
            else:
                raise ValueError("unexpected character")
    tokens.append(("end", None, n, n))
    return tokens


def _is_ident(word):
    return bool(word) and "a" <= word[0] <= "z" and all(c == "_" or "a" <= c <= "z" or "0" <= c <= "9" for c in word)


class _SqlParser:
    def __init__(self, sql):
        self.sql, self.toks, self.pos = sql, _sql_tokens(sql), 0

    def peek(self, offset=0):
        return self.toks[min(self.pos + offset, len(self.toks) - 1)]

    def take(self):
        tok = self.toks[self.pos]
        self.pos += 1
        return tok

    def at(self, kind, value=None, offset=0):
        tok = self.peek(offset)
        return tok[0] == kind and (value is None or tok[1] == value)

    def accept(self, kind, value=None):
        if self.at(kind, value):
            return self.take()
        return None

    def expect(self, kind, value=None):
        tok = self.accept(kind, value)
        if tok is None:
            raise ValueError(f"expected {value or kind}")
        return tok

    def ident(self):
        tok = self.expect("word")
        if not _is_ident(tok[1]):
            raise ValueError("invalid identifier")
        return tok[1]

    def statement(self):
        self.expect("kw", "SELECT")
        distinct = bool(self.accept("kw", "DISTINCT"))
        if self.accept("sym", "*"):
            items = None
        else:
            items = []
            while True:
                start = self.peek()[2]
                expr = self.expr()
                end = self.toks[self.pos - 1][3]
                alias = self.ident() if self.accept("kw", "AS") else None
                items.append((expr, alias, self.sql[start:end]))
                if not self.accept("sym", ","):
                    break
        self.expect("kw", "FROM")
        source = [self.table_ref(None, None)]
        while self.at("kw", "JOIN") or self.at("kw", "LEFT"):
            left = bool(self.accept("kw", "LEFT"))
            self.expect("kw", "JOIN")
            table, alias = self.table_ref(None, None)[:2]
            self.expect("kw", "ON")
            source.append((table, alias, left, self.expr()))
        where = self.expr() if self.accept("kw", "WHERE") else None
        group = None
        if self.accept("kw", "GROUP"):
            self.expect("kw", "BY")
            group = [self.column_ref()]
            while self.accept("sym", ","):
                group.append(self.column_ref())
        having = self.expr() if self.accept("kw", "HAVING") else None
        order = []
        if self.accept("kw", "ORDER"):
            self.expect("kw", "BY")
            while True:
                bare = self.at("int") and (self.at("sym", ",", 1) or self.at("kw", None, 1) or self.at("end", None, 1)
                                           or self.at("sym", ";", 1))
                key = ("position", self.take()[1]) if bare else self.expr()
                desc = False
                if self.accept("kw", "DESC"):
                    desc = True
                else:
                    self.accept("kw", "ASC")
                order.append((key, desc))
                if not self.accept("sym", ","):
                    break
        limit = offset = None
        if self.accept("kw", "LIMIT"):
            limit = self.expect("int")[1]
            if self.accept("kw", "OFFSET"):
                offset = self.expect("int")[1]
        self.accept("sym", ";")
        self.expect("end")
        return {"distinct": distinct, "items": items, "source": source, "where": where, "group": group,
                "having": having, "order": order, "limit": limit, "offset": offset}

    def table_ref(self, _a, _b):
        table = self.ident()
        alias = None
        if self.accept("kw", "AS"):
            alias = self.ident()
        elif self.at("word"):
            alias = self.ident()
        return (table, alias, False, None)

    def column_ref(self):
        first = self.ident()
        if self.accept("sym", "."):
            return ("col", first, self.ident())
        return ("col", None, first)

    # precedence climbing, loosest first
    def expr(self):
        node = self.and_expr()
        while self.accept("kw", "OR"):
            node = ("or", node, self.and_expr())
        return node

    def and_expr(self):
        node = self.not_expr()
        while self.accept("kw", "AND"):
            node = ("and", node, self.not_expr())
        return node

    def not_expr(self):
        if self.accept("kw", "NOT"):
            return ("not", self.not_expr())
        return self.eq_expr()

    def eq_expr(self):
        node = self.rel_expr()
        while True:
            tok = self.peek()
            if tok[0] == "sym" and tok[1] in {"=", "==", "!=", "<>"}:
                self.take()
                op = "=" if tok[1] in {"=", "=="} else "!="
                node = ("cmp", op, node, self.rel_expr())
            elif tok[0] == "kw" and tok[1] == "IS":
                self.take()
                negate = bool(self.accept("kw", "NOT"))
                node = ("is", negate, node, self.rel_expr())
            elif tok[0] == "kw" and tok[1] in {"IN", "BETWEEN"} or (
                    tok[0] == "kw" and tok[1] == "NOT" and (self.at("kw", "IN", 1) or self.at("kw", "BETWEEN", 1))):
                negate = bool(self.accept("kw", "NOT"))
                if self.accept("kw", "IN"):
                    self.expect("sym", "(")
                    elements = [self.expr()]
                    while self.accept("sym", ","):
                        elements.append(self.expr())
                    self.expect("sym", ")")
                    node = ("in", negate, node, elements)
                else:
                    self.expect("kw", "BETWEEN")
                    low = self.rel_expr()
                    self.expect("kw", "AND")
                    node = ("between", negate, node, low, self.rel_expr())
            else:
                return node

    def rel_expr(self):
        node = self.add_expr()
        while self.peek()[0] == "sym" and self.peek()[1] in {"<", "<=", ">", ">="}:
            node = ("cmp", self.take()[1], node, self.add_expr())
        return node

    def add_expr(self):
        node = self.mul_expr()
        while self.peek()[0] == "sym" and self.peek()[1] in {"+", "-"}:
            node = ("arith", self.take()[1], node, self.mul_expr())
        return node

    def mul_expr(self):
        node = self.cat_expr()
        while self.peek()[0] == "sym" and self.peek()[1] in {"*", "/", "%"}:
            node = ("arith", self.take()[1], node, self.cat_expr())
        return node

    def cat_expr(self):
        node = self.unary_expr()
        while self.accept("sym", "||"):
            node = ("concat", node, self.unary_expr())
        return node

    def unary_expr(self):
        if self.accept("sym", "-"):
            return ("neg", self.unary_expr())
        return self.primary()

    def primary(self):
        tok = self.peek()
        if tok[0] == "int":
            self.take()
            return ("lit", tok[1])
        if tok[0] == "str":
            self.take()
            return ("lit", tok[1])
        if tok[0] == "kw" and tok[1] == "NULL":
            self.take()
            return ("lit", None)
        if tok[0] == "sym" and tok[1] == "(":
            self.take()
            node = self.expr()
            self.expect("sym", ")")
            return node
        if tok[0] == "kw" and tok[1] == "CASE":
            self.take()
            branches = []
            while self.accept("kw", "WHEN"):
                cond = self.expr()
                self.expect("kw", "THEN")
                branches.append((cond, self.expr()))
            if not branches:
                raise ValueError("CASE needs WHEN")
            default = self.expr() if self.accept("kw", "ELSE") else ("lit", None)
            self.expect("kw", "END")
            return ("case", branches, default)
        if tok[0] == "word" and self.at("sym", "(", 1):
            name = tok[1].upper()
            self.take()
            self.take()
            if name in _AGGREGATES:
                if name == "COUNT" and self.accept("sym", "*"):
                    self.expect("sym", ")")
                    return ("agg", "COUNT", False, None)
                distinct = bool(self.accept("kw", "DISTINCT"))
                if distinct and name not in {"COUNT", "SUM"}:
                    raise ValueError("DISTINCT only in COUNT and SUM")
                arg = self.expr()
                self.expect("sym", ")")
                return ("agg", name, distinct, arg)
            if name not in _SCALARS:
                raise ValueError("unknown function")
            args = [self.expr()]
            while self.accept("sym", ","):
                args.append(self.expr())
            self.expect("sym", ")")
            low, high = _SCALARS[name]
            if len(args) < low or (high is not None and len(args) > high):
                raise ValueError("wrong number of arguments")
            return ("fn", name, args)
        if tok[0] == "word":
            return self.column_ref()
        raise ValueError("unexpected token")


def _sql_truth(value):
    return None if value is None else value != 0


def _sql_bool(flag):
    return None if flag is None else (1 if flag else 0)


def _sql_compare(op, a, b):
    if a is None or b is None:
        return None
    return 1 if {"=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op] else 0


def _trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


class _SqlQuery:
    def __init__(self, tables, ast):
        self.tables, self.ast = tables, ast
        self.ranges = []  # (range name, table name, columns)
        seen = set()
        for table, alias, _left, _on in ast["source"]:
            if not isinstance(tables, dict) or table not in tables:
                raise ValueError("unknown table")
            name = alias or table
            if name in seen:
                raise ValueError("duplicate range name")
            seen.add(name)
            self.ranges.append((name, table, list(tables[table]["columns"])))

    def resolve(self, node, visible):
        _, qualifier, name = node
        if qualifier is not None:
            for i in range(visible):
                if self.ranges[i][0] == qualifier:
                    if name not in self.ranges[i][2]:
                        raise ValueError("unknown column")
                    return (i, self.ranges[i][2].index(name))
            raise ValueError("unknown range")
        hits = [(i, self.ranges[i][2].index(name)) for i in range(visible) if name in self.ranges[i][2]]
        if not hits:
            raise ValueError("unknown column")
        if len(hits) > 1:
            raise ValueError("ambiguous column")
        return hits[0]

    def check(self, node, visible, aggregates_ok, in_agg=False, grouped=None, found=None):
        """Resolve columns in place (returns a bound tree); enforce aggregate placement and grouping."""
        kind = node[0]
        if kind == "lit":
            return node
        if kind == "col":
            where = self.resolve(node, visible)
            if grouped is not None and not in_agg and where not in grouped:
                raise ValueError("column must be grouped")
            return ("ref", where)
        if kind == "agg":
            if not aggregates_ok or in_agg:
                raise ValueError("misplaced aggregate")
            if found is not None:
                found.append(True)
            arg = None if node[3] is None else self.check(node[3], visible, aggregates_ok, True, grouped, found)
            return ("agg", node[1], node[2], arg)

        def sub(child):
            return self.check(child, visible, aggregates_ok, in_agg, grouped, found)
        if kind in {"or", "and"}:
            return (kind, sub(node[1]), sub(node[2]))
        if kind in {"not", "neg"}:
            return (kind, sub(node[1]))
        if kind in {"cmp", "arith"}:
            return (kind, node[1], sub(node[2]), sub(node[3]))
        if kind == "concat":
            return (kind, sub(node[1]), sub(node[2]))
        if kind == "is":
            return (kind, node[1], sub(node[2]), sub(node[3]))
        if kind == "in":
            return (kind, node[1], sub(node[2]), [sub(e) for e in node[3]])
        if kind == "between":
            return (kind, node[1], sub(node[2]), sub(node[3]), sub(node[4]))
        if kind == "case":
            return (kind, [(sub(c), sub(v)) for c, v in node[1]], sub(node[2]))
        if kind == "fn":
            return (kind, node[1], [sub(a) for a in node[2]])
        raise ValueError("bad expression")

    @staticmethod
    def has_agg(node):
        if not isinstance(node, tuple):
            return False
        if node[0] == "agg":
            return True
        return any(_SqlQuery.has_agg(c) if isinstance(c, tuple) else
                   any(_SqlQuery.has_agg(x) if isinstance(x, tuple) else
                       any(_SqlQuery.has_agg(y) for y in x if isinstance(y, tuple)) for x in c)
                   if isinstance(c, list) else False for c in node[1:])

    def evaluate(self, node, row, group=None):
        kind = node[0]
        if kind == "lit":
            return node[1]
        if kind == "ref":
            part = row[node[1][0]]
            return None if part is None else part[node[1][1]]
        if kind == "agg":
            name, distinct, arg = node[1], node[2], node[3]
            if arg is None:
                return len(group)
            values = [v for v in (self.evaluate(arg, r) for r in group) if v is not None]
            if distinct:
                unique, seen = [], set()
                for v in values:
                    if v not in seen:
                        seen.add(v)
                        unique.append(v)
                values = unique
            if name == "COUNT":
                return len(values)
            if not values:
                return None
            return sum(values) if name == "SUM" else min(values) if name == "MIN" else max(values)
        if kind == "or":
            a = _sql_truth(self.evaluate(node[1], row, group))
            if a is True:
                return 1
            b = _sql_truth(self.evaluate(node[2], row, group))
            if b is True:
                return 1
            return None if a is None or b is None else 0
        if kind == "and":
            a = _sql_truth(self.evaluate(node[1], row, group))
            if a is False:
                return 0
            b = _sql_truth(self.evaluate(node[2], row, group))
            if b is False:
                return 0
            return None if a is None or b is None else 1
        if kind == "not":
            a = _sql_truth(self.evaluate(node[1], row, group))
            return None if a is None else (0 if a else 1)
        if kind == "neg":
            a = self.evaluate(node[1], row, group)
            return None if a is None else -a
        if kind == "cmp":
            return _sql_compare(node[1], self.evaluate(node[2], row, group), self.evaluate(node[3], row, group))
        if kind == "arith":
            a, b = self.evaluate(node[2], row, group), self.evaluate(node[3], row, group)
            if a is None or b is None:
                return None
            op = node[1]
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if b == 0:
                return None
            q = _trunc_div(a, b)
            return q if op == "/" else a - b * q
        if kind == "concat":
            a, b = self.evaluate(node[1], row, group), self.evaluate(node[2], row, group)
            return None if a is None or b is None else a + b
        if kind == "is":
            same = self.evaluate(node[2], row, group) == self.evaluate(node[3], row, group)
            return 1 if same != node[1] else 0
        if kind == "in":
            x = self.evaluate(node[2], row, group)
            values = [self.evaluate(e, row, group) for e in node[3]]
            if x is not None and any(v is not None and v == x for v in values):
                result = True
            elif x is None or any(v is None for v in values):
                result = None
            else:
                result = False
            if result is None:
                return None
            return _sql_bool(result != node[1])
        if kind == "between":
            x = self.evaluate(node[2], row, group)
            low = _sql_truth(_sql_compare(">=", x, self.evaluate(node[3], row, group)))
            high = _sql_truth(_sql_compare("<=", x, self.evaluate(node[4], row, group)))
            if low is False or high is False:
                result = False
            elif low is None or high is None:
                result = None
            else:
                result = True
            if result is None:
                return None
            return _sql_bool(result != node[1])
        if kind == "case":
            for cond, value in node[1]:
                if _sql_truth(self.evaluate(cond, row, group)) is True:
                    return self.evaluate(value, row, group)
            return self.evaluate(node[2], row, group)
        if kind == "fn":
            name, args = node[1], node[2]
            if name == "COALESCE":
                for a in args:
                    v = self.evaluate(a, row, group)
                    if v is not None:
                        return v
                return None
            values = [self.evaluate(a, row, group) for a in args]
            if name == "NULLIF":
                a, b = values
                return None if (a is not None and b is not None and a == b) else a
            v = values[0]
            if v is None:
                return None
            return {"ABS": abs, "LENGTH": len, "UPPER": str.upper, "LOWER": str.lower}[name](v)
        raise ValueError("bad expression")

    def join_rows(self):
        source = self.ast["source"]
        first = self.tables[source[0][0]]["rows"]
        rows = [[list(r)] for r in first]
        for index in range(1, len(source)):
            table, _alias, left, on = source[index]
            on_bound = self.check(on, index + 1, False)
            right_rows = [list(r) for r in self.tables[table]["rows"]]
            probe = self.equi_key(on_bound, index)
            if probe is not None:
                right_side, left_side = probe
                buckets = {}
                for r in right_rows:
                    key = self.evaluate(right_side, [None] * index + [r])
                    if key is not None:
                        buckets.setdefault(key, []).append(r)
            joined = []
            for row in rows:
                if probe is not None:
                    key = self.evaluate(left_side, row + [None])
                    candidates = buckets.get(key, []) if key is not None else []
                else:
                    candidates = right_rows
                matched = False
                for r in candidates:
                    if _sql_truth(self.evaluate(on_bound, row + [r])) is True:
                        joined.append(row + [r])
                        matched = True
                if left and not matched:
                    joined.append(row + [None])
            rows = joined
        return rows

    @staticmethod
    def refs(node, out):
        if isinstance(node, tuple):
            if node and node[0] == "ref":
                out.add(node[1][0])
            else:
                for c in node[1:]:
                    _SqlQuery.refs(c, out)
        elif isinstance(node, list):
            for c in node:
                _SqlQuery.refs(c, out)
        return out

    def equi_key(self, on, index):
        """For an ON condition with a top-level equality between the new range and earlier ranges, return the
        (new-range side, earlier side) expressions used to bucket candidate rows (an optimisation only: the full
        condition is still evaluated on every candidate)."""
        conjuncts, stack = [], [on]
        while stack:
            n = stack.pop()
            if n[0] == "and":
                stack.extend([n[1], n[2]])
            else:
                conjuncts.append(n)
        for n in conjuncts:
            if n[0] == "cmp" and n[1] == "=":
                a, b = self.refs(n[2], set()), self.refs(n[3], set())
                if a == {index} and b and max(b) < index:
                    return n[2], n[3]
                if b == {index} and a and max(a) < index:
                    return n[3], n[2]
        return None

    def run(self):
        ast = self.ast
        visible = len(self.ranges)
        where = self.check(ast["where"], visible, False) if ast["where"] is not None else None
        group_cols = None
        if ast["group"] is not None:
            group_cols = [self.resolve(c, visible) for c in ast["group"]]
        if ast["having"] is not None and ast["group"] is None:
            raise ValueError("HAVING requires GROUP BY")
        raw_items = ast["items"]
        uses_agg = ast["group"] is not None or (raw_items is not None and any(self.has_agg(e) for e, _a, _t in raw_items))
        grouped = (set(group_cols) if group_cols is not None else set()) if uses_agg else None
        if raw_items is None:
            if uses_agg:
                raise ValueError("* in an aggregate query")
            items = [(("ref", (i, j)), None) for i in range(visible) for j in range(len(self.ranges[i][2]))]
            names = [c for _n, _t, cols in self.ranges for c in cols]
        else:
            items, names = [], []
            for expr, alias, text in raw_items:
                items.append((self.check(expr, visible, True, False, grouped), alias))
                names.append(alias if alias is not None else expr[2] if expr[0] == "col" else text)
        having = self.check(ast["having"], visible, True, False, grouped) if ast["having"] is not None else None
        keys = []
        for key, desc in ast["order"]:
            if key[0] == "position":
                if not 1 <= key[1] <= len(names):
                    raise ValueError("ORDER BY position out of range")
                keys.append(("out", key[1] - 1, desc))
            elif key[0] == "col" and key[1] is None and key[2] in names:
                keys.append(("out", names.index(key[2]), desc))
            else:
                if ast["distinct"]:
                    raise ValueError("ORDER BY with DISTINCT must pick an output column")
                keys.append(("expr", self.check(key, visible, uses_agg, False, grouped), desc))
        rows = self.join_rows()
        if where is not None:
            rows = [r for r in rows if _sql_truth(self.evaluate(where, r)) is True]
        if uses_agg:
            if group_cols is None:
                units = [(rows[0] if rows else [None] * visible, rows)]
            else:
                order, buckets = [], {}
                for r in rows:
                    k = tuple(None if r[i] is None else r[i][j] for i, j in group_cols)
                    if k not in buckets:
                        buckets[k] = []
                        order.append(k)
                    buckets[k].append(r)
                units = [(buckets[k][0], buckets[k]) for k in order]
            if having is not None:
                units = [u for u in units if _sql_truth(self.evaluate(having, u[0], u[1])) is True]
        else:
            units = [(r, None) for r in rows]
        produced = []
        for row, group in units:
            out = [self.evaluate(e, row, group) for e, _a in items]
            sort_values = [out[k[1]] if k[0] == "out" else self.evaluate(k[1], row, group) for k in keys]
            produced.append((out, sort_values))
        if ast["distinct"]:
            seen, unique = set(), []
            for out, sv in produced:
                t = tuple(out)
                if t not in seen:
                    seen.add(t)
                    unique.append((out, sv))
            produced = unique
        for index in range(len(keys) - 1, -1, -1):
            desc = keys[index][2]
            produced.sort(key=lambda p, i=index: (0, 0) if p[1][i] is None else (1, p[1][i]), reverse=desc)
        result = [p[0] for p in produced]
        if ast["offset"] is not None:
            result = result[ast["offset"]:]
        if ast["limit"] is not None:
            result = result[:ast["limit"]]
        return {"columns": names, "rows": result}


def sqlmini_oracle(tables, sql):
    ast = _SqlParser(sql).statement()
    return _SqlQuery(tables, ast).run()


# ---------------------------------------------------------------- sqlmini generators

_SQL_WORDS = ["ash", "Birch", "cedar", "Dove", "elm", "fig", "Gale", "hazel", "iris", "O'Neil", "kale", "", "ash ",
              "Ash", "b_2", "zz"]


def _sql_text(rng):
    return rng.choice(_SQL_WORDS)


def _sql_quote(text):
    return "'" + text.replace("'", "''") + "'"


def _sql_db(rng, sizes=(8, 10, 6), null_rate=0.18):
    """Three related tables; every column holds one type (plus NULL)."""
    def maybe(value):
        return None if rng.random() < null_rate else value
    n1, n2, n3 = sizes
    t1 = {"columns": ["id", "a", "b", "s"],
          "rows": [[i + 1, maybe(rng.randint(-4, 9)), maybe(rng.randint(0, 5)), maybe(_sql_text(rng))]
                   for i in range(n1)]}
    t2 = {"columns": ["id", "pid", "c", "u"],
          "rows": [[i + 1, maybe(rng.randint(1, n1 + 2)), maybe(rng.randint(-3, 12)), maybe(_sql_text(rng))]
                   for i in range(n2)]}
    t3 = {"columns": ["id", "qid", "w"],
          "rows": [[i + 1, maybe(rng.randint(1, n2 + 1)), maybe(_sql_text(rng))] for i in range(n3)]}
    rng.shuffle(t1["rows"])
    rng.shuffle(t2["rows"])
    return {"t1": t1, "t2": t2, "t3": t3}


class _SqlGen:
    """Random well-typed expressions over the visible columns (name, type) of a query."""

    def __init__(self, rng, columns, aggregate=False, grouped=()):
        self.rng, self.columns, self.aggregate, self.grouped = rng, columns, aggregate, list(grouped)

    def col(self, kind, inside_agg):
        pool = [c for c, t in self.columns if t == kind]
        if self.aggregate and not inside_agg:
            pool = [c for c, t in self.grouped if t == kind]
        return self.rng.choice(pool) if pool else None

    def integer(self, depth, inside_agg=False):
        r = self.rng
        if depth <= 0 or r.random() < 0.3:
            c = self.col("int", inside_agg)
            if c is not None and r.random() < 0.7:
                return c
            return str(r.randint(0, 12)) if r.random() < 0.9 else "NULL"
        choice = r.random()
        if self.aggregate and not inside_agg and choice < 0.35:
            fn = r.choice(["COUNT(*)", "COUNT", "SUM", "MIN", "MAX", "CNTD", "SUMD"])
            if fn == "COUNT(*)":
                return fn
            if fn == "CNTD":
                return f"COUNT(DISTINCT {self.any(depth - 1, True)})"
            if fn == "SUMD":
                return f"SUM(DISTINCT {self.integer(depth - 1, True)})"
            if fn == "COUNT":
                return f"COUNT({self.any(depth - 1, True)})"
            return f"{fn}({self.integer(depth - 1, True)})"
        if choice < 0.55:
            ops = [r.choice(["+", "-", "*", "/", "%"]) for _ in range(r.randint(1, 3))]
            parts = [self.integer(depth - 1, inside_agg) for _ in range(len(ops) + 1)]
            text = parts[0]
            for op, part in zip(ops, parts[1:], strict=True):
                text += f" {op} {part}"
            return f"({text})" if r.random() < 0.5 else text if depth > 1 else f"({text})"
        if choice < 0.62:
            return f"-{self.wrap(self.integer(depth - 1, inside_agg))}"
        if choice < 0.68:
            return f"ABS({self.integer(depth - 1, inside_agg)})"
        if choice < 0.74:
            return f"LENGTH({self.text(depth - 1, inside_agg)})"
        if choice < 0.82:
            return (f"CASE WHEN {self.boolean(depth - 1, inside_agg)} THEN {self.integer(depth - 1, inside_agg)}"
                    + (f" ELSE {self.integer(depth - 1, inside_agg)}" if r.random() < 0.7 else "") + " END")
        if choice < 0.88:
            return f"COALESCE({self.integer(depth - 1, inside_agg)}, {self.integer(depth - 1, inside_agg)})"
        if choice < 0.92:
            return f"NULLIF({self.integer(depth - 1, inside_agg)}, {self.integer(depth - 1, inside_agg)})"
        return f"({self.boolean(depth - 1, inside_agg)})"

    def text(self, depth, inside_agg=False):
        r = self.rng
        if depth <= 0 or r.random() < 0.35:
            c = self.col("text", inside_agg)
            if c is not None and r.random() < 0.7:
                return c
            return _sql_quote(_sql_text(r)) if r.random() < 0.9 else "NULL"
        choice = r.random()
        if self.aggregate and not inside_agg and choice < 0.25:
            return f"{r.choice(['MIN', 'MAX'])}({self.text(depth - 1, True)})"
        if choice < 0.5:
            return f"{self.wrap(self.text(depth - 1, inside_agg))} || {self.wrap(self.text(depth - 1, inside_agg))}"
        if choice < 0.65:
            return f"{r.choice(['UPPER', 'LOWER', 'upper', 'Lower'])}({self.text(depth - 1, inside_agg)})"
        if choice < 0.8:
            return f"COALESCE({self.text(depth - 1, inside_agg)}, {self.text(depth - 1, inside_agg)})"
        if choice < 0.88:
            return f"NULLIF({self.text(depth - 1, inside_agg)}, {self.text(depth - 1, inside_agg)})"
        return (f"CASE WHEN {self.boolean(depth - 1, inside_agg)} THEN {self.text(depth - 1, inside_agg)} "
                f"ELSE {self.text(depth - 1, inside_agg)} END")

    def any(self, depth, inside_agg=False):
        return self.integer(depth, inside_agg) if self.rng.random() < 0.6 else self.text(depth, inside_agg)

    def wrap(self, text):
        simple = text.replace("_", "").replace(".", "").isalnum() or text.startswith("'") and text.count("'") == 2
        return text if simple else f"({text})"

    def boolean(self, depth, inside_agg=False):
        r = self.rng
        choice = r.random()
        if depth <= 0 or choice < 0.35:
            kind = r.random()
            if kind < 0.55:
                op = r.choice(["=", "==", "!=", "<>", "<", "<=", ">", ">="])
                return f"{self.wrap(self.integer(depth - 1, inside_agg))} {op} {self.wrap(self.integer(depth - 1, inside_agg))}"
            if kind < 0.75:
                op = r.choice(["=", "<>", "<", ">="])
                return f"{self.wrap(self.text(depth - 1, inside_agg))} {op} {self.wrap(self.text(depth - 1, inside_agg))}"
            value = self.wrap(self.any(depth - 1, inside_agg))
            return f"{value} IS {'NOT ' if r.random() < 0.5 else ''}NULL"
        if choice < 0.5:
            op = r.choice(["AND", "OR", "and", "Or"])
            return f"{self.boolean(depth - 1, inside_agg)} {op} {self.boolean(depth - 1, inside_agg)}"
        if choice < 0.58:
            return f"NOT {self.boolean(depth - 1, inside_agg)}"
        if choice < 0.68:
            if r.random() < 0.6:
                x, items = self.integer(depth - 1, inside_agg), [self.integer(0, inside_agg) for _ in range(r.randint(1, 4))]
            else:
                x, items = self.text(depth - 1, inside_agg), [self.text(0, inside_agg) for _ in range(r.randint(1, 4))]
            return f"{self.wrap(x)} {'NOT ' if r.random() < 0.4 else ''}IN ({', '.join(items)})"
        if choice < 0.76:
            low, high = self.integer(0, inside_agg), self.integer(0, inside_agg)
            return f"{self.wrap(self.integer(depth - 1, inside_agg))} {'NOT ' if r.random() < 0.3 else ''}BETWEEN {low} AND {high}"
        if choice < 0.84:
            if r.random() < 0.5:
                return f"{self.wrap(self.integer(depth - 1, inside_agg))} IS {'NOT ' if r.random() < 0.5 else ''}{self.wrap(self.integer(0, inside_agg))}"
            return f"{self.wrap(self.text(depth - 1, inside_agg))} IS {'NOT ' if r.random() < 0.5 else ''}{self.wrap(self.text(0, inside_agg))}"
        if choice < 0.92:
            # comparison chains without parentheses exercise the two comparison levels
            return (f"{self.wrap(self.integer(0, inside_agg))} {r.choice(['=', '<>'])} "
                    f"{self.wrap(self.integer(0, inside_agg))} {r.choice(['<', '>='])} {self.wrap(self.integer(0, inside_agg))}")
        return f"({self.boolean(depth - 1, inside_agg)})"


_SQL_COLUMNS = frozenset({"id", "a", "b", "s", "pid", "c", "u", "qid", "w"})


def _sql_key(gen):
    """An ORDER BY expression that reads a column or an aggregate (constant keys would be read as positions)."""
    for _ in range(20):
        key = gen.any(1)
        words = {t[1] for t in _sql_tokens(key) if t[0] == "word"}
        if words & _SQL_COLUMNS or "COUNT(*)" in key:
            return key
    return "1"


def _sql_random_query(rng, depth=2):
    """A random valid statement over the _sql_db tables; ORDER BY is made total over the output when present."""
    shape = rng.random()
    columns = []
    if shape < 0.35:
        ranges = [("t1", rng.choice(["t1", "x", None]))]
    elif shape < 0.8:
        ranges = [("t1", "x"), ("t2", "y")]
    else:
        ranges = [("t1", "x"), ("t2", "y"), ("t3", "z")]
    names = {"t1": ["id", "a", "b", "s"], "t2": ["id", "pid", "c", "u"], "t3": ["id", "qid", "w"]}
    types = {"id": "int", "a": "int", "b": "int", "s": "text", "pid": "int", "c": "int", "u": "text", "qid": "int",
             "w": "text"}
    for table, alias in ranges:
        rn = alias or table
        for c in names[table]:
            ambiguous = c == "id" and len(ranges) > 1 or c in {"id"} and rng.random() < 0.2
            columns.append((f"{rn}.{c}" if ambiguous or rng.random() < 0.3 else c, types[c]))
    source = f"{ranges[0][0]}" + (f" AS {ranges[0][1]}" if ranges[0][1] and ranges[0][1] != ranges[0][0] else "")
    if len(ranges) > 1:
        kind = rng.choice(["JOIN", "LEFT JOIN", "join", "LEFT JOIN"])
        extra = f" AND {_SqlGen(rng, columns[:8]).boolean(0)}" if rng.random() < 0.25 else ""
        source += f" {kind} t2 {rng.choice(['AS ', ''])}y ON x.id = y.pid{extra}"
    if len(ranges) > 2:
        source += f" {rng.choice(['JOIN', 'LEFT JOIN'])} t3 z ON z.qid = y.id"
    aggregate = rng.random() < 0.4
    grouped = []
    if aggregate and rng.random() < 0.8:
        candidates = [(c, t) for c, t in columns if not c.endswith("id")]
        grouped = rng.sample(candidates, k=min(len(candidates), rng.randint(1, 2)))
    gen = _SqlGen(rng, columns, aggregate, grouped)
    distinct = not aggregate and rng.random() < 0.2
    items = []
    if not aggregate and rng.random() < 0.12:
        item_text = "*"
        width = sum(len(names[t]) for t, _a in ranges)
    else:
        for c, _t in grouped:
            items.append(c)
        if aggregate and not grouped:  # no GROUP BY: an aggregate item makes it an aggregate query
            items.append(rng.choice(["COUNT(*)", f"SUM({gen.integer(1, True)})", f"MAX({gen.text(1, True)})"]))
        for i in range(rng.randint(1, 3)):
            expr = gen.any(depth)
            items.append(expr + (f" AS k{i}" if rng.random() < 0.4 else ""))
        item_text = ", ".join(items)
        width = len(items)
    sql = f"SELECT {'DISTINCT ' if distinct else ''}{item_text} FROM {source}"
    if rng.random() < 0.6:
        sql += f" WHERE {_SqlGen(rng, columns).boolean(depth)}"
    if aggregate and grouped:
        sql += " GROUP BY " + ", ".join(c for c, _t in grouped)
        if rng.random() < 0.4:
            sql += f" HAVING {gen.boolean(1)}"
    total = False
    if rng.random() < 0.85:
        keys = []
        for _ in range(rng.randint(0, 2)):
            if distinct or rng.random() < 0.4:
                keys.append(str(rng.randint(1, width)))
            else:
                keys.append(_sql_key(gen))
            if rng.random() < 0.4:
                keys[-1] += rng.choice([" DESC", " ASC", " desc"])
        keys += [str(i) + (" DESC" if rng.random() < 0.3 else "") for i in range(1, width + 1)]
        sql += " ORDER BY " + ", ".join(keys)
        total = True
        if rng.random() < 0.35:
            sql += f" LIMIT {rng.randint(0, 6)}" + (f" OFFSET {rng.randint(0, 4)}" if rng.random() < 0.5 else "")
    if rng.random() < 0.2:
        sql += ";"
    if rng.random() < 0.3:
        sql = sql.replace("SELECT", rng.choice(["select", "Select"]), 1).replace(" FROM ", rng.choice([" from ", " FROM\n  "]), 1)
    return sql, total


def _sql_big(rng, n_orders, n_customers):
    regions = ["north", "south", "east", "west", "central"]
    customers = {"columns": ["id", "name", "tier"],
                 "rows": [[i + 1, f"c{i + 1}", rng.choice(["gold", "silver", "bronze", None])]
                          for i in range(n_customers)]}
    orders = {"columns": ["id", "cust", "amount", "region"],
              "rows": [[i + 1, rng.randint(1, n_customers + 50), rng.randint(-20, 400) if rng.random() > 0.05 else None,
                        rng.choice(regions)] for i in range(n_orders)]}
    rng.shuffle(orders["rows"])
    return {"orders": orders, "customers": customers}


_SQL_EDGE_DB = {
    "p": {"columns": ["id", "n", "t"], "rows": [[1, 7, "x"], [2, None, "y"], [3, -7, None], [4, 0, "x"], [5, 2, "O'k"]]},
    "q": {"columns": ["id", "pid", "v"], "rows": [[10, 1, 5], [11, 1, None], [12, 3, 2], [13, 9, 1]]},
    "e": {"columns": ["id", "n"], "rows": []},
}

SQL_EDGE = [
    "SELECT n / 2, n % 3, -n % 3, n / 0, n % 0 FROM p ORDER BY id",
    "SELECT 7 / -2, -7 / 2, 7 % -3, -7 % -3, 2 + 3 * 4 - 10 / 3 % 2 FROM p WHERE id = 1",
    "SELECT COUNT(*), COUNT(n), SUM(n), MIN(n), MAX(n) FROM e",
    "SELECT COUNT(*) FROM p WHERE n > 100",
    "SELECT n, COUNT(*) FROM e GROUP BY n",
    "SELECT COUNT(*), COUNT(n), COUNT(DISTINCT t), SUM(DISTINCT n), MIN(t), MAX(t) FROM p",
    "SELECT n IN (7, NULL), n NOT IN (1, 2), NULL IN (1), n IN (0) FROM p ORDER BY id",
    "SELECT n BETWEEN 0 AND 7, n NOT BETWEEN -7 AND 0, n IS NULL, n IS NOT NULL, n IS 7 FROM p ORDER BY 1, 2, 3, 4, 5",
    "SELECT NULL AND 0, NULL AND 1, NULL OR 1, NULL OR 0, NOT NULL, NOT 0, NOT 5 FROM p WHERE id = 1",
    "SELECT 1 = 1 < 2, 2 < 1 = 0, NOT 1 = 2, 1 || 2 = 12 FROM p WHERE id = 1",
    "SELECT t || '-' || UPPER(t), LENGTH(t), LOWER('AbC'), COALESCE(t, 'none'), NULLIF(t, 'x') FROM p ORDER BY id",
    "SELECT CASE WHEN n > 0 THEN 'pos' WHEN n < 0 THEN 'neg' END AS sign, id FROM p ORDER BY sign, id",
    "SELECT t, COUNT(*) AS k FROM p GROUP BY t ORDER BY k DESC, t",
    "SELECT p.id, q.v FROM p LEFT JOIN q ON q.pid = p.id ORDER BY p.id, q.v DESC",
    "SELECT p.id, q.id FROM p JOIN q ON q.pid = p.id AND q.v > 1 ORDER BY 1, 2",
    "SELECT DISTINCT t FROM p ORDER BY t DESC",
    "SELECT id FROM p ORDER BY n, id LIMIT 2 OFFSET 1",
    "SELECT * FROM q WHERE v IS NOT NULL ORDER BY id LIMIT 10",
    "SELECT pid, SUM(v), COUNT(v) FROM q GROUP BY pid HAVING SUM(v) > 1 OR COUNT(*) > 1 ORDER BY pid",
    "select ID from p",
    "SELECT n FROM p GROUP BY t",
    "SELECT COUNT(*), n FROM p",
    "SELECT id FROM p WHERE COUNT(*) > 1",
    "SELECT SUM(COUNT(*)) FROM p",
    "SELECT id FROM p ORDER BY COUNT(*)",
    "SELECT id FROM p HAVING id > 1",
    "SELECT id FROM p, q",
    "SELECT id FROM p JOIN q ON q.pid = p.id",
    "SELECT x.id FROM p AS x JOIN p AS x ON 1 = 1",
    "SELECT p.n FROM p AS a",
    "SELECT n FROM missing",
    "SELECT n FROM p ORDER BY 4",
    "SELECT DISTINCT n FROM p ORDER BY id",
    "SELECT MAX(DISTINCT n) FROM p",
    "SELECT COALESCE(n) FROM p",
    "SELECT n FROM p LIMIT 1 + 1",
    "SELECT 'abc FROM p",
    "SELECT 12ab FROM p",
    "SELECT n FROM p WHERE n ! 3",
    "SELECT n AS FROM p",
    "SELECT * , n FROM p",
    "SELECT n FROM p WHERE n IN ()",
    "SELECT CASE n WHEN 7 THEN 1 END FROM p",
    "SELECT FOO(n) FROM p",
    "SELECT n FROM p WHERE",
    "SELECT n, t FROM p ORDER BY t, n;",
    "SELECT id, -n AS m FROM p ORDER BY m DESC, id",
    "SELECT p.id FROM p LEFT JOIN q ON q.pid = p.id WHERE q.id IS NULL ORDER BY 1",
]


def sqlmini_cases(seed):
    rng = random.Random(seed)
    shop = {"items": {"columns": ["id", "name", "price", "cat"],
                      "rows": [[1, "pen", 3, "office"], [2, "ink", None, "office"], [3, "mug", 8, "home"],
                               [4, "lamp", 25, "home"], [5, "tape", 3, None]]},
            "sales": {"columns": ["id", "item", "qty"], "rows": [[1, 1, 10], [2, 3, 2], [3, 1, 5], [4, 9, 1]]}}
    public = (
        case("join-group", [shop, "SELECT i.cat, COUNT(*) AS n, SUM(s.qty * i.price) AS revenue FROM sales s "
                                  "JOIN items i ON i.id = s.item GROUP BY i.cat ORDER BY revenue DESC"], sqlmini_oracle),
        case("nulls", [shop, "SELECT name, price / 2, price IS NULL, cat IN ('home', NULL) FROM items "
                             "ORDER BY cat DESC, name LIMIT 4"], sqlmini_oracle),
        case("invalid", [shop, "SELECT name, COUNT(*) FROM items"], sqlmini_oracle),
    )
    edge = tuple(case(f"edge-{i}", [_SQL_EDGE_DB, sql], sqlmini_oracle) for i, sql in enumerate(SQL_EDGE))
    seeded = []
    for i in range(36):
        db = _sql_db(rng)
        sql, _total = _sql_random_query(rng, depth=rng.randint(1, 3))
        seeded.append(case(f"seeded-{i}", [db, sql], sqlmini_oracle))
    # Each holdout group is one guest run whose check script must stay under 200 KB, so every large join gets
    # its own group. A nested-loop join of these tables exceeds the compute budget; an equality join does not.
    big = _sql_big(rng, 3500, 2500)
    join = (case("join-0", [big, "SELECT c.tier, COUNT(*) AS n, SUM(o.amount) AS total, MAX(o.amount) FROM orders o "
                                 "JOIN customers c ON o.cust = c.id WHERE o.amount > 10 GROUP BY c.tier "
                                 "ORDER BY total DESC, 1"], sqlmini_oracle),)
    other = _sql_big(rng, 3000, 2200)
    left = (case("left-0", [other, "SELECT o.region, COUNT(*), MIN(o.id) FROM orders o LEFT JOIN customers c "
                                   "ON c.id = o.cust WHERE c.id IS NULL GROUP BY o.region ORDER BY 2 DESC, 1"],
                 sqlmini_oracle),)
    mid = _sql_big(rng, 400, 300)
    mixed = (
        case("mixed-0", [mid, "SELECT o.id, c.name, o.amount FROM customers c JOIN orders o ON o.cust = c.id "
                              "AND o.amount >= 360 ORDER BY o.amount DESC, o.id LIMIT 15 OFFSET 3"], sqlmini_oracle),
        case("mixed-1", [mid, "SELECT DISTINCT region, amount % 7 FROM orders WHERE amount BETWEEN 100 AND 130 "
                              "ORDER BY 1, 2 DESC"], sqlmini_oracle),
    )
    return public, {"syntax-and-semantics": edge, "seeded-queries": tuple(seeded), "holdout-join": join,
                    "holdout-left-join": left, "holdout-mixed": mixed}


# ================================================================ rrule

RRULE_SPEC = """
Implement expand(rule, dtstart, after, n) in the supplied module: expand a recurrence rule, a strict subset of
the iCalendar RRULE of RFC 5545, as defined here. dtstart and after are local date-times written exactly
"YYYY-MM-DDTHH:MM:SS" (years 0001-9999, no time zone). n is an int, 1 <= n <= 500. Return a list of strings
of the same form: the first n occurrences of the rule that are >= after, in increasing order (fewer if the
rule ends). Raise ValueError if any argument or the rule is invalid.

Rule syntax. Parts NAME=VALUE joined by ";" with no spaces; names are uppercase, each appears at most once,
and FREQ is required. Integers are ASCII digit strings; where a sign is allowed it is an optional + or -.
  FREQ        YEARLY, MONTHLY, WEEKLY, DAILY or HOURLY
  INTERVAL    integer >= 1 (default 1)
  COUNT       integer >= 1                 UNTIL   YYYYMMDDTHHMMSS (a valid date-time)
  BYMONTH     list of 1..12                BYMONTHDAY  list of signed 1..31
  BYYEARDAY   list of signed 1..366        BYWEEKNO    list of signed 1..53
  BYDAY       list of [signed ordinal 1..53]WD, WD one of MO TU WE TH FR SA SU (e.g. MO, +2TU, -1FR)
  BYHOUR      list of 0..23                BYMINUTE    list of 0..59
  BYSETPOS    list of signed 1..366        WKST        a WD (default MO)
A list is one or more comma-separated items; repeated items are allowed and count once. Signed values are
never 0 (a negative value counts from the end). Also invalid: COUNT together with UNTIL; BYWEEKNO unless FREQ
is YEARLY; BYYEARDAY with FREQ MONTHLY, WEEKLY or DAILY; BYMONTHDAY with FREQ WEEKLY; a BYDAY ordinal unless
FREQ is MONTHLY or YEARLY, or with YEARLY together with BYWEEKNO; BYSETPOS without at least one of BYMONTH,
BYWEEKNO, BYYEARDAY, BYMONTHDAY, BYDAY, BYHOUR or BYMINUTE.

Periods. FREQ picks the period: a calendar year, a calendar month, a week (seven days starting on the WKST
weekday), a day, or an hour. Period 0 is the one containing dtstart; period k starts k*INTERVAL periods after
period 0 (counted in years, months, weeks, days or hours).

Candidate days of a period (for HOURLY: the hour's day) are its days that pass every filter present:
- BYMONTH: the day's month is listed.
- BYYEARDAY / BYMONTHDAY: the day is the n-th day of its year / month for a listed n (-1 is the last day).
- BYWEEKNO: weeks start on WKST. A week belongs to the calendar year that contains its fourth day, so week 1
  of a year is the week containing January 4 (with WKST=MO these are ISO 8601 weeks). The day passes if its
  week number w is listed, or w - W - 1 is listed, where W (52 or 53) is the number of weeks of the year its
  week belongs to. The days of a calendar year can thus lie in week 52 or 53 of the previous year or week 1 of
  the next one.
- BYDAY: the day passes if it matches any item. WD matches that weekday. nWD matches the n-th such weekday
  counted from the start (n > 0) or from the end (n < 0) of the day's month if FREQ is MONTHLY or FREQ is
  YEARLY with BYMONTH present, else of the day's year.
If none of BYWEEKNO, BYYEARDAY, BYMONTHDAY and BYDAY is present, dtstart supplies the day: YEARLY behaves as
if BYMONTHDAY were dtstart's day and, unless BYMONTH is present, BYMONTH dtstart's month; MONTHLY as if
BYMONTHDAY were dtstart's day; WEEKLY as if BYDAY were dtstart's weekday. (A day that does not exist, such
as February 30, simply never occurs.)

Times. For YEARLY to DAILY each candidate day gets every combination of a BYHOUR hour (default: dtstart's
hour) and a BYMINUTE minute (default: dtstart's minute). For HOURLY the time is the period's hour, kept only
if BYHOUR is absent or lists it, with every BYMINUTE minute (default: dtstart's minute). The second is always
dtstart's second.

Selection. The period's candidate set is these date-times in increasing order. BYSETPOS keeps only the listed
positions of that set (1 is the first, -1 the last; a position beyond the set selects nothing). The
occurrences are the kept date-times of periods 0, 1, 2, ... that are >= dtstart, in increasing order. COUNT
ends the rule after that many occurrences; UNTIL ends it before the first occurrence later than UNTIL. No
occurrence is later than 9999-12-31T23:59:59. dtstart itself occurs only if the rule produces it.

Scale. Hidden rules never go more than 2000 consecutive periods without a kept date-time (unless they have
ended), and a rule with COUNT reaches its last occurrence within 4000 periods. after may be thousands of years
later than dtstart for a rule without COUNT, and rules may run into year 9999. Use only the Python standard
library.
"""

_RR_FREQS = ("YEARLY", "MONTHLY", "WEEKLY", "DAILY", "HOURLY")
_RR_DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_RR_NAMES = frozenset({"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYMONTH", "BYMONTHDAY", "BYYEARDAY", "BYWEEKNO",
                       "BYDAY", "BYHOUR", "BYMINUTE", "BYSETPOS", "WKST"})
_RR_MAX_ORDINAL = 3652059  # 9999-12-31
_RR_STAMP = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})")
_RR_UNTIL = re.compile(r"([0-9]{4})([0-9]{2})([0-9]{2})T([0-9]{2})([0-9]{2})([0-9]{2})")
_RR_INT = re.compile(r"[+-]?[0-9]+")
_RR_DAY = re.compile(r"([+-]?[0-9]+)?(MO|TU|WE|TH|FR|SA|SU)")


def _rr_leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


_RR_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _rr_dim(y, m):
    return 29 if m == 2 and _rr_leap(y) else _RR_MONTH_DAYS[m - 1]


def _rr_ordinal(y, m, d):
    """Proleptic Gregorian day number (0001-01-01 is 1), valid for any integer year."""
    before = sum(_RR_MONTH_DAYS[:m - 1]) + (1 if m > 2 and _rr_leap(y) else 0)
    p = y - 1
    return p * 365 + p // 4 - p // 100 + p // 400 + before + d


def _rr_civil(ordinal):
    d = _dt.date.fromordinal(ordinal)
    return d.year, d.month, d.day


def _rr_moment(match, text):
    if not isinstance(text, str):
        raise ValueError("date-time must be a string")
    m = match.fullmatch(text)
    if not m:
        raise ValueError("bad date-time")
    y, mo, d, h, mi, s = map(int, m.groups())
    if not (1 <= y <= 9999 and 1 <= mo <= 12 and 1 <= d <= _rr_dim(y, mo) and h < 24 and mi < 60 and s < 60):
        raise ValueError("bad date-time")
    return (_rr_ordinal(y, mo, d), h, mi, s)


def _rr_ints(value, low, high, signed):
    out = []
    for item in value.split(","):
        if not _RR_INT.fullmatch(item) or (not signed and item[0] in "+-"):
            raise ValueError("bad list item")
        v = int(item)
        if not (low <= abs(v) <= high) or (signed and v == 0) or (not signed and v < low):
            raise ValueError("list value out of range")
        out.append(v)
    return sorted(set(out))


def _rr_parse(rule):
    if not isinstance(rule, str) or not rule:
        raise ValueError("empty rule")
    parts = {}
    for part in rule.split(";"):
        name, eq, value = part.partition("=")
        if not eq or name not in _RR_NAMES or name in parts or not value:
            raise ValueError("bad rule part")
        parts[name] = value
    if "FREQ" not in parts or parts["FREQ"] not in _RR_FREQS:
        raise ValueError("bad FREQ")
    r = {"freq": _RR_FREQS.index(parts["FREQ"]), "interval": 1, "count": None, "until": None, "wkst": 0}
    for key in ("INTERVAL", "COUNT"):
        if key in parts:
            if not parts[key].isascii() or not parts[key].isdigit() or int(parts[key]) < 1:
                raise ValueError("bad " + key)
            r[key.lower()] = int(parts[key])
    if "UNTIL" in parts:
        r["until"] = _rr_moment(_RR_UNTIL, parts["UNTIL"])
    if "WKST" in parts:
        if parts["WKST"] not in _RR_DAYS:
            raise ValueError("bad WKST")
        r["wkst"] = _RR_DAYS.index(parts["WKST"])
    spans = {"BYMONTH": (1, 12, False), "BYMONTHDAY": (1, 31, True), "BYYEARDAY": (1, 366, True),
             "BYWEEKNO": (1, 53, True), "BYHOUR": (0, 23, False), "BYMINUTE": (0, 59, False),
             "BYSETPOS": (1, 366, True)}
    for key, (low, high, signed) in spans.items():
        r[key.lower()] = _rr_ints(parts[key], low, high, signed) if key in parts else None
    plain, nth = set(), set()
    if "BYDAY" in parts:
        for item in parts["BYDAY"].split(","):
            m = _RR_DAY.fullmatch(item)
            if not m:
                raise ValueError("bad BYDAY item")
            wd = _RR_DAYS.index(m.group(2))
            if m.group(1) is None:
                plain.add(wd)
            else:
                k = int(m.group(1))
                if not 1 <= abs(k) <= 53:
                    raise ValueError("BYDAY ordinal out of range")
                nth.add((k, wd))
    r["byday"] = plain if "BYDAY" in parts else None
    r["bynday"] = nth
    freq = r["freq"]
    if r["count"] is not None and r["until"] is not None:
        raise ValueError("COUNT with UNTIL")
    if r["byweekno"] is not None and freq != 0:
        raise ValueError("BYWEEKNO needs YEARLY")
    if r["byyearday"] is not None and freq in (1, 2, 3):
        raise ValueError("BYYEARDAY not allowed here")
    if r["bymonthday"] is not None and freq == 2:
        raise ValueError("BYMONTHDAY not allowed with WEEKLY")
    if nth and (freq not in (0, 1) or r["byweekno"] is not None):
        raise ValueError("BYDAY ordinal not allowed here")
    if r["bysetpos"] is not None and all(r[k] is None for k in ("bymonth", "byweekno", "byyearday", "bymonthday",
                                                                 "byday", "byhour", "byminute")):
        raise ValueError("BYSETPOS needs another BY part")
    return r


class _RRule:
    def __init__(self, r, start):
        self.r, self.start = r, start
        d0, self.h0, self.m0, self.s0 = start
        self.d0 = d0
        self.y0, self.mo0, self.day0 = _rr_civil(d0)
        r = dict(r)
        if r["byweekno"] is None and r["byyearday"] is None and r["bymonthday"] is None and r["byday"] is None:
            if r["freq"] == 0:
                r["bymonthday"] = [self.day0]
                if r["bymonth"] is None:
                    r["bymonth"] = [self.mo0]
            elif r["freq"] == 1:
                r["bymonthday"] = [self.day0]
            elif r["freq"] == 2:
                r["byday"] = {(d0 + 6) % 7}
        self.f = r
        self.month_scope = r["freq"] == 1 or (r["freq"] == 0 and r["bymonth"] is not None)
        self.week_start0 = d0 - (((d0 + 6) % 7 - r["wkst"]) % 7)
        self._weekyear = {}

    def week1(self, year):
        jan4 = _rr_ordinal(year, 1, 4)
        return jan4 - (((jan4 + 6) % 7 - self.f["wkst"]) % 7)

    def weekno(self, ordinal):
        ws = ordinal - (((ordinal + 6) % 7 - self.f["wkst"]) % 7)
        year = _rr_civil(min(ws + 3, _RR_MAX_ORDINAL))[0] + (1 if ws + 3 > _RR_MAX_ORDINAL else 0)
        if year not in self._weekyear:
            self._weekyear[year] = (self.week1(year), (self.week1(year + 1) - self.week1(year)) // 7)
        first, weeks = self._weekyear[year]
        return (ws - first) // 7 + 1, weeks

    def day_ok(self, ordinal):
        f = self.f
        y, m, d = _rr_civil(ordinal)
        if f["bymonth"] is not None and m not in f["bymonth"]:
            return False
        if f["bymonthday"] is not None:
            dim = _rr_dim(y, m)
            if d not in f["bymonthday"] and d - dim - 1 not in f["bymonthday"]:
                return False
        if f["byyearday"] is not None:
            yd = ordinal - _rr_ordinal(y, 1, 1) + 1
            diy = 366 if _rr_leap(y) else 365
            if yd not in f["byyearday"] and yd - diy - 1 not in f["byyearday"]:
                return False
        if f["byweekno"] is not None:
            w, weeks = self.weekno(ordinal)
            if w not in f["byweekno"] and w - weeks - 1 not in f["byweekno"]:
                return False
        if f["byday"] is not None or f["bynday"]:
            wd = (ordinal + 6) % 7
            ok = f["byday"] is not None and wd in f["byday"]
            if not ok and f["bynday"]:
                if self.month_scope:
                    pos, length = d, _rr_dim(y, m)
                else:
                    pos, length = ordinal - _rr_ordinal(y, 1, 1) + 1, 366 if _rr_leap(y) else 365
                first, last = (pos - 1) // 7 + 1, -((length - pos) // 7 + 1)
                ok = (first, wd) in f["bynday"] or (last, wd) in f["bynday"]
            if not ok:
                return False
        return True

    def period(self, k):
        """(first day ordinal, list of day ordinals, fixed hour or None) of period k, or None past year 9999."""
        f, step = self.f, k * self.f["interval"]
        freq = f["freq"]
        if freq == 0:
            y = self.y0 + step
            if y > 9999:
                return None
            first = _rr_ordinal(y, 1, 1)
            if f["bymonth"] is not None:
                days = [o for mo in f["bymonth"] for o in range(_rr_ordinal(y, mo, 1), _rr_ordinal(y, mo, 1) +
                                                                 _rr_dim(y, mo))]
            else:
                days = list(range(first, _rr_ordinal(y + 1, 1, 1)))
            return first, days, None
        if freq == 1:
            index = self.y0 * 12 + self.mo0 - 1 + step
            y, mo = divmod(index, 12)
            if y > 9999:
                return None
            first = _rr_ordinal(y, mo + 1, 1)
            return first, list(range(first, first + _rr_dim(y, mo + 1))), None
        if freq == 2:
            first = self.week_start0 + 7 * step
            if first > _RR_MAX_ORDINAL:
                return None
            return first, [o for o in range(first, first + 7) if o <= _RR_MAX_ORDINAL], None
        if freq == 3:
            first = self.d0 + step
            return (first, [first], None) if first <= _RR_MAX_ORDINAL else None
        hour = self.d0 * 24 + self.h0 + step
        day, h = divmod(hour, 24)
        return (day, [day], h) if day <= _RR_MAX_ORDINAL else None

    def candidates(self, k):
        got = self.period(k)
        if got is None:
            return None
        first, days, fixed = got
        f = self.f
        minutes = f["byminute"] if f["byminute"] is not None else [self.m0]
        if fixed is None:
            hours = f["byhour"] if f["byhour"] is not None else [self.h0]
        elif f["byhour"] is None or fixed in f["byhour"]:
            hours = [fixed]
        else:
            hours = []
        out = [(o, h, mi, self.s0) for o in sorted(days) if self.day_ok(o) for h in hours for mi in minutes] \
            if hours else []
        if f["bysetpos"] is not None:
            picked = set()
            for pos in f["bysetpos"]:
                index = pos - 1 if pos > 0 else len(out) + pos
                if 0 <= index < len(out):
                    picked.add(out[index])
            out = sorted(picked)
        return first, out

    def first_period(self, after):
        """Index of the period containing after (0 if after precedes period 0)."""
        f = self.f
        d, h = after[0], after[1]
        y, mo, _day = _rr_civil(d)
        units = (y - self.y0, (y * 12 + mo) - (self.y0 * 12 + self.mo0), (d - self.week_start0) // 7, d - self.d0,
                 (d * 24 + h) - (self.d0 * 24 + self.h0))[f["freq"]]
        return max(0, units // f["interval"])

    def run(self, after, n, max_gap=None):
        f = self.f
        k = 0 if f["count"] is not None else self.first_period(max(after, self.start))
        emitted, out, gap = 0, [], 0
        self.periods = k
        while len(out) < n:
            got = self.candidates(k)
            if got is None:
                break
            first, items = got
            if f["until"] is not None and (first, 0, 0, 0) > f["until"]:
                break
            kept = [t for t in items if t >= self.start]
            if kept:
                gap = 0
            else:
                gap += 1
                if max_gap is not None and gap > max_gap:
                    raise OverflowError("rule exceeds the stated gap")
            for t in kept:
                if f["until"] is not None and t > f["until"]:
                    return out
                emitted += 1
                if f["count"] is not None and emitted > f["count"]:
                    return out
                if t >= after:
                    out.append(t)
                    if len(out) == n:
                        return out
            k += 1
            self.periods = k
        return out


def _rr_format(t):
    y, m, d = _rr_civil(t[0])
    return f"{y:04d}-{m:02d}-{d:02d}T{t[1]:02d}:{t[2]:02d}:{t[3]:02d}"


def rrule_oracle(rule, dtstart, after, n, max_gap=None):
    start, low = _rr_moment(_RR_STAMP, dtstart), _rr_moment(_RR_STAMP, after)
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 500:
        raise ValueError("bad n")
    return [_rr_format(t) for t in _RRule(_rr_parse(rule), start).run(low, n, max_gap)]


# ---------------------------------------------------------------- rrule generators


def _rr_stamp(rng, y_low, y_high):
    y, m = rng.randint(y_low, y_high), rng.randint(1, 12)
    return f"{y:04d}-{m:02d}-{rng.randint(1, _rr_dim(y, m)):02d}T{rng.randint(0, 23):02d}:" \
           f"{rng.choice([0, 0, 15, 30, rng.randint(0, 59)]):02d}:{rng.choice([0, 0, rng.randint(0, 59)]):02d}"


def _rr_list(rng, low, high, k, signed=False, plus=False):
    items = rng.sample(range(low, high + 1), k=min(k, high - low + 1))
    out = []
    for v in items:
        if signed and rng.random() < 0.35:
            v = -v
        out.append(("+" if plus and v > 0 and rng.random() < 0.2 else "") + str(v))
    return ",".join(out)


def _rr_days(rng, k, ordinals=None):
    days = rng.sample(_RR_DAYS, k=k)
    if ordinals is None:
        return ",".join(days)
    return ",".join(f"{rng.choice(ordinals)}{d}" for d in days)


def _rr_random_rule(rng, allow_weekno_edges=False):
    """A valid rule in the shapes the contract describes; plain and ordinal BYDAY items are never mixed."""
    freq = rng.choices(_RR_FREQS, weights=(26, 26, 20, 17, 11))[0]
    parts = [f"FREQ={freq}"]
    r = rng.random()
    if freq == "YEARLY":
        if r < 0.15:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(1, 3))}")
            parts.append(f"BYMONTHDAY={_rr_list(rng, 1, 31, rng.randint(1, 3), signed=True)}")
        elif r < 0.32:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(1, 4))}")
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 2), ['1', '2', '-1', '+3', '4', '-2', '5'])}")
        elif r < 0.44:
            parts.append(f"BYYEARDAY={_rr_list(rng, 1, 366, rng.randint(1, 4), signed=True, plus=True)}")
        elif r < 0.6:
            top = 53 if allow_weekno_edges else 51
            parts.append(f"BYWEEKNO={_rr_list(rng, 1, top, rng.randint(1, 3), signed=True)}")
            if rng.random() < 0.8:
                parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 3))}")
        elif r < 0.72:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 2), ['1', '10', '20', '-1', '-5', '26', '52', '53', '-53'])}")
        elif r < 0.84:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(1, 3))}")
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 5))}")
            parts.append(f"BYSETPOS={_rr_list(rng, 1, 6, rng.randint(1, 2), signed=True)}")
        elif r < 0.92:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(1, 3))}")
        if rng.random() < 0.15:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(2, 6))}") if not any(
                x.startswith("BYMONTH=") for x in parts) and not any(x.startswith("BYWEEKNO") for x in parts) else None
    elif freq == "MONTHLY":
        if r < 0.22:
            parts.append(f"BYMONTHDAY={_rr_list(rng, 1, 31, rng.randint(1, 4), signed=True)}")
        elif r < 0.44:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 3), ['1', '2', '3', '4', '5', '-1', '-2', '+1', '-5'])}")
        elif r < 0.62:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(2, 6))}")
            parts.append(f"BYSETPOS={_rr_list(rng, 1, 8, rng.randint(1, 3), signed=True)}")
        elif r < 0.74:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 2))}")
            parts.append(f"BYMONTHDAY={_rr_list(rng, 1, 31, rng.randint(1, 7), signed=True)}")
        elif r < 0.84:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 2))}")
        if rng.random() < 0.25:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(3, 8))}")
    elif freq == "WEEKLY":
        if r < 0.6:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 4))}")
        if rng.random() < 0.2:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(3, 9))}")
        if rng.random() < 0.15 and any(x.startswith("BYDAY") for x in parts):
            parts.append(f"BYSETPOS={_rr_list(rng, 1, 3, 1, signed=True)}")
    elif freq == "DAILY":
        if r < 0.3:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(1, 5))}")
        elif r < 0.45:
            parts.append(f"BYMONTHDAY={_rr_list(rng, 1, 31, rng.randint(2, 8), signed=True)}")
        elif r < 0.55:
            parts.append(f"BYMONTH={_rr_list(rng, 1, 12, rng.randint(2, 6))}")
    else:
        if r < 0.5:
            parts.append(f"BYHOUR={_rr_list(rng, 0, 23, rng.randint(1, 6))}")
        if rng.random() < 0.25:
            parts.append(f"BYDAY={_rr_days(rng, rng.randint(2, 5))}")
        if rng.random() < 0.12:
            parts.append(f"BYYEARDAY={_rr_list(rng, 1, 366, rng.randint(20, 60), signed=True)}")
    if freq != "HOURLY" and rng.random() < 0.3:
        parts.append(f"BYHOUR={_rr_list(rng, 0, 23, rng.randint(1, 3))}")
    if rng.random() < 0.25:
        parts.append(f"BYMINUTE={_rr_list(rng, 0, 59, rng.randint(1, 3))}")
    if freq in ("DAILY", "HOURLY") and rng.random() < 0.2 and not any(x.startswith("BYSETPOS") for x in parts) \
            and any(x.startswith(("BYHOUR", "BYMINUTE")) for x in parts):
        parts.append(f"BYSETPOS={_rr_list(rng, 1, 4, rng.randint(1, 2), signed=True)}")
    if rng.random() < 0.5:
        top = {"YEARLY": 3, "MONTHLY": 7, "WEEKLY": 5, "DAILY": 12, "HOURLY": 40}[freq]
        parts.append(f"INTERVAL={rng.randint(1, top)}")
    if rng.random() < 0.3:
        parts.append(f"WKST={rng.choice(_RR_DAYS)}")
    return parts


def _rr_random_case(rng, far=False, weekno_edges=False):
    """(rule, dtstart, after, n) satisfying the contract's scale promises."""
    for _ in range(400):
        parts = _rr_random_rule(rng, weekno_edges)
        dtstart = _rr_stamp(rng, 1950, 2100)
        end = rng.random()
        if not far and end < 0.3:
            parts.append(f"COUNT={rng.randint(2, 40)}")
        elif end < 0.55:
            y = int(dtstart[:4]) + rng.randint(0, 40) if not far else rng.randint(4000, 9999)
            u = _rr_stamp(rng, min(y, 9999), min(y, 9999)).replace("-", "").replace(":", "")
            parts.append(f"UNTIL={u}")
        rng.shuffle(parts)
        rule = ";".join(parts)
        if far:
            after = _rr_stamp(rng, 3000, 9999)
        else:
            after = rng.choice([_rr_stamp(rng, 1900, int(dtstart[:4])), dtstart,
                                _rr_stamp(rng, int(dtstart[:4]), int(dtstart[:4]) + 6)])
        n = rng.randint(3, 25)
        try:
            r = _rr_parse(rule)
            engine = _RRule(r, _rr_moment(_RR_STAMP, dtstart))
            if r["count"] is not None:
                engine.run(engine.start, r["count"], max_gap=2000)
                if engine.periods > 4000:
                    continue
            got = engine.run(_rr_moment(_RR_STAMP, after), n, max_gap=2000)
        except (ValueError, OverflowError):
            continue
        if got or rng.random() < 0.1:
            return rule, dtstart, after, n
    raise RuntimeError("no rule found")


RRULE_INVALID = [
    ("", "2026-01-01T00:00:00"), ("INTERVAL=2", "2026-01-01T00:00:00"), ("FREQ=MINUTELY", "2026-01-01T00:00:00"),
    ("FREQ=DAILY;", "2026-01-01T00:00:00"), ("freq=DAILY", "2026-01-01T00:00:00"),
    ("FREQ=DAILY;FREQ=DAILY", "2026-01-01T00:00:00"), ("FREQ=DAILY;INTERVAL=0", "2026-01-01T00:00:00"),
    ("FREQ=DAILY;INTERVAL=+2", "2026-01-01T00:00:00"), ("FREQ=DAILY;COUNT=3;UNTIL=20270101T000000", "2026-01-01T00:00:00"),
    ("FREQ=DAILY;UNTIL=20270101", "2026-01-01T00:00:00"), ("FREQ=DAILY;UNTIL=20270230T000000", "2026-01-01T00:00:00"),
    ("FREQ=MONTHLY;BYWEEKNO=3", "2026-01-01T00:00:00"), ("FREQ=MONTHLY;BYYEARDAY=3", "2026-01-01T00:00:00"),
    ("FREQ=WEEKLY;BYMONTHDAY=3", "2026-01-01T00:00:00"), ("FREQ=WEEKLY;BYDAY=1MO", "2026-01-01T00:00:00"),
    ("FREQ=YEARLY;BYWEEKNO=3;BYDAY=1MO", "2026-01-01T00:00:00"), ("FREQ=DAILY;BYSETPOS=1", "2026-01-01T00:00:00"),
    ("FREQ=MONTHLY;BYMONTHDAY=0", "2026-01-01T00:00:00"), ("FREQ=MONTHLY;BYMONTHDAY=32", "2026-01-01T00:00:00"),
    ("FREQ=YEARLY;BYMONTH=-1", "2026-01-01T00:00:00"), ("FREQ=YEARLY;BYMONTH=13", "2026-01-01T00:00:00"),
    ("FREQ=DAILY;BYHOUR=24", "2026-01-01T00:00:00"), ("FREQ=DAILY;BYMINUTE=1,,2", "2026-01-01T00:00:00"),
    ("FREQ=MONTHLY;BYDAY=0MO", "2026-01-01T00:00:00"), ("FREQ=MONTHLY;BYDAY=54MO", "2026-01-01T00:00:00"),
    ("FREQ=MONTHLY;BYDAY=MON", "2026-01-01T00:00:00"), ("FREQ=WEEKLY;WKST=mo", "2026-01-01T00:00:00"),
    ("FREQ=DAILY;BYSECOND=5", "2026-01-01T00:00:00"), ("FREQ=DAILY;COUNT", "2026-01-01T00:00:00"),
    ("FREQ=DAILY; COUNT=2", "2026-01-01T00:00:00"), ("FREQ=YEARLY;BYYEARDAY=367", "2026-01-01T00:00:00"),
    ("FREQ=DAILY", "2026-02-29T00:00:00"), ("FREQ=DAILY", "2026-01-01 00:00:00"), ("FREQ=DAILY", "26-01-01T00:00:00"),
    ("FREQ=DAILY;BYYEARDAY=5", "2026-01-01T00:00:00"), ("FREQ=HOURLY;BYMINUTE=60", "2026-01-01T00:00:00"),
]

RRULE_EDGE = [
    ("FREQ=YEARLY", "2024-02-29T12:00:00", "2024-01-01T00:00:00", 3),
    ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1", "2023-01-10T07:00:00", "2023-01-01T00:00:00", 4),
    ("FREQ=MONTHLY;BYDAY=5MO", "2026-01-01T09:00:00", "2026-01-01T00:00:00", 5),
    ("FREQ=MONTHLY;BYDAY=MO,-1FR", "2026-03-01T09:00:00", "2026-03-01T00:00:00", 8),
    ("FREQ=YEARLY;BYDAY=53FR", "2000-01-01T00:00:00", "2000-01-01T00:00:00", 4),
    ("FREQ=YEARLY;BYDAY=-53MO,20MO", "2000-01-01T00:00:00", "2000-01-01T00:00:00", 6),
    ("FREQ=YEARLY;BYYEARDAY=366,-366", "2023-06-01T00:00:00", "2023-01-01T00:00:00", 4),
    ("FREQ=YEARLY;BYWEEKNO=53;BYDAY=TH", "2015-01-01T10:00:00", "2015-01-01T00:00:00", 4),
    ("FREQ=YEARLY;BYWEEKNO=1,-1;BYDAY=SU;WKST=SU", "2018-06-01T08:00:00", "2018-06-01T00:00:00", 8),
    ("FREQ=YEARLY;BYWEEKNO=-52;BYDAY=MO,SU", "2019-01-01T08:00:00", "2019-01-01T00:00:00", 8),
    ("FREQ=YEARLY;BYWEEKNO=52;WKST=TH", "2020-03-01T00:00:00", "2020-12-20T00:00:00", 9),
    ("FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=9", "2026-01-01T09:00:00", "2026-01-01T00:00:00", 3),
    ("FREQ=MONTHLY;BYMONTHDAY=13;BYDAY=FR", "2026-01-01T09:00:00", "2026-01-01T00:00:00", 3),
    ("FREQ=DAILY;BYHOUR=9,9,17;BYMINUTE=30;BYSETPOS=-1,1,5", "2026-05-05T12:00:00", "2026-05-05T00:00:00", 4),
    ("FREQ=DAILY;COUNT=3", "2026-05-05T12:00:00", "2026-05-06T12:00:00", 5),
    ("FREQ=DAILY;COUNT=3", "2026-05-05T12:00:00", "2026-05-08T00:00:00", 5),
    ("FREQ=DAILY;UNTIL=20260507T120000", "2026-05-05T12:00:00", "2000-01-01T00:00:00", 9),
    ("FREQ=DAILY;UNTIL=20200101T000000", "2026-05-05T12:00:00", "2000-01-01T00:00:00", 9),
    ("FREQ=MONTHLY;BYMONTHDAY=1;COUNT=2", "2026-05-05T12:00:00", "2000-01-01T00:00:00", 9),
    ("FREQ=WEEKLY;BYDAY=FR,SA,SU", "9999-12-20T23:00:00", "9999-12-25T00:00:00", 9),
    ("FREQ=WEEKLY;INTERVAL=3;WKST=WE", "2026-12-06T06:06:06", "2026-12-06T06:06:06", 3),
    ("FREQ=HOURLY;INTERVAL=7;BYYEARDAY=1,-1;BYMINUTE=5,0", "2025-12-30T22:10:00", "2025-12-30T00:00:00", 9),
    ("FREQ=YEARLY;BYMONTH=1;BYDAY=MO;BYSETPOS=-1,2;BYHOUR=8,20", "2026-01-01T00:00:00", "2026-01-01T00:00:00", 6),
    ("FREQ=MONTHLY;INTERVAL=13;BYMONTHDAY=31,-31", "2026-01-31T00:00:00", "2026-01-31T00:00:00", 6),
    ("FREQ=HOURLY;INTERVAL=25;BYHOUR=0", "2026-01-01T03:00:00", "2026-01-01T00:00:00", 4),
]


def rrule_cases(seed):
    rng = random.Random(seed)
    public = (
        case("last-friday", ["FREQ=MONTHLY;BYDAY=-1FR;COUNT=4", "2026-01-01T09:00:00", "2026-01-01T00:00:00", 10],
             rrule_oracle),
        case("biweekly", ["FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,SU;WKST=SU", "1997-08-05T09:00:00",
                          "1997-08-01T00:00:00", 4], rrule_oracle),
        case("invalid", ["FREQ=WEEKLY;BYMONTHDAY=3", "2026-01-01T00:00:00", "2026-01-01T00:00:00", 4], rrule_oracle),
    )
    edge = [case(f"edge-{i}", list(args), rrule_oracle) for i, args in enumerate(RRULE_EDGE)]
    edge += [case(f"invalid-{i}", [rule, start, start, 3], rrule_oracle) for i, (rule, start) in enumerate(RRULE_INVALID)]
    edge += [case("bad-n", ["FREQ=DAILY", "2026-01-01T00:00:00", "2026-01-01T00:00:00", 0], rrule_oracle),
             case("bad-after", ["FREQ=DAILY", "2026-01-01T00:00:00", "2026-13-01T00:00:00", 2], rrule_oracle)]
    seeded = tuple(case(f"seeded-{i}", list(_rr_random_case(rng)), rrule_oracle) for i in range(40))
    far = tuple(case(f"far-{i}", list(_rr_random_case(rng, far=True)), rrule_oracle) for i in range(14))
    weeks = []
    for i in range(10):
        wkst = _RR_DAYS[i % 7]
        nums = rng.sample([1, 2, 52, 53, -1, -2, -52, -53, 26], k=rng.randint(1, 3))
        rule = f"FREQ=YEARLY;BYWEEKNO={','.join(map(str, nums))};WKST={wkst}"
        if rng.random() < 0.7:
            rule += f";BYDAY={_rr_days(rng, rng.randint(1, 3))}"
        start = f"{rng.randint(1990, 2030)}-01-0{rng.randint(1, 9)}T08:00:00"
        weeks.append(case(f"weeks-{i}", [rule, start, start, rng.randint(15, 30)], rrule_oracle))
    return public, {"syntax-and-edges": tuple(edge), "seeded-rules": seeded, "holdout-far": far,
                    "holdout-weeks": tuple(weeks)}


# ================================================================ perft

PERFT_SPEC = """
Implement perft(fen, depth) in the supplied module: count the leaves of the legal-move tree of a chess
position under the standard rules of movement (no draw rules: the fifty-move rule, repetition and
insufficient material end nothing). fen is a position in Forsyth-Edwards Notation and depth an int with
0 <= depth <= 5. Return {"nodes": N, "captures": C, "en_passant": E, "castles": K, "promotions": P,
"checks": X, "checkmates": M}: N is the number of sequences of exactly depth legal moves from the position
(1 for depth 0), and each other counter counts the sequences whose last move is a capture (en passant
included), an en passant capture, a castling move, a promotion, gives check, or gives checkmate. With depth 0
every counter but nodes is 0. Raise ValueError for an invalid fen or depth.

FEN: six fields separated by single spaces: placement, side to move, castling, en passant, halfmove clock,
fullmove number. Nothing else (no leading or trailing space).
- Placement: ranks 8 down to 1 separated by "/"; each rank lists files a to h with KQRBNP (white), kqrbnp
  (black) and the digits 1-8 for runs of empty squares; each rank covers exactly 8 files and no two digits
  are adjacent. Each side has exactly one king. No pawn stands on rank 1 or rank 8.
- Side to move: w or b. The side not to move must not be in check.
- Castling: "-" or one or more of K, Q, k, q in this order without repeats. K needs the white king on e1 and a
  white rook on h1; Q the white king on e1 and a white rook on a1; k and q likewise with black on e8, h8, a8.
- En passant: "-" or the square a pawn of the side not to move just skipped with a double step: a square on
  rank 6 if white is to move (rank 3 if black is), which is empty, whose square behind (rank 7, resp. 2) is
  empty, and whose square in front (rank 5, resp. 4) holds a pawn of the side not to move. It may be given
  even if no en passant capture is possible.
- Halfmove clock: digits, any value. Fullmove number: digits, value at least 1.

Moves. Pieces move as usual: rook, bishop and queen slide until blocked, knight jumps, king steps, pawn
steps forward one square to an empty square, two from its starting rank through two empty squares, and
captures diagonally forward. A pawn reaching the last rank promotes to a queen, rook, bishop or knight (four
moves, each counted as a promotion; a capturing promotion is also a capture). En passant: right after an
enemy pawn's double step past a square, a pawn that attacks that square may move there, capturing the pawn
that stepped (at the root, the fen's en passant square plays this role). Castling moves the king two squares
toward a rook and that rook to the square the king crossed; it needs the right, every square between king and
rook empty, and the king not in check and not crossing or landing on an attacked square. A king move ends
both rights of its side; a move from or a capture on a1, h1, a8 or h8 ends the right that uses that corner.
A move is legal only if the mover's own king is not attacked afterwards. A move gives check if the opponent's
king is then attacked, and checkmate if the opponent then also has no legal move.

Hidden checks cover every rule above and invalid fens, and include positions with up to 10,000 leaves at the
requested depth. Use only the Python standard library.
"""

_PF_ORTH, _PF_DIAG = ((0, 1), (1, 0), (0, -1), (-1, 0)), ((1, 1), (1, -1), (-1, 1), (-1, -1))


def _pf_tables():
    def ok(f, r):
        return 0 <= f < 8 and 0 <= r < 8
    knight, king, rays = [], [], []
    for sq in range(64):
        f, r = sq % 8, sq // 8
        knight.append([(r + dr) * 8 + f + df for df, dr in ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1),
                                                            (-2, 1), (-1, 2)) if ok(f + df, r + dr)])
        king.append([(r + dr) * 8 + f + df for df in (-1, 0, 1) for dr in (-1, 0, 1)
                     if (df or dr) and ok(f + df, r + dr)])
        lines = []
        for df, dr in _PF_ORTH + _PF_DIAG:
            line, ff, rr = [], f + df, r + dr
            while ok(ff, rr):
                line.append(rr * 8 + ff)
                ff, rr = ff + df, rr + dr
            lines.append(line)
        rays.append(lines)
    return knight, king, rays


_PF_KNIGHT, _PF_KING, _PF_RAYS = _pf_tables()
_PF_CORNER_RIGHT = {7: 1, 0: 2, 63: 4, 56: 8}  # h1 K, a1 Q, h8 k, a8 q


def _pf_attacked(board, sq, by_white):
    """Is sq attacked by the given side?"""
    f = sq % 8
    if by_white:
        knight, king, rook, bishop, queen = "N", "K", "R", "B", "Q"
        if sq >= 8:
            if f > 0 and board[sq - 9] == "P":
                return True
            if f < 7 and board[sq - 7] == "P":
                return True
    else:
        knight, king, rook, bishop, queen = "n", "k", "r", "b", "q"
        if sq < 56:
            if f > 0 and board[sq + 7] == "p":
                return True
            if f < 7 and board[sq + 9] == "p":
                return True
    for t in _PF_KNIGHT[sq]:
        if board[t] == knight:
            return True
    for t in _PF_KING[sq]:
        if board[t] == king:
            return True
    rays = _PF_RAYS[sq]
    for i in range(8):
        slider = rook if i < 4 else bishop
        for t in rays[i]:
            piece = board[t]
            if piece != ".":
                if piece == slider or piece == queen:
                    return True
                break
    return False


class _PfPosition:
    __slots__ = ("board", "white", "rights", "ep", "kings")

    def __init__(self, board, white, rights, ep, kings):
        self.board, self.white, self.rights, self.ep, self.kings = board, white, rights, ep, kings

    def in_check(self):
        return _pf_attacked(self.board, self.kings[0 if self.white else 1], not self.white)

    def pseudo(self):
        """Pseudo-legal moves (from, to, promotion, kind) with kind 0 normal, 1 en passant, 2 castle."""
        board, white, moves = self.board, self.white, []
        own = str.isupper if white else str.islower
        for sq in range(64):
            piece = board[sq]
            if piece == "." or not own(piece):
                continue
            kind = piece.upper()
            if kind == "P":
                step, start, last = (8, 1, 7) if white else (-8, 6, 0)
                f, r = sq % 8, sq // 8
                t = sq + step
                if board[t] == ".":
                    if t // 8 == last:
                        moves.extend((sq, t, p, 0) for p in "QRBN")
                    else:
                        moves.append((sq, t, None, 0))
                        if r == start and board[t + step] == ".":
                            moves.append((sq, t + step, None, 0))
                for df in (-1, 1):
                    if 0 <= f + df < 8:
                        t = sq + step + df
                        target = board[t]
                        if target != "." and not own(target):
                            if t // 8 == last:
                                moves.extend((sq, t, p, 0) for p in "QRBN")
                            else:
                                moves.append((sq, t, None, 0))
                        elif t == self.ep:
                            moves.append((sq, t, None, 1))
            elif kind == "N" or kind == "K":
                for t in (_PF_KNIGHT if kind == "N" else _PF_KING)[sq]:
                    target = board[t]
                    if target == "." or not own(target):
                        moves.append((sq, t, None, 0))
            else:
                rays = _PF_RAYS[sq]
                for i in (range(4) if kind == "R" else range(4, 8) if kind == "B" else range(8)):
                    for t in rays[i]:
                        target = board[t]
                        if target == ".":
                            moves.append((sq, t, None, 0))
                        else:
                            if not own(target):
                                moves.append((sq, t, None, 0))
                            break
        rights, enemy = self.rights, not white
        if white and rights & 3 and self.kings[0] == 4 and not _pf_attacked(board, 4, enemy):
            if rights & 1 and board[5] == board[6] == "." and not _pf_attacked(board, 5, enemy) \
                    and not _pf_attacked(board, 6, enemy):
                moves.append((4, 6, None, 2))
            if rights & 2 and board[3] == board[2] == board[1] == "." and not _pf_attacked(board, 3, enemy) \
                    and not _pf_attacked(board, 2, enemy):
                moves.append((4, 2, None, 2))
        if not white and rights & 12 and self.kings[1] == 60 and not _pf_attacked(board, 60, enemy):
            if rights & 4 and board[61] == board[62] == "." and not _pf_attacked(board, 61, enemy) \
                    and not _pf_attacked(board, 62, enemy):
                moves.append((60, 62, None, 2))
            if rights & 8 and board[59] == board[58] == board[57] == "." and not _pf_attacked(board, 59, enemy) \
                    and not _pf_attacked(board, 58, enemy):
                moves.append((60, 58, None, 2))
        return moves

    def play(self, move):
        """The position after a pseudo-legal move, or None if it leaves the mover's king attacked."""
        a, b, promo, kind = move
        board = self.board[:]
        piece = board[a]
        board[a] = "."
        board[b] = (promo if self.white else promo.lower()) if promo else piece
        if kind == 1:
            board[b - 8 if self.white else b + 8] = "."
        elif kind == 2:
            if b == a + 2:
                board[a + 1], board[a + 3] = board[a + 3], "."
            else:
                board[a - 1], board[a - 4] = board[a - 4], "."
        kings = self.kings
        if piece in "Kk":
            kings = (b, kings[1]) if self.white else (kings[0], b)
        if _pf_attacked(board, kings[0 if self.white else 1], not self.white):
            return None
        rights = self.rights
        if rights:
            if piece == "K":
                rights &= ~3
            elif piece == "k":
                rights &= ~12
            rights &= ~(_PF_CORNER_RIGHT.get(a, 0) | _PF_CORNER_RIGHT.get(b, 0))
        ep = -1
        if piece in "Pp" and abs(b - a) == 16:
            ep = (a + b) // 2
        return _PfPosition(board, not self.white, rights, ep, kings)

    def legal(self):
        out = []
        for m in self.pseudo():
            nxt = self.play(m)
            if nxt is not None:
                out.append((m, nxt))
        return out

    def has_move(self):
        for m in self.pseudo():
            if self.play(m) is not None:
                return True
        return False


def _pf_square(name):
    if len(name) != 2 or name[0] not in "abcdefgh" or name[1] not in "12345678":
        raise ValueError("bad square")
    return (int(name[1]) - 1) * 8 + "abcdefgh".index(name[0])


def _pf_parse(fen):
    if not isinstance(fen, str):
        raise ValueError("fen must be a string")
    fields = fen.split(" ")
    if len(fields) != 6:
        raise ValueError("fen needs six fields")
    placement, side, castling, ep, half, full = fields
    ranks = placement.split("/")
    if len(ranks) != 8:
        raise ValueError("placement needs eight ranks")
    board = ["."] * 64
    for i, text in enumerate(ranks):
        r, f, digit = 7 - i, 0, False
        if not text:
            raise ValueError("empty rank")
        for ch in text:
            if ch in "12345678":
                if digit:
                    raise ValueError("adjacent digits")
                f += int(ch)
                digit = True
            elif ch in "KQRBNPkqrbnp":
                if f >= 8:
                    raise ValueError("rank too long")
                board[r * 8 + f] = ch
                f += 1
                digit = False
            else:
                raise ValueError("bad placement character")
            if f > 8:
                raise ValueError("rank too long")
        if f != 8:
            raise ValueError("rank must cover eight files")
    if board.count("K") != 1 or board.count("k") != 1:
        raise ValueError("each side needs exactly one king")
    if any(board[sq] in "Pp" for sq in list(range(8)) + list(range(56, 64))):
        raise ValueError("pawn on the first or last rank")
    if side not in ("w", "b"):
        raise ValueError("bad side to move")
    white = side == "w"
    rights = 0
    if castling != "-":
        order = "KQkq"
        last = -1
        for ch in castling:
            i = order.find(ch)
            if i <= last:
                raise ValueError("bad castling field")
            last = i
            rights |= 1 << i
        if not castling:
            raise ValueError("bad castling field")
        needs = {1: (4, "K", 7, "R"), 2: (4, "K", 0, "R"), 4: (60, "k", 63, "r"), 8: (60, "k", 56, "r")}
        for bit, (ks, kp, rs, rp) in needs.items():
            if rights & bit and (board[ks] != kp or board[rs] != rp):
                raise ValueError("castling right without king and rook at home")
    ep_sq = -1
    if ep != "-":
        ep_sq = _pf_square(ep)
        rank, behind, front, pawn = (5, 8, -8, "p") if white else (2, -8, 8, "P")
        if ep_sq // 8 != rank or board[ep_sq] != "." or board[ep_sq + behind] != "." or board[ep_sq + front] != pawn:
            raise ValueError("bad en passant square")
    if not half.isascii() or not half.isdigit() or not full.isascii() or not full.isdigit() or int(full) < 1:
        raise ValueError("bad move counters")
    kings = (board.index("K"), board.index("k"))
    pos = _PfPosition(board, white, rights, ep_sq, kings)
    if _pf_attacked(board, kings[1 if white else 0], white):
        raise ValueError("the side not to move is in check")
    return pos


def _pf_count(pos, depth, stats):
    if depth == 1:
        for (_a, b, promo, kind), nxt in pos.legal():
            stats[0] += 1
            if kind == 1:
                stats[1] += 1
                stats[2] += 1
            elif pos.board[b] != ".":
                stats[1] += 1
            if kind == 2:
                stats[3] += 1
            if promo:
                stats[4] += 1
            if nxt.in_check():
                stats[5] += 1
                if not nxt.has_move():
                    stats[6] += 1
        return
    for _m, nxt in pos.legal():
        _pf_count(nxt, depth - 1, stats)


def perft_oracle(fen, depth):
    if not isinstance(depth, int) or isinstance(depth, bool) or not 0 <= depth <= 5:
        raise ValueError("bad depth")
    pos = _pf_parse(fen)
    stats = [0] * 7
    if depth == 0:
        stats[0] = 1
    else:
        _pf_count(pos, depth, stats)
    return dict(zip(("nodes", "captures", "en_passant", "castles", "promotions", "checks", "checkmates"), stats,
                    strict=True))


# ---------------------------------------------------------------- perft generators

PERFT_BASES = (
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
    "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
    "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    "4k3/1P6/8/8/8/8/6p1/4K3 w - - 0 1",
    "r3k3/8/8/2pP4/8/8/8/4K2R w Kq c6 0 1",
    "8/8/8/K2pP2r/8/8/8/7k w - d6 0 1",
)


def _pf_fen(pos, half=0, full=1):
    rows = []
    for r in range(7, -1, -1):
        row, run = "", 0
        for f in range(8):
            piece = pos.board[r * 8 + f]
            if piece == ".":
                run += 1
            else:
                row += (str(run) if run else "") + piece
                run = 0
        rows.append(row + (str(run) if run else ""))
    rights = "".join(ch for bit, ch in ((1, "K"), (2, "Q"), (4, "k"), (8, "q")) if pos.rights & bit) or "-"
    ep = "-" if pos.ep < 0 else "abcdefgh"[pos.ep % 8] + str(pos.ep // 8 + 1)
    return f"{'/'.join(rows)} {'w' if pos.white else 'b'} {rights} {ep} {half} {full}"


def _pf_flip(fen):
    """The colour-mirrored position: same tree statistics, different fen."""
    placement, side, castling, ep, half, full = fen.split(" ")
    placement = "/".join(reversed(placement.split("/"))).swapcase()
    castling = "-" if castling == "-" else "".join(sorted(castling.swapcase(), key="KQkq".index))
    ep = "-" if ep == "-" else ep[0] + str(9 - int(ep[1]))
    return f"{placement} {'b' if side == 'w' else 'w'} {castling} {ep} {half} {full}"


def _pf_random(rng, cap, low=200):
    """A position from random legal play and the largest depth whose tree has at most cap leaves."""
    while True:
        pos = _pf_parse(rng.choice(PERFT_BASES))
        plies = rng.randint(1, 24)
        for _ in range(plies):
            moves = pos.legal()
            if not moves:
                break
            # Prefer pawn double steps and captures a little so en passant and promotions show up.
            weighted = [mv for mv in moves if mv[0][3] or abs(mv[0][1] - mv[0][0]) == 16 or pos.board[mv[0][1]] != "."]
            pos = rng.choice(weighted if weighted and rng.random() < 0.3 else moves)[1]
        fen = _pf_fen(pos, rng.randint(0, 40), rng.randint(1, 60))
        best = None
        for depth in range(1, 6):
            nodes = perft_oracle(fen, depth)["nodes"]
            if nodes > cap:
                break
            best = depth
            if nodes == 0:
                break
        if best is not None and perft_oracle(fen, best)["nodes"] >= min(low, cap // 4) or rng.random() < 0.05:
            return fen, best or 1


PERFT_INVALID = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1 ",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR  w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1",
    "rnbqkbnr/pppppppp/9/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/pppppppp/44/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/ppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/ppppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNX w KQkq - 0 1",
    "rnbqqbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQ - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBKKBNR w kq - 0 1",
    "rnbqkbnP/pppppppp/8/8/8/8/PPPPPPP1/RNBQKBNR w KQq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w QK - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KKq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBN1 w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQ1BNR w kq - 0 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e3 0 1",
    "rnbqkbnr/pppp1ppp/8/4p3/8/8/PPPPPPPP/RNBQKBNR w KQkq e3 0 2",
    "rnbqkbnr/pppp1ppp/8/8/4p3/8/PPPPPPPP/RNBQKBNR w KQkq e6 0 2",
    "rnbqkbnr/pppp1ppp/8/4p3/8/8/PPPPPPPP/RNBQKBNR w KQkq e9 0 2",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - -1 1",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 0",
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 +1",
    "4k3/8/8/8/8/8/4R3/4K3 w - - 0 1",
    "4k3/8/8/8/8/8/8/4K3 w - - 0 1 extra",
    "4k3/8/8/8/8/8/8/4K3 w",
    "rnbqkbnr/pppp1ppp/8/4p3/8/8/PPPPPPPP/RNBQKBNR w KQkq E6 0 2",
]

PERFT_EDGE = [
    ("8/8/8/K2pP2r/8/8/8/7k w - d6 0 1", 1),      # en passant would expose the king along the rank
    ("8/8/8/2k5/3Pp3/8/8/4K3 b - d3 0 1", 1),      # en passant captures the checking pawn
    ("8/8/3k4/8/2pP4/8/8/3RK3 b - d3 0 1", 1),     # en passant on the rook's file: the capturing pawn blocks it
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1),
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 2),
    ("2r1k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1),     # c1 attacked: no queenside castle
    ("1r2k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1),     # only b1 attacked: queenside castle allowed
    ("4k3/8/8/8/8/8/8/R3K2r w Q - 0 1", 1),        # in check: no castling
    ("r3k2r/8/8/8/8/8/8/R3K2R b kq - 0 1", 2),
    ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", 2),
    ("4k3/1P6/8/8/8/8/8/4K3 w - - 0 1", 1),
    ("n3k3/1P6/8/8/8/8/8/4K3 w - - 0 1", 2),
    ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", 1),          # stalemate: no legal move
    ("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", 1),          # checkmated: no legal move
    ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", 1),       # back-rank mate in one
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 0),
    ("4k2r/8/8/8/8/8/8/4K2R w Kk - 0 1", 2),
    ("r3k2r/p6p/8/B7/1pp1p3/3b4/P6P/R3K2R w KQkq - 0 1", 2),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 2),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 2),
]


def perft_cases(seed):
    rng = random.Random(seed)
    public = (
        case("start-d2", ["rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 2], perft_oracle),
        case("castle-ep", ["r3k2r/8/8/2pP4/8/8/8/R3K2R w KQkq c6 0 1", 2], perft_oracle),
        case("invalid", ["rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e3 0 1", 1], perft_oracle),
    )
    rules = [case(f"rule-{i}", [fen, depth], perft_oracle) for i, (fen, depth) in enumerate(PERFT_EDGE)]
    rules += [case(f"invalid-{i}", [fen, 1], perft_oracle) for i, fen in enumerate(PERFT_INVALID)]
    rules += [case("bad-depth", ["4k3/8/8/8/8/8/8/4K3 w - - 0 1", 6], perft_oracle),
              case("bool-depth", ["4k3/8/8/8/8/8/8/4K3 w - - 0 1", True], perft_oracle)]
    seeded = tuple(case(f"seeded-{i}", list(_pf_random(rng, 1200)), perft_oracle) for i in range(16))
    # Published positions, colour-mirrored (same statistics, different fen). Each group is one guest run, and a
    # straightforward generator costs about 1e5 instructions per leaf, so a group stays near 12,000 leaves.
    deep_a = (case("deep-0", [_pf_flip(PERFT_BASES[3]), 3], perft_oracle),
              case("deep-1", [_pf_flip(PERFT_BASES[2]), 3], perft_oracle))
    deep_b = (case("deep-2", [_pf_flip(PERFT_BASES[1]), 2], perft_oracle),
              case("deep-3", [_pf_flip(PERFT_BASES[4]), 2], perft_oracle),
              case("deep-4", [_pf_flip(PERFT_BASES[5]), 2], perft_oracle),
              case("deep-5", [_pf_flip(PERFT_BASES[0]), 3], perft_oracle))
    wide = tuple(case(f"wide-{i}", list(_pf_random(rng, 9000, 4000)), perft_oracle) for i in range(1))
    return public, {"rules-and-invalid": tuple(rules), "seeded-positions": seeded, "holdout-deep-a": deep_a,
                    "holdout-deep-b": deep_b, "holdout-wide": wide}


# ================================================================ hm

HM_SPEC = """
Implement infer(source) in the supplied module: the principal type of a closed expression of a small ML-like
language under Hindley-Milner inference with let-polymorphism. Return the type as a string in the canonical
form below. Raise ValueError for a syntax error, an unbound variable, or an expression that has no type.

Lexical rules. Whitespace is space, tab and newline. Integer literals are ASCII digit strings; a literal
directly followed by a letter, _ or ' is a syntax error. Identifiers are a lowercase
letter a-z or _ followed by any of a-z A-Z 0-9 _ ' and must not be a keyword. Keywords: let rec in fun if
then else true false. Symbols: ( ) [ ] , ; -> :: + - * < = && ||. Anything else is a syntax error.

Grammar, from loosest to tightest:
  expr  := let x p ... = expr in expr  |  let rec f p p ... = expr in expr  |  fun p p ... -> expr
         | if expr then expr else expr  |  or
  or    := or || and  | and              and   := and && cmp | cmp
  cmp   := cons < cons | cons = cons | cons      (non-associative: a < b < c is a syntax error)
  cons  := add :: cons | add                     add   := add + mul | add - mul | mul
  mul   := mul * app | app                       app   := app atom | atom      (application)
  atom  := integer | true | false | x | ( ) | ( expr ) | ( expr , expr ) | [ ] | [ expr ; ... ; expr ]
x, f and p are identifiers. The parameters p of one let or fun are distinct; let rec needs at least one; a
plain let may have none. A let, fun or if cannot be an operand or an argument without parentheses
(f fun x -> x and 1 + if c then 2 else 3 are syntax errors). Pairs have exactly two components and lists
have no trailing ";". There is no unary minus.

Types: int, bool, unit, t list, t1 * t2 and t1 -> t2.
- An integer literal is int, true and false are bool, ( ) is unit, [ ] is 'a list for a fresh 'a.
- + - * take two ints and give int; < and = take two ints and give bool; && and || take two bools and give
  bool; e1 :: e2 needs e2 : t list where e1 : t and gives t list. A list literal's elements share one type
  t and it is t list; ( e1 , e2 ) is t1 * t2. if needs a bool condition and two branches of one type.
- fun p1 ... pn -> e is t1 -> ... -> tn -> t where the parameters are monomorphic in e. Application needs
  a function whose parameter type equals the argument's type.
- let x p1 ... pn = e1 in e2 means let x = fun p1 ... pn -> e1 in e2 (just let x = e1 in e2 for n = 0); x is
  generalized over every type variable of e1's type that is not free in the types of the enclosing
  environment, and every use of x in e2 instantiates those variables afresh.
- let rec f p1 ... pn = e1 in e2: f is monomorphic while typing fun p1 ... pn -> e1 (it is visible there,
  shadowed by a parameter of the same name), and its type is then generalized for e2 as for let.
- Inner bindings shadow outer ones. The initial environment holds fst : 'a * 'b -> 'a, snd : 'a * 'b -> 'b,
  hd : 'a list -> 'a, tl : 'a list -> 'a list and null : 'a list -> bool, each polymorphic.
- Unification includes the occurs check: no type equals a larger type containing it.

Canonical form. list binds tightest, then *, then -> (right-associative). Parenthesize a * or -> type that
is the argument of list or an operand of *, and a -> type on the left of ->; no other parentheses. Write
"t list", "t1 * t2" and "t1 -> t2" with single spaces. Type variables are named 'a, 'b, ..., 'z, 'a1, 'b1,
..., 'z1, 'a2, ... in order of first appearance, reading the text left to right.

Scale: hidden programs have up to 8000 tokens; their syntax trees are at most 30 levels deep.
Use only the Python standard library.
"""

_HM_KEYWORDS = frozenset("let rec in fun if then else true false".split())
_HM_SYMBOLS = ("->", "::", "&&", "||", "(", ")", "[", "]", ",", ";", "+", "-", "*", "<", "=")


def _hm_tokens(source):
    if not isinstance(source, str):
        raise ValueError("source must be a string")
    out, i, n = [], 0, len(source)
    while i < n:
        ch = source[i]
        if ch in " \t\n":
            i += 1
        elif "0" <= ch <= "9":
            j = i
            while j < n and "0" <= source[j] <= "9":
                j += 1
            if j < n and (source[j].isascii() and source[j].isalpha() or source[j] in "_'"):
                raise ValueError("bad integer literal")
            out.append(("int", int(source[i:j])))
            i = j
        elif "a" <= ch <= "z" or ch == "_":
            j = i + 1
            while j < n and (source[j].isascii() and (source[j].isalnum()) or source[j] in "_'"):
                j += 1
            word = source[i:j]
            out.append(("kw", word) if word in _HM_KEYWORDS else ("id", word))
            i = j
        else:
            for sym in _HM_SYMBOLS:
                if source.startswith(sym, i):
                    out.append(("sym", sym))
                    i += len(sym)
                    break
            else:
                raise ValueError("bad character")
    out.append(("end", None))
    return out


class _HmParser:
    def __init__(self, source):
        self.toks, self.i = _hm_tokens(source), 0

    def peek(self, k=0):
        return self.toks[self.i + k]

    def take(self):
        tok = self.toks[self.i]
        self.i += 1
        return tok

    def accept(self, kind, value=None):
        tok = self.toks[self.i]
        if tok[0] == kind and (value is None or tok[1] == value):
            self.i += 1
            return True
        return False

    def expect(self, kind, value=None):
        tok = self.take()
        if tok[0] != kind or (value is not None and tok[1] != value):
            raise ValueError("syntax error")
        return tok[1]

    def program(self):
        node = self.expr()
        self.expect("end")
        return node

    def params(self):
        out = []
        while self.peek()[0] == "id":
            out.append(self.take()[1])
        if len(set(out)) != len(out):
            raise ValueError("repeated parameter")
        return out

    def expr(self):
        if self.accept("kw", "let"):
            rec = self.accept("kw", "rec")
            name = self.expect("id")
            ps = self.params()
            if rec and not ps:
                raise ValueError("let rec needs a parameter")
            self.expect("sym", "=")
            bound = self.expr()
            self.expect("kw", "in")
            body = self.expr()
            if ps:
                bound = ("fun", ps, bound)
            return ("letrec" if rec else "let", name, bound, body)
        if self.accept("kw", "fun"):
            ps = self.params()
            if not ps:
                raise ValueError("fun needs a parameter")
            self.expect("sym", "->")
            return ("fun", ps, self.expr())
        if self.accept("kw", "if"):
            c = self.expr()
            self.expect("kw", "then")
            a = self.expr()
            self.expect("kw", "else")
            return ("if", c, a, self.expr())
        return self.binary(0)

    _LEVELS = (("||",), ("&&",), ("<", "="), ("::",), ("+", "-"), ("*",))

    def binary(self, level):
        if level == 6:
            return self.app()
        ops = self._LEVELS[level]
        if level == 3:  # :: is right-associative
            left = self.binary(4)
            if self.accept("sym", "::"):
                return ("op", "::", left, self.binary(3))
            return left
        if level == 2:  # comparisons are non-associative
            left = self.binary(3)
            tok = self.peek()
            if tok[0] == "sym" and tok[1] in ops:
                self.take()
                node = ("op", tok[1], left, self.binary(3))
                nxt = self.peek()
                if nxt[0] == "sym" and nxt[1] in ops:
                    raise ValueError("comparisons do not associate")
                return node
            return left
        left = self.binary(level + 1)
        while True:
            tok = self.peek()
            if tok[0] == "sym" and tok[1] in ops:
                self.take()
                left = ("op", tok[1], left, self.binary(level + 1))
            else:
                return left

    def starts_atom(self):
        kind, value = self.peek()
        return kind in ("int", "id") or (kind == "kw" and value in ("true", "false")) or \
            (kind == "sym" and value in ("(", "["))

    def app(self):
        node = self.atom()
        while self.starts_atom():
            node = ("app", node, self.atom())
        return node

    def atom(self):
        kind, value = self.take()
        if kind == "int":
            return ("int",)
        if kind == "kw" and value in ("true", "false"):
            return ("bool",)
        if kind == "id":
            return ("var", value)
        if kind == "sym" and value == "(":
            if self.accept("sym", ")"):
                return ("unit",)
            first = self.expr()
            if self.accept("sym", ","):
                second = self.expr()
                self.expect("sym", ")")
                return ("pair", first, second)
            self.expect("sym", ")")
            return first
        if kind == "sym" and value == "[":
            if self.accept("sym", "]"):
                return ("nil",)
            items = [self.expr()]
            while self.accept("sym", ";"):
                items.append(self.expr())
            self.expect("sym", "]")
            return ("list", items)
        raise ValueError("syntax error")


class _HmVar:
    __slots__ = ("ref", "level")

    def __init__(self, level):
        self.ref, self.level = None, level


_HM_GENERIC = 1 << 30


def _hm_prune(t):
    while isinstance(t, _HmVar) and t.ref is not None:
        t = t.ref
    return t


class _HmInfer:
    level = 0

    def instantiate(self, t, mapping):
        t = _hm_prune(t)
        if isinstance(t, _HmVar):
            if t.level == _HM_GENERIC:
                if t not in mapping:
                    mapping[t] = _HmVar(self.level)
                return mapping[t]
            return t
        if isinstance(t, str):
            return t
        return (t[0],) + tuple(self.instantiate(x, mapping) for x in t[1:])

    def occurs_adjust(self, v, t):
        t = _hm_prune(t)
        if t is v:
            raise ValueError("occurs check")
        if isinstance(t, _HmVar):
            if t.level > v.level:
                t.level = v.level
        elif not isinstance(t, str):
            for x in t[1:]:
                self.occurs_adjust(v, x)

    def unify(self, x, y):
        x, y = _hm_prune(x), _hm_prune(y)
        if x is y:
            return
        if isinstance(x, _HmVar):
            self.occurs_adjust(x, y)
            x.ref = y
            return
        if isinstance(y, _HmVar):
            self.unify(y, x)
            return
        if isinstance(x, str) or isinstance(y, str):
            if x != y:
                raise ValueError("type mismatch")
            return
        if x[0] != y[0] or len(x) != len(y):
            raise ValueError("type mismatch")
        for a, b in zip(x[1:], y[1:], strict=True):
            self.unify(a, b)

    def generalize(self, t, level):
        t = _hm_prune(t)
        if isinstance(t, _HmVar):
            if t.level > level:
                t.level = _HM_GENERIC
        elif not isinstance(t, str):
            for x in t[1:]:
                self.generalize(x, level)

    def infer(self, node, env, level):
        self.level = level
        kind = node[0]
        if kind == "int":
            return "int"
        if kind == "bool":
            return "bool"
        if kind == "unit":
            return "unit"
        if kind == "nil":
            return ("list", _HmVar(level))
        if kind == "var":
            if node[1] in env:
                t = env[node[1]]
            elif node[1] in ("fst", "snd", "hd", "tl", "null"):
                t = self._base(node[1])
            else:
                raise ValueError("unbound variable")
            self.level = level
            return self.instantiate(t, {})
        if kind == "fun":
            inner = dict(env)
            params = []
            for p in node[1]:
                v = _HmVar(level)
                inner[p] = v
                params.append(v)
            result = self.infer(node[2], inner, level)
            for v in reversed(params):
                result = ("arrow", v, result)
            return result
        if kind == "app":
            f = self.infer(node[1], env, level)
            a = self.infer(node[2], env, level)
            r = _HmVar(level)
            self.unify(f, ("arrow", a, r))
            return r
        if kind == "let":
            t = self.infer(node[2], env, level + 1)
            self.generalize(t, level)
            inner = dict(env)
            inner[node[1]] = t
            return self.infer(node[3], inner, level)
        if kind == "letrec":
            v = _HmVar(level + 1)
            inner = dict(env)
            inner[node[1]] = v
            t = self.infer(node[2], inner, level + 1)
            self.unify(v, t)
            self.generalize(v, level)
            outer = dict(env)
            outer[node[1]] = v
            return self.infer(node[3], outer, level)
        if kind == "if":
            self.unify(self.infer(node[1], env, level), "bool")
            a = self.infer(node[2], env, level)
            self.unify(a, self.infer(node[3], env, level))
            return a
        if kind == "pair":
            return ("pair", self.infer(node[1], env, level), self.infer(node[2], env, level))
        if kind == "list":
            t = _HmVar(level)
            for item in node[1]:
                self.unify(t, self.infer(item, env, level))
            return ("list", t)
        op, left, right = node[1], node[2], node[3]
        a, b = self.infer(left, env, level), self.infer(right, env, level)
        if op == "::":
            self.unify(("list", a), b)
            return b
        if op in ("&&", "||"):
            self.unify(a, "bool")
            self.unify(b, "bool")
            return "bool"
        self.unify(a, "int")
        self.unify(b, "int")
        return "bool" if op in ("<", "=") else "int"

    def _base(self, name):
        a, b = _HmVar(_HM_GENERIC), _HmVar(_HM_GENERIC)
        return {"fst": ("arrow", ("pair", a, b), a), "snd": ("arrow", ("pair", a, b), b),
                "hd": ("arrow", ("list", a), a), "tl": ("arrow", ("list", a), ("list", a)),
                "null": ("arrow", ("list", a), "bool")}[name]


def _hm_show(t):
    names = {}

    def name(v):
        if v not in names:
            i = len(names)
            names[v] = "'" + chr(97 + i % 26) + (str(i // 26) if i >= 26 else "")
        return names[v]

    def show(t, ctx):
        t = _hm_prune(t)
        if isinstance(t, _HmVar):
            return name(t)
        if isinstance(t, str):
            return t
        if t[0] == "list":
            return show(t[1], "list") + " list"
        if t[0] == "pair":
            text = show(t[1], "pair") + " * " + show(t[2], "pair")
            return f"({text})" if ctx in ("pair", "list") else text
        text = show(t[1], "left") + " -> " + show(t[2], "top")
        return f"({text})" if ctx in ("left", "pair", "list") else text

    return show(t, "top")


def hm_oracle(source):
    tree = _HmParser(source).program()
    return _hm_show(_HmInfer().infer(tree, {}, 0))


# ---------------------------------------------------------------- hm generators

_HM_NAMES = ("x", "y", "z", "f", "g", "h", "xs", "ys", "a", "b", "k", "v", "w", "p", "q", "n", "acc", "x'", "_t",
             "go", "fn2")
_HM_PREC = {"||": 1, "&&": 2, "<": 3, "=": 3, "::": 4, "+": 5, "-": 5, "*": 6}


def _hm_text(node, rng=None, need=0):
    """Source text with the parentheses the grammar needs (and, with rng, a few redundant ones)."""
    kind = node[0]
    if kind in ("let", "letrec", "fun", "if"):
        level = 0
        if kind == "fun":
            text = f"fun {' '.join(node[1])} -> {_hm_text(node[2], rng)}"
        elif kind == "if":
            text = f"if {_hm_text(node[1], rng)} then {_hm_text(node[2], rng)} else {_hm_text(node[3], rng)}"
        else:
            head = "let rec" if kind == "letrec" else "let"
            params = "".join(" " + q for q in node[2])
            text = f"{head} {node[1]}{params} = {_hm_text(node[3], rng)} in {_hm_text(node[4], rng)}"
    elif kind == "op":
        level = _HM_PREC[node[1]]
        if node[1] == "::":
            left, right = _hm_text(node[2], rng, level + 1), _hm_text(node[3], rng, level)
        elif level == 3:
            left, right = _hm_text(node[2], rng, level + 1), _hm_text(node[3], rng, level + 1)
        else:
            left, right = _hm_text(node[2], rng, level), _hm_text(node[3], rng, level + 1)
        text = f"{left} {node[1]} {right}"
    elif kind == "app":
        level = 7
        text = f"{_hm_text(node[1], rng, 7)} {_hm_text(node[2], rng, 8)}"
    else:
        level = 8
        if kind == "int":
            text = str(node[1])
        elif kind in ("bool", "var"):
            text = node[1]
        elif kind == "unit":
            text = "()"
        elif kind == "nil":
            text = "[]"
        elif kind == "pair":
            text = f"({_hm_text(node[1], rng)}, {_hm_text(node[2], rng)})"
        else:
            text = "[" + "; ".join(_hm_text(x, rng) for x in node[1]) + "]"
    if level < need or (rng is not None and level < 8 and rng.random() < 0.08):
        return f"({text})"
    return text


def _hm_depth(node):
    kids = [x for x in node[1:] if isinstance(x, tuple)] + [y for x in node[1:] if isinstance(x, list)
                                                            for y in x if isinstance(y, tuple)]
    return 1 + max((_hm_depth(k) for k in kids), default=0)


def _hm_gen(rng, depth, scope):
    names = list(scope) + ["fst", "snd", "hd", "tl", "null"]
    if depth <= 0 or rng.random() < 0.18:
        r = rng.random()
        if r < 0.55 and names:
            return ("var", rng.choice(names if rng.random() < 0.85 else names + ["zz"]))
        if r < 0.75:
            return ("int", rng.randint(0, 99))
        if r < 0.87:
            return ("bool", rng.choice(["true", "false"]))
        return ("nil",) if r < 0.95 else ("unit",)
    r = rng.random()
    sub = depth - 1
    if r < 0.17:
        params = rng.sample(_HM_NAMES, k=rng.randint(1, 3))
        return ("fun", params, _hm_gen(rng, sub, scope + params))
    if r < 0.40:
        node = _hm_gen(rng, sub, scope)
        for _ in range(rng.randint(1, 2)):
            node = ("app", node, _hm_gen(rng, sub, scope))
        return node
    if r < 0.53:
        name = rng.choice(_HM_NAMES)
        params = rng.sample(_HM_NAMES, k=rng.randint(0, 2))
        bound = _hm_gen(rng, sub, scope + params)
        return ("let", name, params, bound, _hm_gen(rng, sub, scope + [name]))
    if r < 0.60:
        name = rng.choice(_HM_NAMES)
        params = rng.sample([q for q in _HM_NAMES if q != name], k=rng.randint(1, 2))
        bound = ("if", ("app", ("var", "null"), ("var", params[-1])) if rng.random() < 0.6 else _hm_gen(rng, 0, params),
                 _hm_gen(rng, sub - 1, scope + params + [name]), _hm_gen(rng, sub - 1, scope + params + [name]))
        return ("letrec", name, params, bound, _hm_gen(rng, sub, scope + [name]))
    if r < 0.66:
        return ("if", _hm_gen(rng, sub, scope), _hm_gen(rng, sub, scope), _hm_gen(rng, sub, scope))
    if r < 0.78:
        return ("op", rng.choice(["+", "-", "*", "<", "=", "&&", "||", "::", "::"]), _hm_gen(rng, sub, scope),
                _hm_gen(rng, sub, scope))
    if r < 0.89:
        return ("pair", _hm_gen(rng, sub, scope), _hm_gen(rng, sub, scope))
    return ("list", [_hm_gen(rng, sub, scope) for _ in range(rng.randint(1, 3))])


_HM_TVARS = ("A", "B", "C")


def _hm_rtype(rng, depth=2):
    r = rng.random()
    if depth <= 0 or r < 0.35:
        return rng.choice(("int", "bool", "unit", "A", "B", "C", "A"))
    if r < 0.55:
        return ("list", _hm_rtype(rng, depth - 1))
    if r < 0.75:
        return ("pair", _hm_rtype(rng, depth - 1), _hm_rtype(rng, depth - 1))
    return ("arrow", _hm_rtype(rng, depth - 1), _hm_rtype(rng, depth - 1))


def _hm_typed(rng, target, env, depth):
    """A term of the simple type target over env (name -> simple type; A, B, C are opaque base types)."""
    fresh = lambda: rng.choice([q for q in _HM_NAMES if q not in env] or list(_HM_NAMES))  # noqa: E731
    have = [n for n, t in env.items() if t == target]
    if have and (depth <= 0 or rng.random() < 0.3):
        return ("var", rng.choice(have))
    producers = [n for n, t in env.items() if isinstance(t, tuple) and t[0] == "arrow" and t[2] == target]
    if depth <= 0:
        if target == "int":
            return ("int", rng.randint(0, 99))
        if target == "bool":
            return ("bool", rng.choice(("true", "false")))
        if target == "unit":
            return ("unit",)
        if isinstance(target, tuple) and target[0] == "list":
            return ("nil",)
        if have:
            return ("var", rng.choice(have))
    r, sub = rng.random(), depth - 1
    if r < 0.12 and depth > 0:
        other = _hm_rtype(rng, 1)
        name = fresh()
        bound = _hm_typed(rng, other, env, sub)
        return ("let", name, [], bound, _hm_typed(rng, target, {**env, name: other}, sub))
    if r < 0.2 and producers and depth > 0:
        f = rng.choice(producers)
        return ("app", ("var", f), _hm_typed(rng, env[f][1], env, sub))
    if r < 0.27 and depth > 0:
        other = _hm_rtype(rng, 1)
        return ("app", ("var", rng.choice(("fst", "fst", "snd"))) if False else ("var", "fst"),
                _hm_typed(rng, ("pair", target, other), env, sub))
    if r < 0.32 and depth > 0:
        return ("app", ("var", "hd"), _hm_typed(rng, ("list", target), env, sub))
    if r < 0.38 and depth > 0:
        return ("if", _hm_typed(rng, "bool", env, sub), _hm_typed(rng, target, env, sub),
                _hm_typed(rng, target, env, sub))
    if r < 0.43 and depth > 1:
        # a local polymorphic helper used at the target type
        name, x = fresh(), rng.choice(("x", "y", "v"))
        helper = rng.choice((("fun", [x], ("var", x)), ("fun", [x, "k"], ("var", x))))
        use = ("app", ("var", name), _hm_typed(rng, target, env, sub)) if len(helper[1]) == 1 else \
            ("app", ("app", ("var", name), _hm_typed(rng, target, env, sub)), ("int", 0))
        return ("let", name, [], helper, use)
    if target == "int":
        if r < 0.75:
            return ("op", rng.choice("+-*"), _hm_typed(rng, "int", env, sub), _hm_typed(rng, "int", env, sub))
        return ("int", rng.randint(0, 99))
    if target == "bool":
        if r < 0.6:
            return ("op", rng.choice(("<", "=")), _hm_typed(rng, "int", env, sub), _hm_typed(rng, "int", env, sub))
        if r < 0.75:
            return ("op", rng.choice(("&&", "||")), _hm_typed(rng, "bool", env, sub), _hm_typed(rng, "bool", env, sub))
        if r < 0.85:
            return ("app", ("var", "null"), _hm_typed(rng, ("list", _hm_rtype(rng, 1)), env, sub))
        return ("bool", rng.choice(("true", "false")))
    if target == "unit":
        return ("unit",)
    if isinstance(target, tuple):
        if target[0] == "list":
            if r < 0.6:
                return ("list", [_hm_typed(rng, target[1], env, sub) for _ in range(rng.randint(1, 3))])
            if r < 0.85:
                return ("op", "::", _hm_typed(rng, target[1], env, sub), _hm_typed(rng, target, env, sub))
            return ("app", ("var", "tl"), _hm_typed(rng, target, env, sub))
        if target[0] == "pair":
            return ("pair", _hm_typed(rng, target[1], env, sub), _hm_typed(rng, target[2], env, sub))
        params, t = [], target
        while isinstance(t, tuple) and t[0] == "arrow" and len(params) < 3 and (not params or rng.random() < 0.6):
            q = fresh() if rng.random() < 0.8 else rng.choice(_HM_NAMES)
            if q in params:
                break
            params.append((q, t[1]))
            t = t[2]
        inner = dict(env)
        for q, qt in params:
            inner[q] = qt
        return ("fun", [q for q, _ in params], _hm_typed(rng, t, inner, sub))
    if have:
        return ("var", rng.choice(have))
    # an opaque type with no variable of it: abstract over one
    return ("app", ("fun", ["w"], ("var", "w")), _hm_typed(rng, target, env, depth - 1)) if depth > 1 else ("var", "zz")


def _hm_mutate(rng, node):
    """Replace one random subterm by a small term of another shape (usually breaking the typing)."""
    paths = []

    def walk(n, path):
        paths.append(path)
        for i, kid in enumerate(n[1:], 1):
            if isinstance(kid, tuple):
                walk(kid, path + (i,))
            elif isinstance(kid, list):
                for j, item in enumerate(kid):
                    if isinstance(item, tuple):
                        walk(item, path + (i, j))

    walk(node, ())
    target = rng.choice(paths[1:] or paths)
    junk = rng.choice((("int", 7), ("bool", "true"), ("nil",), ("unit",), ("pair", ("int", 1), ("int", 2)),
                       ("fun", ["q"], ("app", ("var", "q"), ("var", "q"))), ("var", "missing")))

    def put(n, path):
        if not path:
            return junk
        i = path[0]
        if isinstance(n[i], list):
            items = list(n[i])
            items[path[1]] = put(items[path[1]], path[2:])
            return n[:i] + (items,) + n[i + 1:]
        return n[:i] + (put(n[i], path[1:]),) + n[i + 1:]

    return put(node, target)


def _hm_random(rng, typed_share=0.72):
    """A typable program from type-directed generation (an ill-typed mutation of one otherwise)."""
    while True:
        target = _hm_rtype(rng, rng.randint(1, 3))
        free = {}
        for v in _HM_TVARS:
            if rng.random() < 0.7:
                free[rng.choice([q for q in _HM_NAMES if q not in free])] = v
        body = _hm_typed(rng, target, free, rng.randint(3, 6))
        node = ("fun", list(free), body) if free else body
        if _hm_depth(node) > 24:
            continue
        typed = rng.random() < typed_share
        if not typed:
            node = _hm_mutate(rng, node)
        text = _hm_text(node, rng)
        if len(_hm_tokens(text)) < 14:
            continue
        try:
            result = hm_oracle(text)
        except ValueError:
            if not typed:
                return text
            continue
        if typed and len(result) <= 400:
            return text


HM_EDGE = [
    "fun f g x -> f x (g x)",
    "fun x -> let y = x in y",
    "fun x -> let f = fun y -> (x, y) in (f 1, f true)",
    "let rec f x = f x in f",
    "let rec len xs = if null xs then 0 else 1 + len (tl xs) in len",
    "let rec f f = f + 1 in f",
    "let hd = fun x -> x in hd [1]",
    "let x = 1 in let x = true in x",
    "fun x -> ((x, 1), [x])",
    "fun x -> fun y -> (x, (y, x))",
    "fun f -> (f, [f])",
    "[fun x -> x; fun y -> y + 1]",
    "1 + 2 * 3 :: 4 - 5 :: []",
    "1 < 2 && true || false = false",
    "1 = 2 || 3 < 4 && 5 = 5",
    "(fun x -> x) (fun y -> y) 3",
    "let pair x y = (x, y) in pair (pair 1 true) (pair [] ())",
    "let compose f g x = f (g x) in compose compose compose",
    "fun a b c d e f g h i j k l m n o p q r s t u v w x y z a' b' c' -> (z, (a', (b', c')))",
    "fun x'' _y y_' -> [(x'', _y); (x'', y_')]",
    "let rec map f xs = if null xs then [] else f (hd xs) :: map f (tl xs) in map (fun p -> fst p) [(1, true)]",
    "let id x = x in let twice f x = f (f x) in (twice id, twice (fun n -> n * 2) 5)",
    "fun p -> if fst p then snd p else (fun x -> x)",
    "  fun\tx\n->\n x ",
    "(())",
    "[[]; [[]]; [[[]]]]",
    "fun x -> x x",
    "(fun id -> (id 1, id true)) (fun x -> x)",
    "let rec f x = (f 1, f true) in f",
    "fun f -> f (f 1) true",
    "let rec g x = g in g",
    "1 < 2 < 3",
    "1 = 2 = true",
    "f fun x -> x",
    "1 + if true then 1 else 2",
    "(1, 2, 3)",
    "[1;]",
    "[1; true]",
    "fun x x -> x",
    "let f x x = x in f",
    "let rec f = 1 in f",
    "fun -> 1",
    "unknown",
    "12ab",
    "Fun x -> x",
    "let in = 1 in in",
    "let x = 1",
    "1 +",
    "()()",
    "- 1",
    "fun x -> x ;",
    "let rec f x = f in 1",
    "if 1 then 2 else 3",
    "fun x -> (x, x) :: [(1, true)]",
    "tl 1",
    "let x = 0x1 in x",
]


def _hm_wide(rng, count):
    """A flat list of lambdas of one shape with different spellings: thousands of tokens, a small type."""
    shapes = ["fun {a} {b} -> ({b}, {a})", "fun {a} {b} -> let {c} = {b} in ({c}, {a})",
              "fun {a} -> fun {b} -> (snd ({a}, {b}), fst ({a}, {b}))", "(fun {c} -> fun {a} {b} -> ({b}, {c} {a})) (fun {d} -> {d})"]
    items = []
    for _ in range(count):
        a, b, c, d = rng.sample(_HM_NAMES, 4)
        items.append(rng.choice(shapes).format(a=a, b=b, c=c, d=d))
    if rng.random() < 0.5:
        items.append("fun u v -> (v + 1, u)")
    return "[" + "; ".join(items) + "]"


def _hm_chain(rng, length):
    """let-chain of definitions that accept any argument, each later one using earlier ones at several types."""
    while True:
        names, parts = [f"d{i}" for i in range(length)], []
        for i, name in enumerate(names):
            prev = names[:i]
            r = rng.random()
            if not prev or r < 0.15:
                body = rng.choice(["fun x -> x", "fun x -> [x]", "fun x -> (x, 0)", "fun x -> (true, x)",
                                   "fun x -> fun k -> x"])
            elif r < 0.5:
                a, b = rng.choice(prev), rng.choice(prev)
                body = f"fun x -> {a} ({b} x)"
            elif r < 0.7:
                a = rng.choice(prev)
                body = f"fun x -> let y = {a} x in fst (y, {a} true)"
            elif r < 0.85:
                a, b = rng.choice(prev), rng.choice(prev)
                body = f"fun x -> snd ({a} 1, {b} x)"
            else:
                a = rng.choice(prev)
                body = f"fun x -> if null [{a} x] then {a} x else {a} x"
            parts.append(f"let {name} = {body} in")
        last = names[-1]
        mid = rng.choice(names[length // 2:])
        text = " ".join(parts) + f" ({last} [true], ({mid} (), {last}))"
        try:
            result = hm_oracle(text)
        except ValueError:
            continue
        if 30 <= len(result) <= 1500 and _hm_depth(_HmParser(text).program()) <= 30:
            return text


def hm_cases(seed):
    rng = random.Random(seed)
    public = (
        case("compose", ["let compose f g x = f (g x) in compose"], hm_oracle),
        case("let-poly", ["let id = fun x -> x in (id 1, id [true])"], hm_oracle),
        case("occurs", ["fun x -> x x"], hm_oracle),
    )
    edge = tuple(case(f"edge-{i}", [text], hm_oracle) for i, text in enumerate(HM_EDGE))
    seeded = tuple(case(f"seeded-{i}", [_hm_random(rng)], hm_oracle) for i in range(40))
    wide = (case("wide-0", [_hm_wide(rng, 300)], hm_oracle), case("wide-1", [_hm_wide(rng, 250)], hm_oracle))
    chains = tuple(case(f"chain-{i}", [_hm_chain(rng, rng.randint(16, 22))], hm_oracle) for i in range(3))
    k = rng.randint(24, 28)
    fs = [f"f{i}" for i in range(k)]
    nest = "x"
    for name in reversed(fs):
        nest = f"{name} ({nest})"
    big = (case("big-0", [f"fun {' '.join(fs)} x -> {nest}"], hm_oracle),
           case("big-1", ["fun " + " ".join(f"a{i}" for i in range(40)) + " -> [" +
                          "; ".join(f"(a{i}, a{39 - i})" for i in range(20)) + "]"], hm_oracle))
    return public, {"syntax-and-rules": edge, "seeded-programs": seeded, "holdout-wide": wide,
                    "holdout-chains": chains, "holdout-big-types": big}


# ================================================================ family table

FAMILIES = {
    "sheet": ("evaluate", "cells", SHEET_SPEC, sheet_cases),
    "sqlmini": ("run_query", "tables, sql", SQLMINI_SPEC, sqlmini_cases),
    "rrule": ("expand", "rule, dtstart, after, n", RRULE_SPEC, rrule_cases),
    "perft": ("perft", "fen, depth", PERFT_SPEC, perft_cases),
    "hm": ("infer", "source", HM_SPEC, hm_cases),
}
