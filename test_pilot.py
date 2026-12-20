import json
import unittest
from unittest.mock import patch

import bench
import compat
import edit
import prefix


class Experiments(unittest.TestCase):
    def test_no_cross_family_drafter(self):
        target = bench.WEIGHTS.parent / "another" / "current.gguf"
        for mode in ("code", "code6", "direct"):
            with self.assertRaises(ValueError):
                compat.configure(target, mode)
        for mode in ["plain", "simple", "linear"]:
            cmd, env = compat.configure(target, mode)
            self.assertNotIn("-md", cmd)
            self.assertNotIn("SPARK_TREE_COST", env)
            self.assertNotIn("SPEC_TREE_N", env)
            self.assertIn("--offline", cmd)
            self.assertEqual(mode == "linear", "SPARK_LINEAR" in env)
            self.assertEqual(mode != "plain", "--spec-type" in cmd)
            self.assertEqual(str(target), cmd[cmd.index("-m") + 1])
        cmd, _ = compat.configure((bench.WEIGHTS / "current.gguf").resolve(), "code")
        self.assertIn("draft-dflash2", cmd)
        self.assertNotIn("reasoning_effort", compat.request("leap", False))

    @patch("pathlib.Path.is_file", return_value=True)
    def test_tuned_server(self, _):
        import serve

        args, env = serve.tuned_command("code6")
        self.assertIn("warp6", env["LD_LIBRARY_PATH"])
        self.assertNotIn("SPARK_TRACE", env)
        self.assertEqual(env["LOOPOPT"], "-1")
        self.assertEqual(env["SPARK_TILE"], "1")
        self.assertEqual(args[args.index("-np") + 1], "1")
        self.assertNotIn("--skip-chat-parsing", args)
        self.assertNotIn("--chat-template", args)

    @patch("pathlib.Path.is_file", return_value=True)
    @patch("pilot.direct_template", return_value="test template")
    def test_direct_opt_in(self, template, _):
        import serve

        args, env = serve.tuned_command("direct")
        template.assert_called_once()
        self.assertIn("--skip-chat-parsing", args)
        self.assertIn("test template", args)
        self.assertNotIn("SPARK_TRACE", env)

    def test_schema(self):
        for glimmer in (True, False):
            self.assertNotIn("response_format", compat.request("leap", glimmer, True))
            self.assertNotIn("response_format", compat.request("check", glimmer))
            req = compat.request("check", glimmer, True)
            self.assertEqual(req["response_format"]["schema"]["minItems"], 10)
            self.assertEqual(
                req["messages"], compat.request("check", glimmer)["messages"]
            )

    def test_exact(self):
        row = {"text": bench.EXPECTED["edit"], "stop": "stop"}
        self.assertTrue(compat.verify("edit", row))
        self.assertFalse(compat.verify("edit", dict(row, stop="length")))
        self.assertFalse(compat.verify("edit", dict(row, text=row["text"] + " extra")))
        self.assertFalse(
            compat.verify("leap", dict(row, text="def leap(year): return missing"))
        )
        for invalid in ["[1,4]", "", "foo", "[true,4,9,16,25,36,49,64,81,100]"]:
            self.assertFalse(compat.verify("check", dict(row, text=invalid)))

    def test_ask(self):
        src = "x = 42\n"
        self.assertTrue(prefix.content(src, "one").endswith("one"))
        self.assertEqual(
            prefix.content(src, "one")[:-3], prefix.content(src, "two")[:-3]
        )
        self.assertIn(src, prefix.edit_content(src, "one"))

        def result(text, stop="stop"):
            return edit.query_result(
                {"finish_reason": stop, "message": {"content": text}}
            )

        self.assertEqual(json.loads(result("[1,2]")), [1, 2])
        for bad in ["{}", "[NaN]", "[] plus"]:
            with self.assertRaises((ValueError, TypeError)):
                result(bad)
        with self.assertRaises(ValueError):
            result("[]", "length")

    def test_cached_client(self):
        fake = json.dumps(
            {
                "choices": [{"finish_reason": "stop", "message": {"content": "[42]"}}],
                "timings": {"predicted_per_second": 13, "cache_n": 1080},
            }
        )
        with (
            patch(
                "sys.argv",
                [
                    "edit.py",
                    "--model",
                    "auto",
                    "--reuse",
                    "--ask-json",
                    "bench.py",
                    "Q",
                ],
            ),
            patch("subprocess.check_output", return_value=fake) as call,
            patch("sys.stdout"),
            patch("sys.stderr"),
        ):
            edit.main()
        body = json.loads(call.call_args.kwargs["input"])
        self.assertEqual(
            body["messages"][0]["content"],
            prefix.content((bench.ROOT / "bench.py").read_text(), "Q"),
        )
        self.assertEqual(body["model"], "auto")
        self.assertTrue(body["cache_prompt"])
        self.assertEqual(body["temperature"], 0)
