"""Run inside the isolated test container, never directly on the host."""

import ast
import json
import random
import sys
import tracemalloc
from copy import deepcopy
from itertools import combinations, pairwise


def queue(ns, source, answer):
    # Compare all lines outside the two requested method bodies.
    def unchanged(s):
        lines = s.splitlines()
        changes = [
            n
            for n in ast.walk(ast.parse(s))
            if isinstance(n, ast.FunctionDef) and n.name in ("submit", "take")
        ]
        for fn in reversed(changes):
            lines[fn.lineno : fn.end_lineno] = ["..."]
        return lines

    assert unchanged(answer) == unchanged(source)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef):
            assert getattr(ns["Queue"], node.name).__doc__ == ast.get_docstring(
                node, clean=False
            )
    yield
    rng = random.Random(5193)
    for case in range(100):
        q = ns["Queue"]()
        model = {}
        for i in range(100):
            key = rng.choice([0, "a", 3, ("job", 1), None, False, "b", 7])
            op = rng.randrange(5)
            if op < 3:
                priority = rng.randrange(-2, 3)
                value = {"i": i}
                q.submit(key, priority, value)
                model[key] = (priority, value)
            elif op == 3:
                assert q.cancel(key) is (key in model)
                model.pop(key, None)
            else:
                expected = None
                if model:
                    top = max(model, key=lambda k: model[k][0])
                    expected = (top, model.pop(top)[1])
                assert q.take() == expected, (case, i, expected)
            assert len(q) == len(model)
        while model:
            top = max(model, key=lambda k: model[k][0])
            assert q.take() == (top, model.pop(top)[1])
        assert q.take() is None
        yield


def slots(ns, *_):
    fn = ns["free_slots"]
    rng = random.Random(231)
    for i in range(500):
        lo, hi = rng.randint(-10, 3), rng.randint(-3, 14)
        duration = rng.randrange(-1, 8)
        raw = [
            (rng.randint(-20, 18), rng.randint(-15, 20))
            for _ in range(rng.randrange(15))
        ]
        old = deepcopy(raw)
        arg = iter(raw) if i % 2 else raw
        if duration <= 0:
            try:
                fn(arg, lo, hi, duration)
            except ValueError:
                pass
            else:
                raise AssertionError("missing ValueError")
        else:
            expected = []
            start = None
            for t in range(lo, hi + 1):
                if t == hi or any(a <= t < b for a, b in raw):
                    if start is not None and t - start >= duration:
                        expected.append((start, t))
                    start = None
                elif start is None:
                    start = t
            actual = fn(arg, lo, hi, duration)
            assert actual == expected, (old, lo, hi, duration, actual, expected)
        assert raw == old
        yield
    n = 10**12
    assert fn([(5, n - 20), (1, 2), (2, 3)], 0, n, 2) == [(3, 5), (n - 20, n)]
    yield


def cache(ns, *_):
    rng = random.Random(735)
    keys = [0, None, "k", ("key", 1), -1, "z", 9]
    for i in range(90):
        cap = i % 6
        c = ns["Cache"](cap)
        model = {}
        now = 0
        for j in range(150):
            now += rng.choice([0, 0, 0, 1, 2])
            for k, (_, end) in list(model.items()):
                if end <= now:
                    del model[k]
            key = rng.choice(keys)
            if rng.random() < 0.53:
                ttl = rng.randint(-2, 12)
                val = rng.choice([False, None, "", j, ("v", i)])
                c.put(key, val, now, ttl)
                model.pop(key, None)
                if ttl > 0 and cap > 0:
                    if len(model) == cap:
                        del model[next(iter(model))]
                    model[key] = (val, now + ttl)
            else:
                want = None
                if key in model:
                    model[key] = model.pop(key)
                    want = model[key][0]
                got = c.get(key, now)
                assert got == want and type(got) is type(want), (i, j, key, got, want)
        yield
    # Track live Python allocations. This detects stale heap growth, not asymptotic proof.
    c = ns["Cache"](3)
    c.put("anchor", 1, 0, 10**8)
    tracemalloc.start()
    for j in range(1_000_000):
        c.put("k", j, j, 10**9)
    live, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    metrics.update(live_bytes=live, peak_bytes=peak)
    assert c.get("k", 1_000_000) == 999_999 and c.get("anchor", 1_000_000) == 1
    assert live < 1024 * 1024, ("retained bytes", live, peak)
    yield


def plan(ns, *_):
    rng = random.Random(278)
    fixed = [
        [],
        [(1, 2, -1)],
        [(0, 3, 4), (0, 1, 2), (1, 3, 2)],
        [(1, 2, 1), (0, 1, 1), (0, 1, 1)],
        [(0, 1, 0), (1, 2, 1)],
    ]
    for i in range(320):
        jobs = []
        for _j in range(rng.randrange(10)):
            t = rng.randint(-3, 6)
            jobs.append((t, t + rng.randint(1, 5), rng.randint(-2, 5)))
        if i < len(fixed):
            jobs = fixed[i]
        old = jobs.copy()
        best = (0, 0, [])
        for k in range(1, len(jobs) + 1):
            for subset in combinations(range(len(jobs)), k):
                order = sorted(subset, key=lambda pos: jobs[pos][0])
                if all(jobs[a][1] <= jobs[b][0] for a, b in pairwise(order)):
                    best = min(
                        best, (-sum(jobs[pos][2] for pos in order), len(order), order)
                    )
        got = ns["plan"](jobs)
        assert jobs == old
        assert got == (-best[0], best[2]), (old, got, (-best[0], best[2]))
        yield
    assert ns["plan"]([(i, i + 1, 1) for i in range(400)]) == (400, list(range(400)))
    yield


if __name__ == "__main__":
    if sys.argv[1:] != ["--inside-container"]:
        raise SystemExit("Use grade.py with an isolated Python container.")
    data = json.load(sys.stdin)
    env = {"__name__": "submission"}
    n = 0
    metrics = {}
    try:
        answer = data["text"]
        assert data["stop"] == "stop" and answer
        if data["task"] == "stats":
            assert json.loads(answer) == {
                "ok": 6,
                "failed": ["c", "h"],
                "median_ms": 24.5,
                "p95_ms": 100,
            }
            n = 1
        else:
            # Reviewed Python runs only in the disposable container configured by grade.py.
            exec(compile(answer, "submission", "exec"), env)  # noqa: S102
            for _ in {"slots": slots, "queue": queue, "cache": cache, "plan": plan}[
                data["task"]
            ](env, data["source"], answer):
                n += 1
        print(json.dumps({"passed": n, **metrics, "failure": None}))
    except Exception as e:  # noqa: BLE001 - capture the first submission error
        print(
            json.dumps(
                {
                    "passed": n,
                    **metrics,
                    "failure": type(e).__name__ + " " + str(e)[:320],
                }
            )
        )
