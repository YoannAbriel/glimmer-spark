#!/usr/bin/env python3
"""Summarize complete paired benchmarks without pooling unrelated prompts."""

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path


def report(path):
    groups = defaultdict(dict)
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if r["task"] in ("check", "leap", "clamp"):
            continue
        key = (
            r["order"],
            r["profile"],
            r["target"],
            r["kv"],
            r["cost"],
            "stock" if r["profile"] == "reference" else r.get("kernels", "safe"),
        )
        groups[key][(r["task"], r["temp"], r["seed"], r["n"])] = r
    if not groups:
        return
    ref = next(
        (g for k, g in groups.items() if k[1] == "reference"),
        next(iter(groups.values())),
    )
    tasks = list(ref)
    print(
        path.name,
        "decode tok/s",
        *[q[0] for q in tasks],
        "relative",
        "avg rows",
        "ms/cycle",
    )
    for key, g in groups.items():
        rowcounts = Counter()
        for r in g.values():
            rowcounts.update(r["rows"])
        cycles = sum(rowcounts.values())
        rows = sum(int(k) * v for k, v in rowcounts.items())
        ratio = (
            statistics.geometric_mean(g[q]["decode"] / ref[q]["decode"] for q in tasks)
            if g.keys() == ref.keys()
            else None
        )
        elapsed = sum(r["n"] / r["decode"] for r in g.values())
        print(
            key[1],
            key[2],
            key[3],
            key[5],
            *[round(g[q]["decode"], 2) if q in g else "-" for q in tasks],
            f"{ratio:.3f}x" if ratio else "incomplete",
            round(rows / cycles, 2) if cycles else "-",
            round(1000 * elapsed / cycles, 2) if cycles else "-",
        )


if __name__ == "__main__":
    for filename in sys.argv[1:]:
        report(Path(filename))
