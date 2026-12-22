"""Exercise BBP text selection with synthetic SVGs and records only."""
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


def simple(svg):
    with tempfile.TemporaryDirectory() as folder, patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
        path = Path(folder) / "BBP_7-7-7-7_1666nm.svg"
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg">{svg}</svg>', encoding="utf-8")
        record = inspect_files([path], None)[1]["F1"]
    return extract_port(record)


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
