#!/usr/bin/env python3
"""One request at a time. Local-only synthetic prompts. No generated code execution."""

import argparse
import collections
import contextlib
import hashlib
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time

from validate import validate

ROOT = pathlib.Path(__file__).resolve().parent
LAB = ROOT / ".lab"
WEIGHTS = pathlib.Path(
    os.environ.get("GLIMMER_MODELS", "/srv/models/gguf/muse-glimmer")
)
BASE = pathlib.Path(
    os.environ.get("GLIMMER_BASE", ROOT.parent / "build/bin/llama-server")
)
PORT = 18042
URL = f"http://127.0.0.1:{PORT}"
PROMPTS = {
    "warm": "Combien font 3 + 4 ?",
    "py": "Projet 1. Écris un script Python complet pour trier les fichiers par taille dans un dossier avec des tests unitaires et une introduction en français.",
    "ts": "Projet 1. You are a software engineer, working on an offline asset pipeline for artists. Write a full TypeScript module to group photo references and validate camera EXIF metadata, then unit tests. Handle error conditions and duplicates. Start with code.",
    "review": "Projet 1. Review the following API design. A service queues image jobs from many local clients. It processes GPU inference in batches. Write a detailed critique of throughput, fairness, retry behavior, caching and failure recovery. Include a proposed scheduling algorithm and pseudocode.",
    "rust": "Write a complete Rust module implementing a fixed capacity circular buffer with a non-allocating iterator, documented public interface, and tests. Begin with code.",
    "diff": "Propose un correctif Python pour une file de tâches qui perd des éléments si deux producteurs écrivent à la fois. Donne le code complet, trois tests reproductibles et les raisons de ton choix.",
    "json": "Write a JSON array of exactly 80 objects. Each object has an index, its square, and a short name. Start at 1.",
    "clamp": "Python only. Give exactly one function def clamp(x, lo, hi): that limits x to the inclusive range from lo to hi. Use one return expression and only min and max, no comments or explanation.",
    "leap": "Python only. Give exactly one function def leap(year): that returns a boolean for a Gregorian leap year. Use a single return expression with %, comparisons, and/or. No comments or explanation.",
    "check": "Réponds juste par un tableau JSON avec les carrés des entiers de 1 à 10, sans explication ni balises.",
}
EDITS = {
    "report": (
        "report.py",
        [
            ("decode tok/s", "throughput (tokens/s)"),
            ("avg rows", "mean rows per step"),
            ("1000 * elapsed", "1000.0 * elapsed"),
        ],
    ),
    "edit": (
        "validate.py",
        [
            ("depth > 20", "depth > 32"),
            ("unsupported syntax", "unsupported expression"),
            ("range(1600, 2401)", "range(1584, 2501)"),
        ],
    ),
    "cpp": ("budget.hpp", [("x > 5", "x > 4"), ("n-4", "n-3")]),
}
EXPECTED = {}
for key, (filename, edits) in EDITS.items():
    source = (ROOT / filename).read_text()
    PROMPTS[key] = (
        "Apply the following literal replacements in "
        + filename
        + ". Output the entire updated file, preserving every other character including whitespace and comments. No explanation.\n"
        + "\n".join(f"Replace `{a}` with `{b}`." for a, b in edits)
        + "\n\n```\n"
        + source
        + "```"
    )
    for a, b in edits:
        assert source.count(a) == 1
        source = source.replace(a, b)
    EXPECTED[key] = source.strip()

