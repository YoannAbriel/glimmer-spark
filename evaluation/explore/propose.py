"""Propose a Python fix against HEAD. Save a diff for review without applying it."""

import argparse
import io
import re
import signal
import subprocess
import sys
from pathlib import Path

import quality
from evaluation import suite

from .agent import solve


def repository(repo):
    def git(*args, data=None):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], input=data, timeout=90
        )

    revision = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    entries = {}
    for record in git("ls-tree", "--full-tree", "-rz", revision).split(b"\0"):
        header, _, path = record.partition(b"\t")
        if header.startswith(b"100") and re.fullmatch(rb"[A-Za-z0-9_/-]+\.py", path):
            entries[path.decode()] = header.split()[2]
    if not entries:
        raise ValueError("No supported Python sources in HEAD.")
    # Read blobs directly. No checkout, working tree reads, filters or generated commands.
    stream = io.BytesIO(
        git("cat-file", "--batch", data=b"\n".join(entries.values()) + b"\n")
    )
    files = {}
    for path, oid in entries.items():
        returned, kind, size = stream.readline().split()
        if (returned, kind) != (oid, b"blob"):
            raise ValueError("Unexpected Git object")
        source = stream.read(int(size))
        if stream.read(1) != b"\n":
            raise ValueError("Truncated Git output")
        if b"\0" not in source:
            files[path] = source.decode("utf8")
    return revision, files


def prioritize(files, issue):
    """Resolve explicit Python traceback frames and module.function names."""
    refs = []
    # Match a whole tracked path at a directory boundary; never open the
    # absolute filename from the trace. Reject ambiguous or stale frames.
    for raw, number in re.findall(r'File "([^"\n]+\.py)", line (\d{1,8})\b', issue):
        relative = raw.replace("\\", "/")
        candidates = [p for p in files if p == relative or relative.endswith("/" + p)]
        if len(candidates) == 1 and 1 <= int(number) <= len(
            files[candidates[0]].splitlines()
        ):
            refs.append(f"{candidates[0]}:{int(number)}")

    for token in re.findall(r"\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+\b", issue):
        module, _, symbol = token.rpartition(".")
        suffix = module.replace(".", "/") + ".py"
        matches = [
            path for path in files if path == suffix or path.endswith("/" + suffix)
        ]
        if len(matches) != 1:
            continue
        path = matches[0]
        definition = re.compile(rf"^(?:async )?(?:class|def) {re.escape(symbol)}\b")
        for num, line in enumerate(files[path].splitlines(), 1):
            if definition.match(line):
                refs.append(f"{path}:{num}")
    return list(dict.fromkeys(refs))


def looks_comment_only(diff):
    """Flag obvious non-fixes for review without rejecting documentation edits."""
    changes = [
        line[1:].strip()
        for line in diff.splitlines()
        if line.startswith(("+", "-")) and not line.startswith(("--- a/", "+++ b/"))
    ]
    return bool(changes) and all(not line or line.startswith("#") for line in changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument(
        "--issue", required=True, help="Plain-text issue description or - for stdin"
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="New .patch or .diff file"
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Skip the location request when top hits agree",
    )
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Experiment with the plain-text direct profile. Check the resulting patch carefully.",
    )
    args = parser.parse_args()
    if args.issue == "-":
        args.issue = sys.stdin.read(8001)
    if not args.issue.strip() or len(args.issue) > 8000:
        parser.error("Use a nonempty issue of at most 8,000 characters.")
    if args.out.suffix not in {".diff", ".patch"} or args.out.exists():
        parser.error("Choose a new .patch or .diff file.")
    revision, files = repository(args.repo)
    print(f"Reading {len(files)} Python files at {revision}")
    with suite.session("direct" if args.direct else "code6", "propose") as (proc, log):

        def ask(body):
            return quality.generate(proc, log, "propose", body)

        result = solve(
            {
                "problem_statement": args.issue,
                "files": files,
                "locations": prioritize(files, args.issue),
            },
            ask,
            fast=args.fast,
            adaptive=True,
            tolerate_intro=True,
        )
    if not result["diff"]:
        raise SystemExit(result["error"])
    if looks_comment_only(result["diff"]):
        print(
            "Warning: only blank lines or apparent comments changed. Verify the fix.",
            file=sys.stderr,
        )
    with args.out.open("x", encoding="utf-8", newline="") as out:
        out.write(result["diff"])
    print(
        f"Review {args.out} before applying. No tests run. Used {len(result['calls'])} model request(s) in {result['elapsed']:.2f} s."
    )


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    main()
