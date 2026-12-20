"""Verify prompt and response pairing before reporting cold-prompt task totals."""

import argparse
import json
from pathlib import Path
from statistics import median

import bench
from evaluation import suite
from evaluation.agent import BASE
from evaluation.jobs import JOBS


def totals(rows):
    graded = [r for r in rows if r["ok"] is not None]
    return (
        sum(r["ok"] is True for r in graded),
        len(graded),
        sum(r["wall"] for r in rows),
    )


def pair(rows, scores):
    output = []
    for r, s in zip(rows, scores, strict=True):
        if any(s[k] != r[k] for k in ("profile", "task", "request_sha")) or s[
            "response_sha"
        ] != suite.digest(r["text"]):
            raise ValueError("Mismatched score")
        if r["task"] != "review" and type(s["ok"]) is not bool:
            raise ValueError("Missing score")
        output.append(dict(r, ok=s["ok"]))
    suite.validate(rows)
    return output


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, default=bench.ROOT / "results")
    args = p.parse_args()
    samples = pair(
        read(args.results / "task24.jsonl"), read(args.results / "task24-scores.jsonl")
    )
    agents = read(args.results / "maintenance.jsonl")
    keys = {(p, t) for p in suite.PROFILES for t in JOBS}
    if (
        len(agents) != len(keys)
        or {(r["profile"], r["task"]) for r in agents} != keys
        or any(r["base"] != BASE or type(r["ok"]) is not bool for r in agents)
    ):
        raise ValueError("Incomplete maintenance runs")
    for profile in suite.PROFILES:
        print(profile)
        subset = [r for r in samples if r["profile"] == profile]
        tickets = [r for r in agents if r["profile"] == profile]
        for name, rows in [
            *(
                (group, [r for r in subset if suite.GROUPS[r["task"]] == group])
                for group in sorted(set(suite.GROUPS.values()))
            ),
            ("all prompts", subset),
            ("maintenance", tickets),
        ]:
            solved, count, seconds = totals(rows)
            failed = ", ".join(r["task"] for r in rows if r["ok"] is False)
            print(
                f"  {name:<12} {solved}/{count}   total {seconds:.2f}s   median {median(r['wall'] for r in rows):.2f}s   {failed}"
            )
        print("  generation tokens", sum(r["tokens"] for r in subset))
        for r in tickets:
            print(
                " ",
                r["task"],
                "pass" if r["ok"] else "fail",
                len(r["attempts"]),
                "attempt(s)",
                round(r["wall"], 2),
                "s",
            )
    outputs = [
        {r["task"]: r["text"] for r in samples if r["profile"] == p}
        for p in suite.PROFILES
    ]
    print(
        "Identical visible responses",
        sum(outputs[0][t] == outputs[1][t] for t in suite.GROUPS),
    )


if __name__ == "__main__":
    main()
