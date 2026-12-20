import unittest


class ReportTests(unittest.TestCase):
    def test_bad_route_or_reenabled_prefill_is_rejected(self):
        from evaluation.explore.route_report import check_route

        row = {
            "profile": "auto",
            "route": "direct",
            "shared": {},
            "calls": [{"prefill": True}, {"prefill": False}],
        }
        check_route(row)
        with self.assertRaises(ValueError):
            check_route(dict(row, route="fast"))
        with self.assertRaises(ValueError):
            check_route(dict(row, calls=[*row["calls"], {"prefill": True}]))
        with self.assertRaises(ValueError):
            check_route(dict(row, shared={"identifier": ["a.py", "b.py"]}))

    def test_times_include_failed_attempts_and_grading(self):
        from evaluation.explore.route_report import summarize

        rows = [
            {"resolved": True, "elapsed": 5, "grade_seconds": 2, "calls": [{}, {}]},
            {"resolved": False, "elapsed": 10, "grade_seconds": 0, "calls": [{}]},
        ]
        self.assertEqual(
            summarize(rows),
            {
                "solved": 1,
                "issues": 2,
                "agent": 15,
                "grading": 2,
                "work": 17,
                "calls": 3,
            },
        )

    def test_published_routes_and_diagram(self):
        import json
        import xml.etree.ElementTree as ET

        from evaluation.explore.route_report import OUTPUT, summarize, validate

        records = list(map(json.loads, OUTPUT.read_text().splitlines()))
        training, new = validate(records)
        self.assertEqual((len(training), len(new)), (15, 15))
        labels = [
            node.text for node in ET.parse("docs/auto.svg").iterfind(".//{*}text")
        ]
        for name, count in (
            ("fast", 10),
            ("direct", 9),
            ("auto", 10),
            ("auto4", 10),
            ("reopen", 11),
        ):
            stats = summarize([r[name] for r in new])
            self.assertEqual(stats["solved"], count)
            if name != "reopen":
                self.assertIn(f"{stats['agent']:.2f} s", labels)
        new[0]["auto4"]["snapshot_sha"] = "other"
        with self.assertRaises(ValueError):
            validate(records)
        with self.assertRaises(ValueError):
            validate(records[:-1])

    def test_cli_checks_match_the_recorded_patches(self):
        import json
        from pathlib import Path

        from evaluation.explore.route_report import OUTPUT

        data = json.loads(Path("results/agent-cli.json").read_text())
        rows = {r["task"]: r for r in map(json.loads, OUTPUT.read_text().splitlines())}
        self.assertEqual(len(data["tickets"]), 2)
        for ticket in data["tickets"]:
            run = rows[ticket["task"]]["runs"]["reopen"]
            self.assertTrue(ticket["resolved"])
            self.assertLess(ticket["proposal_seconds"], ticket["total_seconds"])
            for key in ("patch_sha", "FAIL_TO_PASS", "PASS_TO_PASS"):
                self.assertEqual(ticket[key], run[key])
        results = data["fixture"]
        self.assertEqual(set(results), {"single1", "batch1", "single2", "batch2"})
        for key, run in results.items():
            self.assertEqual(len(run["times"]), 1 if key.startswith("batch") else 3)
            self.assertEqual(len(run["hashes"]), 3)
            self.assertEqual(run["hashes"], results["batch1"]["hashes"])

    def test_report_preserves_order_across_serialization(self):
        import io
        import json
        from contextlib import redirect_stdout

        from evaluation.explore.route_report import OUTPUT, report

        records = list(map(json.loads, OUTPUT.read_text().splitlines()))

        def render():
            out = io.StringIO()
            with redirect_stdout(out):
                report(records)
            return out.getvalue()

        first = render()
        for record in records:
            if "runs" in record:
                record["runs"] = dict(reversed(list(record["runs"].items())))
        self.assertEqual(first, render())
