"""Sphinx transfer checks and test-assisted repair ablations on old failures."""

import argparse
import json
import math
import time
from pathlib import Path

from evaluation.verified.grade import evaluate
from evaluation.verified.pilot import DATA_SHA, sha
from evaluation.verified.prepare import dataset

from .prepare import ROOT, images
from .reduce import variants
from .report import PUBLISHED, check_control, check_verdict, checked_score
from .run import COMPACT, trial_input

OUTPUT = Path("results/transfer.json")
DIRECT = ("direct", "direct-repeat")
PROJECT_MODES = ("fast", "code6", *DIRECT)
FAILED = ("django__django-10999", "pytest-dev__pytest-8399")


def original(task):
    example = json.loads((ROOT / f"{task}.code6.json").read_text())
    if checked_score(task, "code6")["resolved"]:
        raise ValueError("Expected a failed patch")
    return example["diff"]


def test_reductions():
    from swebench.harness.test_spec.test_spec import make_test_spec

    pins = images()
    tickets = dataset(cases=FAILED)
    for task in FAILED:
        for i, diff in enumerate(variants(original(task)), 1):
            start = time.monotonic()
            spec = make_test_spec(tickets[task], namespace="swebench")
            result = evaluate(spec, pins[task], diff, f"omit-{i}", images=pins)
            result.update(patch_sha=sha(diff), elapsed=time.monotonic() - start)
            (ROOT / f"{task}.omit-{i}.score").write_text(json.dumps(result))


def collect():
    records = []
    for task in (*images(True), *images()):
        record = {
            "task": task,
            "dataset": DATA_SHA,
            "control": json.loads((ROOT / f"{task}.control").read_text()),
        }
        if task in FAILED:
            diff = original(task)
            record.update(original_sha=sha(diff), omissions=[])
            for i, variant in enumerate(variants(diff), 1):
                score = json.loads((ROOT / f"{task}.omit-{i}.score").read_text())
                if sha(variant) != score["patch_sha"]:
                    raise ValueError("Reduction digest mismatch")
                record["omissions"].append(score)
            modes = (*COMPACT, *DIRECT)
        elif task in images():
            modes = DIRECT
        else:
            refs = trial_input(task, "guided")["locations"]
            modes = (*PROJECT_MODES, "guided") if refs else PROJECT_MODES
            record["locations"] = refs
        record["runs"] = {mode: checked_score(task, mode) for mode in modes}
        records.append(record)
    validate(records)
    (ROOT / OUTPUT.name).write_text(json.dumps(records, indent=2) + "\n")
    return records


def validate(records):
    previous = {
        r["task"]: r for r in map(json.loads, PUBLISHED.read_text().splitlines())
    }
    pins = images(True)
    if [x["task"] for x in records] != [*pins, *images()]:
        raise ValueError("Missing or reordered transfer checks")
    for record in records:
        task = record["task"]
        runs = record["runs"]
        gold = check_control(record, pins if task in pins else images())
        if task in FAILED:
            source = previous[task]["runs"]["code6"]
            if source["resolved"] or source["patch_sha"] != record["original_sha"]:
                raise ValueError("Wrong initial failure")
            if len(record["omissions"]) != (2 if task.endswith("-8399") else 0):
                raise ValueError("Incomplete reductions")
            for candidate in record["omissions"]:
                passed = all(
                    candidate[k] == gold[k] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")
                )
                if (
                    passed != candidate["resolved"]
                    or not math.isfinite(candidate["elapsed"])
                    or candidate["elapsed"] <= 0
                    or not candidate["patch_sha"]
                ):
                    raise ValueError("Invalid reduction result")
            pairs = (COMPACT, DIRECT)
            expected = {*COMPACT, *DIRECT}
        elif task in previous:
            pairs = (DIRECT,)
            expected = set(DIRECT)
        else:
            pairs = (PROJECT_MODES,)
            expected = set(PROJECT_MODES)
            if bool(record["locations"]) != task.endswith(("-7462", "-7889")):
                raise ValueError("Unexpected explicit references")
            if record["locations"]:
                expected.add("guided")
        if set(runs) != expected:
            raise ValueError("Incomplete experiments")
        if task in previous:
            fast = previous[task]["runs"]["fast"]
            direct = runs["direct"]
            if (
                record["control"] != previous[task]["control"]
                or fast["snapshot_sha"] != direct["snapshot_sha"]
                or fast["calls"][0]["request_sha"] != direct["calls"][0]["request_sha"]
                or fast["direct"] != direct["direct"]
            ):
                raise ValueError("Mismatched original trial")
        for mode, r in runs.items():
            check_verdict(r, gold)
            if r["task"] != task or r["profile"] != mode or not r["calls"]:
                raise ValueError("Wrong trial")
        if runs["direct-repeat"]["direct"] != runs["direct"]["direct"]:
            raise ValueError("Changed shortcut decision")
        for pair in pairs:
            if len({runs[m]["snapshot_sha"] for m in pair}) != 1:
                raise ValueError("Unpaired snapshots")
            if len({runs[m]["calls"][0]["request_sha"] for m in pair}) != 1:
                raise ValueError("Different initial prompts")


def report(records):
    validate(records)
    previous = {
        r["task"]: r["runs"]
        for r in map(json.loads, PUBLISHED.read_text().splitlines())
    }
    groups = [previous.get(r["task"], {}) | r["runs"] for r in records]
    for mode in (*PROJECT_MODES, "guided", *COMPACT):
        rows = [g[mode] for g in groups if mode in g]
        print(
            mode,
            f"{sum(r['resolved'] for r in rows)}/{len(rows)}",
            f"{sum(r['elapsed'] for r in rows):.2f} s",
            f"{sum(len(r['calls']) for r in rows)} requests",
            f"{sum(r['grade_seconds'] for r in rows):.2f} s grading",
        )
    same = sum(
        g["direct"]["patch_sha"] == g["direct-repeat"]["patch_sha"]
        and bool(g["direct"]["patch_sha"])
        for g in groups
    )
    print(f"{same}/{len(groups)} identical nonempty patches across direct runs")
    fallback = [g["direct"] for g in groups] + [
        g["fast"] for g in groups if not g["direct"]["resolved"]
    ]
    print(
        "Simulated direct then fast on failed checks",
        f"{sum(r['resolved'] for r in fallback)}/{len(groups)}",
        f"{sum(r['elapsed'] for r in fallback):.2f} s agent",
        f"{sum(r['grade_seconds'] for r in fallback):.2f} s grading",
    )
    for r in records:
        print(
            r["task"],
            *(
                f"{name} {trial['elapsed']:.2f}{'' if trial['resolved'] else '*'}"
                for name, trial in r["runs"].items()
            ),
        )
        for i, case in enumerate(r.get("omissions", []), 1):
            print(f"  omit {i}: {case['elapsed']:.2f} s, resolved={case['resolved']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--collect", action="store_true")
    group.add_argument("--test-reductions", action="store_true")
    args = parser.parse_args()
    if args.test_reductions:
        test_reductions()
    else:
        report(collect() if args.collect else json.loads(OUTPUT.read_text()))
