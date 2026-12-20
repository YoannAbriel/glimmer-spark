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
from .prepare import EXCLUDED, ROOT, images
from .propose import prioritize
from .repair import repair

COMPACT = ("compact", "compact-direct")
RETRIES = ("retry", "extended", *COMPACT)
AUTO = {"auto": 2, "auto4": 4, "reopen": 4, "cap512": 4}
MODES = (*suite.PROFILES, *AUTO, "fast", "direct", "direct-repeat", "guided", *RETRIES)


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


def trial_input(task, label):
    if label == "guided":
        ticket = load(task)
        return dict(
            ticket, locations=prioritize(ticket["files"], ticket["problem_statement"])
        )
    if label not in COMPACT:
        return load(task, label in ("retry", "extended"))
    first = json.loads((ROOT / f"{task}.code6.json").read_text())
    return dict(
        load(task),
        previous=first["diff"],
        feedback=(ROOT / f"{task}.feedback").read_text(),
    )


def trial(ticket, label, ask):
    if label == "reselect":
        return solve(
            ticket, lambda body: ask(dict(body, max_tokens=1024)), single_attempt=True
        )
    if label == "quick":
        return solve(
            ticket, lambda body: ask(body, prefill=True), fast=True, single_attempt=True
        )
    if label in COMPACT:
        return repair(ticket, ask)

    def capped(body, *, prefill):
        return ask(dict(body, max_tokens=512), prefill=prefill)

    return solve(
        ticket,
        capped if label == "cap512" else ask,
        fast=label in ("fast", "direct", "direct-repeat", "guided"),
        adaptive=label == "extended",
        auto=label in AUTO,
        minimum=AUTO.get(label, 2),
        reopen=label in ("reopen", "cap512"),
    )


def main(label, sphinx=False, routing=False, holdout=False):
    retry = label in RETRIES
    profile = "code6" if retry or label in (*AUTO, "fast", "guided") else label
    if label in ("compact-direct", "direct-repeat"):
        profile = "direct"
    tasks = images(sphinx, routing=routing, holdout=holdout)
    with suite.session(profile, "explore") as (proc, log):
        for task in tasks:
            if task in EXCLUDED:
                continue
            path = ROOT / f"{task}.{label}.json"
            if retry and not (ROOT / f"{task}.feedback").exists():
                continue
            if label == "extended" and not truncated(task):
                continue
            ticket = trial_input(task, label)
            if label == "guided" and not ticket["locations"]:
                continue
            if path.exists():
                raise FileExistsError(path)

            def ask(body, task=task, *, prefill=False):
                return quality.generate(proc, log, task, body, prefill=prefill)

            result = trial(ticket, label, ask)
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
    parser.add_argument("profile", choices=MODES)
    parser.add_argument("--sphinx", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--routing", action="store_true")
    args = parser.parse_args()
    main(args.profile, args.sphinx, args.routing, args.holdout)
