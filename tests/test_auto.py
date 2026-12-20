import json
import unittest
from pathlib import Path

import quality
from evaluation.explore import agent
from evaluation.explore.prepare import images


class AutoTests(unittest.TestCase):
    def test_holdout_excludes_calibration_tickets(self):
        pins = images(routing=True)
        self.assertEqual(len(pins), 18)
        self.assertFalse(set(pins) & set(images() | images(True)))
        for pin in pins.values():
            self.assertRegex(pin, r"^swebench/.*@sha256:[0-9a-f]{64}$")
        with self.assertRaises(ValueError):
            images(True, routing=True)

    def test_shared_symbol_routes_only_when_named(self):
        from evaluation.explore.routing import choose

        hits = "one.py:1 class Item:\ntwo.py:2 class Item:\none.py:7 async def load():\ntwo.py:8 def load():"
        self.assertEqual(
            choose(hits, "Update items"), ("fast", {"Item": ["one.py", "two.py"]})
        )
        self.assertEqual(choose(hits, "Fix load()")[0], "fast")
        self.assertEqual(choose(hits, "load the data")[0], "direct")
        self.assertEqual(
            choose(hits.replace("two.py", "one.py"), "Fix Item")[0], "direct"
        )
        self.assertEqual(
            choose(hits.replace("load", "__init__"), "Fix __init__()")[0], "direct"
        )
        self.assertEqual(choose("x.py:1 pass\n" * 9 + hits, "Fix Item")[0], "direct")

    def test_auto_escalates_only_after_invalid_draft(self):
        ticket = {
            "files": {"app.py": "def f():\n    return 1\n"},
            "problem_statement": "Fix f()",
        }
        answers = iter(
            [
                "app.py:1",
                "FILE app.py\n<<<<<<< SEARCH\n    return 1\n=======\n    # TODO\n    return 1\n>>>>>>> REPLACE",
                "FILE app.py\n<<<<<<< SEARCH\n    return 1\n=======\n    return 2\n>>>>>>> REPLACE",
            ]
        )
        routes = []

        def ask(body, *, prefill):
            routes.append(prefill)
            return {"stop": "stop", "text": next(answers)}

        result = agent.solve(ticket, ask, auto=True)
        self.assertEqual(routes, [True, True, False])
        self.assertIn("+    return 2", result["diff"])
        self.assertNotIn("TODO", result["diff"])

    def test_auto_never_returns_a_partial_patch(self):
        def ask(body, *, prefill):
            return {"stop": "length", "text": "app.py:1"}

        result = agent.solve(
            {
                "files": {"app.py": "def f():\n    pass\n"},
                "problem_statement": "Fix f()",
            },
            ask,
            auto=True,
        )
        self.assertFalse(result["diff"])
        self.assertIn("truncated", result["error"])
        self.assertEqual(len(result["calls"]), 2)

    def test_direct_prefix_requires_exact_single_user_template(self):
        body = quality.request("queue")
        prompt = "abc<|eot|><|start|>assistant"
        result = quality.prefill_request(body, prompt)
        self.assertEqual(result["prompt"], prompt + " to=user<|message|>")
        self.assertEqual(result["n_predict"], 2048)
        self.assertEqual(result["temperature"], 0)
        self.assertFalse(result["cache_prompt"])
        for bad in ["", "abc", "<|start|>assistant to=user<|message|>"]:
            with self.assertRaises(ValueError):
                quality.prefill_request(body, bad)
        for bad in [
            dict(body, tools=[{}]),
            dict(body, messages=[{"role": "system", "content": "x"}]),
            dict(body, stream=True),
        ]:
            with self.assertRaises(ValueError):
                quality.prefill_request(bad, prompt)

    def test_native_response_handles_limit_and_rejects_truncated_input(self):
        result = {
            "content": "partial",
            "tokens_predicted": 2,
            "tokens_evaluated": 123,
            "stop_type": "limit",
            "truncated": False,
            "timings": {},
        }
        mapped = quality.prefill_response(result)
        self.assertEqual(mapped["choices"][0]["finish_reason"], "length")
        self.assertEqual(
            mapped["usage"], {"completion_tokens": 2, "prompt_tokens": 123}
        )
        self.assertEqual(
            quality.prefill_response(dict(result, stop_type="eos"))["choices"][0][
                "finish_reason"
            ],
            "stop",
        )
        with self.assertRaises(ValueError):
            quality.prefill_response(dict(result, truncated=True))
        with self.assertRaises(ValueError):
            quality.prefill_response(dict(result, stop_type="other"))

    def test_prefill_calls_the_same_local_server_with_original_request_digest(self):
        import tempfile
        from unittest.mock import patch

        from evaluation import suite

        body = quality.request("queue")
        seen = []

        def post(proc, endpoint, payload):
            seen.append((endpoint, json.loads(payload)))
            if endpoint == "/apply-template":
                return {"prompt": "hello<|eot|><|start|>assistant"}
            return {
                "content": "example",
                "stop_type": "eos",
                "tokens_predicted": 1,
                "tokens_evaluated": 12,
                "truncated": False,
                "timings": {
                    "prompt_ms": 6,
                    "predicted_per_second": 7,
                    "prompt_n": 12,
                    "cache_n": 0,
                },
            }

        with (
            tempfile.TemporaryDirectory() as d,
            patch("quality.bench.guard"),
            patch("quality._post", post),
        ):
            log = Path(d) / "server"
            log.touch()
            row = quality.generate(None, log, "test", body, prefill=True)
        self.assertEqual([k for k, _ in seen], ["/apply-template", "/completion"])
        self.assertEqual(seen[0][1], body)
        self.assertEqual(row["request_sha"], suite.digest(body))
        self.assertEqual(row["text"], "example")
        self.assertTrue(row["prefill"])

    def test_auto_uses_same_search_for_routing_and_opening(self):
        ticket = {
            "problem_statement": "Fix fee_total()",
            "files": {
                "a.py": "def fee_total():\n    return 0\n",
                "b.py": "def fee_total():\n    return 0\n",
            },
        }

        def ask(body, *, prefill):
            self.assertFalse(prefill)
            return {
                "stop": "stop",
                "text": "FILE a.py\n<<<<<<< SEARCH\n    return 0\n=======\n    return 1\n>>>>>>> REPLACE",
            }

        result = agent.solve(ticket, ask, auto=True)
        self.assertEqual(result["route"], "fast")
        self.assertEqual(result["shared"], {"fee_total": ["a.py", "b.py"]})
        self.assertTrue(result["direct"])
        self.assertEqual(result["paths"], ["a.py"])
        self.assertEqual(len(result["calls"]), 1)

    def test_replay_rejects_falsified_route(self):
        from evaluation import suite
        from evaluation.explore.run import MODES, trial
        from evaluation.explore.score import replay
        from evaluation.verified.pilot import sha

        self.assertIn("auto", MODES)
        ticket = {
            "files": {"app.py": "def f():\n    return 1\n"},
            "problem_statement": "Fix f()",
            "instance_id": "sample",
        }
        answers = iter(
            [
                "app.py:1",
                "FILE app.py\n<<<<<<< SEARCH\n    return 1\n=======\n    return 2\n>>>>>>> REPLACE",
            ]
        )

        def ask(body, *, prefill):
            return {
                "text": next(answers),
                "task": "sample",
                "request_sha": suite.digest(body),
                "cache_n": 0,
                "evaluated": 10,
                "prompt_tokens": 10,
                "prefill": prefill,
                "stop": "stop",
            }

        row = trial(ticket, "auto", ask)
        row.update(
            profile="auto",
            task="sample",
            snapshot_sha=sha(json.dumps(ticket, sort_keys=True)),
        )
        self.assertEqual(replay(ticket, "auto", row)["route"], "direct")
        with self.assertRaises(ValueError):
            replay(ticket, "auto", dict(row, route="fast"))
        row["calls"][1]["prefill"] = False
        with self.assertRaises(ValueError):
            replay(ticket, "auto", row)

    def test_preview_works_without_model(self):
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            for arg in ("init", "add", "commit"):
                if arg == "add":
                    for f in ("a.py", "b.py"):
                        Path(root, f).write_text("class Payment:\n    pass\n")
                extra = {
                    "init": ["-q"],
                    "add": ["a.py", "b.py"],
                    "commit": ["-qm", "test"],
                }[arg]
                subprocess.run(
                    [
                        "git",
                        "-C",
                        root,
                        "-c",
                        "user.name=Example",
                        "-c",
                        "user.email=test@example.invalid",
                        arg,
                        *extra,
                    ],
                    check=True,
                )
            command = [
                sys.executable,
                "-m",
                "evaluation.explore.propose",
                root,
                "--auto",
                "--preview",
                "--issue",
                "Fix Payment",
            ]
            result = subprocess.run(
                command, check=False, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("fast", result.stdout)
            self.assertIn("a.py", result.stdout)
            self.assertIn("b.py", result.stdout)
            self.assertNotEqual(
                subprocess.run(
                    [*command, "--direct"], check=False, capture_output=True
                ).returncode,
                0,
            )

    def test_full_checkout_runs_before_applying_a_candidate(self):
        from evaluation.verified.grade import setup_script

        rev = "abcde12345" * 4
        script = setup_script(f"git checkout {rev} \ngit apply -\n", "candidate")
        self.assertIn("PYTEST_ADDOPTS=-rA", script)
        self.assertLess(
            script.index(f"git checkout --detach {rev}"), script.index("git apply")
        )
        self.assertNotIn(
            "checkout",
            setup_script(f"git checkout {rev} tests/test_a.py\n", "candidate"),
        )
        self.assertNotIn(
            "checkout", setup_script(f"git checkout {rev}; echo data\n", "candidate")
        )

    def test_large_test_manifest_has_bounded_extra_time(self):
        from evaluation.verified.grade import test_timeout

        self.assertEqual(test_timeout(6), 240)
        self.assertEqual(test_timeout(1870), 900)

    def test_crashing_import_is_a_failed_patch_only_with_exact_trace(self):
        from evaluation.verified.grade import added_import_crash

        patch = (
            "--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1,2 @@\n+from b import bad\n pass\n"
        )
        log = '>>>>> Start Test Output\n  File "/testbed/src/a.py", line 1, in <module>\n    from b import bad\nImportError: cannot import name bad\n>>>>> End Test Output'
        self.assertTrue(added_import_crash(patch, log))
        self.assertFalse(added_import_crash(patch, log.replace("bad", "other")))
        self.assertFalse(
            added_import_crash(patch, log.replace("src/a.py", "src/other.py"))
        )
        self.assertFalse(added_import_crash(patch, log.split(">>>>> End")[0]))
        self.assertFalse(added_import_crash(patch.replace("+from", "-from"), log))

    def test_calibrated_trial_requires_four_shared_files(self):
        from evaluation.explore.run import MODES, trial

        self.assertIn("auto4", MODES)
        ticket = {
            "problem_statement": "Fix fee_total()",
            "files": {
                "a.py": "def fee_total():\n    return 0\n",
                "b.py": "def fee_total():\n    return 0\n",
            },
        }

        def ask(body, *, prefill):
            self.assertTrue(prefill)
            return {
                "stop": "stop",
                "text": "FILE a.py\n<<<<<<< SEARCH\n    return 0\n=======\n    return 1\n>>>>>>> REPLACE",
            }

        self.assertEqual(trial(ticket, "auto4", ask)["route"], "direct")

    def test_excluded_control_is_not_a_successful_prediction(self):
        from evaluation.explore.prepare import EXCLUDED

        self.assertEqual(len(EXCLUDED), 3)
        self.assertEqual(len(set(images(routing=True)) - set(EXCLUDED)), 15)

    def test_reopen_replaces_context_before_reconsidering_an_edit(self):
        ticket = {
            "files": {
                "a.py": "def fee():\n    return 0\n",
                "b.py": "def fee():\n    return 2\n",
            },
            "problem_statement": "Fix fee()",
            "locations": ["a.py:1"],
        }
        calls = []

        def ask(body, *, prefill):
            prompt = body["messages"][0]["content"]
            calls.append(prompt)
            return {
                "stop": "stop",
                "text": "FILE b.py\n<<<<<<< SEARCH\n    return 2\n=======\n    return "
                + str(3 + len(calls))
                + "\n>>>>>>> REPLACE",
            }

        result = agent.solve(ticket, ask, auto=True, reopen=True)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("FILE b.py", calls[0])
        self.assertIn("FILE b.py", calls[1])
        self.assertEqual(result["opened"], ["a.py", "b.py"])
        self.assertIn("+    return 5", result["diff"])
        self.assertNotIn("+    return 4", result["diff"])

    def test_no_reopen_for_unknown_or_malformed_requests(self):
        from evaluation.explore.agent import reconsider

        files = {"a.py": "x\n", "b.py": "y\n"}
        block = "FILE b.py\n<<<<<<< SEARCH\ny\n=======\nz\n>>>>>>> REPLACE"
        for text in [
            block.replace("b.py", "../b.py"),
            block.replace("b.py", "x.py"),
            block.replace("b.py", "a.py"),
            block + "\n" + block,
            block[:-5],
        ]:
            self.assertIsNone(reconsider(files, {"a.py": "x\n"}, text))

    def test_reopen_uses_a_unique_anchor_in_large_files(self):
        from evaluation.explore.agent import reconsider

        files = {"a.py": "x\n", "b.py": "y\n" * 1400 + "def end():\n    pass\n"}
        block = "FILE b.py\n<<<<<<< SEARCH\ndef end():\n    pass\n=======\nz\n>>>>>>> REPLACE"
        self.assertIn("def end():", reconsider(files, {"a.py": "x\n"}, block)["b.py"])
        self.assertIsNone(
            reconsider(
                files, {"a.py": "x\n"}, block.replace("def end():\n    pass", "y")
            )
        )

    def test_edit_parser_stays_strict_about_unsolicited_prefixes(self):
        files = {"app.py": "value = 1\n"}
        block = "FILE app.py\n<<<<<<< SEARCH\nvalue = 1\n=======\nvalue = 2\n>>>>>>> REPLACE"
        reply = "Updating the value." + block
        with self.assertRaises(ValueError):
            agent.edit(files, files, reply)
