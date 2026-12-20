"""Drive a single Spark engine from a Docker host without access to the answer key."""

import argparse
import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import quality
from evaluation import suite
from evaluation.verified.pilot import sha

from .loop import cycle, probe
from .prepare import images
from .run import load, trial
from .score import replay

ROOT = Path(".lab/loop")
CHECKS = Path(__file__).with_name("checks")


def request(line):
    pair = json.loads(line)
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError("Expected a ticket and mode")
    task, mode = pair
    if (
        not isinstance(task, str)
        or task not in images(holdout=True)
        or mode not in ("quick", "fast", "reselect")
    ):
        raise ValueError("Unexpected task or profile")
    return task, mode


def worker():
    with suite.session("code6", "loop") as (proc, log):
        for line in sys.stdin:
            task, mode = request(line)
            ticket = load(task)

            def ask(body, *, prefill=False, task=task):
                return quality.generate(proc, log, task, body, prefill=prefill)

            row = trial(ticket, mode, ask)
            row.update(
                task=task,
                profile=mode,
                snapshot_sha=sha(json.dumps(ticket, sort_keys=True)),
            )
            print(json.dumps(row), flush=True)


def run_one(proc, task, pin, *, reselect=False):
    start = time.monotonic()
    ticket = load(task)
    source = (CHECKS / f"{task}.py").read_text()
    rows = []

    def generate(mode):
        print(json.dumps([task, mode]), file=proc.stdin, flush=True)
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("Generation host disconnected")
        row = json.loads(line)
        replay(ticket, mode, row)
        rows.append({"row": row, "probe_seconds": 0})
        return row

    def check(diff):
        then = time.monotonic()
        verdict = probe(pin, source, diff, commit=ticket["base_commit"])
        rows[-1]["probe_seconds"] = round(time.monotonic() - then, 4)
        return verdict

    accepted, trace = cycle(generate, check, reselect=reselect)
    result = {
        "task": task,
        "image": pin,
        "probe_sha": sha(source),
        "attempts": rows,
        "trace": trace,
        "patch_sha": sha(accepted["diff"]) if accepted else None,
        "seconds": round(time.monotonic() - start, 4),
    }
    dest = ROOT / "reselect" if reselect else ROOT
    with (dest / f"{task}.json").open("x") as out:
        json.dump(result, out)
    print(task, trace, result["seconds"], flush=True)


def measure(command, *, reselect=False):
    dest = ROOT / "reselect" if reselect else ROOT
    dest.mkdir(parents=True, exist_ok=True)
    pins = images(holdout=True)
    if reselect:
        pins = {
            t: pin
            for t, pin in pins.items()
            if json.loads((ROOT / f"{t}.json").read_text())["trace"][0] == "empty"
        }
    if (
        not pins
        or any((dest / f"{t}.json").exists() for t in pins)
        or (dest / "clock").exists()
    ):
        raise FileExistsError("Expected unmeasured tickets in the loop directory")
    start = time.monotonic()
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:
        try:
            for task, pin in pins.items():
                run_one(proc, task, pin, reselect=reselect)
        finally:
            proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Remote worker failed")
    elapsed = round(time.monotonic() - start, 4)
    (dest / "clock").write_text(json.dumps(elapsed))
    print("Through final probe", elapsed, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--host")
    parser.add_argument("--repo")
    parser.add_argument(
        "--reselect",
        action="store_true",
        help="Rerun the missing-edit subset separately",
    )
    args = parser.parse_args()
    if args.worker:
        worker()
    elif args.repo and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_@.-]*", args.host or ""):
        measure(
            [
                "ssh",
                "-o",
                "BatchMode=yes",
                args.host,
                f"cd {shlex.quote(args.repo)} && python3 -u -m evaluation.explore.loop_bench --worker",
            ],
            reselect=args.reselect,
        )
    else:
        parser.error("Supply a trusted --host and --repo")
