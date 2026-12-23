"""End-to-end checks for lossless field selection across bounded detail pages."""
import html
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from install_skill import install
from test_verify_svg import ENTRY, OTDR


class DetailPageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.env = dict(os.environ, TMPDIR=temp.name, TMP=temp.name, TEMP=temp.name)
        self.env.pop("PYTHONPATH", None)
        self.entry = ENTRY
        self.source = self.work / "合成.svg"
        self.xml = OTDR.read_text(encoding="utf-8")

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-B", self.entry, *args], cwd=self.work,
                           env=self.env, capture_output=True)
        self.assertEqual(p.returncode, code, p.stderr)
        return p.stdout

    def collect(self, limit, *args):
        result = {}

        def add(path, value, start=None):
            if isinstance(value, dict) and value:
                for key, child in value.items():
                    add([*path, key], child)
                return
            node = result
            for key in path[:-1]:
                node = node.setdefault(key, {})
            key = path[-1]
            if start is None:
                self.assertNotIn(key, node)
                node[key] = value
            else:
                self.assertEqual(start, len(node.setdefault(key, "")))
                node[key] += value

        raw = self.cli(*args, "--max-bytes", str(limit))
        total = json.loads(raw)["pages"]
        self.assertGreater(total, 1)
        for i in range(1, total + 1):
            self.assertLessEqual(len(raw), limit)
            self.assertNotIn(b"UNSELECTED", raw)
            page = json.loads(raw)
            self.assertEqual((page["page"], page["pages"]), (i, total))
            self.assertIs(page["complete"], i == total)
            self.assertTrue(page["items"])
            for item in page["items"]:
                add(item["path"], item["value"], item.get("start"))
            if i < total:
                self.assertTrue(page["next"])
                raw = self.cli("--next", page["next"])
            else:
                self.assertIsNone(page["next"])
        return result

    def test_mixed_group_and_table_still_returns_evidence_on_every_page(self):
        self.source.write_text("<svg><g><text>组内</text></g>" +
                               "".join(f"<text>外部文字{i}</text>" for i in range(100)) +
                               "</svg>", encoding="utf-8")
        token = self.cli(self.source).split()[1].decode()
        data = self.collect(512, "--details", token, "G002", "texts", "--only",
                            "groups,texts", "--fields", "text,group.label")["F1"]
        self.assertIn("G002", data["groups"])
        self.assertEqual(len(data["texts"]), 101)
        self.assertEqual(data["texts"]["T101"]["text"], "外部文字99")

    def test_single_oversized_ev003_string_is_lossless(self):
        tip = '超长😀"引号"\n' * 625
        payload = html.escape(json.dumps(tip, ensure_ascii=False))
        self.source.write_text(self.xml.replace('"损耗过大"', payload + ',"extra":"UNSELECTED"'),
                               encoding="utf-8")
        token = self.cli(self.source).split()[1].decode()
        field = "data.messageTipDesc.text"
        result = self.collect(3800, "--details", token, "EV003", "--only", "events", "--fields", field)
        self.assertEqual(result, {"F1": {"events": {"EV003": {field: tip}}}})

    def test_installed_multiple_files_and_overlapping_selectors(self):
        self.entry = install(self.work / "skills") / "scripts" / ENTRY.name
        self.source.write_text(self.xml.replace("down_connector", "other_connector")
                               .replace("损耗过大", "UNSELECTED"), encoding="utf-8")
        token = self.cli(OTDR, self.source).split()[1].decode()
        args = ("--details", token, "F1:N03", "F1:EV003", "F1:N01", "F2:N05", "F2:N03",
                "F2:EV003", "--only", "events", "--fields",
                "owner,data.id,data.toggleDesc.filterValue,data.messageTipDesc.defaultShow")
        expected = json.loads(self.cli(*args))
        self.assertEqual(expected["F1"]["events"]["EV003"]["data.id"], "down_connector")
        self.assertEqual(expected["F2"]["events"]["EV003"]["data.id"], "other_connector")
        self.assertEqual(self.collect(512, *args), expected)

    def test_change_after_first_page_invalidates_continuation(self):
        self.source.write_text(self.xml, encoding="utf-8")
        token = self.cli(self.source).split()[1].decode()
        first = self.cli("--details", token, "events", "--only", "events", "--fields",
                         "owner,type,key,label,data.id,data.toggleDesc.filterValue", "--max-bytes", "512")
        self.source.write_text(self.xml + "\n", encoding="utf-8")
        self.cli("--next", json.loads(first)["next"], code=2)

    def test_column_projection_stream_and_stateless_pages(self):
        rows = [{"otdrDetailPosition": {"value": str(i)}, "otdrLoss": {"value": "UNSELECTED"},
                 "otdrDetailStatus": {"value": "异常" if i == 179 else "正常"}} for i in range(180)]
        table = dict(columns=[dict(key="otdrDetailPosition")], data=rows)
        dialog = dict(content=[dict(type="table", data=table)])
        button = dict(type="button", buttonDesc=dict(action=dict(dialogDesc=dialog)))
        payload = html.escape(json.dumps(button, ensure_ascii=False))
        self.source.write_text(self.xml.replace("<svg ", f'<svg data-info="{payload}" ', 1),
                               encoding="utf-8")
        args = (self.source, "--select", "D01", "--only", "diagnostics",
                "--fields", "rows[].position,rows[].status", "--max-bytes", "3800")
        stream = self.cli(*args, "--all-pages").splitlines(keepends=True)
        self.assertGreater(len(stream), 1)
        output = []
        for number, raw in enumerate(stream, 1):
            self.assertLessEqual(len(raw), 3800)
            self.assertNotIn(b"UNSELECTED", raw)
            self.assertEqual(raw, self.cli(*args, "--page", str(number)))
            page = json.loads(raw)
            self.assertEqual(page["next"], number+1 if number < len(stream) else None)
            for part in page["items"]:
                self.assertEqual(part["path"], ["F1", "diagnostics", "D01", "rows"])
                self.assertEqual(part["start"], len(output))
                output.extend(part["value"])
        self.assertEqual(output, [{"position": i, "status": "异常" if i == 179 else "正常"}
                                  for i in range(180)])
        self.cli(*args, "--page", "0", code=2)
        self.cli(*args, "--page", str(len(stream)+1), code=2)
        self.assertEqual(list(self.work.iterdir()), [self.source])

        token = self.cli(self.source).split()[1].decode()
        args = ("--details", token, "D01", "--only", "diagnostics",
                "--fields", "direction,rows[].position,rows[].status", "--max-bytes", "3800")
        first = json.loads(self.cli(*args))
        self.assertEqual(first["pages"], 2)
        self.assertIn("direction", first["items"][0]["value"])
        last = json.loads(self.cli("--next", first["next"]))
        self.assertIsNone(last["next"])
        self.assertEqual([row for item in first["items"] + last["items"] if "start" in item
                          for row in item["value"]], output)

    def test_no_cache_details_continue_by_number_without_creating_a_page_file(self):
        token = self.cli(OTDR).split()[1].decode()
        args = ("--details", token, "events", "--only", "events", "--fields",
                "owner,type,key,label,data.id,data.toggleDesc.filterValue", "--max-bytes", "512")
        pages = self.cli(*args, "--all-pages").splitlines(keepends=True)
        self.assertGreater(len(pages), 1)
        first = self.cli(*args, "--no-cache")
        self.assertEqual(first, pages[0])
        self.assertEqual(json.loads(first)["next"], 2)
        self.assertEqual(self.cli(*args, "--page", "2"), pages[1])
        self.assertFalse(list(self.work.glob("*.pages")))

    def test_invalid_cursor_and_expired_query(self):
        token = self.cli(OTDR).split()[1].decode()
        first = self.cli("--details", token, "events", "--only", "events", "--max-bytes", "512")
        cursor = json.loads(first)["next"]
        key = cursor.split(".")[0]
        for invalid in ("../bad", key+".1", key+".999999999", token+".2"):
            self.cli("--next", invalid, code=2)
        self.cli("--next", cursor, "--max-bytes", "1024", code=2)
        path, = self.work.glob("*.pages")
        header, data = path.read_bytes().split(b"\n", 1)
        meta = json.loads(header)
        parent, = self.work.glob("*.json")
        self.assertEqual(meta["created"], json.loads(parent.read_bytes())["created"])
        meta["created"] = 1
        path.write_bytes(json.dumps(meta).encode() + b"\n" + data)
        self.cli("--next", cursor, code=2)


if __name__ == "__main__":
    unittest.main()
