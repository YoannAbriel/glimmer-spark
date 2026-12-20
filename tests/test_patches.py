"""Exercise patch application with real git and disposable, offline source trees."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGE = """--- a/common/spec-tree.cpp
+++ b/common/spec-tree.cpp
@@ -1,3 +1,3 @@
 start
-old
+new
 end
"""
BEFORE = b"start\nold\nend\nother line\n"
AFTER = b"start\nnew\nend\nother line\n"


def digest(data):
    return hashlib.sha256(data).hexdigest()


class PatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine = self.root / ".lab/engine"
        self.file = self.engine / "common/spec-tree.cpp"
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(BEFORE)
        self.patches = self.root / "patches/v1"
        self.patches.mkdir(parents=True)
        self.patch = self.patches / "engine.patch"
        self.patch.write_text(CHANGE)
        for filename in ["adapt.py", "budget.hpp", "copy.hpp"]:
            shutil.copyfile(ROOT / filename, self.root / filename)
        self.lock = {
            "engine": {
                "sha256": digest(self.patch.read_bytes()),
                "before": {"common/spec-tree.cpp": digest(BEFORE)},
                "after": {"common/spec-tree.cpp": digest(AFTER)},
            }
        }

    def apply(self, *args):
        (self.patches / "manifest.json").write_text(json.dumps(self.lock))
        return subprocess.run(
            [sys.executable, "-B", "adapt.py", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_reinstall_preserves_source_and_header_mtimes(self):
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.file.read_bytes(), AFTER)
        header = self.engine / "common/spark-copy.hpp"
        self.assertEqual(header.read_bytes(), (ROOT / "copy.hpp").read_bytes())
        for file in [self.file, header]:
            os.utime(file, (946684800, 946684800))
        result = self.apply()
        self.assertEqual(result.returncode, 0, result.stderr)
        for file in [self.file, header]:
            self.assertEqual(file.stat().st_mtime, 946684800)

    def test_drift_outside_hunk_stops_before_any_writes(self):
        self.file.write_bytes(BEFORE + b"unexpected\n")
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("common/spec-tree.cpp", result.stderr)
        self.assertEqual(self.file.read_bytes(), BEFORE + b"unexpected\n")
        self.assertFalse((self.engine / "common/spark-copy.hpp").exists())

    def test_partial_install_is_rejected(self):
        other = self.file.with_name("other.cpp")
        other.write_bytes(AFTER)
        self.patch.write_text(CHANGE + CHANGE.replace("spec-tree", "other"))
        spec = self.lock["engine"]
        spec["sha256"] = digest(self.patch.read_bytes())
        spec["before"]["common/other.cpp"] = digest(BEFORE)
        spec["after"]["common/other.cpp"] = digest(AFTER)
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("common/other.cpp", result.stderr)
        self.assertEqual(self.file.read_bytes(), BEFORE)
        self.assertEqual(other.read_bytes(), AFTER)

    def test_patch_corruption_is_rejected_even_if_applicable(self):
        self.patch.write_text(CHANGE.replace("+new", "+different"))
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("engine.patch", result.stderr)
        self.assertEqual(self.file.read_bytes(), BEFORE)

    def test_unexpected_result_is_never_installed(self):
        self.lock["engine"]["after"]["common/spec-tree.cpp"] = digest(b"wrong")
        result = self.apply()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("result", result.stderr)
        self.assertEqual(self.file.read_bytes(), BEFORE)

    def test_overlay_input_checked_before_engine_publication(self):
        self.lock["pilot"] = self.lock["engine"]
        (self.patches / "pilot.patch").write_text(CHANGE)
        result = self.apply("--check-overlays")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pilot.patch", result.stderr)
        self.assertEqual(self.file.read_bytes(), BEFORE)

    def test_overlay_uses_isolated_copy(self):
        self.lock["pilot"] = self.lock["engine"]
        (self.patches / "pilot.patch").write_text(CHANGE)
        (self.patches / "manifest.json").write_text(json.dumps(self.lock))
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                'import adapt; adapt.overlay("pilot", adapt.ROOT / ".lab/pilot")',
            ],
            cwd=self.root,
            check=True,
        )
        self.assertEqual((self.root / ".lab/pilot/spec-tree.cpp").read_bytes(), AFTER)
        self.assertEqual(self.file.read_bytes(), BEFORE)

    def test_checked_in_patches_match_their_manifests(self):
        patches = ROOT / "patches/v1"
        metadata = json.loads((patches / "manifest.json").read_text())
        self.assertEqual(set(metadata), {"engine", "pilot", "tiles"})
        for name, spec in metadata.items():
            patch = patches / f"{name}.patch"
            self.assertEqual(digest(patch.read_bytes()), spec["sha256"])
            summary = subprocess.check_output(
                ["git", "apply", "--numstat", str(patch)], cwd=self.root, text=True
            )
            self.assertEqual(
                {line.split("\t")[-1] for line in summary.splitlines()},
                set(spec["before"]),
            )
            self.assertEqual(set(spec["before"]), set(spec["after"]))
            for key, prefix in [("before", "--- a/"), ("after", "+++ b/")]:
                files = {
                    line[len(prefix) :]
                    for line in patch.read_text().splitlines()
                    if line.startswith(prefix)
                }
                self.assertEqual(files, set(spec[key]))
        for filename, sha in metadata["engine"]["after"].items():
            if filename in metadata["pilot"]["before"]:
                self.assertEqual(sha, metadata["pilot"]["before"][filename])


class OverlayBuildTests(unittest.TestCase):
    def test_compiler_redirects_only_exact_arguments(self):
        from build_pilot import compile_command

        command = [
            "nvcc",
            "-DNAME=src.cu.o",
            "-MT",
            "src.cu.o",
            "-MF",
            "src.cu.o.d",
            "-x",
            "cu",
            "-c",
            "src.cu",
            "-o",
            "src.cu.o",
        ]
        args, original, dest = compile_command(
            [command], Path("src.cu"), Path("overlay")
        )
        self.assertEqual(original, "src.cu.o")
        self.assertEqual(dest, "overlay/src.cu.o")
        self.assertEqual(args[1], "-DNAME=src.cu.o")
        for flag, value in [
            ("-c", "overlay/src.cu"),
            ("-o", dest),
            ("-MF", dest + ".d"),
            ("-MT", dest),
        ]:
            self.assertEqual(args[args.index(flag) + 1], value)

    def test_reject_duplicate_unity_includes(self):
        from build_pilot import unity_source

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            file = root / "unit.cxx"
            out = root / "pilot"
            out.mkdir()
            src = root / "dflash.cpp"
            line = f'#include "{src}"\n'
            file.write_text(line * 2)
            with self.assertRaises(ValueError):
                unity_source(root, src, out)
            self.assertFalse((out / file.name).exists())
            file.write_text(line)
            self.assertEqual(unity_source(root, src, out), file)
            self.assertEqual(file.read_text(), line)
            self.assertEqual(
                (out / file.name).read_text(), f'#include "{out / src.name}"\n'
            )
