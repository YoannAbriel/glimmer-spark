"""Offline, one-slot comparison. Only synthetic prompts and checksums are saved."""

import argparse
import fcntl
import hashlib
import json
import re
import signal
import sys
import time
from pathlib import Path

import bench
import pilot
import quality
from serve import TUNED
from validate import validate


def configure(path, mode, width=96, match=10):
    cmd, env = bench.command("code", kernels="loop")
    cmd[cmd.index("-m") + 1] = str(path)
    if mode in ("code", *TUNED):
        if path not in [
            (bench.WEIGHTS / name).resolve() for name in ("fast.gguf", "current.gguf")
        ]:
            raise ValueError("DFlash only configured for the two local Glimmer aliases")
        if mode in TUNED:
            return pilot.apply_options(
                pilot.options(["compat", "quality", *TUNED[mode]]), cmd, env
            )
        return cmd, env
    del cmd[cmd.index("-md") : cmd.index("--jinja")]
    for key in list(env):
        if key.startswith(("SPARK_", "SPEC_TREE_")):
            del env[key]
    env["LD_LIBRARY_PATH"] = ":".join(
        str(bench.LAB / item) for item in ["pilot", "build/bin"]
    )
    env["SPARK_TRACE"] = "1"
    if mode in ("linear", "simple"):
        cmd.extend(
            [
                "--spec-type",
                "ngram-simple",
                "--spec-ngram-simple-size-n",
                str(match),
                "--spec-ngram-simple-size-m",
                str(width),
                "--spec-ngram-simple-min-hits",
                "1",
            ]
        )
        if mode == "linear":
            env["SPARK_LINEAR"] = str(match)
    elif mode != "plain":
        raise ValueError("unknown mode")
    return cmd, env


def verify(name, row):
    if row["stop"] != "stop":
        return False
    text = row["text"].strip()
    code = re.sub(r"^\x60\x60\x60[^\n]*\n|\n\x60\x60\x60$", "", text)
    try:
        if name == "check":
            values = json.loads(text)
            return values == [i * i for i in range(1, 11)] and all(
                type(v) is int for v in values
            )
        if name in ("leap", "clamp"):
            return validate(name, code) > 0
        return code == bench.EXPECTED[name]
    except (
        KeyError,
        TypeError,
        ValueError,
        SyntaxError,
        ArithmeticError,
        RecursionError,
    ):
        return False


def request(name, glimmer, schema=False):
    body = quality.request("slots")
    body.update(seed=110, max_tokens=1800 if name in bench.EDITS else 512)
    body["messages"][0]["content"] = bench.PROMPTS[name]
    if name == "check" and schema:
        body["response_format"] = {
            "type": "json_object",
            "schema": {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 10,
                "maxItems": 10,
            },
        }
    if not glimmer:
        del body["reasoning_effort"]
        body["chat_template_kwargs"] = {"enable_thinking": False}
    return body


def main():
    p = argparse.ArgumentParser()
    p.add_argument("tag")
    p.add_argument("path", type=Path)
    p.add_argument(
        "modes", nargs="+", choices=["plain", "simple", "linear", "code", *TUNED]
    )
    p.add_argument(
        "--tasks",
        nargs="+",
        choices=["check", "clamp", "leap", *bench.EDITS],
        default=["check", "leap", "edit"],
    )
    p.add_argument(
        "--schema",
        action="store_true",
        help="Require ten JSON integers on the check task",
    )
    p.add_argument(
        "--ctx", type=int, default=65536, choices=(8192, 16384, 32768, 40960, 65536)
    )
    p.add_argument("--width", type=int, default=96)
    p.add_argument("--match", type=int, default=10)
    args = p.parse_args()
    if (
        not re.fullmatch("[a-z0-9_]+", args.tag)
        or not 4 <= args.match <= 64
        or not 8 <= args.width <= 128
    ):
        p.error("bad tag, width or match")
    path = args.path.resolve(strict=True)
    if path.suffix != ".gguf" or not path.is_file():
        p.error("expected text GGUF")
    glimmer = path in [
        (bench.WEIGHTS / name).resolve() for name in ("current.gguf", "fast.gguf")
    ]
    lock = (bench.LAB / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if bench.shell("ss", "-H", "-ltn", f"sport = :{bench.PORT}"):
        raise SystemExit("Lab busy")
    with (bench.LAB / (args.tag + ".jsonl")).open("x") as out:
        for mode in args.modes:
            cmd, env = configure(path, mode, args.width, args.match)
            cmd[cmd.index("-c") + 1] = str(args.ctx)
            log = bench.LAB / f"{args.tag}-{mode}.server"
            print(time.strftime("%T"), args.tag, mode, "starting", flush=True)
            with bench.server(cmd, env, log) as proc:
                warm = request("warm", glimmer)
                warm["max_tokens"] = 24
                quality.generate(proc, log, "warm", warm)
                for name in args.tasks:
                    row = quality.generate(
                        proc, log, name, request(name, glimmer, args.schema)
                    )
                    row["passed"] = verify(name, row)
                    row["sha"] = hashlib.sha256(row.pop("text").encode()).hexdigest()[
                        :16
                    ]
                    row.update(
                        tag=args.tag,
                        mode=mode,
                        size_bytes=path.stat().st_size,
                        match=args.match,
                        width=args.width,
                        ctx=args.ctx,
                        schema=args.schema and name == "check",
                    )
                    if mode == "plain" and row["draft"]:
                        raise RuntimeError("unexpected draft")
                    if (
                        mode in ("code", *TUNED)
                        and name in bench.EDITS
                        and not row["steps"]
                    ):
                        raise RuntimeError("missing DFlash tree")
                    print(json.dumps(row), file=out, flush=True)
                    print(
                        time.strftime("%T"),
                        args.tag,
                        mode,
                        name,
                        row["passed"],
                        row["tokens"],
                        row["decode"],
                        row["wall"],
                        row["linear"],
                        row["accepted"],
                        flush=True,
                    )
            time.sleep(2)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    main()
