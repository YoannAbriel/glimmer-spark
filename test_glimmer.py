import tempfile
import unittest
from pathlib import Path

from hardware import Card

SPARK = Card("0", "NVIDIA GB10", "121")
OTHER = Card("1", "NVIDIA GPU", "86")


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.model = self.home / "fast.gguf"
        self.draft = self.home / "draft-int4.gguf"
        self.draft.write_bytes(b"GGUF")

    def write_model(self, arch):
        key = b"general.architecture"
        self.model.write_bytes(
            b"GGUF"
            + bytes(20)
            + len(key).to_bytes(8, "little")
            + key
            + (8).to_bytes(4, "little")
            + len(arch).to_bytes(8, "little")
            + arch
        )

    def test_spark_specialist_and_concurrent_path(self):
        import glimmer

        self.write_model(b"muse-glimmer")
        self.assertEqual(
            glimmer.routes(self.model, self.home, SPARK, 4),
            [("code6", 1), ("batch", 3)],
        )
        self.assertEqual(
            glimmer.routes(self.model, self.home, SPARK, 1), [("code6", 1)]
        )
        self.draft.unlink()
        self.assertEqual(
            glimmer.routes(self.model, self.home, SPARK, 1), [("lookup", 1)]
        )

    def test_other_architectures_never_get_glimmer_drafter(self):
        import glimmer

        for arch in (b"gemma4", b"qwen3", b"llama", b"mistral"):
            self.write_model(arch)
            self.assertEqual(
                glimmer.routes(self.model, self.home, SPARK, 4),
                [("lookup", 1), ("plain", 3)],
            )
            for name in ("lookup", "plain"):
                cmd, env = glimmer.engine(self.model, name, 2, 8192, 18044, "local")
                self.assertNotIn("-md", cmd)
                self.assertNotIn("SPARK_TREE_COST", env)
                self.assertEqual("ngram-simple" in cmd, name == "lookup")
                for flag, want in [
                    ("-m", str(self.model)),
                    ("-np", "2"),
                    ("-c", "16384"),
                    ("--port", "18044"),
                    ("--alias", "local"),
                    ("--host", "127.0.0.1"),
                ]:
                    self.assertEqual(cmd[cmd.index(flag) + 1], want)
                self.assertIn("--offline", cmd)

    def test_unrecognized_gpu_falls_back(self):
        import glimmer

        self.write_model(b"muse-glimmer")
        self.assertEqual(
            glimmer.routes(self.model, self.home, OTHER, 1), [("lookup", 1)]
        )

    def test_missing_and_invalid_weights(self):
        import glimmer

        with self.assertRaises(FileNotFoundError):
            glimmer.routes(self.model, self.home, SPARK, 1)
        self.model.write_bytes(b"oops")
        with self.assertRaises(ValueError):
            glimmer.routes(self.model, self.home, SPARK, 4)

    def test_automatic_memory_policy(self):
        import glimmer

        self.assertEqual(glimmer.capacity(SPARK, 113, 17, 0), 4)
        self.assertEqual(glimmer.capacity(SPARK, 60, 17, 0), 1)
        self.assertEqual(glimmer.capacity(OTHER, 113, 17, 0), 1)
        with self.assertRaises(ValueError):
            glimmer.capacity(SPARK, 60, 17, 8)
        self.assertEqual(glimmer.capacity(SPARK, 113, 17, 8), 8)

    def test_incompatible_gguf_is_not_routed_to_text_workers(self):
        import glimmer

        for arch in (b"clip", b"dflash"):
            self.write_model(arch)
            with self.assertRaises(ValueError):
                glimmer.routes(self.model, self.home, SPARK, 4)
