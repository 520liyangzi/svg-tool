"""Exercise group selectors, original record IDs and isolated output through the CLI."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET


DRAWING = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -50 700 500">
  <defs><filter id="glow"><feGaussianBlur stdDeviation="3"/></filter></defs>
  <g class="detect NORMAL">
    <g id="branch" data-info='{"type":"messageTip","id":"shared","text":"first"}'>
      <svg data-icon="lamp" width="10" height="10"/>
      <text>normal only</text>
    </g>
  </g>
  <g class="detect DETECTING" display="none" transform="translate(5 6)">
    <g id="inner" data-info='{"type":"messageTip","id":"shared","text":"second","table":{"columns":[],"data":[]}}'>
      <g data-icon="lamp" filter="url(#glow)"><text>working</text></g>
    </g>
  </g>tail outside
</svg>"""


class GroupCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "input.svg"
        self.file.write_text(DRAWING, encoding="utf-8")

    def cli(self, command, *args, expected=0):
        tool = Path(__file__).with_name("svg_tool.py")
        p = subprocess.run([sys.executable, str(tool), command, self.file, *args],
                           capture_output=True, encoding="utf-8")
        self.assertEqual(p.returncode, expected, (p.args, p.stderr, p.stdout[:150]))
        if expected == 2:
            return json.loads(p.stderr)["error"]
        if command == "extract" and not p.stdout.startswith("{"):
            return ET.fromstring(p.stdout)
        return json.loads(p.stdout)

    def test_layers_and_relative_depth(self):
        layers = self.cli("layers")["items"]
        self.assertEqual(layers, self.cli("groups", "--depth", "1")["items"])
        self.assertEqual([g["label"] for g in layers], ["detect NORMAL", "detect DETECTING"])
        top = layers[1]
        self.assertTrue(top["hidden"])
        self.assertEqual(top["stats"]["groups"], 2)
        self.assertEqual(top["stats"]["icons"], 1)
        self.assertEqual(top["direct"]["icons"], 0)
        subset = self.cli("groups", "--group", "DETECTING", "--depth", "1")
        self.assertEqual([g["depth"] for g in subset["items"]], [1, 2])
        self.assertEqual(subset["items"][1]["parent"], top["uid"])
        scoped = self.cli("groups", "--group", "#inner", "--depth", "0")
        self.assertEqual(scoped["items"], [subset["items"][1]])
        self.assertEqual(self.cli("groups", "--group", top["path"])["total"], 3)

    def test_scoped_summaries_details_and_listings_keep_global_ids(self):
        summary = self.cli("summary", "--group", "detect DETECTING")
        self.assertEqual(summary["icon_count"], 1)
        self.assertEqual(summary["event_count"], 1)
        group = self.cli("detail", "--group", summary["scope"]["uid"])
        self.assertEqual(group["group"]["label"], "detect DETECTING")
        event = self.cli("detail", "--group", "inner", "--id", "EV002", "--raw")
        self.assertEqual(event["raw_data"]["text"], "second")
        for cmd in ("icons", "events", "tables", "tree", "texts"):
            with self.subTest(command=cmd):
                page = self.cli(cmd, "--group", "DETECTING")
                self.assertTrue(page["items"])
                self.assertEqual({row["layer_label"] for row in page["items"]},
                                 {"detect DETECTING"})
        self.assertEqual(self.cli("search", "--group", "DETECTING",
                                  "--keyword", "normal only")["total"], 0)
        self.assertEqual(self.cli("find", "--group", "DETECTING",
                                  "--icon", "lamp")["items"][0]["uid"], "E002")

    def test_extract_and_report(self):
        fragment = self.cli("extract", "--group", "DETECTING", "--raw")
        self.assertEqual(fragment.tag, "{http://www.w3.org/2000/svg}g")
        self.assertEqual(fragment.get("display"), "none")
        xml = self.root / "isolated.svg"
        self.cli("extract", "--group", "inner", "--reveal", "-o", xml)
        svg = ET.parse(xml).getroot()
        self.assertEqual(svg.get("viewBox"), "0 -50 700 500")
        self.assertIsNotNone(svg.find(".//*[@id='glow']"))
        self.assertIsNone(svg.find(".//*[@display='none']"))
        self.assertIsNone(svg.find(".//*[@id='branch']"))
        self.assertEqual(svg.find(".//*[@class='detect DETECTING']").get("transform"),
                         "translate(5 6)")
        report, data = self.root / "group.html", self.root / "group.json"
        self.cli("export", "--group", "DETECTING", "--html", report, "--reveal", "-o", data)
        payload = json.loads(data.read_text(encoding="utf-8"))
        self.assertEqual([row["uid"] for row in payload["events"]], ["EV002"])
        self.assertTrue(payload["summary"]["scope"]["hidden"])
        page = report.read_text(encoding="utf-8")
        self.assertNotIn("normal only", page)
        image = page.split("data:image/svg+xml;base64,", 1)[1].split('"', 1)[0]
        preview = ET.fromstring(base64.b64decode(image))
        self.assertEqual("".join(preview.itertext()).strip(), "working")
        self.assertIsNone(preview.find(".//*[@display='none']"))

    def test_errors_and_output_protection(self):
        self.cli("extract", expected=2)
        self.cli("groups", "--group", "detect", expected=2)
        self.cli("groups", "--depth", "-1", expected=2)
        self.cli("detail", "--group", "NORMAL", "--id", "EV002", expected=2)
        self.cli("extract", "--group", "NORMAL", "--raw", "--reveal", expected=2)
        self.cli("extract", "--group", "NORMAL", "-o", self.file, expected=2)
        self.assertEqual(self.file.read_text(encoding="utf-8"), DRAWING)
        saved = self.root / "saved.svg"
        saved.write_bytes(b"already exists")
        self.cli("extract", "--group", "NORMAL", "-o", saved, expected=2)
        self.assertEqual(saved.read_bytes(), b"already exists")

    def test_diff_reports_layer(self):
        other = self.root / "changed.svg"
        other.write_text(DRAWING.replace("second", "updated"), encoding="utf-8")
        self.cli("diff", other, "--group", "NORMAL", expected=2)
        row, = self.cli("diff", other)["changes"]["items"]
        self.assertEqual(row["layer_label"], "detect DETECTING")


if __name__ == "__main__":
    unittest.main()
