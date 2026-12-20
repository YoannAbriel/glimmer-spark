import unittest

from evaluation.verified import pilot


class PilotTests(unittest.TestCase):
    def test_no_oracle(self):
        ticket = {
            "problem_statement": "Bug",
            "patch": "leak",
            "hints_text": "leak",
            "test_patch": "leak",
            "FAIL_TO_PASS": "leak",
        }
        body = pilot.request(ticket, "module.py", "value = 1\n")
        self.assertNotIn("leak", str(body))
        self.assertEqual(body["temperature"], 0)
        self.assertFalse(body["cache_prompt"])

    def test_edit(self):
        edit = "<<<<<<< SEARCH\nx\n=======\ny\n>>>>>>> REPLACE"
        self.assertIn("--- a/a.py\n+++ b/a.py", pilot.patch("a.py", "x\n", edit))
        with self.assertRaises(ValueError):
            pilot.patch("a.py", "x\nx\n", edit)

    def test_check_pair(self):
        ticket = {"source": "x\n", "problem_statement": "bug"}
        task = next(iter(pilot.CASES))
        body = pilot.request(ticket, pilot.CASES[task], ticket["source"])
        row = {
            "task": task,
            "request_sha": pilot.suite.digest(body),
            "profile": "reference",
            "run": 1,
            "cache_n": 0,
            "evaluated": 5,
            "prompt_tokens": 5,
        }
        pilot.validate(row, task, 1, ticket)
        for key, value in {
            "task": "other",
            "request_sha": "oops",
            "run": 2,
            "profile": "code6",
            "cache_n": 2,
            "evaluated": 4,
        }.items():
            with self.assertRaises(ValueError):
                pilot.validate(dict(row, **{key: value}), task, 1, ticket)

    def test_offline_grader(self):
        from evaluation.verified.prepare import IMAGES, container

        self.assertEqual(set(IMAGES), set(pilot.CASES))
        for digest in IMAGES.values():
            self.assertRegex(
                digest, r"^swebench/sweb\.eval\.x86_64\..+@sha256:[0-9a-f]{64}$"
            )
            args = container(digest)
            self.assertEqual(args[args.index("--network") + 1], "none")
            self.assertEqual(args[args.index("--cap-drop") + 1], "ALL")
            self.assertFalse({"--privileged", "-v", "--mount", "--volume"} & set(args))

    def test_invalid_output_counts_as_failure(self):
        from evaluation.verified.score import FIELDS, score

        row = dict.fromkeys(FIELDS, 0)
        row.update(task=next(iter(pilot.CASES)), text="not a patch")
        result = score(row, {"source": "unchanged"}, None)
        self.assertFalse(result["resolved"])
        self.assertIsNone(result["patch_sha"])
        self.assertNotIn("text", result)

    def test_reject_unpaired_reports(self):
        from evaluation.verified.report import validate

        with self.assertRaises(ValueError):
            validate({"controls": {}, "runs": []})

    def test_published_pairs_and_chart(self):
        import json
        import xml.etree.ElementTree as ET
        from pathlib import Path

        from evaluation.verified.report import PUBLISHED, validate

        data = json.loads(PUBLISHED.read_text())
        validate(data)
        chart = ET.parse("docs/verified.svg")
        labels = [e.text for e in chart.iterfind(".//{*}text")]
        readme = Path("README.md").read_text()
        for index, other in [(0, 3), (1, 2)]:
            rows = data["runs"][index]
            repeated = data["runs"][other]
            total = 0
            for x, y in zip(rows, repeated, strict=True):
                self.assertEqual(x["patch_sha"], y["patch_sha"])
                self.assertEqual(x["response_sha"], y["response_sha"])
                mean = (x["wall"] + y["wall"]) / 2
                self.assertIn(f"{mean:.2f} s", labels)
                total += mean
            self.assertIn(f"{total:.2f} s", readme)
        for run in data["runs"]:
            self.assertEqual(
                [r["task"] for r in run if not r["resolved"]], ["django__django-10999"]
            )
        data["runs"][1][0]["request_sha"] = "different"
        with self.assertRaises(ValueError):
            validate(data)
