import unittest
from collections import Counter

from evaluation.explore.prepare import images


class HoldoutTests(unittest.TestCase):
    def test_new_pins(self):
        pins = images(holdout=True)
        self.assertFalse(
            set(pins) & set(images() | images(True) | images(routing=True))
        )
        self.assertEqual(len(pins), 12)
        self.assertEqual(
            list(Counter(task.rsplit("-", 1)[0] for task in pins).values()), [3] * 4
        )
        for task, pin in pins.items():
            self.assertTrue(
                pin.startswith(
                    "swebench/sweb.eval.x86_64." + task.replace("__", "_1776_") + "@"
                )
            )
            self.assertRegex(pin, r"@sha256:[a-f0-9]{64}$")
        with self.assertRaises(ValueError):
            images(routing=True, holdout=True)

    def test_clock_requires_all_verdicts_in_order(self):
        from evaluation.explore.timed import check_clock

        events = {"a": [1, 2, 4], "b": [3, 4, 7]}
        check_clock(events, ["a", "b"], 7)
        for bad in (
            {"a": [1, 2, 4]},
            dict(reversed(events.items())),
            dict(events, b=[3, 2, 7]),
            dict(events, b=[3, 4, 8]),
        ):
            with self.assertRaises(ValueError):
                check_clock(bad, ["a", "b"], 7)

    def test_partial_baseline_stays_out_of_strict_score(self):
        from evaluation.explore.holdout import strict

        task = "django__django-11099"
        control = {
            "base": {
                "resolved": False,
                "FAIL_TO_PASS": 1,
                "PASS_TO_PASS": 19,
                "observed": 1,
            },
            "gold": {
                "resolved": True,
                "FAIL_TO_PASS": 3,
                "PASS_TO_PASS": 19,
                "observed": 3,
            },
        }
        self.assertFalse(strict(task, control))
        for key in ["resolved", "PASS_TO_PASS", "FAIL_TO_PASS"]:
            with self.assertRaises(ValueError):
                strict(task, dict(control, gold={**control["gold"], key: 0}))
        with self.assertRaises(ValueError):
            strict("another", control)

    def test_compare_failure_names_not_counts(self):
        from evaluation.explore.audit import compare

        self.assertEqual(
            compare({"x", "y"}, {"x", "z"}, {"x", "w"}),
            {"common": ["x"], "extra": ["w"], "missing": ["z"]},
        )

    def test_cap_changes_only_token_budget(self):
        from evaluation.explore.run import trial

        ticket = {
            "files": {"lib.py": "def add(a,b):\n    return a-b\n"},
            "problem_statement": "Fix add()",
        }

        def run(mode):
            prompts = []

            def ask(body, *, prefill):
                prompts.append((body.pop("max_tokens"), body, prefill))
                return {"text": "", "stop": "length"}

            self.assertFalse(trial(ticket, mode, ask)["diff"])
            return prompts

        normal = run("reopen")
        self.assertEqual([p[0] for p in normal], [2048, 2048])
        self.assertEqual(run("cap512"), [(512, b, p) for _, b, p in normal])

    def test_published_wall_and_grade_labels(self):
        import json
        import xml.etree.ElementTree as ET

        from evaluation.explore.holdout import MODES, OUTPUT, validate

        data = json.loads(OUTPUT.read_text())
        validate(data)
        labels = [
            node.text for node in ET.parse("docs/holdout.svg").iterfind(".//{*}text")
        ]
        strict = [r for r in data["records"] if r["strict"]]
        self.assertEqual(len(strict), 11)
        self.assertTrue(all(r["same_without_reopen"] for r in data["records"]))
        for m in MODES:
            self.assertIn(f"{data['clocks'][m]['wall']:.2f} s", labels)
            self.assertIn(f"{sum(r['runs'][m]['resolved'] for r in strict)}/11", labels)
        for field, value in [
            ("grade_seconds", 1e8),
            ("snapshot_sha", "bad"),
            ("resolved", False),
        ]:
            bad = json.loads(OUTPUT.read_text())
            row = next(
                r["runs"]["direct"]
                for r in bad["records"]
                if r["runs"]["direct"]["resolved"]
            )
            row[field] = value
            with self.assertRaises(ValueError):
                validate(bad)

    def test_old_exclusions_stay_diagnostic(self):
        import json
        from pathlib import Path

        from evaluation.explore.prepare import EXCLUDED

        old = json.loads(Path("results/exclusions.json").read_text())
        self.assertEqual(set(old), set(EXCLUDED))
        for task, rows in old.items():
            auto = rows["auto"]
            for key in ["FAIL_TO_PASS", "PASS_TO_PASS"]:
                stats = auto[key]
                self.assertEqual(stats["extra"], [])
                self.assertEqual(stats["missing"], [])
                self.assertEqual(len(stats["common"]), stats["gold"])
            if task.startswith("sphinx"):
                self.assertEqual(auto["FAIL_TO_PASS"]["base"], 1)
                self.assertEqual(auto["FAIL_TO_PASS"]["candidate"], 0)
                self.assertEqual(auto["PASS_TO_PASS"]["gold"], 3)

    def test_grading_worker_limit(self):
        from evaluation.explore.timed import check_clock

        overlap = {"a": [1, 1, 5], "b": [2, 2, 5], "c": [3, 3, 5]}
        with self.assertRaises(ValueError):
            check_clock(overlap, list(overlap), 5)

    def test_remote_runner_requires_one_artifact_per_ticket(self):
        import io
        import tempfile
        from pathlib import Path
        from unittest.mock import MagicMock, patch

        from evaluation.explore import timed

        process = MagicMock()
        process.__enter__.return_value = process
        process.wait.return_value = 0
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("builtins.print"),
            patch.object(timed, "ROOT", Path(tmp)),
            patch.object(timed, "images", return_value={"one": None, "two": None}),
            patch.object(timed, "dataset", return_value={"one": 1, "two": 2}),
            patch.object(timed.subprocess, "Popen", return_value=process),
            patch.object(timed.subprocess, "check_output", return_value=b"{}"),
            patch.object(timed, "score") as grade,
        ):
            process.stdout = io.StringIO("banner\none 1\none 2\n")
            with self.assertRaises(ValueError):
                timed.measure(["ssh", "local"], "repo", "fast")
            self.assertFalse((Path(tmp) / "holdout-fast.clock").exists())
            grade.assert_called_once_with(1, "fast")

    def test_oracle_only_retries_misses_and_charges_both(self):
        from evaluation.explore.holdout import oracle

        ok = {"resolved": True, "elapsed": 1.0, "grade_seconds": 5.0}
        miss = {"resolved": False, "elapsed": 3.0, "grade_seconds": 0}
        rows = [
            {"strict": True, "runs": {"direct": ok}},
            {"strict": True, "runs": {"direct": miss, "fast": ok}},
            {"strict": False, "runs": {"direct": miss, "fast": miss}},
        ]
        self.assertEqual(
            oracle(rows, "direct"),
            {"solved": 2, "strict": 2, "retried": 2, "agent": 11.0, "grading": 10.0},
        )
