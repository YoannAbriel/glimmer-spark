"""Retry one failed patch using the original source and compact failure evidence."""

import re
import time

import quality

from .agent import GUIDE, edit, read


def summarize(message):
    """Show normalized duration assertions in seconds. Ignore arbitrary expressions."""

    def seconds(m):
        days, sec, micro = (int(n or 0) for n in m.groups())
        return f"{days * 86400 + sec + micro / 1_000_000:g}s"

    text = re.sub(
        r"datetime\.timedelta\((-?\d{1,8})(?:, (\d{1,5}))?(?:, (\d{1,6}))?\)",
        seconds,
        message[:3200],
    )
    return "\n".join(
        dict.fromkeys(line.strip()[:260] for line in text.splitlines() if line.strip())
    )[:1250]


def context(files, patch):
    path = None
    refs = []
    for line in patch.splitlines():
        if line.startswith("--- a/"):
            path = line[6:]
            if path not in files:
                raise ValueError("Patch does not match a supported HEAD file.")
        match = re.match(r"@@ -(\d+)(?:,\d+)? \+", line)
        if match and path:
            refs.append(f"{path}:{max(1, int(match[1]))}")
    return read(files, "\n".join(dict.fromkeys(refs)))


def repair(ticket, ask):
    start = time.monotonic()
    patch = ticket["previous"]
    files = ticket["files"]
    opened = context(files, patch)
    body = quality.request("queue")
    body["max_tokens"] = 1536
    source = "\n".join(f"FILE {path}\n{code}" for path, code in opened.items())
    body["messages"][0]["content"] = (
        "Task: "
        + ticket["problem_statement"].splitlines()[0][:300]
        + "\nThe following attempted diff failed:\n"
        + patch[:2200]
        + "\nTest failures (actual != expected):\n"
        + summarize(ticket["feedback"])
        + "\nOriginal code before the attempted diff:\n"
        + source
        + "\nStart from this original code. Reuse existing logic. Remove unnecessary changes from the failed patch. "
        "Infer the rule from the examples. Prefer one small fix. Keep reasoning brief.\n"
        + GUIDE
    )
    row = ask(body)
    result = {
        "calls": [row],
        "opened": list(opened),
        "paths": [],
        "diff": "",
        "direct": True,
    }
    try:
        if row["stop"] == "length":
            raise ValueError("Answer truncated.")
        result["diff"], result["paths"] = edit(files, opened, row["text"])
    except ValueError as exc:
        result["error"] = str(exc)
    result["elapsed"] = round(time.monotonic() - start, 4)
    return result
