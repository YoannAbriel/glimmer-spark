"""Verify local trajectories and grade candidate edits in isolated containers."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor

from evaluation import suite
from evaluation.verified.grade import controls, evaluate
from evaluation.verified.pilot import ROOT as LOGS
from evaluation.verified.pilot import sha
from evaluation.verified.prepare import dataset

from .feedback import diagnostic
from .prepare import EXCLUDED, PARTIAL, ROOT, images
from .run import AUTO, MODES, RETRIES, trial, trial_input, truncated


def replay(ticket, profile, row):
    task = ticket["instance_id"]
    if (
        row["task"] != task
        or row["profile"] != profile
        or row["snapshot_sha"] != sha(json.dumps(ticket, sort_keys=True))
    ):
        raise ValueError("Wrong snapshot or profile")
    calls = iter(row["calls"])

    def ask(body, *, prefill=False):
        call = next(calls, None)
        if (
            not call
            or call["task"] != task
            or call["request_sha"] != suite.digest(body)
            or call.get("prefill", False) is not prefill
            or call["cache_n"] != 0
            or call["evaluated"] != call["prompt_tokens"]
        ):
            raise ValueError(f"Unexpected request for {task}")
        return call

    # Supply recorded answers only. No model calls or filesystem writes.
    result = trial(ticket, profile, ask)
    if (
        (result["direct"] != row.get("direct", False))
        or next(calls, None) is not None
        or any(
            result.get(k) != row.get(k)
            for k in ("calls", "opened", "paths", "diff", "error", "route", "shared")
        )
    ):
        raise ValueError(f"Trajectory mismatch for {task}")
    return result


def score(ticket, profile):
    from swebench.harness.test_spec.test_spec import make_test_spec

    task = ticket["instance_id"]
    pins = images() | images(True) | images(routing=True) | images(holdout=True)
    row = json.loads((ROOT / f"{task}.{profile}.json").read_text())
    result = replay(trial_input(task, profile), profile, row)
    summary = {
        k: row[k]
        for k in ("profile", "task", "snapshot_sha", "elapsed", "opened", "paths")
    }
    summary["direct"] = result["direct"]
    summary["calls"] = [
        {
            k: c[k]
            for k in (
                "request_sha",
                "tokens",
                "prompt_tokens",
                "cache_n",
                "wall",
                "stop",
            )
        }
        for c in row["calls"]
    ]
    if profile in AUTO:
        summary["route"] = result["route"]
        summary["shared"] = result["shared"]
        for call, raw in zip(summary["calls"], row["calls"], strict=True):
            call["prefill"] = raw.get("prefill", False)
    if result["diff"]:
        start = time.monotonic()
        spec = make_test_spec(ticket, namespace="swebench")
        verdict = evaluate(
            spec, pins[task], result["diff"], f"explore-{profile}", images=pins
        )
        summary.update(
            verdict,
            patch_sha=sha(result["diff"]),
            grade_seconds=round(time.monotonic() - start, 4),
        )
    else:
        summary.update(
            resolved=False, error=result["error"], patch_sha=None, grade_seconds=0
        )
    if profile == "code6" and not summary["resolved"]:
        message = summary.get("error") or diagnostic(
            (LOGS / f"{task}-explore-code6.log").read_text()
        )
        (ROOT / f"{task}.feedback").write_text(message)
    (ROOT / f"{task}.{profile}.score").write_text(json.dumps(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=(*MODES, "controls"))
    parser.add_argument("--task")
    parser.add_argument("--sphinx", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--routing", action="store_true")
    args = parser.parse_args()
    pins = images(args.sphinx, routing=args.routing, holdout=args.holdout)
    if args.task and args.task not in pins:
        parser.error("Unknown task for this suite")
    tasks = dataset(cases=pins)

    def run(task):
        if args.mode in RETRIES and not (ROOT / f"{task}.feedback").exists():
            return
        if args.mode == "extended" and not truncated(task):
            return
        if args.mode == "guided" and not trial_input(task, "guided")["locations"]:
            return
        if args.mode == "controls":
            _, result = controls(
                tasks[task],
                images=pins,
                expected_failure=task in EXCLUDED,
                baseline_passes=PARTIAL.get(task, 0),
            )
            (ROOT / f"{task}.control").write_text(json.dumps(result))
        elif task not in EXCLUDED:
            score(tasks[task], args.mode)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, [args.task] if args.task else pins))


if __name__ == "__main__":
    main()
