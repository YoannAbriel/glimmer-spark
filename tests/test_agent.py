import unittest

from evaluation import agent


class Maintenance(unittest.TestCase):
    def test_exact_patch_preserves_scope(self):
        src = "import sys\nif ready:\n    run()\n"
        change = "<<<<<<< SEARCH\n    run()\n=======\n    run(3)\n>>>>>>> REPLACE"
        self.assertEqual(
            agent.apply(src, change), "import sys\nif ready:\n    run(3)\n"
        )
        for bad in ("", change + "\nexplanation", change.replace("run()", "nope()")):
            with self.assertRaises(ValueError):
                agent.apply(src, bad)
        with self.assertRaises(ValueError):
            agent.apply(src * 2, change)

    def test_reader_never_leaves_snapshot(self):
        self.assertEqual(agent.select("hardware.py\n"), "hardware.py")
        for invalid in ("../hardware.py", "test_bench.py", "unknown.py", "./edit.py"):
            with self.assertRaises(ValueError):
                agent.select(invalid)

    def test_repair_uses_original_and_counts_invalid_patch(self):
        files = {"edit.py": "old\n"}
        prompts = []

        def generate(task, prompt):
            prompts.append(prompt)
            return {
                "text": "edit.py" if len(prompts) == 1 else "no patch",
                "stop": "stop",
                "tokens": 2,
                "wall": 1,
                "request_sha": "test",
            }

        run = agent.solve("code6", "duplicate_keys", files, None, generate)
        self.assertEqual(len(run["attempts"]), 2)
        self.assertEqual(3, len(prompts))
        self.assertIn("Feedback:", prompts[-1])
        self.assertFalse(run["ok"])
        self.assertEqual(files["edit.py"], "old\n")
