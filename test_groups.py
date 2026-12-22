"""Drawing groups, subtree scoping and local preview API."""
import base64
import json
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

from group_index import resolve_group, scope_data
from inspector import Inspector
from reader import Source
from webserver import process


def inspect(body):
    return Inspector(Source.from_bytes("arbitrary.svg", (
        '<svg xmlns="http://www.w3.org/2000/svg">'+body+'</svg>').encode()))


def group_response(svg, **options):
    payload = json.dumps(dict(svg=svg, **options)).encode()
    return json.loads(process("/api/group", payload)[1])


class GroupIndexTests(unittest.TestCase):
    def test_unnamed_nodes_icon_groups_and_non_group_containers(self):
        doc = inspect("""<defs><g id="not-a-layer"/></defs>
          <text>outside</text><g><a><g class="mode paused" id="a">
          <svg data-icon="host"><g data-icon="leaf" data-info='{"type":"toggle"}'>
            <g/><text>inside</text>
          </g></svg></g></a></g><g class="mode unpaused"/>""")
        root, branch, icon, empty, peer = doc.data["group_tree"]
        self.assertEqual(doc.data["summary"]["layer_count"], 2)
        self.assertEqual([g["depth"] for g in doc.data["group_tree"]], [1, 2, 3, 4, 1])
        self.assertEqual(root["children"], [branch["uid"]])
        self.assertEqual(root["stats"], dict(groups=3, icons=2, texts=1, events=1, links=0, shapes=0))
        self.assertEqual(root["direct"]["icons"], 0)
        self.assertEqual(icon["direct"]["events"], 1)
        self.assertEqual(icon["uid"], "E002")
        self.assertEqual(empty["parent"], icon["uid"])
        self.assertEqual(doc.data["texts"][0]["layer"], None)
        self.assertEqual(doc.data["texts"][1]["layer"], root["uid"])
        self.assertEqual(doc.data["events"][0]["group_uid"], icon["uid"])
        self.assertEqual(resolve_group(doc, "paused"), branch["uid"])
        self.assertEqual(resolve_group(doc, "#a"), branch["uid"])
        self.assertEqual(resolve_group(doc, "mode  unpaused"), peer["uid"])
        self.assertEqual(resolve_group(doc, empty["path"]), empty["uid"])
        with self.assertRaisesRegex(ValueError, "匹配 2 个分组"):
            resolve_group(doc, "mode")
        for selector in ("PAUSED", "#not-a-layer", "ause", "", None):
            with self.assertRaises(ValueError):
                resolve_group(doc, selector)

    def test_scoped_checks_and_paths(self):
        doc = inspect("""<g class="first"><text id="dup">other</text></g>
        <g class="second"><text id="dup">chosen</text></g>""")
        chosen = scope_data(doc, resolve_group(doc, "second"))
        self.assertEqual(chosen["summary"]["nodes"], 2)
        self.assertEqual(chosen["summary"]["max_depth"], 2)
        self.assertEqual(chosen["summary"]["tags"], {"g": 1, "text": 1})
        self.assertEqual(chosen["checks"][0]["paths"], ["/svg[1]/g[2]/text[1]"])
        self.assertEqual(len(doc.data["checks"][0]["paths"]), 2)
        self.assertNotIn("other", json.dumps(chosen))

    def test_group_preview_and_report(self):
        svg = (Path(__file__).parent / "examples" / "layers.svg").read_text(encoding="utf-8")
        result = group_response(svg, group="DETECTING")
        sub = result["data"]
        self.assertEqual(sub["summary"]["icon_count"], 3)
        self.assertEqual([e["label"] for e in sub["events"]], ["合分波器 · 正在检测，请稍候"])
        self.assertIn("muxGlowBlur", result["svg"])
        self.assertNotIn("NORMAL", result["svg"])
        self.assertTrue(ET.fromstring(result["xml"]).tag.endswith("}g"))
        safe = base64.b64decode(result["preview"].partition(",")[2]).decode()
        self.assertNotIn("data-info", safe)
        self.assertIn("检测中", "".join(ET.fromstring(safe).itertext()))
        payload = json.dumps(dict(svg=svg, group="DETECTING")).encode()
        report = process("/api/single", payload)[1]
        self.assertIn("正在检测", report)
        self.assertNotIn("链路正常", report)
        for args in ({}, {"group": "mux"}, {"group": "DETECTING", "reveal": "false"}):
            with self.assertRaises(ValueError):
                group_response(svg, **args)

    def test_inline_visibility_and_ancestor_events(self):
        svg = """<svg xmlns="http://www.w3.org/2000/svg">
        <g style="DISPLAY: none !important" data-info='{"type":"button"}'>
          <g id="picked"><text>only</text></g>outside
        </g></svg>"""
        for reveal in (False, True):
            result = group_response(svg, group="picked", reveal=reveal)
            self.assertTrue(result["data"]["summary"]["scope"]["hidden"])
            self.assertNotIn("outside", result["xml"])
            self.assertNotIn("data-info", result["svg"])
            self.assertEqual(result["data"]["events"], [])
            safe = base64.b64decode(result["preview"].partition(",")[2]).decode()
            self.assertEqual('display="none"' in safe, not reveal)


if __name__ == "__main__":
    unittest.main()
