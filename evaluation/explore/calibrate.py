"""Fit a file-count threshold on paired outcomes. Never change a live server."""

import argparse
import json
import math
from pathlib import Path


def validate(rows):
    if not rows:
        raise ValueError("Need paired measurements")
    seen = set()
    for row in rows:
        if not isinstance(row["task"], str) or not row["task"] or row["task"] in seen:
            raise ValueError("Expected unique issue identifiers")
        seen.add(row["task"])
        if type(row["files"]) is not int or not 0 <= row["files"] <= 10:
            raise ValueError("Bad file count")
        for mode in ("direct", "fast"):
            solved, seconds = row[mode]
            if (
                type(solved) is not bool
                or type(seconds) not in (int, float)
                or not math.isfinite(seconds)
                or seconds <= 0
            ):
                raise ValueError("Invalid paired outcome")
    return seen


def totals(rows, minimum):
    outcomes = [r["fast" if r["files"] >= minimum else "direct"] for r in rows]
    return sum(ok for ok, _ in outcomes), sum(t for _, t in outcomes)


def fit(rows):
    """Maximize resolved tickets. Break ties by agent time, then lower threshold."""
    validate(rows)

    def rank(threshold):
        solved, seconds = totals(rows, threshold)
        return (-solved, seconds, threshold)

    return min(range(2, 11), key=rank)


def evaluate(training, validation):
    if validate(training) & validate(validation):
        raise ValueError("Overlapping training and validation tickets")
    minimum = fit(training)
    return minimum, totals(validation, minimum)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pairs", type=Path, help="One paired measurement per JSON line")
    parser.add_argument("--validation", type=Path)
    args = parser.parse_args()

    def read(path):
        return [json.loads(line) for line in path.read_text().splitlines()]

    rows = read(args.pairs)
    minimum = fit(rows)
    changed = sum(r["direct"][0] != r["fast"][0] for r in rows)
    print(f"Training: {len(rows)} issues, {changed} differing verdicts")
    print(f"Candidate: --auto --min-files {minimum}")
    if args.validation:
        holdout = read(args.validation)
        _, (n, elapsed) = evaluate(rows, holdout)
        print(f"Validation replay: {n}/{len(holdout)} in {elapsed:.2f} s of agent work")


if __name__ == "__main__":
    main()
