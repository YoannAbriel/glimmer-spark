"""GB10 smoke test of four concurrent requests, one vs two loaded targets."""

import concurrent.futures
import json
import statistics
import subprocess
import time

import bench


def available():
    samples = []
    for _ in range(5):
        samples.append(bench.headroom())
        time.sleep(0.2)
    return round(statistics.median(samples), 3)


def successor(n):
    body = {
        "model": "auto",
        "temperature": 0,
        "seed": 110,
        "max_tokens": 256,
        "reasoning_effort": "low",
        "messages": [
            {
                "role": "user",
                "content": f"Reply with only the decimal integer just after {n}. No other text.",
            }
        ],
    }
    raw = bench.shell(
        *bench.LOCAL_CURL,
        "-ifsS",
        "--max-time",
        "9",
        "-H",
        "Content-Type: application/json",
        "-d",
        json.dumps(body),
        bench.URL + "/v1/chat/completions",
    )
    headers, payload = raw.split("\n\n", 1)
    route = next(
        line.split(": ", 1)[1]
        for line in headers.splitlines()
        if line.lower().startswith("x-glimmer-route:")
    )
    choice = json.loads(payload)["choices"][0]
    return {
        "route": route,
        "correct": choice["finish_reason"] == "stop"
        and choice["message"]["content"].strip() == str(n + 1),
    }


def trial(shared):
    bench.guard(True)
    if any(
        bench.shell("ss", "-H", "-ltn", f"sport = :{p}")
        for p in range(bench.PORT, bench.PORT + 3)
    ):
        raise RuntimeError("Lab ports already in use")
    before = available()
    command = ["bash", "glimmer.sh", "--slots", "4", "--ctx", "4096"]
    if shared:
        command.append("--single-engine")
    with (bench.LAB / f"layout-{int(shared)}.server").open("wb") as out:
        proc = subprocess.Popen(command, cwd=bench.ROOT, stdout=out, stderr=out)
        try:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("Server startup failed")
                bench.guard()
                data = subprocess.run(
                    [
                        *bench.LOCAL_CURL,
                        "-fs",
                        "--max-time",
                        "1",
                        bench.URL + "/health",
                    ],
                    capture_output=True,
                    check=False,
                )
                if not data.returncode:
                    break
                time.sleep(1)
            else:
                raise TimeoutError("Server did not become ready")
            engines = json.loads(data.stdout)["engines"]
            ready = available()
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                requests = list(pool.map(successor, range(110, 114)))
            return {
                "single_engine": shared,
                "engines": engines,
                "available_before_gib": before,
                "available_ready_gib": ready,
                "drop_gib": round(before - ready, 3),
                "requests": requests,
            }
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=35)


if __name__ == "__main__":
    for mode in (True, False):
        print(json.dumps(trial(mode)), flush=True)
        time.sleep(5)
