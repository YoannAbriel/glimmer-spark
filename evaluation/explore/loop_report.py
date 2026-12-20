"""Grade saved proposals only after the independent repair loop has stopped."""

import argparse
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evaluation.verified.grade import evaluate
from evaluation.verified.pilot import DATA_SHA, sha
from evaluation.verified.prepare import dataset

from . import holdout
from .loop import probe, require_red
from .loop_bench import CHECKS, ROOT
from .prepare import images
from .report import check_verdict
from .run import load
from .score import replay

OUTPUT = Path("results/loop.json")


def validate_path(record, *, reselect=False):
    path = record["trace"]
    attempts = record["attempts"]
    if (
        len(path) != len(attempts)
        or len(path) not in (1, 2)
        or (len(path) == 1) != (path[0] == "pass")
    ):
        raise ValueError("Must stop on success and retry exactly once on failure")
    retry = "reselect" if reselect and path[0] == "empty" else "fast"
    for verdict, attempt, profile in zip(
        path, attempts, ("quick", retry), strict=False
    ):
        spent = attempt["probe_seconds"]
        if (
            attempt["profile"] != profile
            or verdict not in ("pass", "fail", "empty")
            or not math.isfinite(spent)
            or spent < 0
            or (spent == 0) != (verdict == "empty")
            or (verdict != "empty" and not attempt["patch_sha"])
        ):
            raise ValueError("Missing probe or wrong mode")
    accepted = attempts[-1]["patch_sha"] if path[-1] == "pass" else None
    if accepted != record["patch_sha"]:
        raise ValueError("The delivered patch did not pass the local probe")


def controls(task, row, pin):
    source = (CHECKS / f"{task}.py").read_text()

    def check(diff):
        return probe(pin, source, diff, commit=row["base_commit"])

    require_red(check)
    if not check(row["patch"]):
        raise ValueError(f"Reference failed probe for {task}")
    return sha(source)


def grade_one(task, ticket, pins, dest):
    from swebench.harness.test_spec.test_spec import make_test_spec

    start = json.loads((dest / f"{task}.json").read_text())
    if start["task"] != task or start["image"] != pins[task]:
        raise ValueError("Mismatched trajectory")
    spec = make_test_spec(ticket, namespace="swebench")
    snapshot = load(task)
    for attempt in start["attempts"]:
        row = attempt.pop("row")
        profile = row["profile"]
        if profile not in ("quick", "fast", "reselect"):
            raise ValueError("Invalid mode")
        replay(snapshot, profile, row)
        attempt.update(
            {
                k: row[k]
                for k in ("profile", "opened", "paths", "elapsed", "snapshot_sha")
            }
        )
        attempt["calls"] = [
            {k: c[k] for k in ("request_sha", "tokens", "wall", "stop", "cache_n")}
            | {"prefill": c.get("prefill", False)}
            for c in row["calls"]
        ]
        diff = row["diff"]
        if diff:
            then = time.monotonic()
            verdict = evaluate(
                spec, pins[task], diff, "explore-loop-" + profile, images=pins
            )
            attempt.update(
                verdict,
                patch_sha=sha(diff),
                grade_seconds=round(time.monotonic() - then, 4),
            )
        else:
            attempt.update(resolved=False, patch_sha=None, grade_seconds=0)
    validate_path(start, reselect=dest != ROOT)
    return start


