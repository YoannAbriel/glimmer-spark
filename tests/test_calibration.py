import unittest

from evaluation.explore.routing import choose


class CalibrationTests(unittest.TestCase):
    def test_custom_minimum_retains_evidence_for_preview(self):
        hits = "a.py:1 class Item:\nb.py:4 class Item:"
        self.assertEqual(
            choose(hits, "Fix Item", minimum=3), ("direct", {"Item": ["a.py", "b.py"]})
        )
        for limit in (-1, 0, 1, 20):
            with self.assertRaises(ValueError):
                choose(hits, "Fix Item", minimum=limit)

    def test_fit_prioritizes_solved_issues_then_elapsed_seconds(self):
        from evaluation.explore.calibrate import fit, totals

        examples = [
            {"task": "one", "files": 2, "fast": [True, 50], "direct": [True, 2]},
            {"task": "two", "files": 3, "fast": [True, 10], "direct": [False, 1]},
            {"task": "three", "files": 0, "fast": [False, 8], "direct": [True, 3]},
        ]
        self.assertEqual(fit(examples), 3)
        self.assertEqual(totals(examples, 3), (3, 15))
        self.assertEqual(totals(examples, 2), (3, 63))
        self.assertEqual(totals(examples, 4), (2, 6))
        with self.assertRaises(ValueError):
            fit([*examples, examples[0]])

    def test_reject_unpaired_or_impossible_measurements(self):
        from evaluation.explore.calibrate import fit

        example = {"task": "one", "files": 2, "fast": [True, 2], "direct": [True, 1]}
        for bad in [
            dict(example, files=11),
            dict(example, fast=[False, float("nan")]),
            dict(example, fast=["True", 2]),
            dict(example, direct=[True, 0]),
        ]:
            with self.assertRaises(ValueError):
                fit([bad])
        with self.assertRaises(ValueError):
            fit([])

    def test_only_calibration_rows_determine_the_threshold(self):
        from evaluation.explore.calibrate import evaluate

        training = [
            {"task": "one", "files": 2, "fast": [True, 20], "direct": [False, 1]}
        ]
        validation = [
            {"task": "two", "files": 2, "fast": [False, 30], "direct": [True, 1]}
        ]
        self.assertEqual(evaluate(training, validation), (2, (0, 30)))
        with self.assertRaises(ValueError):
            evaluate(training, training)
