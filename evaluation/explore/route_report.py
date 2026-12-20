"""Check paired routes on new projects and report generation and grading work."""

import argparse
import json
from pathlib import Path

from evaluation.verified.pilot import DATA_SHA

from . import calibrate, study
from .prepare import EXCLUDED, ROOT, images
from .report import PUBLISHED, check_control, check_verdict, checked_score
from .routing import file_count
from .run import AUTO

OUTPUT = Path("results/routing.jsonl")
MODES = ("direct", "fast", "auto", "auto4", "reopen")


def previous():
    original = {
        r["task"]: r["runs"]
        for r in map(json.loads, PUBLISHED.read_text().splitlines())
    }
    transfer = json.loads(study.OUTPUT.read_text())
    study.validate(transfer)
    return {
        r["task"]: {
            "control": r["control"],
            "runs": original.get(r["task"], {}) | r["runs"],
        }
        for r in transfer
    }


def collect():
    records = []
    for task in (*previous(), *images(routing=True)):
        record = {
            "task": task,
            "dataset": DATA_SHA,
            "control": json.loads((ROOT / f"{task}.control").read_text()),
        }
        if task in EXCLUDED:
            record["excluded"] = EXCLUDED[task]
        else:
            modes = MODES if task in images(routing=True) else ("auto",)
            record["runs"] = {mode: checked_score(task, mode) for mode in modes}
        records.append(record)
    return records


def check_route(row):
    threshold = AUTO[row["profile"]]
    expected = "fast" if file_count(row["shared"]) >= threshold else "direct"
    flags = [c["prefill"] for c in row["calls"]]
    if (
        row["route"] != expected
        or not flags
        or flags[0] is not (expected == "direct")
        or any(type(f) is not bool for f in flags)
        or flags != sorted(flags, reverse=True)
    ):
        raise ValueError("Inconsistent route or invalid escalation")


def validate(records):
    old = previous()
    pins = images(routing=True)
    if [r["task"] for r in records] != [*old, *pins]:
        raise ValueError("Unexpected or missing ticket")
    groups = [[], []]
    for record in records:
        task = record["task"]
        if record["dataset"] != DATA_SHA:
            raise ValueError("Mismatched dataset")
        if task in EXCLUDED:
            control = record["control"]
            if (
                control["image"] != pins[task]
                or control["gold"]["resolved"]
                or "runs" in record
                or record.get("excluded") != EXCLUDED[task]
            ):
                raise ValueError("Unjustified exclusion")
            continue
        if "excluded" in record:
            raise ValueError("Unexpected exclusion")
        runs = record["runs"]
        if task in old:
            if record["control"] != old[task]["control"] or set(runs) != {"auto"}:
                raise ValueError("Mismatched previous run")
            runs = {m: old[task]["runs"][m] for m in ("direct", "fast")} | runs
            gold = record["control"]["gold"]
        else:
            gold = check_control(record, pins)
            if set(runs) != set(MODES):
                raise ValueError("Missing profile")
        reference = runs["direct"]
        for name, row in runs.items():
            if row["profile"] != name or row["task"] != task or not row["calls"]:
                raise ValueError("Wrong trial")
            check_verdict(row, gold)
            if (
                row["snapshot_sha"] != reference["snapshot_sha"]
                or row["direct"] != reference["direct"]
                or row["calls"][0]["request_sha"]
                != reference["calls"][0]["request_sha"]
            ):
                raise ValueError("Unpaired issue, shortcut or initial input")
            if name in AUTO:
                check_route(row)
                if row["shared"] != runs["auto"]["shared"]:
                    raise ValueError("Different routing evidence")
        groups[int(task in pins)].append(runs)
    return groups


def summarize(rows):
    seconds = sum(r["elapsed"] for r in rows)
    tests = sum(r["grade_seconds"] for r in rows)
    return {
        "solved": sum(r["resolved"] for r in rows),
        "issues": len(rows),
        "agent": seconds,
        "grading": tests,
        "work": seconds + tests,
        "calls": sum(len(r["calls"]) for r in rows),
    }


def pairs(groups):
    return [
        {
            "task": g["auto"]["task"],
            "files": file_count(g["auto"]["shared"]),
            **{m: [g[m]["resolved"], g[m]["elapsed"]] for m in ("direct", "fast")},
        }
        for g in groups
    ]


def write_lines(path, rows):
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))


def report(records, *, export=False):
    training, validation = validate(records)
    examples = pairs(training)
    held = pairs(validation)
    threshold, (solved, seconds) = calibrate.evaluate(examples, held)
    if threshold != AUTO["auto4"]:
        raise ValueError("The archived calibrated profile does not match this fit.")
    for title, groups in [("Calibration", training), ("New tickets", validation)]:
        print(title)
        for mode in MODES:
            if mode not in groups[0]:
                continue
            rows = [g[mode] for g in groups]
            stats = summarize(rows)
            print(
                mode,
                "{solved}/{issues}, {agent:.2f} s agent, {grading:.2f} s tests, {work:.2f} s work, {calls} calls".format(
                    **stats
                ),
            )
            if mode in AUTO:
                print(
                    "  initial fast",
                    sum(r["route"] == "fast" for r in rows),
                    "escalations",
                    sum(
                        r["calls"][0]["prefill"] and not r["calls"][-1]["prefill"]
                        for r in rows
                    ),
                )
    print(
        f"Calibration threshold: {threshold}. Dedicated profile replay: {solved}/{len(held)} in {seconds:.2f} s agent."
    )
    for task, reason in EXCLUDED.items():
        print("Excluded", task, reason)
    if export:
        write_lines(ROOT / OUTPUT.name, records)
        write_lines(ROOT / "train.jsonl", examples)
        write_lines(ROOT / "validation.jsonl", held)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--collect",
        action="store_true",
        help="Replay local outputs and save a report under .lab/explore/",
    )
    args = parser.parse_args()
    report(
        collect()
        if args.collect
        else list(map(json.loads, OUTPUT.read_text().splitlines())),
        export=args.collect,
    )
