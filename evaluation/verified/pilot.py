"""One-file, one-shot paired repair pilot on SWE-bench Verified."""

import difflib
import hashlib
import json
import signal
import sys
import time
from pathlib import Path

import quality
from evaluation import agent, suite

ROOT = Path(".lab/swe")
CASES = {
    "django__django-10999": "django/utils/dateparse.py",
    "django__django-11119": "django/template/engine.py",
    "django__django-11133": "django/http/response.py",
    "pytest-dev__pytest-5262": "src/_pytest/capture.py",
    "pytest-dev__pytest-6202": "src/_pytest/python.py",
    "pytest-dev__pytest-7521": "src/_pytest/capture.py",
}
ORDER = ("reference", "code6", "code6", "reference")
DATA_SHA = "a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd"


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def request(ticket, path, source):
    body = quality.request("queue")
    body["messages"][0]["content"] = (
        f"Issue:\n{ticket['problem_statement']}\n\nSource file {path}:\n{source}\n\n"
        + agent.GUIDE
        + " Make a minimal correct fix. Preserve unrelated behavior."
    )
    return body


def patch(path, source, response):
    updated = agent.apply(source, response)
    return "".join(
        difflib.unified_diff(
            source.splitlines(True), updated.splitlines(True), "a/" + path, "b/" + path
        )
    )


def validate(row, task, run, ticket):
    body = request(ticket, CASES[task], ticket["source"])
    if (
        row["task"] != task
        or row["run"] != run
        or row["profile"] != ORDER[run - 1]
        or row["request_sha"] != suite.digest(body)
        or row["cache_n"] != 0
        or row["evaluated"] != row["prompt_tokens"]
    ):
        raise ValueError(f"Unpaired or cached request in run {run} for {task}")


def generate():
    inputs = json.loads((ROOT / "inputs.json").read_text())
    for run, profile in enumerate(ORDER, 1):
        dest = ROOT / f"run-{run}.jsonl"
        if dest.exists():
            rows = [json.loads(line) for line in dest.read_text().splitlines()]
            for task, row in zip(CASES, rows, strict=True):
                validate(row, task, run, inputs[task])
            continue
        # Let the utilization sample from the previous server expire.
        if run > 1:
            time.sleep(5)
        with suite.session(profile, f"swe-{run}") as (proc, log), dest.open("x") as out:
            for task, path in CASES.items():
                ticket = inputs[task]
                body = request(ticket, path, ticket["source"])
                row = quality.generate(proc, log, task, body)
                print(
                    json.dumps(dict(run=run, profile=profile, **row)),
                    file=out,
                    flush=True,
                )
                print(run, profile, task, row["tokens"], row["wall"], flush=True)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    generate()
