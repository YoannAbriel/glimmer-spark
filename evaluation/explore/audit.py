"""Identify individual test discrepancies on the earlier excluded tickets."""

import json

from evaluation.verified.pilot import ROOT
from evaluation.verified.prepare import dataset

from .prepare import EXCLUDED
from .report import checked_score


def compare(base, gold, candidate):
    """All sets contain required checks without a passing result."""
    return {
        "common": sorted(base & gold & candidate),
        "extra": sorted(candidate - gold),
        "missing": sorted(gold - candidate),
    }


def collect():
    from swebench.harness.grading import get_logs_eval
    from swebench.harness.test_spec.test_spec import make_test_spec

    results = {}
    for task, row in dataset(cases=EXCLUDED).items():
        spec = make_test_spec(row, namespace="swebench")

        def failures(label, spec=spec, task=task):
            status, found = get_logs_eval(spec, str(ROOT / f"{task}-{label}.log"))
            if not found or not status:
                raise ValueError(f"No results for {task} {label}")
            return {
                key: {t for t in getattr(spec, key) if status.get(t) != "PASSED"}
                for key in ("FAIL_TO_PASS", "PASS_TO_PASS")
            }

        base = failures("base")
        gold = failures("gold")
        modes = ("auto",) if task.startswith("django") else ("auto", "direct", "fast")
        results[task] = {}
        for mode in modes:
            score = checked_score(task, mode)
            candidate = failures("explore-" + mode)
            record = {"patch_sha": score["patch_sha"]}
            for key in base:
                if len(getattr(spec, key)) - len(candidate[key]) != score[key]:
                    raise ValueError("Grader counts disagree with log")
                record[key] = dict(
                    base=len(base[key]),
                    gold=len(gold[key]),
                    candidate=len(candidate[key]),
                    **compare(base[key], gold[key], candidate[key]),
                )
            results[task][mode] = record
    if set(results) != set(EXCLUDED):
        raise ValueError("Missing excluded case")
    return results


if __name__ == "__main__":
    print(json.dumps(collect(), indent=2))
