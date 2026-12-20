"""Grade one complete pass. Output only metrics, hashes and the verdict."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from . import pilot
from .grade import evaluate
from .prepare import dataset

FIELDS = (
    "task",
    "run",
    "profile",
    "request_sha",
    "stop",
    "prompt_tokens",
    "cache_n",
    "evaluated",
    "tokens",
    "wall",
    "prompt_ms",
    "decode",
)


def score(row, ticket, spec):
    task = row["task"]
    result = {k: row[k] for k in FIELDS}
    result["response_sha"] = pilot.sha(row["text"])
    try:
        diff = pilot.patch(pilot.CASES[task], ticket["source"], row["text"])
    except ValueError:
        return dict(result, patch_sha=None, resolved=False, error="invalid_edit")
    result["patch_sha"] = pilot.sha(diff)
    return dict(result, **evaluate(spec, ticket["image"], diff, f"run-{row['run']}"))


def main(run):
    from swebench.harness.test_spec.test_spec import make_test_spec

    tickets = dataset()
    inputs = json.loads((pilot.ROOT / "inputs.json").read_text())
    path = pilot.ROOT / f"run-{run}.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    for task, row in zip(pilot.CASES, rows, strict=True):
        pilot.validate(row, task, run, inputs[task])
    with ThreadPoolExecutor(2) as pool:
        jobs = [
            pool.submit(
                score,
                row,
                inputs[task],
                make_test_spec(tickets[task], namespace="swebench"),
            )
            for task, row in zip(pilot.CASES, rows, strict=True)
        ]
        results = [job.result() for job in jobs]
    (pilot.ROOT / f"scores-{run}.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in results)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=int, choices=range(1, len(pilot.ORDER) + 1))
    main(parser.parse_args().run)
