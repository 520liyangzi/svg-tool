"""Tests for the SFP inventory and confirmed endpoint scope using temporary local inputs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from install_skill import BASE, install


class PortScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scripts = install(self.root / "test agent" / "skills") / "scripts"
        (self.scripts / "parse_sfp_mml_local.py").unlink(missing_ok=True)
        self.folder = self.root / "case"
        self.folder.mkdir()
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.demo = BASE / "examples" / "verify" / "otdr"
        self.sfp = self.folder / "sfp.json"
        self.optical = self.folder / "mml.txt"
        self.optical.write_bytes((self.demo / "input.mml.txt").read_bytes())
        self.rows = [dict(port=f"0-0-1-{pn}", wavelength=1331, supportOtdr=True) for pn in range(5)]
        self.rows += [dict(port="0-64-0-1", wavelength=1271, supportOtdr=False)]
        self.sfp.write_text(json.dumps(self.rows), encoding="utf-8")

    def draw(self, name="one.svg", left="0-0-1-2", right="0-64-0-1", wave=1271, bbp_wave=1331):
        svg = (self.demo / "actual.svg").read_text(encoding="utf-8")
        svg = svg.replace(">BBP</text>", f">BBP {left} {bbp_wave}nm</text>")
        label = "" if wave is None else f" {wave}nm"
        svg = svg.replace(">RRU</text>", f">RRU {right}{label}</text>")
        (self.folder / name).write_text(svg, encoding="utf-8")

    def call(self, *args, error=False, detail=False):
        env = dict(os.environ, TMPDIR=str(self.cache), TEMP=str(self.cache), TMP=str(self.cache))
        env.pop("PYTHONPATH", None)
        script = "verify_svg.py" if detail else "verify_case.py"
        result = subprocess.run([sys.executable, "-B", self.scripts / script, *args],
                                cwd=self.root, env=env, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr or result.stdout)
        self.assertLessEqual(len(result.stdout.encode()), 3800)
        return result.stderr if error else result.stdout

    @staticmethod
    def token(report):
        return report.splitlines()[0].split()[1]

    def test_named_inputs_bypass_classification_and_survive_resume(self):
        self.draw()
        sfp = self.folder / "optpath 测试.json"
        optical = self.folder / "sfp 测试.txt"
        # The explicit inputs have misleading names and both commands' markers.
        # The default sfp.json and mml.txt in setUp are also valid distractors.
        sfp.write_text(json.dumps({"ports": [self.rows[2], self.rows[5]], "uplinkNodes": []}),
                       encoding="utf-8")
        sample = self.optical.read_text(encoding="utf-8").replace("损耗过大", "选定故障")
        optical.write_text("备注：参考 DSP SFP\n" + sample, encoding="utf-8")
        (self.folder / "mixed.log").write_text("DSP SFP;\nDSP OPTPATHQUALITYDET;\n",
                                               encoding="utf-8")
        for sfp_arg, opt_arg in ((sfp.name, optical), (sfp, optical.name)):
            with self.subTest(sfp=sfp_arg, optpath=opt_arg):
                menu = self.call(self.folder, "--sfp", sfp_arg, "--optpath", opt_arg, "--inventory")
                self.assertIn('["P1","0-0-1-2",true,"1331"]', menu)
                self.assertIn('["P2","0-64-0-1",false,"1271"]', menu)
                self.assertNotIn("P3", menu)
                self.assertNotIn("选定故障", menu)
                report = self.call("--resume", self.token(menu), "--pair", "P1", "P2", "F1")
                self.assertIn('[2,"下行","连接器","选定故障",85,"-42.0","3.8"]', report)
                self.assertIn("[F1] OTDR one.svg", report)

    def test_named_inputs_reject_same_path_or_missing_file_without_fallback(self):
        message = self.call(self.folder, "--sfp", self.sfp.name, "--optpath", self.sfp, error=True)
        self.assertRegex(message, "同一|不同文件|不同的文件|相同")
        for sfp, optical in (("missing.txt", self.optical), (self.sfp, "missing.txt")):
            with self.subTest(sfp=sfp, optpath=optical):
                message = self.call(self.folder, "--sfp", sfp, "--optpath", optical, error=True)
                self.assertIn("missing.txt", message)
        self.assertFalse(list(self.cache.iterdir()))

    def test_five_support_one_selected_no_false_missing_or_rru_failure(self):
        self.draw()
        menu = self.call(self.folder)
        self.assertNotRegex(menu, "等待确认|询问|请确认|请提供")
        self.assertIn('["P6","0-64-0-1",false,"1271"]', menu)
        self.assertIn('["F1","one.svg"]', menu)
        for field in ("缺图", "下行链路", "发光异常", "唯一匹配", "波长不符"):
            self.assertNotIn(field, menu)
        report = self.call("--resume", self.token(menu), "--pair", "P3", "P6")
        self.assertIn("本次选择 1 个", report)
        self.assertIn('["0-0-1-2","0-64-0-1",["1331","1271"],["F1"],[]]', report)
        self.assertIn("下行链路", report)
        self.assertNotEqual(self.token(menu), self.token(report))
        for field in ("缺图", "不支持 OTDR", "0-0-1-0", "0-0-1-1", "0-0-1-3", "0-0-1-4"):
            self.assertNotIn(field, report)
        self.assertIn("端口清单", self.call("--resume", self.token(report),
                                           "--pair", "P3", "P6", error=True))

    def test_optional_pinned_file_stays_f2_and_other_diagrams_are_not_inspected(self):
        (self.folder / "a.svg").write_text("<broken", encoding="utf-8")
        self.draw("b.svg", right="0-64-0-2", wave=1291)
        menu = self.call(self.folder)
        self.assertNotIn("无法解析", menu)
        report = self.call("--resume", self.token(menu), "--pair", "P3", "P6", "F2")
        self.assertIn("[F2] OTDR b.svg", report)
        self.assertNotIn("a.svg", report)
        self.assertNotIn("无法解析", report)
        self.assertIn("RRU 端口不符，预期 0-64-0-1", report)
        self.assertIn("RRU 波长不符，预期 1271 nm", report)
        self.assertIn("0-64-0-2", report)
        token = self.token(report)
        self.assertIn("0-64-0-2", self.call("--details", token, "F2:N05", "--only", "texts",
                                          "--fields", "text", detail=True))
        self.assertIn("图号无效", self.call("--details", token, "F1:texts", detail=True, error=True))

    def test_single_drawing_cannot_redefine_confirmed_ports(self):
        self.draw(left="0-0-1-1", right="0-64-0-2")
        report = self.call(self.folder, "--pair", "0-0-1-2", "0-64-0-1")
        self.assertIn("BBP 端口不符，预期 0-0-1-2", report)
        self.assertIn("RRU 端口不符，预期 0-64-0-1", report)
        self.assertNotIn("缺图", report)
        self.assertNotIn("波长不符", report)

    def test_wrong_role_or_missing_ref_does_not_select_another_endpoint(self):
        self.draw()
        token = self.token(self.call(self.folder))
        for args in (("P3", "P3"), ("P30", "P6"), ("P3", "P6", "F9"),
                     ("P3", "P6", "--pair", "P6", "P1"),
                     ("P3", "P6", "F1", "--pair", "P2", "P5", "F1")):
            with self.subTest(args=args):
                self.call("--resume", token, "--pair", *args, error=True)
        self.sfp.write_text(json.dumps(list(reversed(self.rows))), encoding="utf-8")
        self.assertIn("已变化", self.call("--resume", token, "--pair", "P3", "P6", error=True))

    def test_bbp_only_never_infers_partner_from_actual(self):
        self.draw()
        report = self.call(self.folder, "--port", "P3")
        self.assertIn('["0-0-1-2",null,["1331",null],["F1"],[]]', report)
        self.assertNotIn("RRU 未确认", report)
        self.assertNotIn("RRU 波长不符", report)
        self.assertIn("下行链路", report)
        (self.folder / "a.svg").write_text("<broken", encoding="utf-8")
        pinned = self.call(self.folder, "--port", "P3", "F2")
        self.assertIn("[F2] OTDR one.svg", pinned)
        self.assertNotIn("a.svg", pinned)
        self.assertNotIn("无法解析", pinned)

    def test_rru_address_without_sfp_record_or_wavelength(self):
        self.sfp.unlink()
        raw = self.folder / "a.txt"
        header = ("DSP SFP;\nRETCODE = 0\n"
                  "柜号  框号  槽号  端口号  在位状态  波长(0.01纳米)  功能是否支持\n"
                  "0  0  4  0  在位  129100  光路质量探测功能:支持\n")
        self.draw(left="0-0-4-0", bbp_wave=1291, right="0-200-0-0", wave=None)
        for peer in ("", "0  200  0  0  在位  NULL  NULL\n"):
            with self.subTest(peer=peer):
                count = 2 if peer else 1
                raw.write_text(header + peer + f"(结果个数 = {count})\n", encoding="utf-8")
                menu = self.call(self.folder, "--sfp", raw.name, "--optpath", self.optical.name, "--inventory")
                self.assertIn('["P1","0-0-4-0",true,"1291"]', menu)
                report = self.call("--resume", self.token(menu), "--pair", "P1", "0-200-0-0")
                self.assertIn('["0-0-4-0","0-200-0-0",["1291",null],["F1"],[]]', report)
                drawing = next(json.loads(row) for row in report.splitlines() if row.startswith('["F1",'))
                self.assertEqual(drawing[3][:2], ["0-0-4-0", "1291"])
                self.assertEqual(drawing[4][:2], ["0-200-0-0", None])
                self.assertEqual(drawing[5], [])
                self.assertIn("下行链路", report)
        self.draw(left="0-0-4-0", bbp_wave=1291, right="0-200-0-1", wave=None)
        report = self.call(self.folder, "--pair", "P1", "0-200-0-0")
        self.assertIn("RRU 端口不符，预期 0-200-0-0", report)

    def test_known_rru_wavelength_still_requires_visible_label(self):
        self.draw(wave=None)
        report = self.call(self.folder, "--pair", "P3", "P6")
        self.assertIn("RRU 波长缺少可确认的标注", report)

    def test_u03_visible_null_is_distinct_from_a_missing_rru_label(self):
        peer = "0-200-0-0"
        self.draw(right=peer, wave=None)
        svg = self.folder / "one.svg"
        original = svg.read_text(encoding="utf-8")
        for separator, evidence_count in ((" ", 1), ('</text><text x="740" y="146">', 2)):
            with self.subTest(separator=separator):
                svg.write_text(original.replace(f"RRU {peer}</text>",
                                                f"RRU {peer}{separator}NULL</text>"),
                               encoding="utf-8")
                report = self.call(self.folder, "--pair", "P3", peer)
                drawing = next(json.loads(line) for line in report.splitlines() if line.startswith('["F1",'))
                self.assertEqual(drawing[4][:2], [peer, "NULL"])
                self.assertEqual(len(drawing[4][2]), evidence_count)
                self.assertEqual(drawing[5], [])

        self.sfp.write_text(json.dumps(self.rows + [
            dict(port=peer, wavelength=1271, supportOtdr=False)]), encoding="utf-8")
        report = self.call(self.folder, "--pair", "P3", peer)
        self.assertIn("RRU 波长不符，预期 1271 nm", report)

    def test_explicit_pairs_keep_their_own_file_even_when_swapped(self):
        self.draw("a.svg", left="0-0-1-0", right="0-0-1-3", wave=1331)
        self.draw("b.svg", left="0-0-1-1")
        token = self.token(self.call(self.folder))
        out = self.call("--resume", token, "--pair", "P1", "P4", "F2", "--pair", "P2", "P6", "F1")
        self.assertEqual(out.count("BBP 端口不符"), 2)
        self.assertEqual(out.count("RRU 端口不符"), 2)
        self.assertIn('["0-0-1-0","0-0-1-3",["1331","1331"],["F2"],[]]', out)
        self.assertIn('["0-0-1-1","0-64-0-1",["1331","1271"],["F1"],[]]', out)
        self.assertEqual(out.count("Nodes fields="), 1)


if __name__ == "__main__":
    unittest.main()