SUITES = {
    "edit": [("edit", 1800, 0, 110)],
    "edits": [("edit", 1800, 0, 110), ("cpp", 1400, 0, 111)],
    "qa": [("clamp", 384, 0, 34), ("leap", 512, 0, 35), ("check", 384, 0, 36)],
    "diagnose": [("py", 160, 0, 123)],
    "smoke": [("py", 96, 0, 121), ("ts", 96, 0.8, 122)],
    "screen": [("py", 224, 0, 123), ("ts", 224, 0.8, 181), ("review", 224, 0.8, 183)],
    "confirm": [
        ("rust", 384, 0, 332),
        ("diff", 384, 0.8, 333),
        ("py", 384, 0, 321),
        ("ts", 384, 0.8, 324),
        ("check", 384, 0, 325),
    ],
    "long": [("rust", 1024, 0, 223), ("diff", 1024, 0.8, 225)],
}
SUITES["work"] = [
    *SUITES["confirm"],
    *SUITES["edits"],
    ("report", 1600, 0, 112),
    *SUITES["qa"][:2],
]
# max draft depth, maximum tree rows (root included), growth option
PRESETS = {
    "reference": (7, 0, None),
    "chain": (7, 0, None),
    "deep": (15, 0, None),
    "t8": (7, 8, None),
    "t16": (15, 16, None),
    "t24": (15, 24, None),
    "turbo": (15, 32, None),
    "spark": (15, 32, "0.18,0.10,0.09"),
    "code": (15, 32, "0.01,0.10,0.10"),
}


def command(
    profile,
    official=False,
    kv="f16",
    cost=None,
    trace=True,
    kernels="safe",
    mmap=False,
    pack=False,
):
    depth, rows, policy = PRESETS[profile]
    binary = BASE if profile == "reference" else LAB / "build/bin/llama-server"
    target = WEIGHTS / ("trials/spark-lab-control.gguf" if official else "fast.gguf")
    env = os.environ.copy()
    for name in list(env):
        if name.startswith(("SPEC_TREE_", "SPARK_", "LLAMA_ARG_", "LLAMA_Q4U")):
            del env[name]
    env["LD_LIBRARY_PATH"] = str(binary.parent.resolve())
    if profile != "reference":
        for key, option in [
            ("DRAFTOPT", "draft"),
            ("LOOPOPT", "loop"),
            ("SMALLOPS", "small"),
        ]:
            env[key] = (
                "-1"
                if (
                    kernels in ("native", option)
                    or kernels == "nosmall"
                    and option != "small"
                )
                else "0"
            )
            if key == "SMALLOPS" and env[key] == "-1":
                env[key] = "15"
    if rows:
        env.update(
            SPEC_TREE_N=str(rows),
            SPEC_TREE_GROW="0.01,0.5,0.8" if rows == 32 else "0,0,0",
        )
        if policy:
            env["SPARK_TREE_COST"] = cost or policy
    if profile == "code":
        env.update(SPARK_TILE="1", SPARK_COPY="12", SPARK_WIDTH="128", SPARK_RESUME="1")
        env["LD_LIBRARY_PATH"] = str(LAB / "tiles") + ":" + env["LD_LIBRARY_PATH"]
    if trace:
        env["SPARK_TRACE"] = "1"
    args = [
        str(binary),
        "-m",
        str(target),
        "-ngl",
        "99",
        "-fa",
        "on",
        "-np",
        "1",
        "-c",
        "65536",
        "-ctk",
        kv,
        "-ctv",
        kv,
        "-b",
        "1536",
        "-md",
        str(WEIGHTS / "draft-int4.gguf"),
        "-ngld",
        "99",
        "--spec-type",
        "draft-dflash2",
        "--spec-draft-n-max",
        str(depth),
        "--spec-draft-sampling",
        "probabilistic",
        "--jinja",
        "--alias",
        "glimmer",
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "--offline",
        "--cors-origins",
        "localhost",
        "--no-ui",
        "--no-slots",
        "--no-ui-mcp-proxy",
    ]
    if pack:
        env["SPARK_IGPU_PACK"] = "1"
    if mmap or pack:
        args.extend(["--load-mode", "mmap"])
    return args, env


def shell(*args):
    return subprocess.check_output(args, text=True, timeout=10).strip()


def busy():
    lines = shell(
        "journalctl",
        "--user",
        "--unit=glimmer.service",
        "--since=-180s",
        "-n",
        "450",
        "-o",
        "cat",
        "--no-pager",
    )
    slots = set()
    for line in lines.splitlines():
        m = re.search(r"(launch_slot_|release:|print_timing:).*?id\s+(\d+)\s+\|", line)
        if m:
            if m[1] == "release:":
                slots.discard(m[2])
            elif (
                m[1] == "launch_slot_"
                or "n_gen =" in line
                or "prompt processing" in line
            ):
                slots.add(m[2])
        if "model loaded" in line or "entering sleeping" in line:
            slots.clear()
    return bool(slots)


