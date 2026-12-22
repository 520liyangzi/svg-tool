"""Exercise the offline SVG summary and snapshot CLI using only public examples."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import html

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
