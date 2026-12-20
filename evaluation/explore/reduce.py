"""Split a small agent patch into candidates that each omit one hunk."""

import argparse
import re
from pathlib import Path

HEADER = re.compile(r"--- a/((?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.py)\n\+\+\+ b/\1\n")
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(,\d+)? @@\n")


def variants(diff):
    """Accept only same-path unified diffs from the agent. Never apply them."""
    lines = diff.splitlines(keepends=True)
    sections = []
    i = 0
    while i < len(lines):
        header = "".join(lines[i : i + 2])
        if not HEADER.fullmatch(header):
            raise ValueError("Expected a same-path Python patch")
        i += 2
        count = 0
        while i < len(lines) and lines[i].startswith("@@ "):
            match = HUNK.fullmatch(lines[i])
            if not match:
                raise ValueError("Malformed hunk header")
            before = int(match[2] or 1)
            after = int((match[4] or ",1")[1:])
            i += 1
            start = i
            old, new = before, after
            while old > 0 or new > 0:
                if i >= len(lines) or lines[i][0] not in " +-":
                    raise ValueError("Truncated hunk")
                old -= lines[i][0] in " -"
                new -= lines[i][0] in " +"
                i += 1
                if i < len(lines) and lines[i] == "\\ No newline at end of file\n":
                    i += 1
            if old or new or start == i:
                raise ValueError("Wrong hunk sizes")
            sections.append((header, match, after - before, "".join(lines[start:i])))
            count += 1
        if not count:
            raise ValueError("Missing hunk")
    if not 2 <= len(sections) <= 4:
        return []
    results = []
    for skip in range(len(sections)):
        removed, _, delta, _ = sections[skip]
        parts = []
        last = None
        for n, (header, m, _, body) in enumerate(sections):
            if n == skip:
                continue
            if header != last:
                parts.append(header)
                last = header
            offset = delta if n > skip and header == removed else 0
            parts.extend(
                [m[0][: m.start(3)], str(int(m[3]) - offset), m[0][m.end(3) :], body]
            )
        results.append("".join(parts))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patch", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    candidates = variants(args.patch.read_bytes().decode())
    if not candidates:
        parser.error("Use a patch containing two to four independent hunks.")
    args.out.mkdir()
    for i, candidate in enumerate(candidates, 1):
        (args.out / f"omit-{i}.patch").write_bytes(candidate.encode())
    print(f"Saved {len(candidates)} candidates for review. No changes applied.")


if __name__ == "__main__":
    main()
