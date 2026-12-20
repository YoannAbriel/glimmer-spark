"""Export read-only Python snapshots from pinned benchmark images."""

import argparse
import gzip
import io
import json
import re
import subprocess
import tarfile
from pathlib import Path

from evaluation.verified.prepare import IMAGES, container, dataset

ROOT = Path(".lab/explore")

# One test labelled FAIL_TO_PASS already passes. Report this ticket separately.
PARTIAL = {"django__django-11099": 1}

# Keep the full selection public, including failed reference controls.
EXCLUDED = {
    "django__django-10097": "Full Django suite fails on the original and reference revisions",
    "sphinx-doc__sphinx-8269": "External link checks fail offline",
    "sphinx-doc__sphinx-8475": "External link checks fail offline",
}


def images(sphinx=False, *, routing=False, holdout=False):
    if sum((routing, sphinx, holdout)) > 1:
        raise ValueError("Choose one suite")
    if holdout:
        return json.loads(Path(__file__).with_name("holdout.json").read_text())
    if routing:
        return json.loads(Path(__file__).with_name("routing.json").read_text())
    if sphinx:
        return json.loads(Path(__file__).with_name("sphinx.json").read_text())
    return IMAGES | json.loads(Path(__file__).with_name("extra.json").read_text())


def snapshot(image, row):
    prefix = {
        "django/django": "django/",
        "pytest-dev/pytest": "src/_pytest/",
        "sphinx-doc/sphinx": "sphinx/",
        "sympy/sympy": "sympy/",
    }[row["repo"]]
    raw = subprocess.check_output(
        container(image)
        + ["-c", 'git archive "$1" "$2"', "bash", row["base_commit"], prefix],
        input=b"",
        timeout=120,
    )
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        for entry in archive:
            name = entry.name
            if (
                entry.isfile()
                and name.startswith(prefix)
                and re.fullmatch(r"[A-Za-z0-9_/]+\.py", name)
                and "/tests/" not in name
                and "/migrations/" not in name
            ):
                files[name] = archive.extractfile(entry).read().decode("utf-8")
    if not files:
        raise ValueError("Empty repository")
    return files


def prepare(pins, pull=False):
    ROOT.mkdir(exist_ok=True, parents=True)
    rows = dataset(["repo", "base_commit", "instance_id", "problem_statement"], pins)
    for task, image in pins.items():
        if pull:
            subprocess.run(
                ["docker", "pull", "--platform", "linux/amd64", image], check=True
            )
        files = snapshot(image, rows[task])
        with gzip.open(ROOT / f"{task}.json.gz", "wt", encoding="utf-8") as out:
            json.dump(dict(**rows[task], files=files), out)
        print(task, len(files), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pull", action="store_true")
    parser.add_argument("--sphinx", action="store_true")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--routing", action="store_true")
    args = parser.parse_args()
    prepare(images(args.sphinx, routing=args.routing, holdout=args.holdout), args.pull)
