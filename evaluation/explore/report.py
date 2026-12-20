"""Check paired edits and compare time spent producing and verifying each patch."""

import argparse
import json
import math
from pathlib import Path

from evaluation.verified.pilot import DATA_SHA, sha

from .prepare import ROOT, images
from .run import AUTO, trial_input, truncated
from .score import replay

MODES = ("reference", "code6", "fast")
PUBLISHED = Path("results/explore.jsonl")


def checked_score(task, mode):
    score = json.loads((ROOT / f"{task}.{mode}.score").read_text())
    row = json.loads((ROOT / f"{task}.{mode}.json").read_text())
    result = replay(trial_input(task, mode), mode, row)
    diff = result["diff"]
    if score["patch_sha"] != (sha(diff) if diff else None) or any(
        score[k] != row[k] for k in ("opened", "paths", "snapshot_sha", "elapsed")
    ):
        raise ValueError(f"Grade does not match local run: {task} {mode}")
    for call, raw in zip(score["calls"], result["calls"], strict=True):
        if any(
            (raw.get(k, False) if k == "prefill" else raw[k]) != v
            for k, v in call.items()
        ):
            raise ValueError("Call record mismatch")
    if mode in AUTO and any(score[k] != result[k] for k in ("route", "shared")):
        raise ValueError("Routing decision mismatch")
    score["direct"] = result["direct"]
    return score


def check_control(record, pins):
    task = record["task"]
    c = record["control"]
    gold = c["gold"]
    if (
        record["dataset"] != DATA_SHA
        or c["image"] != pins[task]
        or c["base"]["resolved"]
        or not gold["resolved"]
        or c["base"]["FAIL_TO_PASS"]
        or not gold["FAIL_TO_PASS"]
        or c["base"]["PASS_TO_PASS"] != gold["PASS_TO_PASS"]
    ):
        raise ValueError(f"Bad controls for {task}")
    return gold


def check_verdict(r, gold):
    wall = sum(call["wall"] for call in r["calls"])
    if (
        not math.isfinite(r["elapsed"])
        or not 0 < wall <= r["elapsed"] + 0.01
        or any(call["cache_n"] for call in r["calls"])
    ):
        raise ValueError("Invalid timings or prompt reuse")
    if not set(r["paths"]) <= set(r["opened"]) or bool(r["paths"]) != bool(
        r["patch_sha"]
    ):
        raise ValueError("Unverified files")
    passed = bool(r["patch_sha"]) and all(
        r[key] == gold[key] for key in ("FAIL_TO_PASS", "PASS_TO_PASS")
    )
    if r["resolved"] != passed or bool(r["patch_sha"]) != (r["grade_seconds"] > 0):
        raise ValueError("Inconsistent verdict or missing test time")


def collect():
    """Rebuild every local diff and compare it to its graded digest."""
    records = []
    for task in images():
        controls = json.loads((ROOT / f"{task}.control").read_text())
        runs = {}
        for mode in (*MODES, "retry", "extended"):
            if mode == "retry" and runs["code6"]["resolved"]:
                continue
            if mode == "extended" and not truncated(task):
                continue
            runs[mode] = checked_score(task, mode)
        records.append(
            {"task": task, "dataset": DATA_SHA, "control": controls, "runs": runs}
        )
    validate(records)
    (ROOT / "explore.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    return records


def validate(records):
    pins = images()
    if [r["task"] for r in records] != list(pins):
        raise ValueError("Unexpected or incomplete task set")
    for record in records:
        task = record["task"]
        gold = check_control(record, pins)
        runs = record["runs"]
        expected = set(MODES)
        if not runs.get("code6", {}).get("resolved"):
            expected.add("retry")
            retry = runs.get("retry", {})
            if not retry.get("patch_sha") and any(
                call["stop"] == "length" for call in retry.get("calls", [])
            ):
                expected.add("extended")
        if set(runs) != expected:
            raise ValueError("Missing trial or unexpected retry")
        if (
            "extended" in runs
            and runs["extended"]["snapshot_sha"] != runs["retry"]["snapshot_sha"]
        ):
            raise ValueError("Mismatched diagnostic input")
        ref = runs["reference"]
        for mode, r in runs.items():
            if r["task"] != task or r["profile"] != mode or not r["calls"]:
                raise ValueError("Wrong run")
            if mode in MODES and r["snapshot_sha"] != ref["snapshot_sha"]:
                raise ValueError("Different snapshots")
            if r["direct"]:
                if mode != "fast":
                    raise ValueError("Unexpected shortcut")
            elif (
                mode in MODES
                and r["calls"][0]["request_sha"] != ref["calls"][0]["request_sha"]
            ):
                raise ValueError("Unpaired location requests")
            check_verdict(r, gold)


def summary(records):
    validate(records)
    for mode in (*MODES, "retry", "extended"):
        rows = [r["runs"][mode] for r in records if mode in r["runs"]]
        print(
            mode,
            f"{sum(r['resolved'] for r in rows)}/{len(rows)} resolved",
            f"{sum(len(r['calls']) for r in rows)} calls",
            f"{sum(r['elapsed'] for r in rows):.2f} s agent",
            f"{sum(r['grade_seconds'] for r in rows):.2f} s grader",
        )
    for record in records:
        print(
            record["task"],
            *(
                f"{mode} {r['elapsed']:.2f}{'' if r['resolved'] else '*'}"
                for mode, r in record["runs"].items()
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--collect",
        action="store_true",
        help="Verify local runs and export to .lab/explore/explore.jsonl",
    )
    args = parser.parse_args()
    summary(
        collect()
        if args.collect
        else [json.loads(line) for line in PUBLISHED.read_text().splitlines()]
    )
