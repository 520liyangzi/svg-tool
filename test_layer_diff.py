"""Synthetic layered diagrams. All identities, labels and positions overlap."""
import json
import unittest

from compare import compare
from inspector import Inspector
from reader import Source
from report import render_report


def group(name, tip="demo"):
    event = json.dumps({"type": "messageTip", "id": "shared",
                        "messageTipDesc": {"text": tip}})
    return f"""<g class="otdr-detect {name}">
        <g data-info='{event}'>
            <svg data-icon="lamp" data-instance-id="p" width="5" height="5"/>
        </g>
        <text x="8" y="4">A</text>
        <line x1="1" y1="2" x2="3" y2="4" data-source="p" data-target="q"/>
        <rect width="5" height="5"/>
    </g>"""


def doc(*parts):
    svg = '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(parts) + "</svg>"
    return Inspector(Source.from_bytes("demo.svg", svg.encode()))


class LayerDiffTests(unittest.TestCase):
    def test_event_in_reordered_layers(self):
        a = doc(group("NORMAL"), group("DETECTING"))
        b = doc(group("DETECTING", "updated"), group("NORMAL"))
        result = compare(a, b)
        self.assertEqual(result["change_count"], 1)
        row, = result["changes"]
        self.assertEqual(row["section"], "events")
        self.assertEqual(row["layer_label"], "otdr-detect DETECTING")
        self.assertEqual((row["before_uid"], row["after_uid"]), ("EV002", "EV001"))
        self.assertEqual(row["changes"], [
            {"field": "data.messageTipDesc.text", "before": "demo", "after": "updated"}
        ])

    def test_same_content_in_different_layers_stays_separate(self):
        result = compare(doc(group("NORMAL")), doc(group("DETECTING")))
        for section in ("icons", "events", "texts", "links", "shapes"):
            with self.subTest(section=section):
                self.assertEqual(result["summary"][section],
                                 dict(added=1, removed=1, modified=0, unchanged=0))
                changes = [r for r in result["changes"] if r["section"] == section]
                self.assertEqual([(r["kind"], r["layer_label"]) for r in changes],
                                 [("removed", "otdr-detect NORMAL"),
                                  ("added", "otdr-detect DETECTING")])

    def test_same_class_distinct_ids(self):
        def layer(identity, label):
            return f'<g class="shared" id="{identity}"><text>{label}</text></g>'
        a = doc(layer("one", "A"), layer("two", "B"))
        b = doc(layer("two", "B2"), layer("one", "A2"))
        changes = compare(a, b)["changes"]
        self.assertEqual([(r["before_uid"], r["after_uid"]) for r in changes],
                         [("T001", "T002"), ("T002", "T001")])
        self.assertEqual(len({r["layer_key"] for r in changes}), 2)
        self.assertEqual([r["layer_label"] for r in changes], ["shared · #one", "shared · #two"])

    def test_unkeyed_event_uses_layer_relative_owner(self):
        def layer(name, message):
            info = json.dumps({"type": "button", "message": message})
            return f"""<g class="{name}"><g data-info='{info}'/></g>"""
        a = doc(layer("day", "x"), layer("night", "x"))
        b = doc(layer("night", "x"), layer("day", "y"))
        row, = compare(a, b)["changes"]
        self.assertEqual((row["match"], row["layer_label"]), ("event_owner", "day"))
        self.assertEqual(row["changes"], [{"field": "data.message", "before": "x", "after": "y"}])

    def test_html_counts_and_tip_keys_are_scoped(self):
        a = doc(group("NORMAL"), group("DETECTING"))
        page = render_report(a.data, a.data, compare(a, a))
        data = page.split('<script type="application/json" id="data">', 1)[1]
        index = json.loads(data.split("</script>", 1)[0])[0]
        self.assertEqual(len(index["layers"]), 2)
        for layer in index["layers"]:
            self.assertEqual(layer["icons"]["lamp"]["n"], 1)
            self.assertEqual(layer["texts"], {"A": 1})
        self.assertEqual(len({(e["layer_key"], e["key"]) for e in index["events"]}), 2)

    def test_unlayered_svg_keeps_existing_matches(self):
        a = doc('<text x="1" y="2">A</text>')
        b = doc('<text x="1" y="2">B</text>')
        row, = compare(a, b)["changes"]
        self.assertEqual((row["kind"], row["layer_key"], row["layer_label"]),
                         ("modified", "", ""))


if __name__ == "__main__":
    unittest.main()
