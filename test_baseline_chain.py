"""Synthetic OTDR baselines for chain assembly and the standalone CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from install_skill import BASE, NAME


SCRIPT = BASE / "skills" / NAME / "scripts" / "otdr_baseline_chain.py"
CMD = [sys.executable, "-B", "-X", "utf8", SCRIPT]
with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
    from otdr_baseline_chain import assemble_full_chain, build_nodes_and_fibers, parse_baseline


HOPS = "LineInfo.AttrInfo.HopCountAndLengthArray"
LENGTH = HOPS + ".HopCountAndLengthInfo.LineLength"
BBP = {"type": "BBP", "length": 0}
RRU = {"type": "RRU", "length": 0}
MUX = {"type": "MUX", "length": 0}
CONNECTOR = {"type": "CONNECTOR", "length": 0}


def line(start, end, *lengths):
    return {
        "LineInfo.NodeID1.MuxID1": start,
        "LineInfo.NodeID2.MuxID2": end,
        HOPS: [{} if length is None else {LENGTH: length} for length in lengths],
    }


def fiber(length):
    return {"type": "FIBER", "length": length}


class BaselineChainTests(unittest.TestCase):
    def test_direct_skips_empty_start(self):
        baseline = {"LineInfo": [line(255, 7), line(4294967295, 255, 42)]}
        self.assertEqual(parse_baseline(baseline), [BBP, fiber(42), RRU])

    def test_one_mux_and_connectors_only_between_hops_of_same_line(self):
        baseline = {"LineInfo": [line(255, 0, 10, None, 12), line(0, 4294967295, 20, 21)]}
        expected = [BBP, fiber(10), CONNECTOR, fiber(0), CONNECTOR, fiber(12),
                    MUX, fiber(20), CONNECTOR, fiber(21), RRU]
        nodes, fibers = build_nodes_and_fibers(baseline)
        self.assertEqual(assemble_full_chain(nodes, fibers), expected)
        self.assertEqual(parse_baseline(baseline), expected)

    def test_two_muxes_follow_ids_and_stop_after_third_line(self):
        baseline = {"LineInfo": [line(9, 3, 30), line(255, 7, 10),
                                 line(3, 255, 40), line(7, 9, 20)]}
        self.assertEqual(parse_baseline(baseline),
                         [BBP, fiber(10), MUX, fiber(20), MUX, fiber(30), RRU])

    def test_standalone_cli_stdin_and_pretty_bom_file(self):
        data = json.dumps({"LineInfo": [line(255, 255, 17)]})
        expected = [BBP, fiber(17), RRU]
        result = subprocess.run(CMD, input=data.encode("utf-8"), capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout), expected)
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "基线 样例.json"
            src.write_text(data, encoding="utf-8-sig")
            result = subprocess.run([*CMD, src, "--pretty"], capture_output=True, check=True)
            self.assertGreater(len(result.stdout.splitlines()), 1)
            self.assertEqual(json.loads(result.stdout), expected)

    def test_warn_on_assumed_length_and_third_segment_endpoint(self):
        warnings = []
        result = parse_baseline({"LineInfo": [line(255, 7, 0), line(7, 8, None), line(8, 7, 9)]},
                                warnings=warnings)
        self.assertEqual(result, [BBP, fiber(0), MUX, fiber(0), MUX, fiber(9), RRU])
        self.assertEqual(len(warnings), 2)
        self.assertIn("[3]", warnings[0])
        self.assertIn("末端", warnings[1])

    def test_report_distinguishes_empty_and_invalid_without_echoing_input(self):
        cases = (("empty", [], False),
                 ("no start", [line(7, 255, 10)], None),
                 ("broken chain", [line(255, 7, 10)], None),
                 ("invalid length", [line(255, 255, -1)], None),
                 ("bad JSON", None, None))
        for name, lines, expected in cases:
            with self.subTest(name=name):
                data = json.dumps({"unrelated": "PRIVATE_MARKER", "LineInfo": lines})
                if lines is None:
                    data = data[:-1]
                result = subprocess.run([*CMD, "--report"], input=data, encoding="utf-8",
                                        capture_output=True, check=True)
                self.assertNotIn("PRIVATE_MARKER", result.stdout + result.stderr)
                report = json.loads(result.stdout)
                self.assertIs(report["hasBaseline"], expected)
                self.assertEqual(report["chain"], [] if expected is False else None)
                self.assertTrue(report["reason"])

    def test_report_warns_and_uses_first_matching_line(self):
        data = json.dumps({"LineInfo": [line(255, 7, 10), line(7, 255, 20), line(7, 255, 30)]})
        result = subprocess.run([*CMD, "--report"], input=data, encoding="utf-8",
                                capture_output=True, check=True)
        report = json.loads(result.stdout)
        self.assertIs(report["hasBaseline"], True)
        self.assertEqual(report["chain"], [BBP, fiber(10), MUX, fiber(20), RRU])
        self.assertTrue(report["warnings"])

    def test_standalone_cli_fails_on_broken_chain(self):
        data = json.dumps({"LineInfo": [line(255, 7, 10)]})
        result = subprocess.run(CMD, input=data, encoding="utf-8", capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.strip())


if __name__ == "__main__":
    unittest.main()
