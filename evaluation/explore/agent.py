"""An issue-driven search, read and edit loop without filesystem or shell access."""

import collections
import difflib
import math
import re
import time

import quality
from evaluation import agent as single

from .routing import choose

WORDS = re.compile(r"[A-Za-z_]\w{2,}")
BLOCK = re.compile(
    r"FILE ([a-zA-Z0-9_/]+\.py)\n(<<<<<<< SEARCH\n.*?\n>>>>>>> REPLACE)(?=\n|$)",
    re.DOTALL,
)


def search(files, issue):
    """Rank matching lines by rare identifiers, definitions and literal references."""
    title = issue.splitlines()[0]
    query = {w.lower() for w in WORDS.findall(issue)}
    head = {w.lower() for w in WORDS.findall(title)}
    head.update(w[:-1] for w in list(head) if w.endswith("s") and len(w) > 5)
    query.update(head)
    counts = collections.Counter()
    hits = []
    for path, source in sorted(files.items()):
        for line, text in enumerate(source.splitlines(), 1):
            if not text.strip() or text.lstrip().startswith("#"):
                continue
            tokens = WORDS.findall(text.lower())
            matched = query.intersection(tokens)
            if "_" in text:
                matched.update(
                    head.intersection(WORDS.findall(text.lower().replace("_", " ")))
                )
            if matched:
                counts.update(matched)
                hits.append((path, line, text, matched))
    weights = {
        w: (1 + math.log((len(hits) + 1) / (n + 1)))
        * (2 if w in head else 1)
        * (1.6 if "_" in w else 1)
        for w, n in counts.items()
    }

    def score(hit):
        path, _, text, matched = hit
        value = sum(weights[w] for w in sorted(matched))
        definition = re.match(r"\s*(?:def|class) (\w+)", text)
        if definition:
            value += 2 * weights.get(definition[1].lower(), 0)
        if (
            text.strip() in issue
            and len(text.strip()) >= 10
            and not text.strip().startswith(("import ", "from ", "@", "assert "))
        ):
            value += 40
        if path in issue:
            value += 15
        return value

    selected = collections.defaultdict(list)
    unique = collections.Counter()
    lines = []
    for path, line, text, _ in sorted(hits, key=score, reverse=True):
        prev = selected[path]
        if (
            unique[text.strip()] < 2
            and len(prev) < 7
            and all(abs(n - line) > 3 for n in prev)
        ):
            unique[text.strip()] += 1
            prev.append(line)
            lines.append(f"{path}:{line} {text.strip()[:140]}")
            if len(lines) == 55:
                break
    return "\n".join(lines)


def read(files, text):
    requests = text.strip().splitlines()
    if not 1 <= len(requests) <= 6:
        raise ValueError("Choose one to six locations.")
    regions = collections.defaultdict(list)
    for request in requests:
        path, _, num = request.strip().rpartition(":")
        if (
            path not in files
            or not num.isdecimal()
            or not 1 <= int(num) <= len(files[path].splitlines())
        ):
            raise ValueError(
                "Use only path:line from the search results, one per line."
            )
        regions[path].append(int(num) - 1)
    out = {}
    for path, points in regions.items():
        src = files[path].splitlines()
        if len(regions) == 1 and len(src) <= 950 and len(files[path]) < 48000:
            out[path] = files[path]
            continue
        chunks = []
        end = -1
        for center in sorted(set(points)):
            start = max(0, center - 72)
            if start > end:
                chunks.append([])
            chunks[-1].extend(src[max(start, end) : center + 73])
            end = max(end, center + 73)
        out[path] = (
            "\n... excerpt break ...\n".join("\n".join(chunk) for chunk in chunks)
            + "\n"
        )
    if len(str(out).encode()) > 65000:
        raise ValueError("Reduce the number of locations.")
    return out


