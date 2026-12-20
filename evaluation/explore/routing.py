"""Choose a text generation mode from the issue and ranked source lines."""

import re
from collections import defaultdict


def file_count(shared):
    return max(map(len, shared.values()), default=0)


def choose(hits, issue, *, minimum=2):
    """Look for ambiguous symbols using issue text and ranked source lines only."""
    if type(minimum) is not int or not 2 <= minimum <= 10:
        raise ValueError("Expected a minimum of 2 to 10 files.")
    symbols = defaultdict(set)
    for hit in hits.splitlines()[:10]:
        m = re.match(r"([^:]+):\d+ (?:async )?(class|def) (\w+)\b", hit)
        if not m:
            continue
        path, kind, name = m.groups()
        if name.startswith("__") and name.endswith("__"):
            continue
        # Require call syntax for ordinary verbs like "handle" or "display".
        suffix = r"s?\b" if kind == "class" or "_" in name else r"\s*\("
        if re.search(r"\b" + re.escape(name) + suffix, issue, re.IGNORECASE):
            symbols[name].add(path)
    shared = {k: sorted(v) for k, v in symbols.items() if len(v) > 1}
    return ("fast" if file_count(shared) >= minimum else "direct"), shared
