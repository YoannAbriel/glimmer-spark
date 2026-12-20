import unittest

from evaluation.explore.repair import context, repair, summarize


class RepairTests(unittest.TestCase):
    def test_only_edited_files(self):
        files = {"a.py": "old\n", "b.py": "private\n"}
        patch = "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+no\n"
        self.assertEqual(context(files, patch), {"a.py": "old\n"})
        with self.assertRaises(ValueError):
            context(files, patch.replace("a/a.py", "a/../bad.py"))

        def ask(body):
            self.assertNotIn("private", str(body))
            self.assertEqual(body["max_tokens"], 1536)
            return {
                "text": "FILE a.py\n<<<<<<< SEARCH\nold\n=======\nnew\n>>>>>>> REPLACE",
                "stop": "stop",
            }

        result = repair(
            {
                "files": files,
                "problem_statement": "Fix",
                "previous": patch,
                "feedback": "wrong",
            },
            ask,
        )
        self.assertIn("+new", result["diff"])

    def test_normalize_duration(self):
        self.assertIn(
            "-870s",
            summarize(
                "AssertionError: datetime.timedelta(-1, 85530) != datetime.timedelta(-1, 85470)"
            ),
        )

    def test_reduction(self):
        from evaluation.explore.reduce import variants

        hdr = "--- a/src.py\n+++ b/src.py\n"
        first = "@@ -1 +1,2 @@\n-x\n+y\n+z\n"
        last = "@@ -11 +12 @@\n-q\n+r\n"
        diff = hdr + first + last
        self.assertEqual(
            variants(diff), [hdr + last.replace("+12", "+11"), hdr + first]
        )
        self.assertFalse(variants(hdr + first))
        other = hdr.replace("src", "main") + first
        self.assertEqual(variants(hdr + first + other), [other, hdr + first])
        with self.assertRaises(ValueError):
            variants(diff.replace("a/src.py", "a/../src.py"))
        with self.assertRaises(ValueError):
            variants(diff.replace("+z\n", ""))

    def test_traceback(self):
        from evaluation.explore.propose import prioritize

        files = {"pkg/main.py": "a\nb\n", "other/main.py": "x\n"}
        self.assertEqual(
            prioritize(files, 'File "/build/pkg/main.py", line 2, in f'),
            ["pkg/main.py:2"],
        )
        self.assertEqual(
            prioritize(files, r'File "C:\app\pkg\main.py", line 2, in f'),
            ["pkg/main.py:2"],
        )
        for line in (
            'File "main.py", line 1',
            'File "/build/pkg/main.py", line 99',
            'File "/build/pkg/main.py", line 0',
        ):
            self.assertFalse(prioritize(files, line))

    def test_location_with_commentary(self):
        from evaluation.explore.agent import normalize_selection

        hits = "pkg/module.py:6 def foo():\nother.py:10 class Test:"
        problem = "Checking foo.\npkg/module.py:6"
        self.assertEqual(normalize_selection(hits, problem), "pkg/module.py:6")
        self.assertEqual(
            normalize_selection(hits, "Checking foo.pkg/module.py:6"), "pkg/module.py:6"
        )
        for raw in [
            "../pkg/module.py:6",
            "unlisted.py:2",
            "other.py:10 or pkg/module.py:6",
            "foo.pkg/module.py:60",
            "pkg/module.py:6; execute",
            "pkg/module.py:6\nother.py:10",
        ]:
            self.assertEqual(normalize_selection(hits, raw), raw)

    def test_reduction_across_files(self):
        from evaluation.explore.reduce import variants

        a = "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a\n+b\n"
        b = "--- a/x/b.py\n+++ b/x/b.py\n@@ -1 +1 @@\n-x\n+y\n"
        self.assertEqual(variants(a + b), [b, a])
        for wrong in [
            a.replace("a.py", "/a.py"),
            a.replace("a.py", "../a.py"),
            a.replace("a.py", "d//a.py"),
            a.replace("b/a.py", "b/other.py"),
        ]:
            with self.assertRaises(ValueError):
                variants(wrong + b)

    def test_reduced_patches_apply_after_deletion(self):
        import difflib
        import subprocess
        import tempfile
        from pathlib import Path

        from evaluation.explore.reduce import variants

        before = [f"line {i}\r\n" for i in range(24)] + ["end"]
        after = before[:4] + before[6:-1] + ["new"]
        diff = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in difflib.unified_diff(before, after, "a/src.py", "b/src.py")
        )
        candidates = variants(diff)
        self.assertEqual(len(candidates), 2)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "src.py"
            for patch, expected in zip(
                candidates,
                [before[:-1] + ["new"], before[:4] + before[6:]],
                strict=True,
            ):
                source.write_bytes("".join(before).encode())
                subprocess.run(
                    ["git", "apply", "-"],
                    cwd=directory,
                    input=patch.encode(),
                    check=True,
                )
                self.assertEqual(source.read_bytes(), "".join(expected).encode())

    def test_transfer_records(self):
        import json

        from evaluation.explore.study import OUTPUT, validate

        records = json.loads(OUTPUT.read_text())
        validate(records)
        for record in records:
            runs = record["runs"]
            self.assertTrue(runs["direct"]["patch_sha"])
            self.assertEqual(
                runs["direct"]["patch_sha"], runs["direct-repeat"]["patch_sha"]
            )
            self.assertEqual(
                runs["direct"]["resolved"], runs["direct-repeat"]["resolved"]
            )
        for task, key in [
            ("sphinx-doc__sphinx-7889", "guided"),
            ("django__django-10999", "compact"),
        ]:
            runs = next(r["runs"] for r in records if r["task"] == task)
            previous = runs.pop(key)
            with self.assertRaises(ValueError):
                validate(records)
            runs[key] = previous
        next(r for r in records if r.get("omissions"))["omissions"].pop()
        with self.assertRaises(ValueError):
            validate(records)

    def test_direct_proposal_opt_in(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from evaluation.explore import propose

        with tempfile.TemporaryDirectory() as directory:
            for profile, args in [("code6", []), ("direct", ["--direct"])]:
                output = Path(directory) / (profile + ".patch")
                with (
                    patch(
                        "sys.argv",
                        [
                            "propose",
                            directory,
                            "--issue",
                            "Fix error",
                            "--out",
                            str(output),
                            *args,
                        ],
                    ),
                    patch.object(
                        propose,
                        "repository",
                        return_value=("HEAD", {"example.py": "old\n"}),
                    ),
                    patch.object(propose.suite, "session") as session,
                    patch.object(
                        propose,
                        "solve",
                        return_value={"diff": "example", "calls": [], "elapsed": 1},
                    ),
                    patch("builtins.print"),
                ):
                    session.return_value.__enter__.return_value = (None, None)
                    propose.main()
                    session.assert_called_once_with(profile, "propose")
                    self.assertEqual(output.read_text(), "example")

    def test_comment_only_warning(self):
        from evaluation.explore.propose import looks_comment_only

        patch = "--- a/lib.py\n+++ b/lib.py\n@@ -1 +1,2 @@\n x = 1\n+    # this is a comment\n"
        self.assertTrue(looks_comment_only(patch))
        self.assertFalse(
            looks_comment_only(patch.replace("# this is a comment", "x += 1"))
        )