def edit(files, context, text):
    """Apply blocks in memory. Reject the entire set on any mismatch."""
    updated = {}
    rest = text.strip()
    while rest:
        match = BLOCK.match(rest)
        if not match or match[1] not in context:
            raise ValueError(
                "Use FILE path.py followed by a SEARCH/REPLACE block for a file you opened."
            )
        path, block = match.groups()
        old = block.split("\n=======\n", 1)[0].splitlines()[1:]
        excerpt = context[path].splitlines()
        if not old or not any(
            excerpt[i : i + len(old)] == old for i in range(len(excerpt))
        ):
            raise ValueError("SEARCH must copy the source excerpt exactly.")
        updated[path] = single.apply(updated.get(path, files[path]), block)
        rest = rest[match.end() :].lstrip()
    changes = []
    for path, source in sorted(updated.items()):
        original = files[path]
        if not original.endswith("\n"):
            source = source.removesuffix("\n")
        if "\r\n" in original:
            if "\n" in original.replace("\r\n", ""):
                raise ValueError("Mixed line endings are unsupported.")
            source = source.replace("\n", "\r\n")
        if original == source:
            raise ValueError("An edit must change the file.")
        for line in difflib.unified_diff(
            original.splitlines(True), source.splitlines(True), "a/" + path, "b/" + path
        ):
            changes.append(line)
            if not line.endswith("\n"):
                changes.append("\n\\ No newline at end of file\n")
    if not changes:
        raise ValueError("No edits.")
    return "".join(changes), sorted(updated)


SELECT = """Choose the source locations needed to implement this fix, including related callers and wrappers. Each opens at least 72 lines before and after where available. Return ONLY one to six path:line entries, each on a separate line, copied from search. Avoid redundant windows."""
GUIDE = (
    "Fix the bug in all affected locations, including relevant callers. Treat proposed solutions as hypotheses. Check the intended behavior on edge cases and reason through the whole function. Keep unrelated behavior unchanged.\n"
    "Return ONLY one or more blocks exactly like this, repeating the FILE line for every change:\n"
    "FILE path/to/file.py\n"
    "<<<<<<< SEARCH\n"
    "unique exact original full lines\n"
    "=======\n"
    "replacement full lines\n"
    ">>>>>>> REPLACE\n"
    "Copy indentation and all characters exactly. Keep blocks short. Use only opened source. No markdown or commentary."
)


def shortcut(files, hits):
    """Skip the location call on two matching hits, otherwise ask the model."""
    top = hits.splitlines()[:2]
    if len(top) != 2:
        return None
    refs = [line.split()[0] for line in top]
    paths = [ref.rsplit(":", 1)[0] for ref in refs]
    if paths[0] == paths[1]:
        if len(files[paths[0]].splitlines()) > 950 or len(files[paths[0]]) >= 48000:
            return None
    else:
        names = [re.match(r"\S+ def (\w+)\(", line) for line in top]
        if not all(names) or names[0][1] != names[1][1]:
            return None
    try:
        return read(files, "\n".join(refs))
    except ValueError:
        return None


class RejectedAnswer(Exception):
    """The model twice returned invalid output for the same step."""


def normalize_selection(hits, text):
    """Allow a single, known search hit after a sentence in local proposals."""
    raw = text.strip()
    if raw.count(".py:") == 1:
        for line in hits.splitlines():
            ref = line.split()[0]
            if raw.endswith(ref) and raw[: -len(ref)].rstrip().endswith("."):
                return ref
    return text


def looks_comment_only(diff):
    """Flag obvious non-fixes for review without rejecting documentation edits."""
    changes = [
        line[1:].strip()
        for line in diff.splitlines()
        if line.startswith(("+", "-")) and not line.startswith(("--- a/", "+++ b/"))
    ]
    return bool(changes) and all(not line or line.startswith("#") for line in changes)


