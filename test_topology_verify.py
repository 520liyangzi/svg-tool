"""Exercise the repository and standalone versions without uploading user data."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from install_skill import BASE, MODULES, NAME, RESOURCES, install


class TopologyVerifyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.portable = install(self.work / "本地 Agent" / "skills")
        self.scan = self.portable / "scripts" / "scan.py"
        self.cli = self.portable / "scripts" / "svg_tool.py"
        self.examples = BASE / "examples"

    def invoke(self, entry, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", str(entry), *args], cwd=self.work,
                                encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        return json.loads(result.stdout if not expected else result.stderr)

    def test_only_required_files_and_no_overwrite(self):
        files = {p.relative_to(self.portable).as_posix() for p in self.portable.rglob("*") if p.is_file()}
        required = set(RESOURCES) | {"scripts/" + f for f in MODULES}
        self.assertIn("scripts/parse_sfp_mml.py", required)
        self.assertIn(files, (required, required | {"scripts/parse_sfp_mml_local.py"}))
        note = self.portable / "SKILL.md"
        note.write_text("my copy", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            install(self.portable.parent)
        self.assertEqual(note.read_text(encoding="utf-8"), "my copy")

    def test_same_evidence_for_installed_and_repo(self):
        source = self.examples / "layers.svg"
        args = [source, "--group", "DETECTING", "--limit", "1"]
        scoped = self.invoke(self.scan, *args)
        self.assertEqual(scoped, self.invoke(BASE / "skills" / NAME / "scripts" / "scan.py", *args))
        self.assertEqual(scoped["scope"]["label"], "otdr-detect DETECTING")
        self.assertEqual(scoped["icons"]["next_offset"], 1)
        self.assertNotIn("链路正常", str(scoped))
        event = scoped["events"]["items"][0]
        detail = self.invoke(self.cli, "detail", source, "--id", event["uid"])
        self.assertEqual(event["owner"], detail["owner"])
        self.assertIn("正在检测", detail["data"]["messageTipDesc"]["text"])

    def test_long_labels_and_page_boundaries(self):
        data = '<svg>' + ''.join(f'<text>{i}{"文"*170}</text>' for i in range(23)) + '</svg>'
        source = self.work / "多页 记录.zip"
        with zipfile.ZipFile(source, "w") as z:
            z.writestr("demo.svg", data.encode())
        page = self.invoke(self.scan, source)["texts"]
        self.assertEqual(page["total"], 23)
        self.assertEqual(page["items"][0]["truncated"], ["text"])
        more = self.invoke(self.cli, "texts", source, "--offset", str(page["next_offset"]),
                           "--fields", "uid,text")
        self.assertEqual(more["returned"], 15)
        self.assertEqual(more["items"][0], dict(uid="T009", text="8"+"文"*170))
        self.assertFalse(more["more"])

    def test_batch_joins_inherited_events_beyond_preview(self):
        source = self.work / "many.svg"
        items = []
        for i in range(12):
            obj = dict(type="messageTip", id=f"p{i}", messageTipDesc={"text": f"{i}" + "长"*180})
            payload = json.dumps([obj, dict(type="toggle", groupId=f"p{i}")], ensure_ascii=False)
            items.append(f"""<g data-instance-id="p{i}" data-info='{payload}'>
                          <g class="static"><svg data-icon="p" width="5" height="5"/></g>
                          <text>{i}</text></g>""")
        source.write_text("<svg>" + "".join(items) + "</svg>", encoding="utf-8")
        result = self.invoke(self.scan, source, "--batch")
        self.assertEqual(result, self.invoke(BASE / "skills" / NAME / "scripts" / "scan.py",
                                             source, "--batch"))
        self.assertTrue(result["complete"])
        def last_row(section, index=-1):
            table = result["tables"][section]
            self.assertEqual(table["total"], len(table["rows"]))
            return dict(zip(table["fields"], table["rows"][index]))
        icon = last_row("icons")
        self.assertEqual(icon["instance"], "p11")
        self.assertEqual(icon["events"], ["EV023", "EV024"])
        tip = last_row("events", -2)
        self.assertEqual(tip["owner"], last_row("groups")["parent"])
        self.assertEqual(tip["data"]["messageTipDesc"]["text"], "11" + "长"*180)
        self.assertEqual(last_row("events")["index"], 1)
        self.assertEqual(last_row("texts")["text"], "11")

    def test_batch_obeys_scope_and_uses_original_uids(self):
        source = self.examples / "layers.svg"
        result = self.invoke(self.scan, source, "--batch", "--group", "DETECTING")
        self.assertTrue(result["complete"])
        self.assertEqual(result["scope"]["label"], "otdr-detect DETECTING")
        self.assertNotIn("链路正常", str(result))
        table = result["tables"]["events"]
        event = dict(zip(table["fields"], table["rows"][0]))
        detail = self.invoke(self.cli, "detail", source, "--id", event["uid"])
        self.assertEqual(event["data"], detail["data"])
        self.assertEqual(event["owner"], detail["owner"])

    def test_batch_large_row_is_deferred_without_losing_the_following_table(self):
        source = self.work / "large.svg"
        label = "文"*24000
        source.write_text(f"<svg><text>{label}</text><line x1='1' x2='2'/></svg>",
                          encoding="utf-8")
        result = self.invoke(self.scan, source, "--batch")
        self.assertFalse(result["complete"])
        texts = result["tables"]["texts"]
        self.assertEqual(texts["total"], 1)
        self.assertEqual(texts["rows"], [])
        self.assertEqual(texts["next_offset"], 0)
        self.assertEqual(len(result["tables"]["links"]["rows"]), 1)
        more = self.invoke(self.cli, "texts", source, "--offset", str(texts["next_offset"]),
                           "--fields", ",".join(texts["fields"]))
        self.assertEqual(more["items"][0]["text"], label)
        self.assertFalse(more["more"])

    def test_example_losses_are_distinct(self):
        rules_input = json.loads((self.examples / "verify" / "input.json").read_text(encoding="utf-8"))
        mml = (self.examples / "verify" / "result.mml.txt").read_text(encoding="utf-8")
        port = rules_input["ports"][0]
        self.assertIn(f'{port["id"]} P1 YES {port["pointLossDb"]}', " ".join(mml.split()))
        expected = f'单点损耗 {port["pointLossDb"]:.2f} dB'
        for name in ("before.svg", "after.svg"):
            svg = self.examples / name
            rows = self.invoke(self.scan, svg)["events"]["items"]
            tip, = [row for row in rows if row["type"] == "messageTip"]
            value = self.invoke(self.cli, "detail", svg, "--id", tip["uid"])
            self.assertEqual(value["data"]["id"], port["id"])
            self.assertEqual(value["data"]["messageTipDesc"]["text"] == expected, name == "before.svg")

    def test_no_success_when_ambiguous_or_invalid(self):
        error = self.invoke(self.scan, self.examples / "layers.svg", "--group", "mux", expected=2)
        self.assertIn("2 个分组", error["error"])
        broken = self.work / "broken.svg"
        broken.write_text("<svg><g>", encoding="utf-8")
        self.assertTrue(self.invoke(self.scan, broken, expected=2)["error"])


if __name__ == "__main__":
    unittest.main()
