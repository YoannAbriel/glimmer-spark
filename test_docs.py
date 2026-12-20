"""Keep the illustrated comparisons tied to the recorded runs."""

import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).parent
DOCS = ROOT / "docs"


def six_tasks(filename, key, value):
    # The seventh row repeats the slots exercise and is excluded from both charts.
    with (ROOT / "results" / filename).open(encoding="utf-8") as stream:
        return [r for r in map(json.loads, stream) if r[key] == value][:6]


def decimal(value):
    return f"{value:.2f}".replace(".", ",")


class Diagrams(unittest.TestCase):
    def test_standalone_images(self):
        for path in DOCS.glob("*.svg"):
            with self.subTest(image=path.name):
                root = ET.parse(path).getroot()
                self.assertTrue(root.findtext("{*}title"))
                self.assertTrue(root.findtext("{*}desc"))
                for node in root.iter():
                    self.assertNotIn(
                        node.tag.split("}")[-1], ("script", "foreignObject")
                    )
                    for key, ref in node.attrib.items():
                        if key.split("}")[-1] == "href":
                            self.assertTrue(ref.startswith("#"))

    def test_measured_labels(self):
        cases = [
            ("classique.svg", "", "profile", ["classic", "reference", "code"]),
            ("mesures.svg", "hour-", "tag", ["ha0", "hw6", "hf0"]),
        ]
        for filename, prefix, key, runs in cases:
            labels = [t.text for t in ET.parse(DOCS / filename).iterfind(".//{*}text")]
            for run in runs:
                with self.subTest(chart=filename, run=run):
                    rows = six_tasks(prefix + "quality.jsonl", key, run)
                    tag = run + "scores" if prefix else run
                    scores = six_tasks(prefix + "scores.jsonl", key, tag)
                    self.assertEqual(len({r["task"] for r in rows}), 6)
                    self.assertEqual(
                        [r["task"] for r in rows], [s["task"] for s in scores]
                    )
                    seconds = sum(r["wall"] for r in rows)
                    tokens = sum(r["tokens"] for r in rows)
                    decoding = sum(r["tokens"] / r["decode"] for r in rows)
                    passed = sum(s.get("passed", 0) for s in scores)
                    if prefix:
                        self.assertIn(decimal(seconds), labels)
                        self.assertIn(decimal(tokens / decoding), labels)
                        count = f"{passed:,}".replace(",", " ")
                        self.assertIn(f"{count} / 1 015", labels)
                    else:
                        self.assertIn(decimal(seconds) + " s", labels)
                        self.assertIn(decimal(tokens / decoding) + " tok/s", labels)
                        self.assertEqual(passed, 1015)
