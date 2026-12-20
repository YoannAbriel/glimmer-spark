"""Replay the frozen agent comparison and check elapsed time through grading."""

import argparse
import json
import math
from pathlib import Path

from evaluation.verified.pilot import DATA_SHA

from .prepare import PARTIAL, ROOT, images
from .report import check_verdict, checked_score
from .route_report import check_route
from .run import AUTO, trial_input
from .score import replay
from .timed import MODES, check_clock

OUTPUT = Path("results/holdout.json")


def strict(task, control):
    base, gold = control["base"], control["gold"]
    if (
        base["resolved"]
        or not gold["resolved"]
        or base["PASS_TO_PASS"] != gold["PASS_TO_PASS"]
        or base["FAIL_TO_PASS"] != PARTIAL.get(task, 0)
        or gold["FAIL_TO_PASS"] <= base["FAIL_TO_PASS"]
        or gold["observed"] != gold["FAIL_TO_PASS"]
    ):
        raise ValueError("Invalid control")
    return task not in PARTIAL


def check_without_reopen(task):
    """Replay an identical answer tape with reopening disabled. No new model calls."""
    row = json.loads((ROOT / f"{task}.reopen.json").read_text())
    try:
        replay(trial_input(task, "auto4"), "auto4", dict(row, profile="auto4"))
    except ValueError:
        return False
    return True


def collect():
    records = []
    for task in images(holdout=True):
        control = json.loads((ROOT / f"{task}.control").read_text())
        records.append(
            {
                "task": task,
                "control": control,
                "strict": strict(task, control),
                "same_without_reopen": check_without_reopen(task),
                "runs": {m: checked_score(task, m) for m in MODES},
            }
        )
    return {
        "dataset": DATA_SHA,
        "clocks": {
            m: json.loads((ROOT / f"holdout-{m}.clock").read_text()) for m in MODES
        },
        "records": records,
    }


def validate(data):
    records, clocks = data["records"], data["clocks"]
    pins = images(holdout=True)
    if (
        data["dataset"] != DATA_SHA
        or [r["task"] for r in records] != list(pins)
        or set(clocks) != set(MODES)
    ):
        raise ValueError("Incomplete holdout")
    for clock in clocks.values():
        check_clock(clock["events"], pins, clock["wall"])
    previous = dict.fromkeys(MODES, 0)
    for record in records:
        task, c, runs = record["task"], record["control"], record["runs"]
        if type(record["same_without_reopen"]) is not bool:
            raise ValueError("Missing replay result")
        if c["image"] != pins[task] or record["strict"] is not strict(task, c):
            raise ValueError("Wrong image or baseline classification")
        if (
            set(runs) != set(MODES)
            or len({r["snapshot_sha"] for r in runs.values()}) != 1
        ):
            raise ValueError("Unpaired runs")
        for mode, r in runs.items():
            if r["profile"] != mode or r["task"] != task:
                raise ValueError("Mislabelled run")
            check_verdict(r, c["gold"])
            if (
                r["direct"] != runs["reopen"]["direct"]
                or (
                    mode != "cap512"
                    and r["calls"][0]["request_sha"]
                    != runs["reopen"]["calls"][0]["request_sha"]
                )
                or any(
                    call["tokens"] > (512 if mode == "cap512" else 2048)
                    for call in r["calls"]
                )
            ):
                raise ValueError("Inconsistent prompt, shortcut or budget")
            if mode in AUTO:
                check_route(r)
            ready, start, end = clocks[mode]["events"][task]
            if (
                r["elapsed"] > ready - previous[mode] + 0.1
                or not math.isfinite(r["grade_seconds"])
                or r["grade_seconds"] > end - start + 0.01
            ):
                raise ValueError("Work exceeds elapsed time")
            previous[mode] = ready
        if runs["reopen"]["route"] != runs["cap512"]["route"]:
            raise ValueError("Inconsistent initial route")


def oracle(records, first):
    """Hypothetical retry policy using private verdicts. No live routing."""
    attempts = []
    solved = strict_count = 0
    for record in records:
        row = record["runs"][first]
        attempts.append(row)
        if not row["resolved"]:
            row = record["runs"]["fast"]
            attempts.append(row)
        solved += row["resolved"]
        strict_count += row["resolved"] and record["strict"]
    return {
        "solved": solved,
        "strict": strict_count,
        "retried": len(attempts) - len(records),
        "agent": round(sum(r["elapsed"] for r in attempts), 2),
        "grading": round(sum(r["grade_seconds"] for r in attempts), 2),
    }


def summary(data):
    validate(data)
    for mode in MODES:
        rows = [r["runs"][mode] for r in data["records"]]
        main = [r["runs"][mode] for r in data["records"] if r["strict"]]
        clock = data["clocks"][mode]
        print(
            mode,
            {
                "strict": sum(r["resolved"] for r in main),
                "eligible": len(main),
                "all_solved": sum(r["resolved"] for r in rows),
                "total": len(rows),
                "calls": sum(len(r["calls"]) for r in rows),
                "agent": round(sum(r["elapsed"] for r in rows), 2),
                "grading": round(sum(r["grade_seconds"] for r in rows), 2),
                "wall": round(clock["wall"], 2),
            },
        )
    print(
        "Identical replay without reopening",
        sum(r["same_without_reopen"] for r in data["records"]),
    )
    for first in ("direct", "cap512"):
        print(
            "Simulated retry after a failed hidden verdict",
            first,
            oracle(data["records"], first),
        )
    for record in data["records"]:
        runs = record["runs"]
        print(record["task"], " ".join(m for m in MODES if runs[m]["resolved"]) or "-")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true")
    if parser.parse_args().collect:
        data = collect()
        summary(data)
        (ROOT / OUTPUT.name).write_text(json.dumps(data, indent=2) + "\n")
    else:
        summary(json.loads(OUTPUT.read_text()))
