"""Group isolation tests use generated XML only."""
import unittest
from xml.etree import ElementTree as ET

from group_svg import extract_group
from inspector import Inspector
from reader import Source, tag, XLINK


def inspect(xml):
    return Inspector(Source.from_bytes("layers.svg", xml.encode("utf-8")))


def group_id(doc, name):
    return doc.uid_for[doc.ids[name][0]]


class ExtractionTests(unittest.TestCase):
    def test_nested_group_preserves_coordinates_and_resources(self):
        doc = inspect("""<svg xmlns="http://www.w3.org/2000/svg" width="714.0"
        height="200" viewBox="0 -50 700 500">
        <defs><filter id="blur"><feGaussianBlur stdDeviation="2"/></filter></defs>
        <style>.port { stroke: #264; }</style>
        <g class="otdr-detect NORMAL" transform="translate(20 40)" data-info='{"type":"button"}'>
          <defs><linearGradient id="paint"><stop offset="0" stop-color="blue"/></linearGradient></defs>
          <g id="peer"><text>unrelated</text></g>
          <g id="branch" transform="scale(2)" data-info='[{"type":"messageTip","id":"port-1"}]'>
            <svg data-icon="port" width="12" height="8" filter="url(#blur)">
              <rect width="5" height="5" fill="url(#paint)"/>
            </svg>
            <text x="7" y="17">所选图元</text>
          </g>do-not-export
        </g>
        <g class="otdr-detect DETECTING"><text>other-layer</text></g>
        </svg>""")
        before = ET.tostring(doc.root)
        name = group_id(doc, "branch")
        xml = extract_group(doc, name)
        self.assertEqual(ET.tostring(doc.root), before)
        for missing in ("unrelated", "other-layer", "do-not-export", "DETECTING", "button"):
            self.assertNotIn(missing, xml)
        self.assertIn("stroke: #264", xml)
        sub = inspect(xml)
        self.assertEqual(sub.root.attrib, doc.root.attrib)
        self.assertIn("blur", sub.ids)
        self.assertIn("paint", sub.ids)
        self.assertEqual(sub.data["icons"][0]["bbox"], [20, 40, 24, 16])
        self.assertEqual(sub.data["texts"][0]["anchor"], [34, 74])
        self.assertEqual([e["key"] for e in sub.data["events"]], ["port-1"])
        self.assertEqual(sub.data["checks"], [])

    def test_reveal_only_affects_selected_branch_and_ancestors(self):
        doc = inspect("""<svg display="none">
        <g style="fill:red; display: none !important; opacity:0.00; visibility: hidden;stroke: blue">
          <g id="focus" visibility="hidden" opacity="0%" style="display:none">
            <g display="none" id="detail"><text>Hidden</text></g>
          </g>
        </g></svg>""")
        uid = group_id(doc, "focus")
        dim = inspect(extract_group(doc, uid))
        self.assertEqual(dim.ids["focus"][0].get("visibility"), "hidden")
        sub = inspect(extract_group(doc, uid, reveal=True))
        self.assertEqual(sub.root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertNotIn("display", sub.root.attrib)
        self.assertEqual(sub.root[0].get("style"), "fill:red;stroke: blue")
        self.assertEqual(sub.ids["focus"][0].attrib, {"id":"focus"})
        self.assertEqual(sub.ids["detail"][0].get("display"), "none")
        self.assertEqual(doc.root.get("display"), "none")

    def test_external_reference_closure(self):
        doc = inspect("""<svg xmlns:xlink="http://www.w3.org/1999/xlink">
        <g id="other"><defs>
         <linearGradient id="a" xlink:href="#b"/><linearGradient id="b" href="#a"/>
        </defs><text>unrelated</text></g>
        <g id="chosen"><rect fill="url(#a)" width="5" height="6"/></g></svg>""")
        xml = extract_group(doc, group_id(doc,"chosen"))
        sub = inspect(xml)
        self.assertEqual(sub.ids["a"][0].get(XLINK), "#b")
        self.assertEqual(sub.ids["b"][0].get("href"), "#a")
        self.assertNotIn("unrelated", xml)
        self.assertFalse(sub.data["checks"])

    def test_icon_group_and_invalid_uids(self):
        doc = inspect("""<svg><g data-icon="port" id="target" data-info='{"type":"button"}'>
                    <text>label</text></g><g id="other"/></svg>""")
        uid = group_id(doc, "target")
        self.assertTrue(uid.startswith("E"))
        selected = ET.fromstring(extract_group(doc, uid))
        self.assertEqual([tag(n) for n in selected], ["g"])
        for invalid in ("EV001", "T001", "G001", "missing"):
            with self.assertRaises(ValueError):
                extract_group(doc, invalid)


if __name__=="__main__":
    unittest.main()
