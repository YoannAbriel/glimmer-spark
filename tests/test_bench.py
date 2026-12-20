import itertools
import os
import unittest
from unittest.mock import MagicMock, patch

import bench


class BenchmarkIsolation(unittest.TestCase):
    def test_local_http_never_uses_proxy_or_curlrc(self):
        with (
            patch.object(bench, "guard"),
            patch.object(bench.subprocess, "Popen") as launch,
            patch.object(bench.subprocess, "run") as health,
            patch.object(bench, "shell") as props,
        ):
            launch.return_value.poll.return_value = None
            health.return_value.returncode = 0
            props.return_value = (
                '{"total_slots":1,"default_generation_settings":{"n_ctx":65536}}'
            )
            log = MagicMock()
            with bench.server(["server", "-c", "65536"], {}, log) as proc:
                launch.side_effect = FileNotFoundError("stop before transfer")
                with self.assertRaises(FileNotFoundError):
                    bench.measure(proc, log, "warm", 1, 0, 42, False)
            for args in [
                health.call_args.args[0],
                props.call_args.args,
                launch.call_args.args[0],
            ]:
                with self.subTest(url=args[-1]):
                    self.assertEqual(list(args[:4]), ["curl", "-q", "--noproxy", "*"])

    @staticmethod
    def cards(args, **kwargs):
        if "--query-gpu=index,name,compute_cap" in args:
            return "0, NVIDIA GB10, 12.1\n1, NVIDIA GeForce RTX 3090, 8.6"
        readings = (
            ["87", "11"] if "--query-gpu=utilization.gpu" in args else ["67", "42"]
        )
        for index in range(2):
            if f"--id={index}" in args:
                return readings[index]
        return "\n".join(readings)

    @patch.object(bench, "headroom", return_value=80)
    @patch.object(bench, "busy", return_value=False)
    def test_guard_checks_only_selected_gpu(self, _busy, _headroom):
        with patch.object(bench.subprocess, "check_output", self.cards):
            with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="1"):
                bench.guard(start=True)
            with (
                patch.dict(os.environ, CUDA_VISIBLE_DEVICES="0"),
                self.assertRaisesRegex(SystemExit, "GPU in use"),
            ):
                bench.guard(start=True)

    def test_temperature_comes_from_selected_gpu(self):
        with (
            patch.object(bench.subprocess, "check_output", self.cards),
            patch.dict(os.environ, CUDA_VISIBLE_DEVICES="1"),
        ):
            self.assertEqual(bench.gpu_metric("temperature.gpu"), 42)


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
