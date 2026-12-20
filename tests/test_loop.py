import unittest

from evaluation.explore import loop
from evaluation.explore.run import trial


class LoopTests(unittest.TestCase):
    def test_green_first_attempt_stops(self):
        self.assertEqual(
            loop.cycle(lambda mode: {"diff": mode}, lambda diff: diff == "quick"),
            ({"diff": "quick"}, ["pass"]),
        )

    def test_second_attempt_must_pass(self):
        for ok in [True, False]:
            result, trace = loop.cycle(
                lambda mode: {"diff": mode}, lambda diff, ok=ok: ok and diff == "fast"
            )
            self.assertEqual(result, {"diff": "fast"} if ok else None)
            self.assertEqual(trace, ["fail", "pass" if ok else "fail"])

    def test_no_patch_is_a_miss_not_a_test_pass(self):
        result, trace = loop.cycle(
            lambda mode: {"diff": "" if mode == "quick" else "replacement"},
            lambda diff: bool(diff),
        )
        self.assertEqual(trace, ["empty", "pass"])
        self.assertEqual(result["diff"], "replacement")

    def test_infrastructure_error_does_not_trigger_retry(self):
        calls = []

        def generate(mode):
            calls.append(mode)
            return {"diff": mode}

        with self.assertRaises(RuntimeError):
            loop.cycle(generate, lambda diff: None)
        self.assertEqual(calls, ["quick"])

    def test_no_retry_inside_quick_generation(self):
        def ask(body, *, prefill=False):
            self.assertTrue(prefill)
            return {"text": "invalid", "stop": "stop"}

        r = trial(
            {"files": {"a.py": "x=1\n"}, "problem_statement": "Fix x"}, "quick", ask
        )
        self.assertFalse(r["diff"])
        self.assertEqual(len(r["calls"]), 1)

    def test_require_known_broken_baseline(self):
        with self.assertRaises(ValueError):
            loop.require_red(lambda diff: True)
        loop.require_red(lambda diff: False)

    def test_only_explicit_probe_outcomes_count(self):
        self.assertTrue(loop.outcome(40))
        self.assertFalse(loop.outcome(41))
        for rc in [0, 1, 2, 125, 137]:
            with self.assertRaises(RuntimeError):
                loop.outcome(rc)

    def test_worker_accepts_only_pinned_mode_pairs(self):
        from evaluation.explore.loop_bench import request

        self.assertEqual(
            request('["sympy__sympy-15345","quick"]'), ("sympy__sympy-15345", "quick")
        )
        for line in (
            '["../path","fast"]',
            '["sympy__sympy-15345","auto"]',
            '["test","quick","prompt"]',
        ):
            with self.assertRaises(ValueError):
                request(line)

    def test_no_grader_outcome_can_replace_a_failed_probe(self):
        from evaluation.explore.loop_report import validate_path

        valid = {
            "trace": ["fail", "pass"],
            "patch_sha": "b",
            "attempts": [
                {
                    "profile": "quick",
                    "patch_sha": "a",
                    "probe_seconds": 1,
                    "resolved": True,
                },
                {
                    "profile": "fast",
                    "patch_sha": "b",
                    "probe_seconds": 2,
                    "resolved": False,
                },
            ],
        }
        validate_path(valid)
        for invalid in [
            dict(valid, trace=["pass", "pass"]),
            dict(valid, patch_sha="a"),
            dict(valid, trace=["fail"]),
            dict(valid, trace=["fail", "empty"]),
        ]:
            with self.assertRaises(ValueError):
                validate_path(invalid)

    def test_reselection_only_after_missing_edit(self):
        for first, expected in [("", "reselect"), ("bad", "fast")]:

            def generate(mode, initial=first):
                return {"diff": initial if mode == "quick" else mode}

            result, trace = loop.cycle(
                generate, lambda diff: diff != "bad", reselect=True
            )
            self.assertEqual(result["diff"], expected)
            self.assertEqual(trace[-1], "pass")

    def test_reselection_bounds_location_and_edit(self):
        source = "def add(a,b):\n    return a-b\n"
        responses = iter(["a.py:1", "invalid"])

        def ask(body, *, prefill=False):
            self.assertFalse(prefill)
            self.assertEqual(body["max_tokens"], 1024)
            return {"text": next(responses), "stop": "stop"}

        r = trial(
            {"files": {"a.py": source}, "problem_statement": "Fix add()"},
            "reselect",
            ask,
        )
        self.assertEqual(len(r["calls"]), 2)
        self.assertFalse(r["diff"])

    def test_reselect_experiment_must_use_missing_edits(self):
        from evaluation.explore.loop_report import validate_path

        record = {
            "trace": ["empty", "fail"],
            "patch_sha": None,
            "attempts": [
                {"profile": "quick", "patch_sha": None, "probe_seconds": 0},
                {"profile": "reselect", "patch_sha": "b", "probe_seconds": 1},
            ],
        }
        validate_path(record, reselect=True)
        with self.assertRaises(ValueError):
            validate_path(record)
        record["attempts"][0].update(probe_seconds=1, patch_sha="a")
        with self.assertRaises(ValueError):
            validate_path(dict(record, trace=["fail", "fail"]), reselect=True)

    def test_validate_published_decisions(self):
        import json

        from evaluation.explore.loop_report import OUTPUT, validate

        primary = json.loads(OUTPUT.read_text())
        retry = json.loads(OUTPUT.with_name("reselect.json").read_text())
        validate(primary)
        validate(retry, primary=primary)
        with self.assertRaises(ValueError):
            validate(dict(primary, wall=1))
        with self.assertRaises(ValueError):
            validate(dict(retry, records=[]), primary=primary)
        primary["records"][0]["probe_sha"] = "different"
        with self.assertRaises(ValueError):
            validate(primary)

    def test_probe_rejects_unpinned_images_and_unsafe_paths(self):
        for image, files in [
            ("latest", {"app.py": "pass"}),
            ("repo@sha256:" + "0" * 64, {"../app.py": "pass"}),
        ]:
            with self.assertRaises(ValueError):
                loop.probe(image, "assert False", "", files=files)
