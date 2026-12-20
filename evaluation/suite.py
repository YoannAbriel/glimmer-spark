"""Paired, single-stream Glimmer evaluation. This module never runs generated code."""

import argparse
import fcntl
import hashlib
import json
import re
import signal
import sys
import time
from contextlib import contextmanager

import bench
import quality
import serve

PYTHON = {
    "ranges": "Given a list of integers, deduplicate and sort. Return a list of inclusive [start,end] lists for maximal runs of consecutive integers.",
    "merge": "Implement JSON Merge Patch given [target,patch]. A non-object patch replaces the target. For an object patch, start with the target if it is an object, otherwise {}. Null members delete keys, other members recurse. Do not mutate either input.",
    "dependencies": "Given a dict mapping package names to lists of dependencies, return the lexicographically smallest valid install order (list of names). Include dependencies missing as keys. Return null on cycles. Duplicate edges count only once.",
    "peak": "Given a list of half-open integer intervals [start,end), ignore empty or reversed intervals. Return [maximum overlap, earliest time at that maximum], or [0,null] if none. Avoid iteration over individual times.",
    "semver": "Given a list of valid SemVer 2 version strings, return them in ascending precedence order. Ignore build metadata for precedence. Preserve input order among ties. Standard library only.",
    "columns": "Given CSV text, return rows as dictionaries using the first row as column names. Skip entirely blank lines, preserve quoted commas and newlines, fill missing fields with null, ignore extra fields. Return [] if there is no header.",
}
SCHEMA = (
    "jobs(id INTEGER PRIMARY KEY, team TEXT, day INTEGER, cost INTEGER, state TEXT)"
)
SQL = {
    "latest": "For each team return (team,id) for the latest job, breaking day ties by largest id. Sort by team.",
    "running": "For each team and day with at least one done job, return (team,day,cumulative_cost) summing done jobs through that day. Sort by team then day.",
    "missing": "Return (team, job_count) for teams with no done job and at least two jobs. Sort by count descending then team ascending.",
    "runner_up": "Return (team,second_largest_distinct_cost) per team. Return NULL for teams with only one distinct cost. Sort by team.",
    "streak": "Return (team,length) for each team's longest run of consecutive distinct days with done jobs. Omit teams without done jobs. Sort by team.",
    "above_avg": "Return (id,team) for jobs whose cost exceeds the average of all other jobs in that team. Exclude one-job teams. Sort by id.",
}
JSON_TASKS = {
    "stock": "Begin with stock A=4,B=0,C=1. Apply A->B 3, B->C 4, C->A 1, A->B 2, B->A 4 in order. Skip a transfer if stock is insufficient. Return an object with keys A,B,C and skipped (list of 1-based indices).",
    "paging": "Events (id,time) are (b,8),(c,7),(a,7),(z,8),(x,4),(d,7). Sort time descending then id ascending. Return the next three IDs strictly after (a,7) as an array.",
    "offsets": "Return the following timestamps as a JSON array of strings in UTC YYYY-MM-DDTHH:MMZ in input order: 2024-03-01T00:15+01:00, 2023-12-31T23:45-04:30, 2024-06-30T08:00+05:45.",
    "rollup": "Log pairs (path,bytes): /a/x 10, /b/y 3, /a/x 6, /a/z/u 8, /ab/t 9. Only the last size of each path counts. Return total recursive bytes as an object for exactly /, /a, /a/z, /b, /ab.",
    "backoff": "Send at t=0. After failure number n (from 1), retry after min(3*2^(n-1),10) seconds. All attempts fail. Suppress sends at t>=30. Return the array of integer send times.",
    "percentile": "Latencies are [9,3,4,4,8,10,20,1,2,6]. Return an object with median (average middle two), p90 (nearest rank) and slow (count strictly above 8).",
}
GROUPS = {
    **dict.fromkeys(quality.PROMPTS, "original"),
    **dict.fromkeys(PYTHON, "python"),
    **dict.fromkeys(SQL, "sql"),
    **dict.fromkeys(JSON_TASKS, "json"),
}
PROFILES = ("reference", "code6")


def request(task):
    if task in quality.PROMPTS:
        return quality.request(task)
    if task in PYTHON:
        prompt = (
            "Return only Python source defining solve(data). Standard library only. No markdown or tests. Use None for JSON null. "
            + PYTHON[task]
        )
    elif task in SQL:
        prompt = (
            f"Return only one SQLite query without markdown. Schema: {SCHEMA}. No null inputs. State is 'done' or 'failed'. "
            + SQL[task]
        )
    else:
        prompt = "Return only JSON. No markdown. " + JSON_TASKS[task]
    body = quality.request("queue")
    body["messages"][0]["content"] = prompt
    return body


def digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def validate(rows):
    seen = set()
    for r in rows:
        key = (r["profile"], r["task"])
        if (
            key in seen
            or key[1] not in GROUPS
            or r["request_sha"] != digest(request(key[1]))
        ):
            raise ValueError("Duplicate or mismatched request")
        seen.add(key)
    if seen != {(p, t) for p in PROFILES for t in GROUPS}:
        raise ValueError("Incomplete comparison")


@contextmanager
def session(profile, tag):
    if profile not in (*PROFILES, "direct") or not re.fullmatch(r"[A-Za-z0-9_-]+", tag):
        raise ValueError("Invalid profile or tag")
    with (bench.LAB / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if bench.shell("ss", "-H", "-ltn", f"sport = :{bench.PORT}"):
            raise SystemExit("Lab busy")
        cmd, env = (
            quality.profile_command(profile)
            if profile == "reference"
            else serve.tuned_command(profile)
        )
        log = bench.LAB / f"{tag}-{profile}.server"
        with bench.server(cmd, env, log) as proc:
            bench.measure(proc, log, "warm", 24, 0, 1, False)
            yield proc, log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("profile", choices=PROFILES)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.tag):
        parser.error("Invalid tag")
    dest = bench.LAB / f"{args.tag}-{args.profile}.jsonl"
    with dest.open("x") as out, session(args.profile, args.tag) as (proc, log):
        for task in GROUPS:
            row = quality.generate(proc, log, task, request(task))
            print(json.dumps(dict(profile=args.profile, **row)), file=out, flush=True)
            print(time.strftime("%T"), task, row["stop"], row["wall"], flush=True)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    main()
