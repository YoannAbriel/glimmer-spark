"""Restricted interpreter for two one-expression Python tasks. No exec or eval."""

import ast
import operator
import re


def expression(node, names, depth=0):
    if depth > 20:
        raise ValueError("too deep")

    def visit(x):
        return expression(x, names, depth + 1)

    if (
        isinstance(node, ast.Constant)
        and type(node.value) in (int, bool)
        and abs(node.value) < 10000
    ):
        return node.value
    if isinstance(node, ast.Name):
        return names[node.id]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and not node.keywords
        and len(node.args) == 2
    ):
        return {"max": max, "min": min}[node.func.id](*map(visit, node.args))
    if isinstance(node, ast.IfExp):
        return visit(node.body if visit(node.test) else node.orelse)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return visit(node.left) % visit(node.right)
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        ops = {
            ast.Lt: operator.lt,
            ast.LtE: operator.le,
            ast.Gt: operator.gt,
            ast.GtE: operator.ge,
            ast.Eq: operator.eq,
            ast.NotEq: operator.ne,
        }
        return ops[type(node.ops[0])](visit(node.left), visit(node.comparators[0]))
    if isinstance(node, ast.BoolOp):
        for child in node.values:
            result = visit(child)
            if bool(result) == isinstance(node.op, ast.Or):
                return result
        return result
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not visit(node.operand)
    raise ValueError("unsupported syntax")


def validate(task, text):
    code = re.sub(r"^\s*```(?:python|py)?\s*|\s*```\s*$", "", text.strip())
    (fn,) = ast.parse(code).body
    if not isinstance(fn, ast.FunctionDef) or fn.decorator_list or fn.name != task:
        raise ValueError("unexpected function")
    (body,) = fn.body
    if not isinstance(body, ast.Return):
        raise TypeError("need a single return")
    args = fn.args
    if (
        args.posonlyargs
        or args.defaults
        or args.kwonlyargs
        or args.kwarg
        or args.vararg
    ):
        raise ValueError("unexpected signature")
    params = [a.arg for a in args.args]
    if task == "clamp" and params == ["x", "lo", "hi"]:
        cases = [
            ((x, l, h), min(h, max(l, x)))
            for x in range(-10, 11)
            for l, h in [(-4, 5), (0, 0), (2, 4), (-7, -5)]
        ]
    elif task == "leap" and params == ["year"]:
        cases = [
            ((y,), y % 400 == 0 or (y % 4 == 0 and y % 100 != 0))
            for y in range(1600, 2401)
        ]
    else:
        raise ValueError("wrong name or parameters")
    for values, expected in cases:
        got = expression(body.value, dict(zip(params, values)))
        if type(got) != type(expected) or got != expected:
            raise ValueError("counterexample " + str(values))
    return len(cases)
