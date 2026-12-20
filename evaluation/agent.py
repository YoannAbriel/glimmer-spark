"""Closed-loop maintenance benchmark against real Glimmer Spark sources."""

import argparse
import difflib
import json
import re
import subprocess
import time

import bench
import quality
from evaluation import suite
from evaluation.isolation import image_id, isolated
from evaluation.jobs import JOBS

BASE = "eb93ab7db21ca8c80bc8609a848bacb11861d027"
FILES = ("hardware.py", "edit.py", "validate.py", "compare_quality.py", "report.py")
SUPPORT = (
    "bench.py",
    "budget.hpp",
    "quality.py",
    "compat.py",
    "pilot.py",
    "serve.py",
    "prefix.py",
    "test_bench.py",
    "test_hardware.py",
    "test_quality.py",
    "test_pilot.py",
)
REGRESSION = [
    "test_bench",
    "test_quality",
    "test_pilot",
    "test_hardware.HardwareTests.test_no_implicit_gpu_when_multiple_cards",
    "test_hardware.HardwareTests.test_spark_needs_matching_name_and_capability",
]

# Sent to python3 inside an ephemeral container. Only a fixed test list runs.
RUNNER = """
import contextlib,io,json,pathlib,sys,traceback,unittest
data=json.load(sys.stdin)
for name,source in data['files'].items():
    pathlib.Path(name).write_text(source)
sys.path.insert(0,'/work')
out=io.StringIO()
result={"ok":False}
with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
    try:
        suite=unittest.defaultTestLoader.loadTestsFromNames(data["tests"])
        run=unittest.TextTestRunner(stream=out).run(suite)
        result["tests"]=run.testsRun
        result["skipped"]=len(run.skipped)
        if run.wasSuccessful():
            result["phase"]="acceptance"
            exec(compile(data['acceptance'],'acceptance.py','exec'),{})
            result["ok"]=True
    except Exception:
        traceback.print_exc(file=out)
result["feedback"]=out.getvalue()[-700:]
print(json.dumps(result))
"""


def snapshot():
    return {
        name: subprocess.check_output(
            ["git", "show", BASE + ":" + name], cwd=bench.ROOT, text=True
        )
        for name in FILES + SUPPORT
    }


def check(image, files, acceptance):
    result = isolated(
        image, RUNNER, {"files": files, "tests": REGRESSION, "acceptance": acceptance}
    )
    if not isinstance(result, dict) or not isinstance(result.get("feedback"), str):
        return {"ok": False, "feedback": "Test execution failed"}
    return result


def preflight(image, files):
    baseline = check(image, files, "")
    if baseline["ok"] is not True or not baseline.get("tests"):
        raise RuntimeError(baseline["feedback"])
    for task, (_, test) in JOBS.items():
        result = check(image, files, test)
        if (
            result.get("phase") != "acceptance"
            or result["ok"]
            or "SyntaxError" in result["feedback"]
        ):
            raise RuntimeError(f"Invalid regression test for {task}: {result}")
    return baseline["tests"], baseline["skipped"]


def select(text):
    name = text.strip()
    if name not in FILES:
        raise ValueError("Choose a single filename from the list.")
    return name


def apply(source, text):
    # One exact, unique, whole-line replacement. No model-provided paths or commands.
    head, sep, tail = "<<<<<<< SEARCH", "=======", ">>>>>>> REPLACE"
    lines = text.strip().splitlines()
    if (
        not lines
        or lines[0] != head
        or lines[-1] != tail
        or any(lines.count(marker) != 1 for marker in (head, sep, tail))
    ):
        raise ValueError("Return one SEARCH/REPLACE block with no markdown.")
    cut = lines.index(sep)
    old = lines[1:cut]
    new = lines[cut + 1 : -1]
    src = source.splitlines()
    matches = [i for i in range(len(src)) if src[i : i + len(old)] == old]
    if not old or len(matches) != 1 or new == old:
        raise ValueError(
            "SEARCH must match one unique range of full lines and the patch must change it."
        )
    i = matches[0]
    return "\n".join(src[:i] + new + src[i + len(old) :]) + "\n"


GUIDE = (
    "Edit this file to resolve the issue. Output exactly one block in this format:\n"
    "<<<<<<< SEARCH\n"
    "exact lines to replace\n"
    "=======\n"
    "replacement lines\n"
    ">>>>>>> REPLACE\n"
    "Include indentation. SEARCH must match a unique region of entire lines. No fences or explanation."
)


def solve(profile, task, files, image, ask):
    issue, test = JOBS[task]
    start = time.monotonic()
    calls = []

    def generate(prompt):
        row = ask(task, prompt)
        calls.append(
            {k: row[k] for k in ("request_sha", "wall", "tokens", "stop", "text")}
        )
        return row["text"] if row["stop"] == "stop" else ""

    name = None
    feedback = ""
    patch = ""
    ok = False
    attempts = []
    for _ in range(2):
        if not name:
            raw = generate(
                "Issue: "
                + issue
                + "\nChoose the source file to inspect. Reply only with its filename.\n"
                + "\n".join(FILES)
                + "\n"
                + feedback
            )
            try:
                name = select(raw)
            except ValueError as exc:
                feedback = str(exc)
                attempts.append({"error": feedback})
                continue
        source = files[name]
        answer = generate(
            f"Issue: {issue}\nFile: {name}\n{source}\n{feedback}\n{GUIDE}"
        )
        try:
            updated = apply(source, answer)
        except ValueError as exc:
            feedback = str(exc)
            attempts.append({"file": name, "error": feedback})
        else:
            patch = "".join(
                difflib.unified_diff(
                    source.splitlines(True),
                    updated.splitlines(True),
                    "a/" + name,
                    "b/" + name,
                )
            )
            t = time.monotonic()
            result = check(image, {**files, name: updated}, test)
            ok = result.get("ok") is True
            attempts.append(
                {
                    "file": name,
                    "passed": ok,
                    "test_seconds": round(time.monotonic() - t, 4),
                    "regression_tests": result.get("tests", 0),
                    "skipped": result.get("skipped", 0),
                }
            )
            if ok:
                break
            feedback = result["feedback"]
        feedback = (
            "Previous attempt on the original file failed. Try again from the original.\n"
            + answer
            + "\nFeedback:\n"
            + feedback
        )
    return {
        "profile": profile,
        "task": task,
        "base": BASE,
        "ok": ok,
        "wall": round(time.monotonic() - start, 4),
        "attempts": attempts,
        "calls": calls,
        "diff": patch,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--tag", default="maintenance")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--profile", choices=suite.PROFILES)
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]+", args.tag) or not (args.check or args.profile):
        parser.error("Provide --profile or --check and a simple tag")
    files = snapshot()
    image = image_id(args.image)
    count, skipped = preflight(image, files)
    print(
        "Baseline tests:",
        count,
        "skipped:",
        skipped,
        "red acceptance cases:",
        len(JOBS),
        flush=True,
    )
    if args.check:
        return
    dest = bench.LAB / f"{args.tag}-{args.profile}.jsonl"
    with dest.open("x") as out, suite.session(args.profile, args.tag) as (proc, log):

        def ask(task, prompt):
            body = quality.request("queue")
            body["messages"][0]["content"] = prompt
            return quality.generate(proc, log, task, body)

        for task in JOBS:
            row = solve(args.profile, task, files, image, ask)
            row.update(image=image, baseline_tests=count, baseline_skipped=skipped)
            print(json.dumps(row), file=out, flush=True)
            print(task, row["ok"], row["wall"], len(row["calls"]), flush=True)


if __name__ == "__main__":
    main()
