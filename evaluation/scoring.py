"""Regrade a complete pair of reviewed responses using isolated containers."""

import argparse
import json
from pathlib import Path

import quality
from compare_quality import TOTAL
from evaluation import suite
from evaluation.isolation import image_id, isolated

JSON_EXPECTED = {
    "stock": {"A": 4, "B": 1, "C": 0, "skipped": [2]},
    "paging": ["c", "d", "x"],
    "offsets": ["2024-02-29T23:15Z", "2024-01-01T04:15Z", "2024-06-30T02:15Z"],
    "rollup": {"/": 26, "/a": 14, "/a/z": 8, "/b": 3, "/ab": 9},
    "backoff": [0, 3, 9, 19, 29],
    "percentile": {"median": 5, "p90": 10, "slow": 3},
}

FUNCTIONS = {
    "ranges": [([], []), ([0, 2, -1, 2, 3], [[-1, 0], [2, 3]]), ([-7], [[-7, -7]])],
    "merge": [
        (
            [{"x": {"a": 1, "b": 2}}, {"x": {"a": None, "c": 3}}],
            {"x": {"b": 2, "c": 3}},
        ),
        ([[], {"x": None}], {}),
        ([1, None], None),
        ([{}, [0, 1]], [0, 1]),
    ],
    "dependencies": [
        ({}, []),
        ({"a": ["b", "b"], "c": []}, ["b", "a", "c"]),
        ({"x": ["y"], "y": ["x"]}, None),
        ({"k": ["k"]}, None),
    ],
    "peak": [
        ([], [0, None]),
        ([[0, 1], [1, 2], [2, 1]], [1, 0]),
        ([[-9, 7], [-5, 1], [2, 3]], [2, -5]),
        ([[0, 10**9], [0, 10**9]], [2, 0]),
    ],
    "semver": [
        ([], []),
        (
            [
                "1.0.0+z",
                "1.0.0-rc.2",
                "1.0.0-rc.10",
                "1.0.0+1",
                "1.0.0-1",
                "1.0.0-rc",
                "1.0.0-beta",
                "0.9.99",
            ],
            [
                "0.9.99",
                "1.0.0-1",
                "1.0.0-beta",
                "1.0.0-rc",
                "1.0.0-rc.2",
                "1.0.0-rc.10",
                "1.0.0+z",
                "1.0.0+1",
            ],
        ),
    ],
    "columns": [
        ("", []),
        (
            'a,b\n1,"two,3"\n\n4\n5,6,7\n',
            [{"a": "1", "b": "two,3"}, {"a": "4", "b": None}, {"a": "5", "b": "6"}],
        ),
        ('x\n"a\nb"\n', [{"x": "a\nb"}]),
    ],
}

JOBS = [
    (1, "a", 1, 10, "done"),
    (2, "a", 1, 30, "done"),
    (3, "a", 2, 30, "done"),
    (4, "a", 5, 10, "failed"),
    (5, "a", 6, 50, "done"),
    (6, "b", 1, 5, "failed"),
    (7, "b", 3, 5, "failed"),
    (8, "c", 7, 10, "done"),
    (9, "d", 4, 2, "failed"),
    (10, "d", 5, -1, "failed"),
    (11, "e", 4, 1, "failed"),
    (12, "a", 6, 1, "failed"),
]
QUERIES = {
    "latest": [["a", 12], ["b", 7], ["c", 8], ["d", 10], ["e", 11]],
    "running": [["a", 1, 40], ["a", 2, 70], ["a", 6, 120], ["c", 7, 10]],
    "missing": [["b", 2], ["d", 2]],
    "runner_up": [["a", 30], ["b", None], ["c", None], ["d", -1], ["e", None]],
    "streak": [["a", 2], ["c", 1]],
    "above_avg": [[2, "a"], [3, "a"], [5, "a"], [9, "d"]],
}

# This source is passed as a literal argument to the container's python3.
CHECK = """
import json,sqlite3,sys
row=json.load(sys.stdin)
values=[]
if row["group"]=="sql":
    for jobs in ([],row["inputs"],row["inputs"][::-1]):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE "+row["schema"])
        db.executemany("INSERT INTO jobs VALUES (?,?,?,?,?)",jobs)
        db.execute("PRAGMA query_only=1")
        values.append(db.execute(row["text"]).fetchmany(100))
else:
    import copy
    ns={}
    exec(compile(row["text"],"submission","exec"),ns)
    for arg in row["inputs"]:
        old=copy.deepcopy(arg)
        values.append(ns["solve"](arg))
        if row["task"]=="merge":
            assert arg==old
print(json.dumps(values,allow_nan=False))
"""


def matches(text, target):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate keys")
        return dict(pairs)

    try:
        got = json.loads(text, object_pairs_hook=unique)

        def equal(a, b):
            if type(a) is not type(b):
                return type(a) in (float, int) and type(b) in (float, int) and a == b
            if isinstance(a, list):
                return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
            if isinstance(a, dict):
                return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
            return a == b

        return equal(got, target)
    except (ValueError, RecursionError):
        return False


def score(row, image):
    task = row["task"]
    group = suite.GROUPS[task]
    if row["stop"] != "stop" or not row["text"].strip():
        return {"ok": False, "failure": "incomplete"}
    if task == "review":
        return {"ok": None, "words": len(row["text"].split())}
    if group == "original":
        script = Path(quality.__file__).with_name("cases.py").read_text()
        result = isolated(image, script, dict(row, source=quality.SOURCE))
        if not isinstance(result, dict):
            return {"ok": False, "failure": "execution"}
        return {
            "ok": result.get("passed") == TOTAL[task] and result.get("failure") is None,
            "passed": result.get("passed", 0),
        }
    if group == "json":
        return {"ok": matches(row["text"], JSON_EXPECTED[task])}
    if group == "python":
        inputs, expected = zip(*FUNCTIONS[task])
        expected = list(expected)
    else:
        inputs = JOBS
        expected = [[], QUERIES[task], QUERIES[task]]
    result = isolated(
        image, CHECK, dict(row, group=group, inputs=inputs, schema=suite.SCHEMA)
    )
    return {"ok": matches(json.dumps(result), expected)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("responses", type=Path)
    p.add_argument("--image", required=True)
    args = p.parse_args()
    rows = [json.loads(line) for line in args.responses.read_text().splitlines()]
    suite.validate(rows)
    image = image_id(args.image)
    for row in rows:
        print(
            json.dumps(
                {k: row[k] for k in ("profile", "task", "request_sha")}
                | {"response_sha": suite.digest(row["text"])}
                | score(row, image)
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
