"""Exercise the offline SVG summary and snapshot CLI using only public examples."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import html
from concurrent.futures import ThreadPoolExecutor

from install_skill import BASE, NAME, install


ENTRY = BASE / "skills" / NAME / "scripts" / "verify_svg.py"
EXAMPLES = BASE / "examples"
OTDR = EXAMPLES / "verify" / "otdr" / "actual.svg"
SHOW = "data.messageTipDesc.defaultShow"
ACTIVE = "data.toggleDesc.defaultActive"


class VerifySvgTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.cache = self.work / "隔离缓存"
        self.cache.mkdir()
        self.env = dict(os.environ, TMPDIR=str(self.cache), TEMP=str(self.cache),
                        TMP=str(self.cache))
        self.env.pop("PYTHONPATH", None)
        self.entry = ENTRY

    def invoke(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, "-B", self.entry, *args], env=self.env,
            cwd=BASE if self.entry == ENTRY else self.work,
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        if expected:
            self.assertIn("error", result.stderr.lower())
        return result.stdout

    def test_event_paths_are_discoverable_and_shorthand_preserves_the_real_path(self):
        inner = {"type": "button", "buttonDesc": {"buttonDesc": {"disable": False, "text": "探测"},
                 "action": {"type": "open", "dialogDesc": {"content": [
                     {"type": "table", "data": {"columns": [], "data": [{"status": "ALARM"}]}}]}}}}
        xml = self.work / "event.svg"
        xml.write_text('<svg><g data-info="' + html.escape(json.dumps([inner])) + '"/></svg>', encoding="utf-8")
        token, _ = self.summary(xml)
        paths = self.details(token, "--only", "events", "EV001", "--paths")["F1"]["events"]["EV001"]
        field = "data.buttonDesc.buttonDesc.disable"
        self.assertIn(field, paths)
        self.assertIn("tables[].path", paths)
        self.assertNotIn("ALARM", str(paths))
        row = self.details(token, "EV001", "--only", "events", "--fields",
                           "switch,disable,text,tables")["F1"]["events"]["EV001"]
        self.assertIs(row[field], False)
        self.assertEqual(row["data.buttonDesc.buttonDesc.text"], "探测")
        column = "data." + row["tables"][0]["path"] + ".data[].status"
        row = self.details(token, "EV001", "--only", "events", "--fields", column)["F1"]["events"]["EV001"]
        self.assertEqual(list(row.values()), [[{"status": "ALARM"}]])
        token, _ = self.summary(OTDR)
        row = self.details(token, "N02", "N05", "--only", "events", "--fields", "switch")["F1"]["events"]
        self.assertEqual(row["EV005"]["switch"], "S0")
        self.assertEqual(row["EV006"]["switch"], "A1")

    def test_invalid_event_trace_and_group_text_subtree(self):
        xml = self.work / "event.svg"
        xml.write_text('<svg><g id="BBP"><g data-info="secret-invalid"><g><text>发起探测</text></g></g>'
                       '<text>相邻</text></g></svg>', encoding="utf-8")
        token, summary = self.summary(xml)
        self.assertIn("bad_data_info → EV001 → G003", summary)
        self.assertNotIn("secret-invalid", summary)
        data = self.details(token, "EV001", "--only", "events", "--fields",
                            "owner,host.semantic,host.ancestor.semantic,host.sourceUid")["F1"]["events"]
        self.assertEqual(data["EV001"], {"owner": "G003", "host.semantic": "发起探测",
                                        "host.ancestor.semantic": "BBP", "host.sourceUid": "T001"})
        result = self.details(token, "G003", "--only", "texts", "--fields", "text")
        self.assertEqual(result["F1"]["texts"], {"T001": {"text": "发起探测"}})

    def summary(self, *args):
        header, _, body = self.invoke(*args).partition("\n")
        self.assertRegex(header, r"^SNAPSHOT \S+$")
        return header.split()[1], body

    def details(self, token, *args):
        def unique_keys(pairs):
            # json.loads would otherwise silently discard duplicate event IDs.
            record = dict(pairs)
            self.assertEqual(len(record), len(pairs), pairs)
            return record

        return json.loads(self.invoke("--details", token, *args), object_pairs_hook=unique_keys)

    def test_compact_summary_and_projected_batch_in_repo_and_standalone(self):
        installed = install(self.work / "本地 Agent" / "skills") / "scripts" / ENTRY.name
        for self.entry in (ENTRY, installed):
            with self.subTest(entry=self.entry):
                token, body = self.summary(OTDR, "--group", "G002")
                for item in ("[F1] OTDR", "BBP", "RRU", "发光异常", "损耗过大", "反射过强",
                             "N01", "N03", "N05"):
                    self.assertIn(item, body)
                self.assertNotIn("defaultShow", body)
                self.assertNotIn("defaultActive", body)
                self.assertLess(len(body.encode("utf-8")), OTDR.stat().st_size)

                result = self.details(token, "N01", "N03", "N05", "--only", "events",
                                      "--fields", f"{SHOW},{ACTIVE}")
                self.assertEqual(set(result), {"F1"})
                self.assertEqual(set(result["F1"]), {"events"})
                events = result["F1"]["events"]
                self.assertEqual(set(events), {f"EV{i:03}" for i in range(1, 7)})
                for i in range(1, 7):
                    row = events[f"EV{i:03}"]
                    field = SHOW if i % 2 else ACTIVE
                    self.assertEqual(set(row), {field})
                    self.assertIs(row[field], i in (1, 6))

    def test_default_otdr_keeps_marker_and_geometry_evidence(self):
        _, body = self.summary(OTDR)
        for item in ("EV001", "发光异常", "E001", "24,36,112,168",
                     "EV003", "损耗过大", "E005", "332,62,44,24",
                     "EV005", "反射过强", "E012", "684,36,112,168",
                     "EV001[S1]+EV002[A0]", "EV003[S0]+EV004[A0]", "EV005[S0]+EV006[A1]"):
            self.assertIn(item, body)

    def test_concurrent_rule_groups_share_one_unchanged_snapshot(self):
        self.entry = install(self.work / "skills") / "scripts" / ENTRY.name
        source = self.work / "parallel.svg"
        source.write_text(OTDR.read_text(encoding="utf-8").replace(
            "<svg ", '<svg style="background: #f7f8fc" ', 1), encoding="utf-8")
        token, _ = self.summary(source)
        snapshot, = self.cache.glob("*.json")
        before = snapshot.read_bytes()
        tasks = [("ROOT", "canvas", "style,viewBox"), ("N03", "icons", "state"),
                 ("N01", "texts", "text"), ("G006", "events", "owner,type,index")]

        def query(task):
            key, table, fields = task
            result = self.details(token, "F1:" + key, "--only", table, "--fields", fields,
                                  "--max-bytes", "3800")
            self.assertEqual(set(result["F1"]), {table})
            return result["F1"][table]

        with ThreadPoolExecutor(max_workers=4) as pool:
            canvas, elements, devices, events = pool.map(query, tasks)
        self.assertEqual(canvas["ROOT"], {"style": "background: #f7f8fc", "viewBox": "0 0 820 240"})
        self.assertEqual(elements["E007"]["state"], "active")
        self.assertEqual(devices["T001"]["text"], "BBP")
        self.assertEqual(events["EV003"], {"owner": "G006", "type": "messageTip", "index": 0})
        self.assertEqual(events["EV004"]["index"], 1)
        self.assertEqual(snapshot.read_bytes(), before)
        self.assertEqual(list(self.cache.iterdir()), [snapshot])

    def test_connector_caption_uses_visible_text_not_template_or_last_match(self):
        original = OTDR.read_text(encoding="utf-8")
        caption = '<text x="354" y="49">连接器</text>'
        combined = caption.replace("连接器", "合分波器或连接器")
        hidden = combined.replace("<text ", '<text display="none" ')
        path = self.work / "connector.svg"
        for template, replacement, expected in (
                ("connector", combined, "合分波器或连接器"),
                ("mux", caption, "连接器"),
                ("connector", caption + hidden, "连接器"),
                ("connector", hidden, None),
                ("mux", caption.replace("连接器", "1331"), None),
                ("connector", caption + combined, None)):
            with self.subTest(template=template, replacement=replacement):
                xml = original.replace(caption, replacement).replace(
                    'data-icon="connector_demo"', f'data-icon="{template}_demo"', 1)
                path.write_text(xml, encoding="utf-8")
                token, summary = self.summary(path)
                down = next(s for s in summary.splitlines() if s.startswith("下行链路"))
                node = self.details(token, "N03", "--only", "nodes",
                                    "--fields", "kind,captionId,title")["F1"]["nodes"]["N03"]
                self.assertEqual(node["kind"], template)
                if expected:
                    self.assertEqual(node["title"], expected)
                    self.assertEqual(node["captionId"], "T004")
                    self.assertIn(f"{expected}(损耗过大)[T004]", down)
                else:
                    self.assertIsNone(node["captionId"])
                    self.assertIn("名称待确认", down)
                    self.assertNotIn("连接器", down)
                if hidden in replacement:
                    self.assertIn("!=合分波器或连接器", summary)

    def test_non_boolean_switches_are_not_reported_as_false(self):
        xml = OTDR.read_text(encoding="utf-8")
        path = self.work / "switches.svg"
        path.write_text(xml.replace('"defaultShow":true', '"defaultShow":"false"')
                        .replace('"defaultActive":false', '"defaultActive":0'), encoding="utf-8")
        _, body = self.summary(path)
        self.assertIn("EV001[S?]+EV002[A?]", body)

    def test_projected_output_never_returns_a_broken_json_fragment(self):
        output = self.invoke(OTDR, "--max-bytes", "512")
        self.assertLessEqual(len(output.encode()), 512)
        self.assertIn("PARTIAL", output)
        token = output.splitlines()[0].split()[1]
        too_large = self.details(token, "events", "--max-bytes", "512")
        self.assertFalse(too_large["complete"])
        self.assertEqual(too_large["page"], 1)
        self.assertTrue(too_large["items"])
        self.assertTrue(too_large["next"])
        small = self.details(token, "EV001", "--only", "events", "--fields", SHOW, "--max-bytes", "512")
        self.assertIs(small["F1"]["events"]["EV001"][SHOW], True)

    def test_large_tip_is_bounded_in_summary_but_intact_in_snapshot(self):
        field = "data.messageTipDesc.text"
        tip = "超长提示" * 6000
        for sample, original, mode in ((OTDR, "发光异常", "OTDR"),
                                       (EXAMPLES / "after.svg", "合并损耗 2.36 dB", "GENERIC")):
            with self.subTest(mode=mode):
                path = self.work / sample.name
                xml = sample.read_text(encoding="utf-8").replace(original, tip, 1)
                path.write_text(xml, encoding="utf-8")
                token, body = self.summary(path)
                self.assertLessEqual(len(f"SNAPSHOT {token}\n{body}".encode("utf-8")), 3800)
                self.assertIn(f"[F1] {mode}", body)
                self.assertIn("PARTIAL", body)
                result = self.details(token, "EV001", "--only", "events", "--fields", field)
                self.assertEqual(result["F1"]["events"]["EV001"][field], tip)

    def test_summary_budget_is_shared_by_all_files_and_snapshot_header(self):
        files = (OTDR, EXAMPLES / "after.svg", EXAMPLES / "before.svg")
        output = self.invoke(*files)
        self.assertTrue(output.startswith("SNAPSHOT "))
        self.assertLessEqual(len(output.encode("utf-8")), 3800)
        self.assertIn("PARTIAL", output)
        full = self.invoke(*files, "--full", "--no-cache")
        self.assertGreater(len(full.encode("utf-8")), 3800)
        self.assertIn("[F3] GENERIC", full)

    def test_full_event_records_and_overlapping_selectors(self):
        token, _ = self.summary(OTDR)
        events = self.details(token, "N01", "EV001")["F1"]["events"]
        self.assertEqual(set(events), {"EV001", "EV002"})
        self.assertEqual(events["EV001"]["data"]["id"], "down_bbp")
        self.assertIs(events["EV001"]["data"]["messageTipDesc"]["defaultShow"], True)
        self.assertIs(events["EV002"]["data"]["toggleDesc"]["defaultActive"], False)
        self.assertEqual(events["EV001"]["owner"], "G003")
        self.invoke("--details", token, "N01", "N99", expected=2)

    def test_same_filename_and_ids_in_two_files_require_qualified_selectors(self):
        second = self.work / OTDR.name
        second.write_text(OTDR.read_text(encoding="utf-8").replace(
            '"defaultShow":true', '"defaultShow":false'), encoding="utf-8")
        token, body = self.summary(OTDR, second)
        self.assertIn("[F1] OTDR", body)
        self.assertIn("[F2] OTDR", body)
        for selector in ("N01", "EV001"):
            self.invoke("--details", token, selector, expected=2)
        result = self.details(token, "F1:N01", "F2:EV001", "--only", "events",
                              "--fields", SHOW)
        self.assertIs(result["F1"]["events"]["EV001"][SHOW], True)
        self.assertIs(result["F2"]["events"]["EV001"][SHOW], False)
        self.assertEqual(set(result["F2"]["events"]), {"EV001"})

    def test_modified_source_invalidates_snapshot(self):
        source = self.work / "临时 光路.svg"
        source.write_bytes(OTDR.read_bytes())
        token, _ = self.summary(source)
        source.write_bytes(source.read_bytes() + b"\n")
        self.invoke("--details", token, "EV001", expected=2)

    def test_generic_fallback_and_scoped_original_event_ids(self):
        layers = EXAMPLES / "layers.svg"
        token, body = self.summary(layers, "--group", "DETECTING")
        for item in ("[F1] GENERIC", "fields", "rows", "正在检测", "EV002"):
            self.assertIn(item, body)
        self.assertNotIn("链路正常", body)
        self.assertNotIn("EV001", body)
        event = self.details(token, "EV002")["F1"]["events"]["EV002"]
        self.assertIn("正在检测", event["data"]["messageTipDesc"]["text"])
        self.invoke("--details", token, "EV001", expected=2)
        self.invoke(layers, "--group", "mux", expected=2)

    def test_no_cache_mixed_input(self):
        body = self.invoke(OTDR, EXAMPLES / "after.svg", "--no-cache")
        self.assertIn("[F1] OTDR", body)
        self.assertIn("[F2] GENERIC", body)
        self.assertIn("合并损耗 2.36 dB", body)
        self.assertNotIn("SNAPSHOT ", body)
        self.assertFalse(any(p.is_file() for p in self.cache.rglob("*")))

    def test_route_headlines_do_not_repeat_shared_endpoint_faults(self):
        body = self.invoke(OTDR, "--no-cache")
        down, up = [ln for ln in body.splitlines() if ln.startswith(("下行链路","上行链路"))]
        self.assertIn("BBP(发光异常)", down)
        self.assertNotIn("反射过强", down)
        self.assertIn("RRU(反射过强)", up)
        self.assertNotIn("发光异常", up)
        self.assertIn("marker-mid=url(#arrow)", body)

    def test_mixed_dialog_content_does_not_leak_into_snapshot_or_fallback(self):
        content = []
        for header, text in [("上一次下行表", "secret1"), ("本次下行 ->", "fresh"),
                             ("Previous Uplink", "secret2")]:
            row = {"otdrDetailType":{"value":text}, "otdrDetailPosition":{"value":"12"}}
            content.extend([dict(type="text", data=header),
                            dict(type="table", data={"columns":[{"key":"otdrDetailPosition"}],
                                                     "data":[row]})])
        button = {"type":"button","buttonDesc":{"title":"诊断详情",
                  "action":{"dialogDesc":{"content":content}, "previousUplinkNodes":["secret3"]}}}
        payload = html.escape(json.dumps(button, ensure_ascii=False), quote=True)
        for sample in (OTDR, EXAMPLES / "after.svg"):
            path = self.work / sample.name
            xml = sample.read_text(encoding="utf-8").replace("<svg ", f'<svg data-info="{payload}" ', 1)
            path.write_text(xml, encoding="utf-8")
            token, body = self.summary(path)
            self.assertIn("fresh", body)
            details = self.invoke("--details", token, "EV001", "diagnostics")
            self.assertIn("fresh", details)
            cache, = self.cache.glob(f"*{token}*.json")
            for output in (body, details, cache.read_text(encoding="utf-8")):
                self.assertNotRegex(output, "secret|Previous|previousUplinkNodes|上一次")

    def test_installed_verifier_recovers_markup_without_losing_event_bindings(self):
        self.entry = install(self.work / "skills") / "scripts" / ENTRY.name
        xml = OTDR.read_text(encoding="utf-8")
        icon = json.dumps('<svg data-icon="fault_tip" width="20" height="20"/>')
        escaped = html.escape(icon.replace(r'\"', r'\\"'))
        path = self.work / "export.svg"
        path.write_text(xml.replace('"defaultShow":true', '"icon":'+escaped+',"defaultShow":true'),
                        encoding="utf-8")
        token, body = self.summary(path)
        self.assertIn('"recovered_data_info":1', body)
        self.assertIn("EV001[S1]+EV002[A0] down_bbp 发光异常/同键", body)
        self.assertNotIn("bad_data_info", body)
        data = self.details(token, "EV001", "--only", "events", "--fields",
                            "recovered,data.messageTipDesc.icon.data-icon")
        self.assertEqual(data["F1"]["events"]["EV001"],
                         {"recovered":True, "data.messageTipDesc.icon.data-icon":"fault_tip"})

    def test_unrecoverable_attribute_cannot_bypass_dialog_filter(self):
        path = self.work / "truncated.svg"
        broken = html.escape('{"type":"button","previousDownlinkNodes":["private-row"]')
        xml = OTDR.read_text(encoding="utf-8").replace("<svg ", f'<svg data-info="{broken}" ', 1)
        path.write_text(xml, encoding="utf-8")
        token, body = self.summary(path)
        self.assertIn("bad_data_info", body)
        cache, = self.cache.glob(f"*{token}*.json")
        self.assertNotIn("private-row", cache.read_text(encoding="utf-8"))

    def test_expired_snapshot_and_read_only_batch(self):
        token, _ = self.summary(OTDR)
        cache, = self.cache.glob(f"*{token}*.json")
        saved = json.loads(cache.read_text(encoding="utf-8"))
        saved["created"] = 1
        cache.write_text(json.dumps(saved), encoding="utf-8")
        self.invoke("--details", token, "N01", expected=2)
        self.assertFalse(cache.exists())
        result = self.invoke(OTDR, "--select", "N01,N05", "--only", "events",
                             "--fields", "data.id")
        self.assertEqual(set(json.loads(result)["F1"]["events"]), {"EV001","EV002","EV005","EV006"})
        self.assertFalse(list(self.cache.iterdir()))

    def test_one_parse_per_input_and_none_for_details(self):
        # Instrument both route and generic paths in an isolated Python interpreter.
        probe = """
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import verify_svg as v
assert "inspector" not in sys.modules
import scan
source = scan.Source
with patch.object(scan, 'Source', wraps=source) as original:
    summaries, records = v.inspect_files(sys.argv[2:], None)
    assert original.call_count == 2
    token = v.save_snapshot(records)
    with patch.object(scan, 'Inspector', side_effect=AssertionError('reparse')):
        batch = v.details(v.load_snapshot(token), ['F1:N01','F1:N03','F2:EV001'])
        assert len(batch['F1']['events']) == 4 and 'EV001' in batch['F2']['events']
    assert original.call_count == 2
"""
        result = subprocess.run([sys.executable, "-B", "-c", probe, ENTRY.parent, OTDR,
                                 EXAMPLES / "after.svg"], cwd=self.work, env=self.env,
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
