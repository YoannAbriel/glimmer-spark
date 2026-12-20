import unittest
from collections import Counter

import quality
from evaluation import suite


class Evaluation(unittest.TestCase):
    def test_coverage_and_identical_controls(self):
        self.assertEqual(
            Counter(suite.GROUPS.values()),
            {"original": 6, "python": 6, "sql": 6, "json": 6},
        )
        for task in suite.GROUPS:
            request = suite.request(task)
            self.assertEqual(request["temperature"], 0)
            self.assertEqual(request["seed"], 12345)
            self.assertFalse(request["cache_prompt"])
            if task in quality.PROMPTS:
                self.assertEqual(request, quality.request(task))
            self.assertEqual(len(request["messages"]), 1)
            self.assertTrue(request["messages"][0]["content"].strip())

    def test_incomplete_or_unmatched_runs_fail(self):
        with self.assertRaises(ValueError):
            suite.validate([])
        with self.assertRaises(ValueError):
            suite.validate([{"profile": "code6", "task": "plan", "request_sha": "bad"}])

    def test_scores_are_bound_to_response_and_all_tasks(self):
        from evaluation.report import pair

        row = {
            "profile": "code6",
            "task": "peak",
            "request_sha": suite.digest(suite.request("peak")),
            "text": "some code",
        }
        grade = {**row, "response_sha": suite.digest("different code"), "ok": True}
        with self.assertRaises(ValueError):
            pair([row], [grade])

    def test_failed_tasks_count_in_time_but_not_in_solved(self):
        from evaluation.report import totals

        rows = [
            {"ok": True, "wall": 3.5},
            {"ok": False, "wall": 8},
            {"ok": None, "wall": 2.5},
        ]
        self.assertEqual(totals(rows), (1, 2, 14.0))

    def test_archived_pairs_have_matching_prompts_and_tokens(self):
        from bench import ROOT
        from evaluation.report import pair, read

        rows = pair(
            read(ROOT / "results/task24.jsonl"),
            read(ROOT / "results/task24-scores.jsonl"),
        )
        for name in suite.GROUPS:
            samples = [r for r in rows if r["task"] == name]
            self.assertEqual(len(samples), 2)
            self.assertEqual(samples[0]["prompt_tokens"], samples[1]["prompt_tokens"])
            self.assertEqual(samples[0]["request_sha"], samples[1]["request_sha"])
            self.assertTrue(all("reasoning_content" not in r for r in samples))
