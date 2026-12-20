#!/usr/bin/env python3
"""Ask Glimmer for one complete rewrite and print a reviewable unified diff."""

import argparse
import ast
import difflib
import json
import pathlib
import re
import subprocess
import sys
import time


def patch(filename, source, choice):
    if choice["finish_reason"] != "stop":
        raise ValueError("incomplete response")
    text = choice["message"].get("content") or ""
    match = re.fullmatch(r"\s*```[^\n]*\n(.*)\n```\s*", text, re.DOTALL)
    if not match:
        raise ValueError("expected one fenced code block")
    updated = match[1] + "\n"
    if "\n```" in updated or not updated.strip() or "\x00" in updated:
        raise ValueError("ambiguous response")
    if filename.endswith(".py"):
        ast.parse(updated)
    return "".join(
        difflib.unified_diff(
            source.splitlines(True),
            updated.splitlines(True),
            "a/" + filename,
            "b/" + filename,
        )
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=pathlib.Path)
    p.add_argument("instruction")
    p.add_argument("--max-tokens", type=int, default=8192)
    a = p.parse_args()
    if not 1 <= a.max_tokens < 65536:
        p.error("max-tokens must be between 1 and 65535")
    path = a.path.resolve(strict=True)
    if not path.is_relative_to(pathlib.Path.cwd()) or not path.is_file():
        p.error("choose a file under the current directory")
    name = path.relative_to(pathlib.Path.cwd()).as_posix()
    if not re.fullmatch(r"[\w./+-]+", name):
        p.error("use a simple relative filename")
    source = path.read_bytes().decode("utf8")
    if not source.endswith("\n") or "\r" in source or "\x00" in source:
        p.error("expected a UTF-8 text file with LF line endings and a final newline")
    body = {
        "model": "glimmer",
        "temperature": 0,
        "seed": 110,
        "max_tokens": a.max_tokens,
        "reasoning_effort": "low",
        "cache_prompt": False,
        "messages": [
            {
                "role": "user",
                "content": f"Edit {name}. {a.instruction}\nReturn the entire updated file in a single fenced code block. "
                "Preserve everything else verbatim, including comments and whitespace. No explanation.\n\n"
                + "```\n"
                + source
                + "```",
            }
        ],
    }
    start = time.monotonic()
    result = json.loads(
        subprocess.check_output(
            [
                "curl",
                "-q",
                "--noproxy",
                "*",
                "-fsS",
                "--max-time",
                "300",
                "-H",
                "Content-Type: application/json",
                "--data-binary",
                "@-",
                "http://127.0.0.1:18042/v1/chat/completions",
            ],
            input=json.dumps(body).encode(),
        )
    )
    change = patch(name, source, result["choices"][0])
    if path.read_bytes() != source.encode():
        p.error("file changed during generation")
    print(
        f"{time.monotonic() - start:.2f} s, {result['timings']['predicted_per_second']:.1f} tok/s",
        file=sys.stderr,
    )
    if not change:
        p.error("model returned the input unchanged")
    sys.stdout.write(change)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, SyntaxError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"No patch produced. {error}") from error
