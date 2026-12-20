import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation.explore import propose


class BatchTests(unittest.TestCase):
    def test_one_session_and_independent_patches(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            issues = root / "requests.jsonl"
            issues.write_text('{"issue":"Fix price_total()"}\n{"issue":"Fix echo()"}\n')
            files = {
                "a.py": "def price_total():\n    return 2\ndef echo():\n    return 2\n",
                "b.py": "def price_total():\n    return 2\n",
            }
            out = root / "results"
            argv = ["propose", d, "--auto", "--batch", str(issues), "--out", str(out)]
            requests = []

            def respond(proc, log, name, body, *, prefill):
                requests.append(prefill)
                prompt = body["messages"][0]["content"]
                if "Search results:" in prompt:
                    text = "a.py:3"
                else:
                    target = "echo" if "Fix echo()" in prompt else "price_total"
                    text = f"FILE a.py\n<<<<<<< SEARCH\ndef {target}():\n    return 2\n=======\ndef {target}():\n    return 3\n>>>>>>> REPLACE"
                return {"text": text, "stop": "stop", "prefill": prefill, "tokens": 4}

            with (
                patch("sys.argv", argv),
                patch.object(propose, "repository", return_value=("commit", files)),
                patch.object(propose.suite, "session") as engine,
                patch.object(propose.quality, "generate", respond),
                patch("builtins.print"),
            ):
                engine.return_value.__enter__.return_value = (None, None)
                propose.main()
                self.assertEqual(engine.call_count, 1)
                self.assertFalse(requests[0])
                self.assertTrue(requests[-1])
                self.assertIn("+    return 3", (out / "0001.patch").read_text())
                self.assertIn("+    return 3", (out / "0002.patch").read_text())
                records = (out / "report.jsonl").read_text()
                self.assertNotIn("return 2", records)
                self.assertNotIn("Fix echo", records)
                self.assertEqual(
                    [json.loads(line)["route"] for line in records.splitlines()],
                    ["fast", "direct"],
                )
                with self.assertRaises(SystemExit), patch("sys.stderr"):
                    propose.main()
                self.assertEqual(engine.call_count, 1)

    def test_validate_the_whole_batch_before_loading_weights(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            issues = root / "jobs.jsonl"
            for bad in [
                "",
                "[]",
                "{}",
                "hello",
                '{"issue":" "}',
                '{"issue":"Fix x","out":"elsewhere.patch"}',
                json.dumps({"issue": "x" * 8001}),
            ]:
                issues.write_text(bad + "\n")
                with self.assertRaises(ValueError):
                    propose.read_batch(issues)
