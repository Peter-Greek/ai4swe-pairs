LIMIT = 10 ** 18
DIGITS = "0123456789"


def evaluate(expression):
    tokens = []
    i = 0
    while i < len(expression):
        ch = expression[i]
        if ch == " ":
            i += 1
        elif ch in DIGITS:
            j = i
            while j < len(expression) and expression[j] in DIGITS:
                j += 1
            tokens.append(int(expression[i:j]))
            i = j
        elif ch in "+-*/%^()":
            tokens.append(ch)
            i += 1
        else:
            raise ValueError("invalid character")
    pos = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else None

    def take():
        pos[0] += 1
        return tokens[pos[0] - 1]

    def expr():
        node = term()
        while peek() in ("+", "-"):
            node = (take(), node, term())
        return node

    def term():
        node = power()
        while peek() in ("*", "/", "%"):
            node = (take(), node, power())
        return node

    def power():
        base = unary()
        if peek() == "^":
            take()
            return ("^", base, power())
        return base

    def unary():
        if peek() in ("-", "+"):
            return ("neg" if take() == "-" else "pos", unary())
        return atom()

    def atom():
        token = peek()
        if isinstance(token, int):
            take()
            return ("lit", token)
        if token == "(":
            take()
            node = expr()
            if peek() != ")":
                raise ValueError("expected )")
            take()
            return node
        raise ValueError("expected operand")

    tree = expr()
    if pos[0] != len(tokens):
        raise ValueError("unexpected token")

    def bound(value):
        if value > LIMIT or value < -LIMIT:
            raise OverflowError("out of range")
        return value

    def run(node):
        tag = node[0]
        if tag == "lit":
            return bound(node[1])
        if tag == "neg":
            return -run(node[1])
        if tag == "pos":
            return run(node[1])
        left = run(node[1])
        right = run(node[2])
        if tag == "+":
            return bound(left + right)
        if tag == "-":
            return bound(left - right)
        if tag == "*":
            return bound(left * right)
        if tag in ("/", "%"):
            if right == 0:
                raise ZeroDivisionError("division by zero")
            quotient = abs(left) // abs(right)
            if (left < 0) != (right < 0):
                quotient = -quotient
            return bound(quotient) if tag == "/" else bound(left - quotient * right)
        if right < 0:
            raise ValueError("negative exponent")
        if left in (0, 1):
            return 1 if right == 0 else left
        if left == -1:
            return 1 if right % 2 == 0 else -1
        result = 1
        for _ in range(right):
            result = bound(result * left)
        return result

    return run(tree)
