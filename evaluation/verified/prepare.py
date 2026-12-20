"""Extract only the public issue and fixed source file for each prompt."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from .pilot import CASES, DATA_SHA, ROOT, request


def dataset(columns=None, cases=CASES):
    import pyarrow.parquet as pq

    data = ROOT / "verified.parquet"
    if hashlib.sha256(data.read_bytes()).hexdigest() != DATA_SHA:
        raise ValueError("Unexpected Verified dataset")
    rows = pq.read_table(data, columns=columns).to_pylist()
    return {row["instance_id"]: row for row in rows if row["instance_id"] in cases}


def container(image):
    return [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--platform",
        "linux/amd64",
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        "4g",
        "--cpus",
        "2",
        "--pids-limit",
        "256",
        "--workdir",
        "/testbed",
        "--entrypoint",
        "/bin/bash",
        "-i",
        image,
    ]


IMAGES = json.loads(Path(__file__).with_name("images.json").read_text())


def prepare(pull=False):
    inputs = {}
    tickets = dataset(["instance_id", "base_commit", "problem_statement"])
    for task, path in CASES.items():
        row = tickets[task]
        digest = IMAGES[task]
        if pull:
            subprocess.run(
                ["docker", "pull", "--platform", "linux/amd64", digest], check=True
            )
        source = subprocess.check_output(
            container(digest)
            + ["-c", 'git show "$1:$2"', "bash", row["base_commit"], path],
            text=True,
            input="",
            timeout=60,
        )
        size = len(json.dumps(request(row, path, source)))
        if not source or not source.endswith("\n") or size > 120000:
            raise ValueError(f"Invalid input for {task}")
        inputs[task] = dict(**row, source=source, image=digest)
        print(task, size, flush=True)
    (ROOT / "inputs.json").write_text(json.dumps(inputs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pull",
        action="store_true",
        help="Download the six pinned x86_64 images first.",
    )
    prepare(parser.parse_args().pull)
