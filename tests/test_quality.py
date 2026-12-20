import hashlib
import json
import unittest

import compare_quality as report
import quality


class Quality(unittest.TestCase):
    def test_sweep_preserves_controls(self):
        for name in ("classic", "reference"):
            self.assertEqual(
                quality.profile_command(name),
                quality.profile_command(name, 143, "0.02,0.20,0.6"),
            )
        self.assertNotIn("-md", quality.profile_command("classic")[0])
        self.assertIn("-md", quality.profile_command("reference")[0])
        _, env = quality.profile_command("code", 143, "0.02,0.20,0.6")
        self.assertEqual(env["DRAFTOPT"], "143")
        self.assertEqual(env["SPARK_TREE_COST"], "0.02,0.20,0.6")
        self.assertEqual(quality.profile_command("code")[1]["DRAFTOPT"], "0")

    def test_requests(self):
        for name, prompt in quality.PROMPTS.items():
            data = quality.request(name)
            self.assertEqual(data["temperature"], 0)
            self.assertFalse(data["cache_prompt"])
            self.assertFalse(data["ignore_eos"])
            self.assertEqual(data["max_tokens"], 2048)
            self.assertEqual(data["messages"], [{"role": "user", "content": prompt}])

    def test_comparison(self):
        self.assertEqual(report.diff("one\ntwo", "one\nthree"), [[1], [1]])
        self.assertEqual(report.diff("one", "one"), [[], []])
        self.assertEqual(report.diff("one", "one\ntwo"), [[], [1]])

    def test_reject_incomplete_or_incompatible_data(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            report.collect([], [])
        sample = {"profile": "code", "task": "queue", "request_sha": "invalid"}
        with self.assertRaisesRegex(ValueError, "prompt mismatch"):
            report.collect([sample], [{}])
        sample["request_sha"] = hashlib.sha256(
            json.dumps(quality.request("queue"), sort_keys=True).encode()
        ).hexdigest()
        with self.assertRaisesRegex(ValueError, "score mismatch"):
            report.collect([sample], [{"task": "slots", "profile": "code", "run": 1}])

    def test_results_if_present(self):
        path = report.RESULTS / "quality.jsonl"
        if not path.exists():
            self.skipTest("no archive")
        raw = [json.loads(l) for l in path.read_text().splitlines()]
        grades = [
            json.loads(l)
            for l in (report.RESULTS / "scores.jsonl").read_text().splitlines()
        ]
        tasks = report.collect(raw, grades)
        self.assertEqual(len(tasks), 6)
        for row in raw:
            self.assertNotIn("reasoning_content", row)
            if row["profile"] == "classic":
                self.assertEqual(row["draft"], 0)
            if row["profile"] == "code":
                self.assertGreater(row["steps"], 0)

    def test_source_stays_out_of_argv_and_is_sent_only_once(self):
        import subprocess
        from unittest.mock import Mock, patch

        response = {
            "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
            "timings": {"prompt_ms": 1, "predicted_per_second": 10},
            "usage": {"completion_tokens": 1, "prompt_tokens": 3},
        }
        body = {"source": "private-source-" * 11000}
        payload = json.dumps(body, sort_keys=True).encode()
        server = Mock()
        server.poll.return_value = None
        log = Mock()
        log.stat.return_value.st_size = 0
        log.read_bytes.return_value = b""
        with patch("quality.subprocess.Popen") as popen, patch("quality.bench.guard"):
            client = popen.return_value.__enter__.return_value
            client.communicate.side_effect = [
                subprocess.TimeoutExpired("curl", 1),
                (json.dumps(response).encode(), None),
            ]
            client.returncode = 0
            result = quality.generate(server, log, "demo", body)
            self.assertTrue(
                all("private-source" not in arg for arg in popen.call_args.args[0])
            )
            self.assertIn("@-", popen.call_args.args[0])
            self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.PIPE)
            first, second = client.communicate.call_args_list
            self.assertEqual(first.kwargs["input"], payload)
            self.assertIsNone(second.kwargs.get("input"))
            self.assertEqual(result["request_sha"], hashlib.sha256(payload).hexdigest())
