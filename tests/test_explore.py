import unittest

from evaluation.explore import agent


class ExploreTests(unittest.TestCase):
    def setUp(self):
        self.files = {
            "a.py": "def signal_one(x):\n    return x\n",
            "b.py": "signal_one(1)\n",
            "c.py": "noop()\n",
        }

    def test_search_and_read(self):
        found = agent.search(self.files, "Change signal_one() to take no arguments")
        self.assertIn("a.py:1", found)
        self.assertIn("b.py:1", found)
        context = agent.read(self.files, "a.py:1\nb.py:1")
        self.assertEqual(set(context), {"a.py", "b.py"})
        for text in ("../bad:1", "a.py:0", "a.py:500", "a.py:1; cat /etc/passwd"):
            with self.assertRaises(ValueError):
                agent.read(self.files, text)

    def test_atomic_edits(self):
        edits = "FILE a.py\n<<<<<<< SEARCH\n    return x\n=======\n    return 0\n>>>>>>> REPLACE\nFILE b.py\n<<<<<<< SEARCH\nsignal_one(1)\n=======\nsignal_one(2)\n>>>>>>> REPLACE"
        diff, paths = agent.edit(self.files, self.files, edits)
        self.assertEqual(paths, ["a.py", "b.py"])
        self.assertIn("+signal_one(2)", diff)
        self.assertIn("+    return 0", diff)
        for bad in [
            edits.replace("b.py", "../b.py"),
            edits.replace("one(1)", "one(42)"),
            edits + "\nextra",
        ]:
            with self.assertRaises(ValueError):
                agent.edit(self.files, self.files, bad)
        with self.assertRaises(ValueError):
            agent.edit(self.files, {"a.py": self.files["a.py"]}, edits)
        self.assertEqual(self.files["b.py"], "signal_one(1)\n")

    def test_replay(self):
        import json

        from evaluation.explore.score import replay
        from evaluation.suite import digest
        from evaluation.verified.pilot import sha

        ticket = {
            "problem_statement": "Change signal_one",
            "files": self.files,
            "instance_id": "demo",
        }
        answers = iter(
            [
                "a.py:1",
                "FILE a.py\n<<<<<<< SEARCH\n    return x\n=======\n    return 1\n>>>>>>> REPLACE",
            ]
        )

        def ask(body):
            return {
                "text": next(answers),
                "task": "demo",
                "request_sha": digest(body),
                "cache_n": 0,
                "prompt_tokens": 20,
                "evaluated": 20,
            }

        row = agent.solve(ticket, ask)
        row.update(
            task="demo",
            profile="reference",
            snapshot_sha=sha(json.dumps(ticket, sort_keys=True)),
        )
        replay(ticket, "reference", row)
        row["diff"] += "untrusted"
        with self.assertRaises(ValueError):
            replay(ticket, "reference", row)

    def test_diagnostics_exclude_setup_and_code(self):
        from evaluation.explore.feedback import diagnostic

        log = """+ git diff
hidden test source
+ : '>>>>> Start Test Output'
FAIL: test_example (Sample) (value=1)
    secret_line
AssertionError: 2 != 4
+ : '>>>>> End Test Output'
more hidden data"""
        self.assertEqual(
            diagnostic(log),
            "FAIL: test_example (Sample) (value=1)\nAssertionError: 2 != 4",
        )
        with self.assertRaises(ValueError):
            diagnostic("AssertionError: not really a test")

    def test_repair_does_not_change_original(self):
        from evaluation.explore.feedback import augment

        ticket = {"problem_statement": "Issue", "files": self.files}
        fixed = augment(ticket, "AssertionError: 3 != 2", "previous diff")
        self.assertIn("3 != 2", fixed["problem_statement"])
        self.assertEqual(ticket["problem_statement"], "Issue")
        self.assertEqual(fixed["files"], ticket["files"])

    def test_must_match_whole_open_lines(self):
        with self.assertRaises(ValueError):
            agent.edit(
                {"a.py": "x\nprefix x\n"},
                {"a.py": "prefix x\n"},
                "FILE a.py\n<<<<<<< SEARCH\nx\n=======\ny\n>>>>>>> REPLACE",
            )

    def test_shortcut_is_conservative(self):
        same = "a.py:1 def signal_one(x):\na.py:2     return x"
        self.assertEqual(agent.shortcut(self.files, same), {"a.py": self.files["a.py"]})
        wrappers = "a.py:1 def signal_one(x):\nb.py:1 def signal_one(x):"
        self.assertEqual(set(agent.shortcut(self.files, wrappers)), {"a.py", "b.py"})
        self.assertIsNone(
            agent.shortcut(self.files, "a.py:1 something\nb.py:1 unrelated")
        )
        self.assertIsNone(agent.shortcut(self.files, "a.py:1 def signal_one(x):"))

    def test_reject_missing_or_confounded_scores(self):
        from evaluation.explore.report import validate

        with self.assertRaises(ValueError):
            validate([])

    def test_no_guess_when_context_overflows(self):
        files = {"huge.py": "a = 1\n" * 2500}
        self.assertIsNone(
            agent.shortcut(
                files, "huge.py:5 def example():\nhuge.py:900 def example():"
            )
        )

    def test_feedback_is_optional(self):
        calls = []

        def ask(body):
            calls.append(body)
            return {
                "text": "a.py:1"
                if len(calls) == 1
                else "FILE a.py\n<<<<<<< SEARCH\n    return x\n=======\n    return 2\n>>>>>>> REPLACE"
            }

        row = agent.solve(
            {
                "files": self.files,
                "problem_statement": "fix signal_one",
                "patch": "ORACLE",
                "test_patch": "ORACLE",
                "hints_text": "ORACLE",
            },
            ask,
        )
        self.assertEqual(row["paths"], ["a.py"])
        self.assertNotIn("ORACLE", str(calls))
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertEqual(call["temperature"], 0)
            self.assertFalse(call["cache_prompt"])

    def test_committed_sources_only(self):
        import subprocess
        import tempfile
        from pathlib import Path

        from evaluation.explore.propose import repository

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                subprocess.run(
                    ["git", "-C", directory, *args], check=True, capture_output=True
                )

            git("init", "-q")
            (root / "main.py").write_text("base = 1\n")
            (root / "ignored.txt").write_text("not python")
            (root / "alias.py").symlink_to(root / "ignored.txt")
            git("add", "main.py", "ignored.txt", "alias.py")
            git(
                "-c",
                "user.name=testing",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-qm",
                "snapshot",
            )
            (root / "main.py").write_text("unsaved = 2\n")
            (root / "extra.py").write_text("untracked\n")
            revision, files = repository(root)
            self.assertEqual(files, {"main.py": "base = 1\n"})
            self.assertRegex(revision, "^[a-f0-9]{40,64}$")

    def test_untouched_line_endings(self):
        source = {"a.py": "x\r\ny\r\n"}
        diff, _ = agent.edit(
            source, source, "FILE a.py\n<<<<<<< SEARCH\ny\n=======\nz\n>>>>>>> REPLACE"
        )
        self.assertIn(" x\r\n-y\r\n+z\r\n", diff)
        source = {"a.py": "x\ny"}
        diff, _ = agent.edit(
            source, source, "FILE a.py\n<<<<<<< SEARCH\ny\n=======\nz\n>>>>>>> REPLACE"
        )
        self.assertEqual(diff.count("No newline at end of file"), 2)

    def test_server_failure_is_not_a_failed_edit(self):
        def broken_request(body):
            raise ValueError("Invalid server response")

        with self.assertRaisesRegex(ValueError, "server"):
            agent.solve(
                {"files": self.files, "problem_statement": "fix signal_one"},
                broken_request,
            )

    def test_extra_tokens_only_after_truncation(self):
        for reason, expected in (("length", 4096), ("stop", 2048)):
            limits = []

            def generate(body, limits=limits, reason=reason):
                limits.append(body["max_tokens"])
                if len(limits) == 1:
                    return {"text": "a.py:1", "stop": "stop"}
                if len(limits) == 2:
                    return {"text": "", "stop": reason}
                return {
                    "text": "FILE a.py\n<<<<<<< SEARCH\n    return x\n=======\n    return 0\n>>>>>>> REPLACE",
                    "stop": "stop",
                }

            row = agent.solve(
                {"problem_statement": "signal_one", "files": self.files},
                generate,
                adaptive=True,
            )
            self.assertEqual(limits, [2048, 2048, expected])
            self.assertEqual(row["paths"], ["a.py"])

    def test_qualified_function_beats_unrelated_names(self):
        from evaluation.explore.propose import prioritize

        files = {
            "tests/test_a.py": "def generate():\n    pass\n",
            "app/quality.py": "def generate(x):\n    return x\n",
            "other.py": "def generate():\n    pass\n",
        }
        self.assertEqual(
            prioritize(files, "Fix quality.generate()"), ["app/quality.py:1"]
        )
        self.assertEqual(
            prioritize(files, "Fix app.quality.generate()"), ["app/quality.py:1"]
        )
        self.assertFalse(prioritize(files, "Fix generate()"))
        files["another/quality.py"] = files["app/quality.py"]
        self.assertFalse(prioritize(files, "Fix quality.generate()"))

    def test_archived_results_and_chart(self):
        import json
        import xml.etree.ElementTree as ET

        from evaluation.explore.report import MODES, PUBLISHED, validate

        records = [json.loads(line) for line in PUBLISHED.read_text().splitlines()]
        validate(records)
        chart = ET.parse("docs/agent.svg")
        labels = [node.text for node in chart.iterfind(".//{*}text")]
        for mode in MODES:
            rows = [r["runs"][mode] for r in records]
            self.assertIn(f"{sum(r['elapsed'] for r in rows):.2f} s", labels)
            self.assertIn(str(sum(len(r["calls"]) for r in rows)), labels)
            self.assertEqual(
                [r["task"] for r in rows if not r["resolved"]],
                ["django__django-10999", "pytest-dev__pytest-8399"],
            )
            self.assertEqual(
                sum(r["resolved"] and len(r["paths"]) >= 2 for r in rows), 3
            )
        records[1]["runs"]["fast"]["snapshot_sha"] = "bad"
        with self.assertRaises(ValueError):
            validate(records)
