"""Grade locally inside disposable SWE-bench containers, never in the checkout."""

import base64
import json
import re
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor

from .pilot import CASES, ROOT
from .prepare import IMAGES, container, dataset


def test_timeout(count):
    return 900 if count > 1000 else 240


def setup_script(script, diff):
    setup = "export PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1\n"
    # Some harness scripts switch the entire tree before installing tests.
    # Do that first so the checkout cannot overwrite or reject a candidate.
    checkout = re.search(r"^git checkout ([0-9a-f]{40})[ \t]*$", script, re.MULTILINE)
    if checkout:
        # A full checkout also resets the image's pytest result reporting.
        setup += "export PYTEST_ADDOPTS=-rA\n"
        setup += f"git checkout --detach {checkout[1]} || exit 41\n"
    if diff:
        payload = base64.b64encode(diff.encode()).decode()
        setup += f"echo '{payload}' | base64 -d | git apply --whitespace=nowarn - || exit 42\n"
    return setup


def added_import_crash(diff, log):
    """Separate a patch breaking test startup from infrastructure failures."""
    _, start, output = log.partition(">>>>> Start Test Output")
    tests, end, _ = output.partition(">>>>> End Test Output")
    if not start or not end:
        return False
    additions = set()
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            path = line[6:]
        elif path and line.startswith(("+from ", "+import ")):
            additions.add((path, line[1:].strip()))
    frames = re.findall(
        r'File "/testbed/([^"\n]+)", line \d+, in <module>\n +([^\n]+)\nImportError:',
        tests,
    )
    return any((filename, line.strip()) in additions for filename, line in frames)


def evaluate(spec, image, diff, label, *, images=IMAGES):
    from swebench.harness.grading import get_eval_report, get_logs_eval

    task = spec.instance_id
    if image != images[task]:
        raise ValueError("Unexpected test image")
    name = "glimmer-eval-" + uuid.uuid4().hex
    log = ROOT / f"{task}-{label}.log"
    setup = setup_script(spec.eval_script, diff)
    cmd = container(image)
    cmd[2:2] = ["--name", name]
    with log.open("wb") as out:
        try:
            result = subprocess.run(
                cmd + ["-s"],
                input=(setup + spec.eval_script).encode(),
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=test_timeout(len(spec.PASS_TO_PASS) + len(spec.FAIL_TO_PASS)),
                check=False,
            )
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], timeout=30, check=False)
            raise
    if result.returncode:
        raise RuntimeError(f"Failed container or patch: see {log}")
    prediction = {"instance_id": task, "model_name_or_path": label, "model_patch": diff}
    status, found = get_logs_eval(spec, str(log))
    if not found or not status:
        if label.startswith("explore-") and added_import_crash(diff, log.read_text()):
            return {
                "resolved": False,
                "failure": "import_error",
                "FAIL_TO_PASS": 0,
                "PASS_TO_PASS": 0,
                "observed": 0,
            }
        raise RuntimeError(f"Missing test results: see {log}")
    if label == "base":
        # Django subtests may append the next case to the same output line.
        # Require an actual named failure even if the parser loses that line.
        lines = log.read_text().split(">>>>> Start Test Output")[-1].splitlines()
        if not any(
            status.get(test) in ("FAILED", "ERROR")
            or any(line.startswith(f"FAIL: {test} ") for line in lines)
            for test in spec.FAIL_TO_PASS
        ):
            raise ValueError(f"No named baseline failure: {log}")
    report = get_eval_report(spec, prediction, str(log), True)[task]
    tests = report["tests_status"]
    counts = {
        key: len(tests[key]["success"]) for key in ("FAIL_TO_PASS", "PASS_TO_PASS")
    }
    print(task, label, report["resolved"], counts, flush=True)
    return {
        "resolved": report["resolved"],
        **counts,
        "observed": sum(t in status for t in spec.FAIL_TO_PASS),
    }


def controls(ticket, *, images=IMAGES, expected_failure=False, baseline_passes=0):
    from swebench.harness.test_spec.test_spec import make_test_spec

    spec = make_test_spec(ticket, namespace="swebench")
    task = spec.instance_id
    image = images[task]
    base = evaluate(spec, image, "", "base", images=images)
    gold = evaluate(spec, image, ticket["patch"], "gold", images=images)
    if expected_failure:
        if gold["resolved"]:
            raise ValueError(f"Previously excluded reference now passes: {task}")
    elif (
        base["FAIL_TO_PASS"] != baseline_passes
        or base["resolved"]
        or base["PASS_TO_PASS"] != len(spec.PASS_TO_PASS)
        or not gold["resolved"]
    ):
        raise ValueError(f"Invalid controls for {task}: {base} / {gold}")
    return task, {"base": base, "gold": gold, "image": image}


if __name__ == "__main__":
    tickets = dataset()
    with ThreadPoolExecutor(2) as pool:
        results = dict(pool.map(controls, [tickets[k] for k in reversed(CASES)]))
    (ROOT / "controls.json").write_text(json.dumps(results, indent=2))