def headroom():
    return (
        int(
            re.search(
                r"MemAvailable:\s*(\d+)", pathlib.Path("/proc/meminfo").read_text()
            )[1]
        )
        / 1048576
    )


def guard(start=False):
    if busy() or headroom() < (45 if start else 16):
        raise SystemExit("Stopped to protect the active service or memory headroom")
    if (
        start
        and int(
            shell(
                "nvidia-smi",
                "--query-gpu=utilization.gpu",
                "--format=csv,noheader,nounits",
            )
        )
        >= 18
    ):
        raise SystemExit("GPU in use")


@contextlib.contextmanager
def server(args, env, log):
    guard(True)
    with log.open("wb") as out:
        proc = subprocess.Popen(args, env=env, cwd=LAB, stdout=out, stderr=out)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("startup failed, see " + str(log))
                guard()
                if (
                    subprocess.run(
                        ["curl", "-fs", "--max-time", "1", URL + "/health"],
                        check=False,
                        stdout=subprocess.DEVNULL,
                    ).returncode
                    == 0
                ):
                    pid = json.loads(
                        shell("curl", "-fs", "--max-time", "3", URL + "/props")
                    )
                    if (
                        pid["total_slots"] != 1
                        or pid["default_generation_settings"]["n_ctx"] != 65536
                    ):
                        raise RuntimeError("Unexpected server configuration")
                    yield proc
                    return
                time.sleep(0.5)
            raise RuntimeError("startup timeout")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def measure(proc, log, task, count, temp, seed, require_tree):
    guard()
    offset = log.stat().st_size
    body = {
        "model": "glimmer",
        "messages": [{"role": "user", "content": PROMPTS[task]}],
        "max_tokens": count,
        "temperature": temp,
        "seed": seed,
        "cache_prompt": False,
        "reasoning_effort": "low",
        "ignore_eos": task not in ("check", "clamp", "leap", *EDITS),
    }
    if task == "check":
        body["response_format"] = {
            "type": "json_object",
            "schema": {"type": "array", "items": {"type": "integer"}},
        }
    start = time.monotonic()
    with subprocess.Popen(
        [
            "curl",
            "-fsS",
            "--max-time",
            "150",
            "-H",
            "Content-Type: application/json",
            "--data-binary",
            json.dumps(body),
            URL + "/v1/chat/completions",
        ],
        stdout=subprocess.PIPE,
        text=True,
    ) as call:
        try:
            while True:
                try:
                    raw, _ = call.communicate(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    guard()
                    if proc.poll() is not None:
                        raise RuntimeError("engine exited")
        finally:
            if call.poll() is None:
                call.terminate()
    wall = time.monotonic() - start
    if call.returncode:
        raise RuntimeError(f"curl error {call.returncode}")
    msg = json.loads(raw)
    t = msg["timings"]
    guard()
    n = msg["usage"]["completion_tokens"]
    text = msg["choices"][0]["message"].get("content") or ""
    chunk = log.read_bytes()[offset:].decode(errors="replace")
    rows = collections.Counter(
        map(int, re.findall(r"\[spark-tree\] rows=(\d+)", chunk))
    )
    if require_tree and not rows and task not in ("warm", "check"):
        raise RuntimeError("tree requested but no tree rows observed")
    passed = None
    if task in ("clamp", "leap"):
        if msg["choices"][0]["finish_reason"] != "stop":
            raise RuntimeError("code truncated")
        passed = validate(task, text)
    elif task == "check":
        if (
            json.loads(text) != [i * i for i in range(1, 11)]
            or msg["choices"][0]["finish_reason"] != "stop"
        ):
            raise RuntimeError("incorrect JSON answer")
    elif task in EDITS:
        code = re.sub(r"^\x60\x60\x60[^\n]*\n|\n\x60\x60\x60$", "", text.strip())
        passed = msg["choices"][0]["finish_reason"] == "stop" and code == EXPECTED[task]
        if not passed:
            import difflib

            print(
                "\n".join(
                    difflib.unified_diff(
                        EXPECTED[task].splitlines(), code.splitlines(), n=1
                    )
                )[:550]
            )
    elif n != count:
        raise RuntimeError(f"expected {count} tokens, got {n}")
    return {
        "task": task,
        "temp": temp,
        "seed": seed,
        "n": n,
        "inp": msg["usage"]["prompt_tokens"],
        "decode": round(t["predicted_per_second"], 3),
        "wall": round(wall, 4),
        "prompt_ms": round(t["prompt_ms"], 2),
        "draft": t.get("draft_n"),
        "accepted": t.get("draft_n_accepted"),
        "rows": rows,
        "copies": chunk.count("[spark-copy]"),
        "passed": passed,
        "chars": len(text),
        "sha": hashlib.sha256(text.encode()).hexdigest()[:16],
    }


def main():
    import fcntl

    parser = argparse.ArgumentParser()
    parser.add_argument("profiles", nargs="+", choices=list(PRESETS))
    parser.add_argument("--official", action="store_true")
    parser.add_argument("--kv", choices=["q8_0", "f16"], default="f16")
    parser.add_argument("--cost")
    parser.add_argument(
        "--kernels",
        choices=["safe", "native", "draft", "loop", "small", "nosmall"],
        default="safe",
    )
    parser.add_argument("--pack", action="store_true")
    parser.add_argument("--mmap", action="store_true")
    parser.add_argument("--suite", choices=list(SUITES), default="screen")
    parser.add_argument("--tag", required=True)
    opts = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]+", opts.tag):
        parser.error("invalid tag")
    LAB.mkdir(exist_ok=True)
    lock = (LAB / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if shell("ss", "-H", "-ltn", f"sport = :{PORT}"):
        raise SystemExit("test port is busy")
    target = "official" if opts.official else "uncensored"
    output = LAB / (opts.tag + ".jsonl")
    if output.exists():
        raise SystemExit("Choose a new tag")
    for i, profile in enumerate(opts.profiles):
        cmd, env = command(
            profile,
            opts.official,
            opts.kv,
            opts.cost,
            kernels=opts.kernels,
            mmap=opts.mmap,
            pack=opts.pack,
        )
        if profile == "code" and not (LAB / "tiles/libggml-cuda.so.1").is_file():
            raise SystemExit("Missing CUDA overlay. Run build.sh")
        log = LAB / f"{opts.tag}-{i}-{profile}.server"
        print(time.strftime("%T"), "start", target, profile, flush=True)
        with server(cmd, env, log) as proc:
            measure(proc, log, "warm", 24, 0, 1, False)
            model_log = log.read_text(errors="replace")
            packs = model_log.count("[spark-pack]")
            target_packs = model_log.partition("loading draft model")[0].count(
                "[spark-pack]"
            )
            if opts.pack and not packs:
                raise RuntimeError("No tensors packed on this build")
            for task in SUITES[opts.suite]:
                result = measure(
                    proc, log, *task, require_tree=bool(PRESETS[profile][1])
                )
                result.update(
                    target=target,
                    profile=profile,
                    order=i,
                    kv=opts.kv,
                    copy_threshold=env.get("SPARK_COPY"),
                    copy_width=env.get("SPARK_WIDTH"),
                    resume=env.get("SPARK_RESUME"),
                    tile=env.get("SPARK_TILE"),
                    cost=env.get("SPARK_TREE_COST"),
                    tag=opts.tag,
                    kernels=opts.kernels,
                    mmap=opts.mmap or opts.pack,
                    packed=packs,
                    main_packed=target_packs,
                    temperature_gpu=int(
                        shell(
                            "nvidia-smi",
                            "--query-gpu=temperature.gpu",
                            "--format=csv,noheader,nounits",
                        )
                    ),
                )
                with output.open("a") as dest:
                    print(json.dumps(result), file=dest)
                print(
                    time.strftime("%T"),
                    profile,
                    result["task"],
                    result["decode"],
                    result["n"],
                    result["rows"],
                    packs,
                    flush=True,
                )
        time.sleep(1)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    main()
