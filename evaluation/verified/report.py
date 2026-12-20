"""Check the paired runs, then print timings or export a compact local report."""

import argparse
import json
import statistics
from pathlib import Path

from .pilot import CASES, DATA_SHA, ORDER, ROOT
from .prepare import IMAGES

PUBLISHED = Path("results/verified.json")


def validate(data):
    controls = data["controls"]
    if set(controls) != set(CASES) or data["dataset_sha"] != DATA_SHA:
        raise ValueError("Missing controls or unexpected dataset")
    for task, c in controls.items():
        base, gold = c["base"], c["gold"]
        if (
            c["image"] != IMAGES[task]
            or base["resolved"]
            or not gold["resolved"]
            or base["FAIL_TO_PASS"] != 0
            or gold["FAIL_TO_PASS"] <= 0
            or base["PASS_TO_PASS"] != gold["PASS_TO_PASS"]
        ):
            raise ValueError(f"Invalid controls for {task}")
    seen = {}
    for run, rows in zip(range(1, len(ORDER) + 1), data["runs"], strict=True):
        for task, r in zip(CASES, rows, strict=True):
            pair = (r["request_sha"], r["prompt_tokens"])
            gold = controls[task]["gold"]
            passed = r["patch_sha"] is not None and all(
                r[key] == gold[key] for key in ("FAIL_TO_PASS", "PASS_TO_PASS")
            )
            if (
                r["profile"] != ORDER[run - 1]
                or r["run"] != run
                or r["task"] != task
                or seen.setdefault(task, pair) != pair
                or r["evaluated"] != r["prompt_tokens"]
                or r["cache_n"] != 0
                or r["resolved"] != passed
                or r["wall"] <= 0
                or "text" in r
            ):
                raise ValueError(f"Inconsistent result for {task} in pass {run}")


def collect():
    runs = []
    for run in range(1, len(ORDER) + 1):
        scores = (ROOT / f"scores-{run}.jsonl").read_text().splitlines()
        runs.append([json.loads(line) for line in scores])
    data = {
        "dataset_sha": DATA_SHA,
        "controls": json.loads((ROOT / "controls.json").read_text()),
        "runs": runs,
    }
    validate(data)
    (ROOT / "verified.json").write_text(json.dumps(data, indent=2) + "\n")
    return data


def summary(data):
    validate(data)
    runs = data["runs"]
    for rows in runs:
        total = sum(r["wall"] for r in rows)
        solved = sum(r["resolved"] for r in rows)
        print(
            f"{rows[0]['run']} {rows[0]['profile']}  {solved}/{len(rows)}  {total:.2f} s"
        )
    for profile in dict.fromkeys(ORDER):
        a, b = [rows for rows in runs if rows[0]["profile"] == profile]
        stable = sum(
            x["patch_sha"] is not None and x["patch_sha"] == y["patch_sha"]
            for x, y in zip(a, b, strict=True)
        )
        print(
            f"{profile}  {stable} repeated patches  {statistics.mean(sum(r['wall'] for r in rows) for rows in (a, b)):.2f} s per pass"
        )
    for group in zip(*runs, strict=True):
        print(
            group[0]["task"],
            *(f"{r['wall']:.2f}{'' if r['resolved'] else '*'}" for r in group),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--collect",
        action="store_true",
        help="Read local scores and save .lab/swe/verified.json",
    )
    args = parser.parse_args()
    summary(collect() if args.collect else json.loads(PUBLISHED.read_text()))
