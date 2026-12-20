"""Generate local repairs from unlabelled repository snapshots."""

import argparse
import gzip
import json
import signal
import sys

import quality
from evaluation import suite
from evaluation.verified.pilot import sha

from .agent import solve
from .feedback import augment
from .prepare import ROOT, images


def load(task, retry=False):
    with gzip.open(ROOT / f"{task}.json.gz", "rt", encoding="utf8") as f:
        ticket = json.load(f)
    if retry:
        first = json.loads((ROOT / f"{task}.code6.json").read_text())
        ticket = augment(ticket, (ROOT / f"{task}.feedback").read_text(), first["diff"])
    return ticket


def truncated(task):
    path = ROOT / f"{task}.retry.json"
    if not path.exists():
        return False
    row = json.loads(path.read_text())
    return not row["diff"] and any(c["stop"] == "length" for c in row["calls"])


def main(label):
    retry = label in ("retry", "extended")
    profile = "code6" if retry or label == "fast" else label
    with suite.session(profile, "explore") as (proc, log):
        for task in images():
            path = ROOT / f"{task}.{label}.json"
            if retry and not (ROOT / f"{task}.feedback").exists():
                continue
            if label == "extended" and not truncated(task):
                continue
            ticket = load(task, retry)
            if path.exists():
                raise FileExistsError(path)

            def ask(body, task=task):
                return quality.generate(proc, log, task, body)

            result = solve(
                ticket, ask, fast=label == "fast", adaptive=label == "extended"
            )
            row = dict(
                task=task,
                profile=label,
                snapshot_sha=sha(json.dumps(ticket, sort_keys=True)),
                **result,
            )
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(row))
            tmp.rename(path)
            print(
                task,
                result["elapsed"],
                len(result["calls"]),
                result["paths"],
                result.get("error", ""),
                flush=True,
            )


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "profile", choices=(*suite.PROFILES, "retry", "fast", "extended")
    )
    main(parser.parse_args().profile)
