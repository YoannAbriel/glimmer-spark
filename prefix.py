"""Compare cold vs reusable prompts across distinct questions about the same source."""

import argparse
import fcntl
import hashlib
import json
import re
import time
from pathlib import Path

import bench
import quality
from edit import content, edit_content

QUESTIONS = [
    (
        "network",
        "Report the HTTP port, hostname bound by --host and context length (-c) as a JSON array in this order.",
        [18042, "127.0.0.1", 65536],
    ),
    (
        "limits",
        "For the profile named code, report SPARK_TILE, SPARK_COPY and SPARK_WIDTH in that order, as a JSON array of integers.",
        [1, 12, 128],
    ),
    (
        "cases",
        "For suite confirm, list all task names in execution order. Return a JSON array of strings.",
        ["rust", "diff", "py", "ts", "check"],
    ),
    (
        "sampling",
        "Find the five seed values used by suite confirm. Return all five in execution order as a JSON array of integers.",
        [332, 333, 321, 324, 325],
    ),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("tag")
    p.add_argument("--edits", action="store_true")
    p.add_argument("--reverse", action="store_true")
    p.add_argument(
        "--fixture", type=Path, help="An earlier bench.py snapshot for the reading test"
    )
    a = p.parse_args()
    if a.fixture and a.edits:
        p.error("fixture only applies to reading tests")
    if not re.fullmatch("[a-z0-9_]+", a.tag):
        p.error("invalid tag")
    lock = (bench.LAB / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if bench.shell("ss", "-H", "-ltn", f"sport = :{bench.PORT}"):
        raise SystemExit("Lab busy")
    source = (bench.ROOT / ("validate.py" if a.edits else "bench.py")).read_text()
    if a.fixture:
        source = a.fixture.read_text()
    jobs = QUESTIONS
    if a.edits:
        jobs = [
            (
                "replace" + str(k),
                f"Replace only `{old}` with `{new}`.",
                source.replace(old, new).strip(),
            )
            for k, (old, new) in enumerate(
                [
                    *bench.EDITS["edit"][1],
                    ("x in range(-10, 11)", "x in range(-15, 16)"),
                ]
            )
        ]
        assert all(v != source.strip() for _, _, v in jobs)
    with (bench.LAB / (a.tag + ".jsonl")).open("x") as out:
        for cache in [True, False] if a.reverse else [False, True]:
            cmd, env = bench.command("code", kernels="loop")
            log = bench.LAB / f"{a.tag}-{int(cache)}.server"
            with bench.server(cmd, env, log) as proc:
                bench.measure(proc, log, "warm", 24, 0, 1, False)
                for name, q, expected in jobs:
                    body = quality.request("slots")
                    body.update(cache_prompt=cache, max_tokens=1792 if a.edits else 800)
                    body["messages"][0]["content"] = (
                        edit_content if a.edits else content
                    )(source, q)
                    row = quality.generate(proc, log, name, body)
                    text = row.pop("text")
                    try:
                        value = (
                            re.sub(r"^```[^\n]*\n|\n```$", "", text.strip())
                            if a.edits
                            else json.loads(text)
                        )
                    except ValueError:
                        value = None
                    row.update(
                        cache=cache,
                        passed=row["stop"] == "stop" and value == expected,
                        sha=hashlib.sha256(text.encode()).hexdigest()[:16],
                    )
                    print(json.dumps(row), file=out, flush=True)
                    print(
                        time.strftime("%T"),
                        name,
                        cache,
                        row["passed"],
                        row["evaluated"],
                        row["prompt_ms"],
                        row["wall"],
                        row["tokens"],
                        flush=True,
                    )
            time.sleep(2)


if __name__ == "__main__":
    main()
