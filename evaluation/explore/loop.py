"""At most one reasoning retry. Run operator-written probes in offline containers."""

import io
import re
import subprocess
import tarfile
import uuid

from evaluation.verified.prepare import container

from .agent import looks_comment_only


def require_red(check):
    if check("") is not False:
        raise ValueError("The probe must fail an assertion on the unmodified snapshot.")


def cycle(generate, check, *, reselect=False):
    trace = []
    mode = "quick"
    for _ in range(2):
        result = generate(mode)
        diff = result["diff"]
        if not diff or looks_comment_only(diff):
            trace.append("empty")
            mode = "reselect" if reselect else "fast"
            continue
        passed = check(diff)
        if type(passed) is not bool:
            raise RuntimeError("Missing probe verdict")
        trace.append("pass" if passed else "fail")
        if passed:
            return result, trace
        mode = "fast"
    return None, trace


def outcome(code):
    if code not in (40, 41):
        raise RuntimeError(f"Probe did not finish normally (exit {code})")
    return code == 40


# Only the container sees this program. A missing dependency, invalid diff,
# crash, or an early sys.exit(0) cannot accidentally signal a green check.
SCRIPT = """set -eu
work=$(mktemp -d)
tar xf - -C "$work"
if [ -n "$1" ]; then
    source /opt/miniconda3/bin/activate testbed
    git checkout --quiet --detach "$1"
else
    cd "$work/src"
fi
if [ -s "$work/edit.diff" ]; then
    git apply --whitespace=nowarn "$work/edit.diff"
fi
export PYTHONPATH="$PWD/src:$PWD"
unset PYTHONOPTIMIZE
python -B - "$work/probe.py" <<'PY'
import sys
try:
    with open(sys.argv[1], "rb") as source:
        code = compile(source.read(), "probe.py", "exec")
    exec(code, {"__name__":"__main__"})
except AssertionError:
    sys.exit(41)
except BaseException:
    sys.exit(42)
sys.exit(40)
PY
"""


def probe(image, source, diff, *, commit="", files=None):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}", image):
        raise ValueError("Use a local image pinned by digest")
    if bool(files) == bool(commit) or (
        commit and not re.fullmatch("[0-9a-f]{40}", commit)
    ):
        raise ValueError("Provide either Python sources or a benchmark commit")
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as tar:

        def add(name, data):
            entry = tarfile.TarInfo(name)
            raw = data.encode()
            entry.size = len(raw)
            tar.addfile(entry, io.BytesIO(raw))

        add("probe.py", source)
        add("edit.diff", diff)
        for path, text in (files or {}).items():
            if not re.fullmatch(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.py", path):
                raise ValueError("Invalid source path")
            add("src/" + path, text)
    name = "glimmer-probe-" + uuid.uuid4().hex
    cmd = container(image)
    if files:
        # Native architecture on user machines, x86-64 for benchmark images.
        del cmd[cmd.index("--platform") : cmd.index("--platform") + 2]
        cmd[cmd.index("--workdir") + 1] = "/tmp"
        cmd[2:2] = ["--env", "NVIDIA_VISIBLE_DEVICES=void"]
    cmd[2:2] = ["--name", name]
    try:
        result = subprocess.run(
            cmd + ["-c", SCRIPT, "bash", commit],
            input=payload.getvalue(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=90,
            check=False,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], timeout=30, check=False)
        raise
    return outcome(result.returncode)
