"""Build the offline comparison exclusively from the two archived JSONL files."""

import hashlib
import json
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from quality import PROMPTS, request

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
TOTAL = {"queue": 101, "slots": 501, "cache": 91, "plan": 321, "stats": 1}
PROFILES = ("classic", "reference", "code")


def lines(text):
    return text.split("\n")


def diff(a, b):
    result = [[], []]
    for kind, i, j, k, l in SequenceMatcher(
        None, lines(a), lines(b), autojunk=False
    ).get_opcodes():
        if kind != "equal":
            result[0].extend(range(i, j))
            result[1].extend(range(k, l))
    return result


def collect(responses, grades):
    tasks = {
        name: {"prompt": prompt, "total": TOTAL.get(name)}
        for name, prompt in PROMPTS.items()
    }
    counts = Counter()
    for row, grade in zip(responses, grades, strict=True):
        profile = row["profile"]
        name = row["task"]
        if profile not in PROFILES or name not in tasks:
            raise ValueError("Unknown sample")
        counts[profile, name] += 1
        digest = hashlib.sha256(
            json.dumps(request(name), sort_keys=True).encode()
        ).hexdigest()
        if digest != row["request_sha"]:
            raise ValueError("prompt mismatch")
        if (profile, name, counts[profile, name]) != (
            grade["profile"],
            grade["task"],
            grade["run"],
        ):
            raise ValueError("score mismatch")
        if grade["run"] == 2:
            tasks[name][profile]["same"] = row["text"] == tasks[name][profile]["text"]
            continue
        tasks[name][profile] = {**row, **grade}
    for name, t in tasks.items():
        if any(counts[p, name] != (2 if name == "slots" else 1) for p in PROFILES):
            raise ValueError("incomplete run")
        if len({t[p]["prompt_tokens"] for p in PROFILES}) != 1:
            raise ValueError("input token count mismatch")
        for p in PROFILES[:2]:
            t[p]["diff"] = diff(t[p]["text"], t["code"]["text"])
    return tasks


def main():
    def load(file):
        return [json.loads(line) for line in (RESULTS / file).read_text().splitlines()]

    tasks = collect(load("quality.jsonl"), load("scores.jsonl"))
    for p in PROFILES:
        rows = [t[p] for t in tasks.values()]
        print(
            p,
            "wall",
            round(sum(x["wall"] for x in rows), 2),
            "tokens",
            sum(x["tokens"] for x in rows),
            "tests",
            sum(x.get("passed", 0) for x in rows),
            "identical to code",
            sum(t[p]["text"] == t["code"]["text"] for t in tasks.values()),
            "repeat",
            tasks["slots"][p]["same"],
        )
    json_data = (
        json.dumps(tasks, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    template = (ROOT / "comparison.in.html").read_text()
    if template.count("@@RESULTS@@") != 1:
        raise ValueError("missing data block")
    (RESULTS / "comparison.html").write_text(template.replace("@@RESULTS@@", json_data))


if __name__ == "__main__":
    main()
