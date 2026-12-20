"""Time a fresh Spark session and two overlapping local Docker graders."""

import argparse
import json
import math
import re
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from evaluation.verified.prepare import dataset

from .prepare import ROOT, images
from .score import score

MODES = ("reopen", "direct", "fast", "cap512")


def check_clock(events, tasks, wall):
    if list(events) != list(tasks) or not math.isfinite(wall):
        raise ValueError("Missing or reordered trials")
    previous = 0
    for ready, start, end in events.values():
        if not previous < ready <= start <= end <= wall:
            raise ValueError("Invalid trial clock")
        previous = ready
    workers = [0, 0]
    for _, start, end in sorted(events.values(), key=lambda row: row[1]):
        if min(workers) > start:
            raise ValueError("More than two simultaneous graders")
        workers[workers.index(min(workers))] = end


def measure(ssh, repo, mode, python="python3"):
    pins = images(holdout=True)
    tickets = dataset(cases=pins)
    output = ROOT / f"holdout-{mode}.clock"
    if output.exists() or any((ROOT / f"{t}.{mode}.json").exists() for t in pins):
        raise FileExistsError("Use a clean lab directory for a new measurement")
    prefix = f"cd {shlex.quote(repo)} && "
    command = prefix + f"{python} -u -m evaluation.explore.run {mode} --holdout"

    def now():
        return round(time.monotonic() - origin, 4)

    def verify(task, ready):
        start = now()
        path = ROOT / f"{task}.{mode}.json"
        raw = subprocess.check_output(
            [*ssh, prefix + "cat " + shlex.quote(str(path))], timeout=60
        )
        with path.open("xb") as out:
            out.write(raw)
        score(tickets[task], mode)
        return [ready, start, now()]

    pending = {}
    with ThreadPoolExecutor(2) as pool:
        origin = time.monotonic()
        with subprocess.Popen(
            [*ssh, command], stdout=subprocess.PIPE, text=True
        ) as proc:
            for line in proc.stdout:
                print(mode, now(), line.strip(), flush=True)
                task = line.split(maxsplit=1)[0] if line.strip() else ""
                if task in pins and task not in pending:
                    pending[task] = pool.submit(verify, task, now())
            if proc.wait():
                raise RuntimeError("Remote generation failed")
        events = {t: f.result() for t, f in pending.items()}
        wall = now()
    check_clock(events, pins, wall)
    with output.open("x") as out:
        json.dump({"wall": wall, "events": events}, out)
    print(mode, "total", wall, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH alias for the trusted generation host")
    parser.add_argument(
        "repo", help="Checkout path, absolute or relative to remote home"
    )
    parser.add_argument("mode", choices=MODES)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_@.-]*", args.host):
        parser.error("Invalid SSH alias")
    measure(["ssh", "-o", "BatchMode=yes", args.host], args.repo, args.mode)
