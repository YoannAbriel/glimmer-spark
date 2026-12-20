import itertools
import unittest

import bench


class Plan(unittest.TestCase):
    def test_ports_and_limits(self):
        for name in bench.PRESETS:
            cmd, env = bench.command(name)
            args = dict(itertools.pairwise(cmd))
            self.assertEqual(args["--host"], "127.0.0.1")
            self.assertEqual(args["--port"], "18042")
            self.assertEqual(args["-np"], "1")
            self.assertEqual(args["-c"], "65536")
            self.assertTrue(args["-m"].endswith("/fast.gguf"))
            self.assertIn("--offline", cmd)
            self.assertEqual("SPARK_TREE_COST" in env, name in ("spark", "code"))
            self.assertEqual(int(env.get("SPEC_TREE_N", "0")), bench.PRESETS[name][1])

    def test_control_requires_opt_in(self):
        cmd, _ = bench.command("turbo", True, "q8_0")
        self.assertTrue(
            cmd[cmd.index("-m") + 1].endswith("/trials/spark-lab-control.gguf")
        )
        for flag in ("-ctk", "-ctv"):
            self.assertEqual(cmd[cmd.index(flag) + 1], "q8_0")

    def test_journal(self):
        from unittest.mock import patch

        with patch.object(
            bench, "shell", return_value="slot launch_slot_: id  2 | task 0"
        ):
            self.assertTrue(bench.busy())
        with patch.object(
            bench,
            "shell",
            return_value="slot launch_slot_: id 2 | task 0\nslot release: id 2 | task 0",
        ):
            self.assertFalse(bench.busy())

    def test_packing_is_opt_in(self):
        args, env = bench.command("t8", pack=True)
        self.assertEqual(env["SPARK_IGPU_PACK"], "1")
        self.assertEqual(args[args.index("--load-mode") + 1], "mmap")
        default, env = bench.command("spark")
        self.assertNotIn("SPARK_IGPU_PACK", env)
        self.assertNotIn("--load-mode", default)
        self.assertEqual(env["SMALLOPS"], "0")

    def test_proposal(self):
        from edit import patch

        data = {
            "finish_reason": "stop",
            "message": {"content": "```python\nx = 2\n```"},
        }
        self.assertIn("-x = 1\n+x = 2\n", patch("test.py", "x = 1\n", data))
        with self.assertRaises(ValueError):
            patch("test.py", "x = 1\n", dict(data, finish_reason="length"))
        data["message"]["content"] = "```python\nx = \n```"
        with self.assertRaises(SyntaxError):
            patch("test.py", "x = 1\n", data)

    def test_code(self):
        import os
        from unittest.mock import patch

        with patch.dict(os.environ, SPARK_COPY="4", SPARK_WIDTH="256", SPARK_TILE="7"):
            _, env = bench.command("spark")
            self.assertNotIn("SPARK_COPY", env)
            self.assertNotIn("SPARK_TILE", env)
            _, env = bench.command("code")
            self.assertEqual(env["SPARK_TILE"], "1")
            self.assertIn("SPARK_WIDTH", env)
            self.assertTrue(
                env["LD_LIBRARY_PATH"].startswith(str(bench.LAB / "tiles") + ":")
            )

    def test_checker(self):
        self.assertEqual(
            bench.validate("clamp", "def clamp(x, lo, hi): return max(lo,min(hi,x))"),
            84,
        )
        self.assertEqual(
            bench.validate(
                "leap",
                "def leap(year): return year%400==0 or year%4==0 and year%100!=0",
            ),
            801,
        )
        for body in ("0", "open('x')", "x+1"):
            with self.assertRaises((KeyError, ValueError)):
                bench.validate("clamp", "def clamp(x, lo, hi): return " + body)


if __name__ == "__main__":
    unittest.main()
