"""Score reviewed visible answers in disposable offline Python containers."""

import argparse
import hashlib
import json
import pathlib
import subprocess
from collections import Counter

import quality


def main():
    p = argparse.ArgumentParser()
    p.add_argument("responses", type=pathlib.Path)
    p.add_argument(
        "--image",
        required=True,
        help="Local image with python3 and no declared volumes",
    )
    args = p.parse_args()
    if args.image.startswith("-"):
        p.error("invalid image")
    spec = json.loads(
        subprocess.check_output(["docker", "image", "inspect", args.image])
    )[0]
    if spec["Config"].get("Volumes"):
        p.error("image declares volumes")
    checker = pathlib.Path(__file__).with_name("cases.py").read_text()
    repeats = Counter()
    for line in args.responses.read_text().splitlines():
        row = json.loads(line)
        name = row["task"]
        body = json.dumps(quality.request(name), sort_keys=True).encode()
        if row["request_sha"] != hashlib.sha256(body).hexdigest():
            raise ValueError("request changed")
        key = (row["profile"], name)
        repeats[key] += 1
        result = {
            "profile": key[0],
            "task": name,
            "run": repeats[key],
            "words": len(row["text"].split()),
        }
        if name != "review":
            cmd = [
                "docker",
                "run",
                "--pull",
                "never",
                "--rm",
                "-i",
                "--network",
                "none",
                "--runtime=runc",
                "--user",
                "65534:65534",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--pids-limit",
                "12",
                "--cpus=1",
                "--memory=256m",
                "--ulimit",
                "cpu=40:45",
                "--workdir",
                "/",
                "--entrypoint",
                "python3",
                spec["Id"],
                "-IS",
                "-c",
                checker,
                "--inside-container",
            ]
            data = json.dumps({**row, "source": quality.SOURCE}).encode()
            try:
                result.update(
                    json.loads(subprocess.check_output(cmd, input=data, timeout=60))
                )
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
                if isinstance(
                    exc, subprocess.CalledProcessError
                ) and exc.returncode in (125, 126, 127):
                    raise
                result.update(passed=0, failure=str(type(exc).__name__))
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
