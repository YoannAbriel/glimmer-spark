"""Propose a Python fix against HEAD. Save a diff for review without applying it."""

import argparse
import io
import json
import re
import signal
import subprocess
import sys
from pathlib import Path

import quality
from evaluation import suite

from .agent import looks_comment_only, search, solve
from .routing import choose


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


def show_route(route, shared):
    print(f"Initial mode: {route}")
    for symbol, paths in shared.items():
        print(f"{symbol} appears in {', '.join(paths)}")
    if not shared:
        print("No shared symbol detected in the top ten hits.")


def valid_issue(text):
    return isinstance(text, str) and text.strip() and len(text) <= 8000


def read_batch(path):
    issues = []
    with path.open(encoding="utf-8") as stream:
        for i, line in enumerate(stream, 1):
            item = json.loads(line)
            if (
                not isinstance(item, dict)
                or set(item) != {"issue"}
                or not valid_issue(item["issue"])
            ):
                raise ValueError(
                    f"Expected one issue of 1 to 8000 characters on line {i}."
                )
            issues.append(item["issue"])
    if not issues:
        raise ValueError("Empty batch.")
    return issues


def call_modes(result):
    return ["direct" if c.get("prefill") else "fast" for c in result["calls"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--issue", help="Plain-text issue description or - for stdin")
    inputs.add_argument(
        "--batch",
        type=Path,
        help="JSONL file of independent issues for --auto. Use a new output directory.",
    )
    outputs = parser.add_mutually_exclusive_group(required=True)
    outputs.add_argument(
        "--out", type=Path, help="New .patch or .diff file, or batch directory"
    )
    outputs.add_argument(
        "--preview",
        action="store_true",
        help="Show the auto route on CPU without starting a model.",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Skip the location request when top hits agree",
    )
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument(
        "--auto",
        action="store_true",
        help="Select direct or reasoning per issue on one code6 server. Includes --fast.",
    )
    profiles.add_argument(
        "--direct",
        action="store_true",
        help="Experiment with the plain-text direct profile. Check the resulting patch carefully.",
    )
    parser.add_argument(
        "--min-files",
        type=int,
        choices=range(2, 11),
        help="Minimum number of files defining one named symbol for auto to use fast (default 2).",
    )
    args = parser.parse_args()
    if args.min_files is not None and not args.auto:
        parser.error("--min-files requires --auto")
    if (args.preview or args.batch) and not args.auto:
        parser.error("--preview and --batch require --auto")
    if args.batch:
        try:
            issues = read_batch(args.batch)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    else:
        issue = sys.stdin.read(8001) if args.issue == "-" else args.issue
        if not valid_issue(issue):
            parser.error("Use a nonempty issue of at most 8,000 characters.")
        issues = [issue]
    if args.out and (args.out.exists() or args.out.is_symlink()):
        parser.error("Choose a new output path.")
    if args.out and not args.batch and args.out.suffix not in {".diff", ".patch"}:
        parser.error("Choose a new .patch or .diff file.")
    revision, files = repository(args.repo)
    print(f"Reading {len(files)} Python files at {revision}")
    minimum = args.min_files or 2
    if args.preview:
        for i, issue in enumerate(issues, 1):
            print(f"Issue {i}")
            show_route(*choose(search(files, issue), issue, minimum=minimum))
        return
    if args.batch:
        args.out.mkdir()
    failures = 0
    with suite.session("direct" if args.direct else "code6", "propose") as (proc, log):

        def ask(body, *, prefill=False):
            return quality.generate(proc, log, "propose", body, prefill=prefill)

        for i, issue in enumerate(issues, 1):
            result = solve(
                {
                    "problem_statement": issue,
                    "files": files,
                    "locations": prioritize(files, issue),
                },
                ask,
                fast=args.fast,
                auto=args.auto,
                reopen=args.auto,
                minimum=minimum,
                adaptive=True,
                tolerate_intro=True,
            )
            path = args.out / f"{i:04}.patch" if args.batch else args.out
            if args.auto:
                show_route(result["route"], result["shared"])
                print("Calls: " + " -> ".join(call_modes(result)))
            if result["diff"]:
                if looks_comment_only(result["diff"]):
                    print(
                        "Warning: only blank lines or apparent comments changed. Verify the fix.",
                        file=sys.stderr,
                    )
                with path.open("x", encoding="utf-8", newline="") as out:
                    out.write(result["diff"])
                print(
                    f"Review {path} before applying. No tests run. Used {len(result['calls'])} model request(s) in {result['elapsed']:.2f} s."
                )
            elif not args.batch:
                raise SystemExit(result["error"])
            else:
                print(f"Issue {i}: {result['error']}", file=sys.stderr)
                failures += 1
            if args.batch:
                record = {
                    "index": i,
                    "revision": revision,
                    "route": result["route"],
                    "calls": call_modes(result),
                    "seconds": result["elapsed"],
                    "tokens": sum(c["tokens"] for c in result["calls"]),
                    "patch": path.name if result["diff"] else None,
                }
                with (args.out / "report.jsonl").open(
                    "x" if i == 1 else "a", encoding="utf-8"
                ) as out:
                    out.write(json.dumps(record) + "\n")
    if failures:
        raise SystemExit(f"{failures} issue(s) produced no patch.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    main()
