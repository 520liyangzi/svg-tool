"""Exercise event ownership in synthetic SVGs without reading any case files."""
import json
import sys
import unittest
from unittest.mock import patch

from install_skill import BASE, NAME


SCRIPTS = BASE / "skills" / NAME / "scripts"
with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    from event_hosts import attach_hosts
    from otdr_routes import restrict_dialogs
    from scan import Inspector, Source, scope_data
    from verify_svg import capture, select_tables


def parse(body, *, root="", scope=None, nodes=None):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" {root}>{body}</svg>'
    doc = Inspector(Source.from_bytes("test.svg", svg.encode()))
    data = scope_data(doc, scope) if scope else doc.data
    restrict_dialogs(data)
    graph = dict(nodes=nodes, icons={}, diagnostics=[]) if nodes else None
    return capture(doc, data, graph)


class HostTests(unittest.TestCase):
    def test_unnamed_invalid_event_has_drawn_evidence_and_exact_check(self):
        body = """
        <g class="otdr-detect NORMAL"><g id="BBP">
          <g data-info='{"type":"button"}'><text>其他按钮</text></g>
          <g data-info='{"type":"messageTip"}'/>
          <g data-info='{"type":"toggle"}'/>
          <g data-info='{"type":"button"}'/>
          <g><g class="static">
            <g data-info='{"previousDownlinkNodes":["private-row"]'>
              <svg data-icon="detect_bbp"/>
              <text><tspan>BBP</tspan> 探测</text>
              <g data-info='{"type":"button"}'>
                <title>另一个按钮</title><text>另一个按钮</text><rect data-icon="other"/>
              </g>
            </g>
          </g></g>
        </g></g>"""
        tables = parse(body, nodes={"N03": {"events": ["EV005"]}})
        event = tables["events"]["EV005"]
        host = event["host"]
        check = next(c for c in tables["checks"].values() if c["code"] == "bad_data_info")
        self.assertEqual((check["event"], check["owner"], check["path"]),
                         ("EV005", "G010", host["path"]))
        self.assertEqual((host["owner"], host["tag"], host["parent"]), ("G010", "g", "G009"))
        self.assertEqual((host["ancestor"]["uid"], host["ancestor"]["semantic"]), ("G003", "BBP"))
        self.assertEqual((host["layer"], host["layer_label"]), ("G002", "otdr-detect NORMAL"))
        self.assertEqual((host["source"], host["semantic"], host["sourceUid"]),
                         ("text", "BBP 探测", "T002"))
        self.assertEqual(host["nodes"], ["N03"])
        self.assertEqual(host["icons"], [{"uid": "E001", "dataIcon": "detect_bbp", "hidden": False}])
        self.assertEqual(host["texts"], [{"uid": "T002", "text": "BBP 探测", "hidden": False}])
        self.assertNotRegex(json.dumps(host, ensure_ascii=False), "其他按钮|另一个按钮|other")
        self.assertNotRegex(json.dumps(tables), "private-row|previousDownlinkNodes")
        selected = select_tables(tables, {"EV005"}, ["events"], ["host.semantic", "host.icons[].uid"])
        self.assertEqual(selected["events"]["EV005"],
                         {"host.semantic": "BBP 探测", "host.icons": [{"uid": "E001"}]})
        scoped = parse(body, scope="G010")["events"]["EV005"]["host"]
        self.assertEqual(scoped["semantic"], host["semantic"])
        self.assertNotIn("ancestor", scoped)

    def test_no_geometry_siblings_payload_or_root_contents_as_identity(self):
        body = """
        <title>OTDR 总图</title>
        <g id="rru"><text x="90" y="10">RRU 探测</text></g>
        <g transform="translate(90,10)" data-info="bad"><path d="M0 0L1 1Z"/></g>
        <g data-info='{"type":"button","buttonDesc":{"title":"诊断"}}'/>
        <g data-info="bad"><text display="none">隐藏按钮</text></g>"""
        tables = parse(body, root='data-info="bad"')
        hosts = [event["host"] for event in tables["events"].values()]
        for host in hosts:
            self.assertEqual((host["semantic"], host["source"]), (None, "unknown"))
            self.assertNotRegex(json.dumps(host), "rru|transform|translate|bbox|anchor")
        self.assertEqual((hosts[0]["texts"], hosts[0]["icons"]), ([], []))
        self.assertEqual(hosts[2]["buttonTitle"], "诊断")
        self.assertTrue(hosts[3]["texts"][0]["hidden"])
        self.assertEqual([c["event"] for c in tables["checks"].values() if c["code"] == "bad_data_info"],
                         ["EV001", "EV002", "EV004"])
        tables["checks"]["C099"] = dict(code="bad_data_info", path=hosts[1]["path"] + "/path[1]")
        attach_hosts(tables)
        self.assertNotIn("event", tables["checks"]["C099"])

    def test_owner_categories_ancestor_titles_and_declared_icon_only(self):
        body = """
        <defs><symbol id="ref" data-icon="remote"/></defs>
        <g id="bbp" class="device" data-info="bad"><title>BBP 端点</title></g>
        <g data-icon="port" data-info="bad"/>
        <text data-info="bad">重试</text>
        <path class="trace" d="M0 0 L1 1" stroke="red" data-info="bad"/>
        <rect data-info="bad"><title>重置</title></rect>
        <g data-info="bad"><g><title>检测</title></g></g>
        <use href="#ref" data-info="bad"/>
        <g data-info="bad"><svg data-icon="local"/></g>
        <a data-name="下载" data-info="bad"/>"""
        tables = parse(body)
        hosts = [event["host"] for event in tables["events"].values()]
        self.assertEqual([(h["source"], h["semantic"]) for h in hosts], [
            ("id", "bbp"), ("data-icon", "port"), ("text", "重试"),
            ("class", "trace"), ("title", "重置"), ("title", "检测"),
            ("unknown", None), ("data-icon", "local"), ("data-name", "下载")])
        self.assertEqual((hosts[0]["title"], hosts[0]["class"]), ("BBP 端点", "device"))
        self.assertEqual(hosts[1]["owner"], hosts[1]["icons"][0]["uid"])
        self.assertIsNone(hosts[6]["icons"][0]["dataIcon"])
        self.assertEqual(hosts[7]["sourceUid"], hosts[7]["icons"][0]["uid"])

    def test_shared_owner_has_separate_action_titles_and_node_ids(self):
        tables = parse("""
        <g data-info='[{"type":"button","buttonDesc":{"title":"开始"}},
                       {"type":"button","buttonDesc":{"buttonDesc":{"title":"结束"}}}]'>
            <text>探测</text>
        </g>""", nodes={"N01": {"events": ["EV001"]}, "N02": {"events": ["EV002"]}})
        first, second = [e["host"] for e in tables["events"].values()]
        self.assertEqual((first["buttonTitle"], first["nodes"]), ("开始", ["N01"]))
        self.assertEqual((second["buttonTitle"], second["nodes"]), ("结束", ["N02"]))
        self.assertEqual(first["semantic"], second["semantic"])

    def test_ambiguous_and_long_previews_are_not_confirmed_labels(self):
        body = ('<g data-info="bad"><text>开始</text><text>结束</text></g>'
                '<g data-info="bad"><text>' + '甲' * 8000 + '</text></g>'
                '<g data-info="bad">' + '<text>同名</text>' * 32 + '<text>异名</text></g>')
        hosts = [e["host"] for e in parse(body)["events"].values()]
        self.assertTrue(all(h["source"] == "unknown" for h in hosts))
        self.assertLess(len(hosts[1]["texts"][0]["text"]), 200)
        self.assertEqual(len(hosts[2]["texts"]) + hosts[2]["omitted"]["texts"], 33)


if __name__ == "__main__":
    unittest.main()
