import subprocess
import unittest
from pathlib import Path


class HardwareTests(unittest.TestCase):
    def test_no_implicit_gpu_when_multiple_cards(self):
        import hardware

        with self.assertRaises(ValueError):
            hardware.select("0, NVIDIA GB10, 12.1\n1, NVIDIA GeForce RTX 3090, 8.6")
        card = hardware.select(
            "0, NVIDIA GB10, 12.1\n1, NVIDIA GeForce RTX 3090, 8.6", "1"
        )
        self.assertEqual(card.arch, "86")
        self.assertFalse(card.spark)

    def test_spark_needs_matching_name_and_capability(self):
        import hardware

        card = hardware.select("0, NVIDIA GB10, 12.1")
        self.assertTrue(card.spark)
        self.assertEqual(card.arch, "121")
        self.assertFalse(hardware.select("0, Other GPU, 12.1").spark)
        for bad in ["", "0, GB10, N/A", "0, NVIDIA, 12;1"]:
            with self.assertRaises(ValueError):
                hardware.select(bad)

    def test_installer_check_offline(self):
        self.assertTrue(Path("install.sh").is_file())
        p = subprocess.run(
            ["bash", "install.sh", "--check"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertIn("Python", p.stdout + p.stderr)
        self.assertNotIn("Downloading", p.stdout + p.stderr)