def reconsider(files, opened, answer):
    """Use one rejected block as a location hint. Never apply the rejected edit."""
    raw = answer.strip()
    match = BLOCK.match(raw)
    if not match or match.end() != len(raw):
        return None
    path, block = match.groups()
    if path in opened or path not in files:
        return None
    source = files[path]
    lines = source.splitlines()
    if not lines:
        return None
    line = 1
    if len(lines) > 950 or len(source) >= 48000:
        wanted = set(block.split("\n=======\n", 1)[0].splitlines()[1:])
        counts = collections.Counter(lines)
        anchors = [
            (len(text.strip()), i)
            for i, text in enumerate(lines, 1)
            if text in wanted and text.strip() and counts[text] == 1
        ]
        if not anchors:
            return None
        line = max(anchors)[1]
    try:
        return read(files, f"{path}:{line}")
    except ValueError:
        return None


def solve(
    ticket,
    ask,
    *,
    fast=False,
    adaptive=False,
    tolerate_intro=False,
    auto=False,
    minimum=2,
    reopen=False,
    single_attempt=False,
):
    start = time.monotonic()
    files = ticket["files"]
    issue = "Issue:\n" + ticket["problem_statement"]
    calls = []
    prefill = False

    def generate(prompt, extend):
        body = quality.request("queue")
        body["messages"][0]["content"] = prompt
        if extend:
            body["max_tokens"] *= 2
        row = ask(body, prefill=prefill) if auto else ask(body)
        calls.append(row)
        return row["text"]

    def attempt(prompt, parse, refresh=None):
        nonlocal prefill
        for i in range(2):
            answer = generate(
                prompt, adaptive and i == 1 and calls[-1]["stop"] == "length"
            )
            try:
                if (adaptive or auto or single_attempt) and calls[-1][
                    "stop"
                ] == "length":
                    raise ValueError(
                        "Answer truncated. Use shorter blocks and be concise."
                    )
                return parse(answer)
            except ValueError as exc:
                if i or single_attempt:
                    raise RejectedAnswer(str(exc)) from exc
                # Keep the existing retry bound. Prefer reasoning from here on.
                prefill = False
                if refresh and calls[-1]["stop"] != "length":
                    replacement = refresh(answer)
                    if replacement:
                        prompt = replacement
                        continue
                prompt += f"\nYour last answer was rejected: {exc}\nReturn the complete corrected answer."

    result = {"calls": calls, "opened": [], "paths": [], "diff": ""}
    hits = search(files, ticket["problem_statement"])
    if auto:
        result["route"], result["shared"] = choose(
            hits, ticket["problem_statement"], minimum=minimum
        )
        prefill = result["route"] == "direct"
        fast = True
    direct = shortcut(files, hits) if fast else None
    if fast and ticket.get("locations"):
        # A qualified source reference takes precedence over generic namesakes.
        try:
            direct = read(files, "\n".join(ticket["locations"]))
        except ValueError:
            direct = None
    result["direct"] = bool(direct)
    try:
        context = direct or attempt(
            issue + "\nSearch results:\n" + hits + "\n" + SELECT,
            lambda text: read(
                files, normalize_selection(hits, text) if tolerate_intro else text
            ),
        )
        result["opened"] = list(context)

        def edit_prompt():
            source = "\n".join(f"FILE {path}\n{code}" for path, code in context.items())
            return issue + "\nSource excerpts:\n" + source + "\n" + GUIDE

        def refresh(answer):
            nonlocal context
            alternative = reconsider(files, context, answer)
            if alternative:
                context = alternative
                result["opened"].extend(context)
                return edit_prompt()
            return None

        def parse_edit(text):
            diff, paths = edit(files, context, text)
            if prefill and looks_comment_only(diff):
                raise ValueError(
                    "Only comments or blank lines changed. Fix the behavior."
                )
            return diff, paths

        result["diff"], result["paths"] = attempt(
            edit_prompt(),
            parse_edit,
            refresh if reopen else None,
        )
    except RejectedAnswer as exc:
        result["error"] = str(exc)
    result["elapsed"] = round(time.monotonic() - start, 4)
    return result
