import unittest

from evaluation import scoring
from evaluation.suite import GROUPS


class Scoring(unittest.TestCase):
    def test_structured_output_does_not_accept_boolean_for_one_or_duplicate_keys(self):
        self.assertTrue(scoring.matches("[0,3,9,19,29]", [0, 3, 9, 19, 29]))
        for text in ["[false,3,9,19,29]", "[0,3,9,19,29] trailing", "[NaN]"]:
            self.assertFalse(scoring.matches(text, [0, 3, 9, 19, 29]))
        self.assertFalse(scoring.matches('{"a":0,"a":1}', {"a": 1}))

    def test_grading_covers_new_tasks(self):
        for group, fixtures in [
            ("json", scoring.JSON_EXPECTED),
            ("python", scoring.FUNCTIONS),
            ("sql", scoring.QUERIES),
        ]:
            self.assertEqual({t for t in GROUPS if GROUPS[t] == group}, set(fixtures))

    def test_ignores_review_and_rejects_truncation(self):
        self.assertIsNone(
            scoring.score({"task": "review", "stop": "stop", "text": "words"}, None)[
                "ok"
            ]
        )
        self.assertFalse(
            scoring.score(
                {"task": "backoff", "stop": "length", "text": "[0,3,9,19,29]"}, None
            )["ok"]
        )
