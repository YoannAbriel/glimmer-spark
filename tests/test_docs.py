"""Keep the illustrated comparisons tied to the recorded runs."""

import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def six_tasks(filename, key, value):
    # The seventh row repeats the slots exercise and is excluded from both charts.
    with (ROOT / "results" / filename).open(encoding="utf-8") as stream:
        return [r for r in map(json.loads, stream) if r[key] == value][:6]


def decimal(value):
    return f"{value:.2f}"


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

    def test_readme_example(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        chart = ET.parse(DOCS / "free-slots.svg")
        labels = [t.text for t in chart.iterfind(".//{*}text")]
        timings = {}
        for filename in ("quality", "scores"):
            data = (ROOT / "results" / f"{filename}.jsonl").read_text(encoding="utf-8")
            rows = [
                r for r in map(json.loads, data.splitlines()) if r["task"] == "slots"
            ]
            for profile in ("classic", "reference", "code"):
                runs = [r for r in rows if r["profile"] == profile]
                self.assertEqual(len(runs), 2)
                if filename == "scores":
                    self.assertEqual([r["passed"] for r in runs], [501, 501])
                else:
                    timings[profile] = runs[0]["wall"]
                    self.assertIn(decimal(runs[0]["wall"]) + " s", labels)
                    for run in runs:
                        self.assertIn(decimal(run["wall"]) + " s", readme)
            if filename == "quality":
                self.assertEqual(len({r["request_sha"] for r in rows}), 1)
                snippet = readme.split("```python\n", 1)[1].split("\n```", 1)[0]
                self.assertEqual({r["text"] for r in rows}, {snippet})
        self.assertEqual(round(timings["classic"] - timings["code"]), 20)

    def test_measured_labels(self):
        cases = [
            ("baseline.svg", "", "profile", ["classic", "reference", "code"]),
            ("tuning.svg", "hour-", "tag", ["ha0", "hw6", "hf0"]),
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
                        self.assertIn(f"{passed:,} / 1,015", labels)
                    else:
                        self.assertIn(decimal(seconds) + " s", labels)
                        self.assertIn(decimal(tokens / decoding) + " tok/s", labels)
                        self.assertEqual(passed, 1015)
