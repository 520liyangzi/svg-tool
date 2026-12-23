"""Exercise BBP and RRU text selection with synthetic SVGs and records only."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from install_skill import BASE, NAME


SCRIPTS = BASE / "skills" / NAME / "scripts"
with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    from port_evidence import extract_port
    from verify_svg import inspect_files


def simple(svg, side="bbp"):
    with tempfile.TemporaryDirectory() as folder, patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
        path = Path(folder) / "BBP_7-7-7-7_1666nm.svg"
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg">{svg}</svg>', encoding="utf-8")
        record = inspect_files([path], None)[1]["F1"]
    return extract_port(record, side)


def bound(*labels):
    texts = {f"T{i:03}": dict(text=text) for i, text in enumerate(labels, 1)}
    nodes = dict(N04=dict(kind="bbp", texts=list(texts)),
                 N05=dict(kind="mux", texts=["T090"]), N06=dict(kind="rru", texts=["T091"]))
    texts.update(T080=dict(text="BBP 9-9-9-9 1510nm"), T081=dict(text="1520", hidden=True),
                 T090=dict(text="1530"), T091=dict(text="1540"))
    nodes["N04"]["texts"].append("T081")
    return extract_port(dict(tables=dict(nodes=nodes, texts=texts,
                                        diagnostics=dict(D01=dict(header="BBP 9-9-9-9 1550nm")))))


class PortEvidenceTests(unittest.TestCase):
    def test_bound_endpoints_are_measured_independently(self):
        texts = {
            "T1": dict(text="0-0-1-0"), "T2": dict(text="1331"),
            "T3": dict(text="0-64-0"), "T4": dict(text="2"), "T5": dict(text="1271"),
            "T6": dict(text="1550", hidden=True), "T7": dict(text="1490"),
            "T8": dict(text="BBP 0-0-1-5 1550nm"),
        }
        nodes = dict(N1=dict(kind="bbp", texts=["T1", "T2"]),
                     N2=dict(kind="mux", texts=["T7"]),
                     N3=dict(kind="rru", texts=["T3", "T4", "T5", "T6", "T7", "T8"]))
        record = dict(tables=dict(nodes=nodes, texts=texts))
        self.assertEqual(extract_port(record), dict(port="0-0-1-0", wavelength="1331",
                                                    evidence=["T1", "T2"], issues=[]))
        self.assertEqual(extract_port(record, "rru"), dict(port="0-64-0-2", wavelength="1271",
                                                          evidence=["T3", "T4", "T5"], issues=[]))
        del nodes["N3"]
        result = extract_port(record, "rru")
        self.assertEqual((result["port"], result["wavelength"], result["evidence"]), (None, None, []))
        self.assertTrue(all(i.startswith("RRU ") for i in result["issues"]))
        with self.assertRaises(ValueError):
            extract_port(record, "mux")

    def test_rru_generic_split_or_full_port(self):
        svg = """<g id="bbp"><text>3-2-1-0</text><text>1331</text></g>
                 <g id="mux"><text>1271</text><text>1351</text></g>
                 <g id="rru"><text>0-64-0</text><text>端口号：2</text>
                 <text>波长：1271nm</text><text display="none">1550</text></g>"""
        self.assertEqual(simple(svg, "RRU"), dict(port="0-64-0-2", wavelength="1271",
                                                  evidence=["T005", "T006", "T007"], issues=[]))
        self.assertEqual(simple('<text>BBP 3-2-1-0 1331</text>'
                                '<text>RRU侧 0/64/0/2 1271 nm</text>', "rru"),
                         dict(port="0-64-0-2", wavelength="1271", evidence=["T002"], issues=[]))

    def test_no_inference_for_missing_or_ambiguous_rru(self):
        for svg in ('<text>BBP 3-2-1-0 1331</text><g id="mux"><text>1271</text></g>',
                    '<g id="mux"><text>RRU 0-64-0-2 1271 nm</text></g>',
                    '<g id="bbp"><text>RRU 0-64-0-2 1271 nm</text></g>',
                    '<g class="rru"><text>0-64-0</text></g><g class="rru">'
                    '<text>2</text><text>1351</text></g>',
                    '<g display="none"><text>RRU 0-64-0-2 1271 nm</text></g>'):
            with self.subTest(svg=svg):
                result = simple(svg, "rru")
                self.assertEqual((result["port"], result["wavelength"]), (None, None))
                self.assertIn("RRU", result["issues"][0])

    def test_visible_bound_labels_only(self):
        self.assertEqual(bound("3-2-1", "0", "1470"),
                         dict(port="3-2-1-0", wavelength="1470",
                              evidence=["T001", "T002", "T003"], issues=[]))

    def test_equivalent_formats(self):
        self.assertEqual(bound("03/2/1/0", "端口号：0", "波长(nm): 850.00", "850 nm"),
                         dict(port="3-2-1-0", wavelength="850",
                              evidence=["T001", "T002", "T003", "T004"], issues=[]))

    def test_one_conflicting_field_does_not_erase_the_other(self):
        for labels, port, wave in [
            (("3-2-1-0", "波长：1470 nm", "1480"), "3-2-1-0", None),
            (("3-2-1", "1", "3-2-1-0", "1470"), None, "1470"),
            (("3-2-1", "1470"), None, "1470"),
            (("3-2-1-0", "1480m"), "3-2-1-0", None),
        ]:
            with self.subTest(labels=labels):
                result = bound(*labels)
                self.assertEqual((result["port"], result["wavelength"]), (port, wave))
                self.assertTrue(result["issues"])

    def test_generic_group_or_icon(self):
        for anchor in ('<g id="bbp">', '<g><g><rect data-icon="bbp_demo"/></g>'):
            with self.subTest(anchor=anchor):
                result = simple(anchor + """<text>3-2-1</text>
                    <g><text>端口：0</text><text>1470 nm</text></g></g>
                    <g id="mux"><text>1480</text></g>
                    <g id="rru"><text>4-3-2-1</text><text>1490 nm</text></g>""")
                self.assertEqual(result, dict(port="3-2-1-0", wavelength="1470",
                                              evidence=["T001", "T002", "T003"], issues=[]))

    def test_explicit_flat_labels(self):
        self.assertEqual(simple("<text>BBP 端口：3-2-1-0</text><text>波长：1470nm</text>"),
                         dict(port="3-2-1-0", wavelength="1470", evidence=["T001", "T002"], issues=[]))
        self.assertEqual(simple("<text>BBP port=3-2-1-0 wavelength=1470 nm</text>"
                                "<text>RRU port=1-2-3-4 wavelength=1510 nm</text>"),
                         dict(port="3-2-1-0", wavelength="1470", evidence=["T001"], issues=[]))

    def test_no_guess_or_cross_group_pairing(self):
        for svg in ('<text>3-2-1-0</text><text>1470 nm</text>',
                    '<g class="bbp"><text>3-2-1</text></g><g class="bbp"><text>0</text>'
                    '<text>1470</text></g>', '<g display="none"><text>BBP 3-2-1-0 1470 nm</text></g>'):
            with self.subTest(svg=svg):
                result = simple(svg)
                self.assertIsNone(result["port"])
                self.assertIsNone(result["wavelength"])
                self.assertTrue(result["issues"])

    def test_state_layers_keep_endpoint_and_text_ids_without_double_counting(self):
        content = ('<g><rect data-icon="bbp_demo"/><text>0-0-4</text><text>0</text>'
                   '<text>1291nm</text></g><g class="rru"><text>0-200-0-0 NULL</text></g>')
        svg = (f'<g class="otdr-detect NORMAL">{content}</g>'
               f'<g class="otdr-detect DETECTING">{content}</g>')
        result = simple(svg)
        self.assertEqual((result["port"], result["wavelength"], result["issues"]),
                         ("0-0-4-0", "1291", []))
        self.assertEqual(result["layers"], [
            ["G002", "otdr-detect NORMAL", True, ["G003"], "0-0-4-0", "1291",
             ["T001", "T002", "T003"], []],
            ["G005", "otdr-detect DETECTING", True, ["G006"], "0-0-4-0", "1291",
             ["T005", "T006", "T007"], []]])
        peer = simple(svg, "rru")
        self.assertEqual((peer["port"], peer["wavelength"], peer["evidence"], peer["issues"]),
                         ("0-200-0-0", "NULL", ["T004", "T008"], []))

    def test_conflicts_independent_of_layer_names(self):
        base = '<g data-layer="idle"><text>BBP 0-0-4-0 1291nm</text></g>'
        for address, wave, port, issue in [
                ("0-0-4-0", "1331", "0-0-4-0", "跨图层波长标注冲突"),
                ("0-0-1-0", "1291", None, "跨图层端口标注冲突")]:
            with self.subTest(address=address, wave=wave):
                result = simple(base + f'<g data-layer="busy"><text>BBP {address} {wave}nm</text></g>')
                self.assertEqual((result["port"], result["wavelength"]), (port, None))
                self.assertIn(issue, result["issues"][0])
                self.assertEqual(result["layers"][1][4:7], [address, wave, ["T002"]])

    def test_hidden_layer_is_separate_and_does_not_supply_visible_labels(self):
        hidden = ('<g class="state-a" style="display:none"><g class="bbp"><text>0-0-4-0</text>'
                  '<text>1331</text><text visibility="hidden">1111</text>'
                  '<g style="opacity:0"><text>1234</text></g></g></g>')
        result = simple(hidden + '<g class="state-b"><text>BBP 0-0-4-0 1291</text></g>')
        self.assertEqual(result["layers"][0][2:],
                         [False, ["G003"], "0-0-4-0", "1331", ["T001", "T002"], []])
        self.assertEqual((result["port"], result["wavelength"], result["evidence"]),
                         ("0-0-4-0", "1291", ["T005"]))
        self.assertIn("跨图层波长标注冲突", result["issues"][0])
        result = simple(hidden + '<g class="state-b" opacity="0"><text>BBP 0-0-4-0 1331</text></g>')
        self.assertEqual((result["port"], result["wavelength"], result["evidence"]), (None, None, []))
        self.assertTrue(result["issues"])

    def test_no_joining_partial_layers_or_duplicate_local_endpoints(self):
        fragments = ('<g class="A"><g class="bbp"><text>0-0-4</text></g></g>'
                     '<g class="B"><g class="bbp"><text>0</text><text>1291</text></g></g>')
        first = '<g class="bbp"><text>0-0-4-0 1291</text></g>'
        second = '<g class="bbp"><text>0-0-1-0 1331</text></g>'
        for svg in (fragments, first + second, first * 2, f'<g class="rack">{first}</g>' * 2,
                    f'<g class="A">{first}{second}</g>',
                    f'<g class="A">{first}{second}</g><g class="B">{first}</g>'):
            with self.subTest(svg=svg):
                result = simple(svg)
                self.assertEqual((result["port"], result["wavelength"]), (None, None))
                self.assertTrue(result["issues"])
                if svg != fragments:
                    self.assertIn("多个 BBP", " ".join(result["issues"]))