def validate(data, *, primary=None):
    baseline = json.loads(holdout.OUTPUT.read_text())
    holdout.validate(baseline)
    pins = images(holdout=True)
    if primary is not None:
        validate(primary)
        selected = {r["task"] for r in primary["records"] if r["trace"][0] == "empty"}
        pins = {t: p for t, p in pins.items() if t in selected}
    if (
        data["dataset"] != DATA_SHA
        or [r["task"] for r in data["records"]] != list(pins)
        or set(data["controls"]) != set(images(holdout=True))
        or not math.isfinite(data["grade_wall"])
        or data["grade_wall"] <= 0
    ):
        raise ValueError("Incomplete comparison")
    seconds = 0
    previous = [r for r in baseline["records"] if r["task"] in pins]
    for r, old in zip(data["records"], previous, strict=True):
        task = r["task"]
        validate_path(r, reselect=primary is not None)
        if (
            pins[task] != r["image"]
            or data["controls"][task] != r["probe_sha"]
            or r["probe_sha"] != sha((CHECKS / f"{task}.py").read_text())
        ):
            raise ValueError("Unexpected probe or image")
        cost = 0
        for attempt in r["attempts"]:
            check_verdict(attempt, old["control"]["gold"])
            direct = old["runs"]["direct"]
            calls = attempt["calls"]
            if (
                attempt["snapshot_sha"] != direct["snapshot_sha"]
                or (
                    attempt["profile"] != "reselect"
                    and calls[0]["request_sha"] != direct["calls"][0]["request_sha"]
                )
                or (
                    attempt["profile"] == "reselect"
                    and (len(calls) > 2 or any(c["tokens"] > 1024 for c in calls))
                )
                or any(
                    c["prefill"] is not (attempt["profile"] == "quick") for c in calls
                )
            ):
                raise ValueError("Wrong source, prompt or channel")
            cost += attempt["elapsed"] + attempt["probe_seconds"]
        if not math.isfinite(r["seconds"]) or r["seconds"] + 0.01 < cost:
            raise ValueError("Missing time")
        seconds += r["seconds"]
    if not math.isfinite(data["wall"]) or data["wall"] < seconds - 0.01:
        raise ValueError("Missing wall time")


def summary(data, *, primary=None):
    validate(data, primary=primary)
    records = data["records"]
    successful = [
        r["task"] for r in records if r["patch_sha"] and r["attempts"][-1]["resolved"]
    ]
    attempts = [a for r in records for a in r["attempts"]]
    print("Solved", len(successful), "of", len(records), successful)
    print(
        "First pass",
        sum(r["attempts"][0]["resolved"] for r in records),
        "retries",
        len(attempts) - len(records),
        "delivered",
        sum(bool(r["patch_sha"]) for r in records),
    )
    print(
        "Agent",
        round(sum(a["elapsed"] for a in attempts), 2),
        "probes",
        round(sum(a["probe_seconds"] for a in attempts), 2),
        "loop wall",
        data["wall"],
        "later grading wall",
        data["grade_wall"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("controls", "grade", "report"))
    parser.add_argument("--reselect", action="store_true")
    args = parser.parse_args()
    dest = ROOT / "reselect" if args.reselect else ROOT
    filename = "reselect.json" if args.reselect else OUTPUT.name
    primary = None
    if args.reselect:
        original = OUTPUT if args.action == "report" else ROOT / OUTPUT.name
        primary = json.loads(original.read_text())
    if args.action == "report":
        summary(json.loads((OUTPUT.parent / filename).read_text()), primary=primary)
        return
    pins = images(holdout=True)
    tickets = dataset(cases=pins)
    ROOT.mkdir(exist_ok=True, parents=True)
    controls_file = ROOT / "controls.json"
    with ThreadPoolExecutor(2) as pool:
        if args.action == "controls":
            digests = list(pool.map(lambda t: controls(t, tickets[t], pins[t]), pins))
            controls_file.write_text(json.dumps(dict(zip(pins, digests, strict=True))))
            return
        wall = json.loads((dest / "clock").read_text())
        tested = json.loads(controls_file.read_text())
        tasks = (
            list(pins)
            if primary is None
            else [r["task"] for r in primary["records"] if r["trace"][0] == "empty"]
        )
        start = time.monotonic()
        records = list(pool.map(lambda t: grade_one(t, tickets[t], pins, dest), tasks))
        data = {
            "dataset": DATA_SHA,
            "controls": tested,
            "wall": wall,
            "records": records,
            "grade_wall": round(time.monotonic() - start, 4),
        }
        summary(data, primary=primary)
        (ROOT / filename).write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
