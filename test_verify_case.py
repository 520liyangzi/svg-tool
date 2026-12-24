"""One directory, two synthetic replies and public SVG fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from install_skill import BASE, NAME, install
from test_baseline_chain import line as baseline_line


SCRIPTS = BASE / "skills" / NAME / "scripts"
DEMO = BASE / "examples" / "verify" / "otdr"


def pairs(*ports):
    return [arg for i in ports for arg in ("--pair", f"0-0-1-{i}", f"0-64-1-{i}")]


class CaseTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.folder = self.root / "案例 A"
        self.folder.mkdir()
        self.cache = self.root / "cache"
        self.cache.mkdir()
        self.scripts = SCRIPTS
        self.sfp = self.folder / "sfp.json"
        self.opt = self.folder / "第二份.mml"
        self.command()
        self.ports((1, 1331, True), (2, 1331, True), (3, 1351, False))

    def command(self, params=""):
        text = (DEMO / "input.mml.txt").read_text(encoding="utf-8")
        self.opt.write_text(text.replace("DET;", "DET" + params + ";")
                            + "\n上次下行光路质量探测诊断结果分析\nHISTORY\n(结果个数 = 1)\n",
                            encoding="utf-8")

    def ports(self, *rows):
        sfp = [dict(port=f"0-0-1-{i}", wavelength=w, supportOtdr=ok, unused="PRIVATE")
               for i, w, ok in rows]
        sfp.extend(dict(port=f"0-64-1-{i}", wavelength=1271, supportOtdr=False)
                   for i in sorted({row[0] for row in rows}))
        self.sfp.write_text(json.dumps({"ports": sfp}), encoding="utf-8")

    def draw(self, file, pn, wave=1331, connector="连接器"):
        svg = (DEMO / "actual.svg").read_text(encoding="utf-8")
        svg = svg.replace(">BBP</text>", f">BBP 0-0-1-{pn} {wave}nm</text>")
        svg = svg.replace(">RRU</text>", f">RRU 0-64-1-{pn} 1271nm</text>")
        svg = svg.replace(">连接器</text>", f">{connector}</text>")
        (self.folder / file).write_text(svg, encoding="utf-8")

    def run_cli(self, *args, details=False, expected=0):
        env = dict(os.environ, TMPDIR=str(self.cache), TEMP=str(self.cache), TMP=str(self.cache))
        env.pop("PYTHONPATH", None)
        script = self.scripts / ("verify_svg.py" if details else "verify_case.py")
        result = subprocess.run([sys.executable, "-B", script, *args], cwd=self.root, env=env,
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertLessEqual(len(result.stdout.encode()), 3800)
        for hidden in ("PRIVATE", "HISTORY"):
            self.assertNotIn(hidden, result.stdout + result.stderr)
        return result.stderr if expected else result.stdout

    def summary(self, *opts):
        return self.collect(self.run_cli(self.folder, *opts))

    def collect(self, first):
        header, pages, body = first.split("\n", 2)
        token = header.split()[1]
        for n in range(2, int(pages.split("/")[-1]) + 1):
            body += self.run_cli("--page", token, str(n)).split("\n", 2)[2]
        return token, body

    @staticmethod
    def mux_rows(report):
        return [json.loads(line[4:]) for line in report.splitlines() if line.startswith("MUX ")]

    @staticmethod
    def baseline_rows(report):
        return [json.loads(line[9:]) for line in report.splitlines() if line.startswith("BASELINE ")]

    def test_export_selected_case_from_installed_inventory(self):
        self.scripts = install(self.root / "test agent" / "skills") / "scripts"
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        with self.opt.open("a", encoding="utf-8") as stream:
            stream.write("本次下行光路质量探测诊断结果分析\n下行节点2损耗过大\n(结果个数 = 1)\n"
                         "本次上行光路质量探测诊断结果分析\n上行节点1反射过强\n(结果个数 = 1)\n")
        output = self.root / "选中的 cases.json"
        token, _ = self.summary("--inventory")
        when = "2026-03-21 19:36:43"
        self.collect(self.run_cli("--resume", token, "--pair", "P1", "0-64-1-1", "F1",
                                  "--detect-time", when, "--export-cases", output))
        raw = output.read_text(encoding="utf-8")
        for hidden in ("HISTORY", "PRIVATE"):
            self.assertNotIn(hidden, raw)
        case, = json.loads(raw)["cases"]
        self.assertTrue(case["name"])
        self.assertEqual((case["chainType"], case["detectTime"]), ("CHAIN", when))
        self.assertEqual(case["bbp"], dict(cn=0, srn=0, sn=1, port=1, wavelength="1331", isOtdr=True))
        self.assertEqual(case["rru"], dict(cn=0, srn=64, sn=1, port=1, wavelength="1271", isOtdr=False))
        self.assertNotIn("baseline", case)
        self.assertEqual(case["down"][1], dict(nodeNumber=2, nodeType="连接器", faultType="损耗过大",
                                              distance=85, reflectivity="-42.0", loss="3.8"))
        self.assertEqual([node["distance"] for node in case["up"]], [0, 155, 240])
        self.assertNotIn("type", case["up"][0])
        self.assertEqual(case["downDiag"], ["下行节点2损耗过大"])
        self.assertEqual(case["upDiag"], ["上行节点1反射过强"])

    def test_export_baseline_downlink_only(self):
        self.draw("a.svg", 1)
        down = self.opt.read_text(encoding="utf-8").split("本次上行")[0]
        self.opt.write_text(down + "本次下行光路质量探测诊断结果分析\n节点2损耗过大\n(结果个数 = 1)\n",
                            encoding="utf-8")
        (self.folder / "baseline.json").write_text(json.dumps({"LineInfo": [baseline_line(255, 255, 85, 155)]}))
        output = self.root / "cases.json"
        self.summary(*pairs(1), "--detect-time", "2026-03-21 19:36:43", "--export-cases", output)
        case, = json.loads(output.read_text(encoding="utf-8"))["cases"]
        self.assertEqual([row["type"] for row in case["baseline"]],
                         ["BBP", "FIBER", "CONNECTOR", "FIBER", "RRU"])
        self.assertEqual(len(case["down"]), 3)
        self.assertEqual(case["downDiag"], ["节点2损耗过大"])
        self.assertTrue({"up", "upDiag"}.isdisjoint(case))

    def test_export_explicit_baseline_without_optpath_on_resume(self):
        self.draw("a.svg", 1)
        self.opt.unlink()
        (self.folder / "baseline.json").write_text(json.dumps({
            "LineInfo": [baseline_line(255, 7, 85), baseline_line(7, 255, 155)]}))
        output = self.root / "cases.json"
        token, _ = self.summary("--inventory", "--no-optpath")
        self.collect(self.run_cli("--resume", token, *pairs(1), "--detect-time", "2026-03-21 19:36:43",
                                  "--export-cases", output))
        case, = json.loads(output.read_text(encoding="utf-8"))["cases"]
        self.assertEqual(case["baseline"][2], {"type": "MUX", "length": 0})
        self.assertTrue({"down", "downDiag", "up", "upDiag"}.isdisjoint(case))

    def test_export_refuses_to_overwrite_existing_file(self):
        self.draw("a.svg", 1)
        output = self.root / "cases.json"
        output.write_bytes(b"previous output")
        self.run_cli(self.folder, *pairs(1), "--detect-time", "2026-03-21 19:36:43",
                     "--export-cases", output, expected=2)
        self.assertEqual(output.read_bytes(), b"previous output")

    def test_case_time_held_from_inventory_and_unknown_rru_not_inferred(self):
        output = self.root / "cases.json"
        when = "2026-03-21 19:36:43"
        token, _ = self.summary("--inventory", "--detect-time", when)
        args = ("--resume", token, "--pair", "P1", "0-180-0-0", "--case-name", "A",
                "--export-cases", output)
        self.run_cli(*args, "--detect-time", "2026-03-21 18:36:43", expected=2)
        self.assertFalse(output.exists())
        _, body = self.collect(self.run_cli(*args))
        case, = json.loads(output.read_text(encoding="utf-8"))["cases"]
        self.assertEqual((case["name"], case["detectTime"]), ("A", when))
        self.assertIsNone(case["rru"]["wavelength"])
        self.assertIsNone(case["rru"]["isOtdr"])
        self.assertIn("WAVE_LENGTH_MAP", body)

    def test_export_distinguishes_malformed_direction_from_explicitly_absent(self):
        output = self.root / "cases.json"
        self.opt.write_text("DSP OPTPATHQUALITYDET;\nRETCODE = 0\n本次下行光路质量探测详细信息\n"
                            "1  连接器  正常  12  NULL  NULL\n(结果个数 = 2)\n"
                            "本次上行光路质量探测详细信息\n(结果个数 = 0)\n", encoding="utf-8")
        _, body = self.summary(*pairs(1), "--export-cases", output)
        case, = json.loads(output.read_text(encoding="utf-8"))["cases"]
        self.assertIsNone(case["down"])
        self.assertEqual(case["up"], [])
        self.assertIsNone(case["detectTime"])
        self.assertIn("解析提示", body)

    def test_failed_optpath_cannot_be_exported_as_a_no_mml_case(self):
        output = self.root / "cases.json"
        self.opt.write_text("DSP OPTPATHQUALITYDET;\nRETCODE = 1\n", encoding="utf-8")
        _, body = self.summary(*pairs(1), "--export-cases", output)
        self.assertIn("未导出", body)
        self.assertFalse(output.exists())

    def test_same_measurement_can_export_two_selected_cases(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        output = self.root / "cases.json"
        self.summary(*pairs(2, 1), "--export-cases", output)
        first, second = json.loads(output.read_text(encoding="utf-8"))["cases"]
        self.assertNotEqual(first["name"], second["name"])
        self.assertEqual((first["bbp"]["port"], second["bbp"]["port"]), (2, 1))
        self.assertEqual(first["down"], second["down"])

    def test_installed_baseline_survives_selection_and_invalidates_stale_evidence(self):
        self.scripts = install(self.root / "test agent" / "skills") / "scripts"
        self.draw("a.svg", 1)
        self.ports((1, 1311, True))  # 1311/1271 does not match a wavelength group.
        path = self.root / "other filename.json"
        path.write_text(json.dumps({"LineInfo": [baseline_line(255, 7, 10, 11),
                                                  baseline_line(7, 255, 9)], "unused": "PRIVATE"}))
        menu, listing = self.summary("--inventory", "--baseline", path)
        self.assertIn(path.name, listing)
        self.assertFalse(self.baseline_rows(listing))
        args = ("--resume", menu, "--pair", "0-0-1-1", "0-64-1-1", "F1")
        token, body = self.collect(self.run_cli(*args))
        row, = self.baseline_rows(body)
        self.assertIs(row["hasBaseline"], True)
        self.assertEqual([n["type"] for n in row["chain"]],
                         ["BBP", "FIBER", "CONNECTOR", "FIBER", "MUX", "FIBER", "RRU"])
        self.assertIs(self.mux_rows(body)[0]["hasMux"], False)
        self.assertIn("downlinkNodes", body)
        for snapshot in self.cache.glob("*.json"):
            self.assertNotIn("PRIVATE", snapshot.read_text(encoding="utf-8"))
        self.assertIn("首次", self.run_cli(*args, "--no-baseline", expected=2))
        path.write_text("{}")
        self.assertIn("已变化", self.run_cli(*args, expected=2))
        self.assertIn("已变化", self.run_cli("--page", token, "1", expected=2))
        self.assertIn("已变化", self.run_cli("--details", token, "F1:N01", details=True, expected=2))

    def test_baseline_absent_disabled_empty_or_invalid(self):
        self.draw("a.svg", 1)
        self.ports((1, 1331, True))
        path = self.folder / "基线.json"
        for raw, args, expected in ((None, (), False), ('{"LineInfo":[]}', (), False),
                                    ('{"PRIVATE":', (), None), ('{}', ("--no-baseline",), False)):
            if raw is not None:
                path.write_text(raw)
            _, body = self.summary(*args)
            row, = self.baseline_rows(body)
            self.assertIs(row["hasBaseline"], expected)
            self.assertEqual(row["chain"], None if expected is None else [])
            self.assertTrue(row["reason"])
            self.assertIs(self.mux_rows(body)[0]["hasMux"], True)
            self.assertIn("[F1] OTDR", body)

    def test_missing_explicit_baseline_never_falls_back_to_default_or_no_baseline(self):
        self.draw("a.svg", 1)
        (self.folder / "baseline.json").write_text('{"LineInfo":[]}')
        menu, listing = self.summary("--inventory", "--baseline", "missing.json")
        self.assertIn("missing.json", listing)
        _, body = self.collect(self.run_cli("--resume", menu, "--port", "P1", "F1"))
        row, = self.baseline_rows(body)
        self.assertIsNone(row["hasBaseline"])
        self.assertIn("missing.json", row["reason"])
        self.assertIn("[F1] OTDR", body)
        self.assertIn("downlinkNodes", body)

    def test_long_baseline_once_for_multiple_figures(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        (self.folder / "baseline.json").write_text(json.dumps({
            "LineInfo": [baseline_line(255, 255, *range(101))]}))
        _, body = self.summary("--sfp", self.sfp.name, "--optpath", self.opt.name, *pairs(1, 2))
        chain = []
        for row in self.baseline_rows(body):
            self.assertEqual(row["start"], len(chain))
            self.assertEqual(row["total"], 203)
            chain.extend(row["chain"])
        self.assertEqual(len(chain), 203)
        self.assertEqual([n["length"] for n in chain if n["type"] == "FIBER"], list(range(101)))
        self.assertEqual(body.count("Nodes fields="), 1)
        self.assertEqual(len(self.mux_rows(body)), 2)
        self.assertIn("[F2] OTDR", body)

    def test_installed_mux_uses_selected_sfp_pair_and_reuses_inventory(self):
        self.scripts = install(self.root / "test agent" / "skills") / "scripts"
        self.assertTrue((self.scripts / "determine_mux.py").is_file())
        self.sfp.unlink()
        self.draw("one.svg", 1, wave=1331)  # The drawing must never select its own expected MUX.
        (self.folder / "sfp.txt").write_text(
            "DSP SFP;\nRETCODE = 0\n柜号  框号  槽号  端口号  在位状态  波长  功能是否支持\n"
            "0  0  1  1  在位  129100  光路质量探测功能:支持\n"
            "0  64  1  1  在位  127100  光路质量探测功能:不支持\n"
            "0  64  1  2  在位  135100  NULL\n(结果个数 = 3)\n", encoding="utf-8")
        token, menu = self.summary("--inventory")
        self.assertFalse(self.mux_rows(menu))
        for peer, wave, kind, group in [
                ("P2", "1271", "TYPE_ONE", ["1271-1291", "1311-1331", "1351-1371"]),
                ("P3", "1351", "TYPE_THREE", ["1271-1331", "1291-1351", "1311-1371"])]:
            _, body = self.collect(self.run_cli("--resume", token, "--pair", "P1", peer, "F1"))
            mux, = self.mux_rows(body)
            self.assertEqual((mux["files"], mux["bbpNm"], mux["rruNm"]), (["F1"], "1291", wave))
            self.assertIs(mux["hasMux"], True)
            self.assertEqual((mux["type"], mux["pairs"], mux["source"]), (kind, group, "pair"))
            self.assertIn("波长不符，预期 1291 nm", body)

    def test_mux_fallback_cannot_change_rru_or_use_an_unselected_peer(self):
        self.draw("one.svg", 1)
        self.ports((1, 1291, True))
        for args in ((), ("--port", "P1"), ("--pair", "P1", "0-200-0-0")):
            _, body = self.summary(*args)
            mux, = self.mux_rows(body)
            self.assertEqual((mux["type"], mux["matchRruNm"], mux["source"]),
                             ("TYPE_THREE", "1351", "WAVE_LENGTH_MAP"))
            self.assertIsNone(mux["rruNm"])
            self.assertEqual(mux["rru"], "0-200-0-0" if "--pair" in args else None)
            self.assertIn('["1291",null]', body)
            self.assertNotIn("RRU 波长不符", body)

    def test_one_shared_measurement_keeps_independent_mux_groups_by_file(self):
        rows = []
        for i, (left, right) in enumerate(((1511, 1571), (1271, 1311), (1471, None)), 1):
            rows += [dict(port=f"0-0-1-{i}", wavelength=left, supportOtdr=True),
                     dict(port=f"0-64-1-{i}", wavelength=right, supportOtdr=False)]
            self.draw(f"{4-i}.svg", i, left)
        self.sfp.write_text(json.dumps(rows), encoding="utf-8")
        _, body = self.summary(*pairs(1, 2, 3))
        self.assertEqual(body.count("Nodes fields="), 1)
        mux = {r["files"][0]: r for r in self.mux_rows(body)}
        self.assertEqual(mux["F3"]["type"], "TYPE_FOUR")
        self.assertEqual(mux["F2"]["pairs"], [])
        self.assertIs(mux["F2"]["hasMux"], False)
        self.assertEqual(mux["F2"]["matchRruNm"], "1311")
        self.assertEqual((mux["F1"]["type"], mux["F1"]["matchRruNm"]), ("TYPE_TWO", "1491"))
        _, selected = self.summary(*pairs(2))
        self.assertEqual(self.mux_rows(selected), [mux["F2"]])

    def test_invalid_or_conflicting_measurements_are_not_empty_peer_waves(self):
        self.draw("one.svg", 1)
        for left, peers in [(None, [1291]), (1271, ["bad"]), (1271, [1291.25]), (1271, [1291, 1331])]:
            rows = [dict(port="0-0-1-1", wavelength=left, supportOtdr=True)]
            rows.extend(dict(port="0-64-1-1", wavelength=w, supportOtdr=False) for w in peers)
            self.sfp.write_text(json.dumps(rows), encoding="utf-8")
            _, body = self.summary(*pairs(1))
            mux, = self.mux_rows(body)
            self.assertIsNone(mux["hasMux"])
            self.assertEqual(mux["pairs"], [])
            for key in ("source", "matchRruNm", "type"):
                self.assertIsNone(mux[key])
            self.assertIn("reason", mux)
            self.assertNotIn("WAVE_LENGTH_MAP", body)
            self.assertIn("[F1] OTDR", body)

    def test_port_not_file_order_or_wavelength_and_batched_evidence(self):
        self.draw("0-0-1-1.svg", 2)
        self.draw("z.svg", 1)
        self.command(":CN=0, SRN=0,SN=1,PN=01")
        token, body = self.summary(*pairs(1, 2))
        self.assertIn("唯一匹配 2", body)
        self.assertIn('["0-0-1-1",true,"1331",["F2"],[]]', body)
        self.assertIn('["0-0-1-2",true,"1331",["F1"],[]]', body)
        self.assertIn("共用", body)
        self.assertIn("属于所选 BBP 之一", body)
        self.assertNotIn("与所选 BBP 不一致", body)
        self.assertIn('[F1] OTDR', body)
        self.assertIn('[F2] OTDR', body)
        self.assertIn('EV001[S1]', body)
        self.assertIn('下行链路', body)
        self.assertEqual(body.count('[2,"下行","连接器","损耗过大",85,"-42.0","3.8"]'), 1)
        self.assertEqual(body.count('[2,"上行","连接器","正常",155,"-43.0","0.3"]'), 1)
        self.assertNotIn("0-0-1-3", body)
        self.assertNotIn("0-64-1-3", body)
        self.assertNotIn("缺图", body)
        self.assertIn("0-64-1-2", body)
        self.assertIn("0-64-1-1", body)
        detail = self.run_cli("--details", token, "F1:N01", "F2:N01", "--only", "texts",
                              "--fields", "text", "--max-bytes", "3800", details=True)
        self.assertEqual(set(json.loads(detail)), {"F1", "F2"})
        self.assertIn("BBP 0-0-1-2", detail)
        self.assertIn("BBP 0-0-1-1", detail)
        snapshot, = self.cache.glob("*.json")
        for hidden in ("PRIVATE", "HISTORY", "DSP OPTPATHQUALITYDET:"):
            self.assertNotIn(hidden, snapshot.read_text(encoding="utf-8"))
        self.ports((2, 1310, True))
        self.assertIn("已变化", self.run_cli("--page", token, "1", expected=2))
        self.assertIn("已变化", self.run_cli("--details", token, "F1:N01", details=True, expected=2))

    def test_detail_pages_keep_selected_scope_and_require_original_sfp(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        token, _ = self.summary(*pairs(1), "F1")
        raw = self.run_cli("--details", token, "F1:events", "--only", "events", "--fields",
                           "owner,type,key,label,data.id,data.toggleDesc.filterValue,data.messageTipDesc.defaultShow",
                           "--max-bytes", "512", details=True)
        first = json.loads(raw)
        self.assertIsInstance(first["next"], str)
        self.assertGreaterEqual(first["pages"], 2)
        for number in range(1, first["pages"] + 1):
            self.assertLessEqual(len(raw.encode()), 512)
            self.assertNotIn('"F2"', raw)
            page = json.loads(raw)
            self.assertEqual(page["page"], number)
            self.assertEqual(page["complete"], number == first["pages"])
            if not page["complete"]:
                raw = self.run_cli("--next", page["next"], details=True)
        self.ports((1, 1351, True))
        self.assertIn("已变化", self.run_cli("--next", first["next"], details=True, expected=2))

    def test_shared_nodes_preserve_per_port_labels_and_sfp_wavelength(self):
        # The same displayed wave must not overwrite either SFP fact or the SVG labels.
        self.ports((1, 1331, True), (2, 1351, True))
        self.draw("a.svg", 1, 1351, "合分波器或连接器")
        self.draw("b.svg", 2, 1351)
        _, result = self.summary(*pairs(1, 2))
        self.assertIn('["0-0-1-1",true,"1331",["F1"],[]]', result)
        self.assertIn('["0-0-1-2",true,"1351",["F2"],[]]', result)
        self.assertIn('波长不符，预期 1331 nm', result)
        self.assertEqual(result.count("Nodes fields="), 1)
        self.assertIn("[F1] OTDR", result)
        self.assertIn("[F2] OTDR", result)
        first, second = result.split('[F1] OTDR', 1)[1].split('[F2] OTDR', 1)
        self.assertIn("合分波器或连接器", first)
        self.assertIn("连接器", second)
        self.assertNotIn("合分波器或连接器", second)

    def test_only_identical_rows_are_reused(self):
        self.ports((1, 1331, True), (2, 1351, True), (3, 1351, True))
        self.draw("a.svg", 1)
        self.draw("b.svg", 2, 1351, "合分波器或连接器")
        self.draw("c.svg", 3, 1351)
        changed = self.folder / "c.svg"
        changed.write_text(changed.read_text(encoding="utf-8").replace(
            '"defaultShow":true', '"defaultShow":false'), encoding="utf-8")
        _, result = self.summary(*pairs(1, 2, 3))
        first, more = result.split('[F2] OTDR', 1)
        second, third = more.split('[F3] OTDR', 1)
        self.assertIn("EV001[S1]", first)
        self.assertIn("同 F1", second)
        self.assertIn("T004=合分波器或连接器", second)
        self.assertIn("T008=合分波器或连接器", second)
        self.assertIn("EV001[S0]", third)

    def test_shared_alias_and_explicit_scope_override_echo(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        self.command(':BBPINFO="0-0-1-1"')
        _, result = self.summary("--port", "0-0-1-2")
        self.assertIn('指定端口 0-0-1-2 → F2', result)
        self.assertIn('[F2] OTDR', result)
        self.assertNotIn('[F1] OTDR', result)
        self.assertIn("命令回显第1行 0-0-1-1，与所选 BBP 不一致", result)
        self.assertNotIn("0-0-1-1", result.split("SFP [", 1)[1])
        _, inventory = self.summary("--shared")
        self.assertIn("0-0-1-1", inventory)
        self.assertIn("0-64-1-2", inventory)
        self.assertNotIn("Nodes fields=", inventory)
        self.assertNotIn("[F1] OTDR", inventory)
        _, result = self.summary("--shared", *pairs(1, 2))
        self.assertEqual(result.count("Nodes fields="), 1)
        for ref in ("F1", "F2"):
            self.assertIn(f'[{ref}] OTDR', result)

    def test_differences_and_unknown_evidence(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 1)
        self.draw("c.svg", 3)
        self.draw("d.svg", 4)
        _, result = self.summary(*pairs(1, 2, 3, 4))
        for issue in ("缺图", "同端口重复图", "不支持 OTDR", "SFP 未列出", "未绑定"):
            self.assertIn(issue, result)
        (self.folder / "broken.svg").write_bytes(b"<svg>")
        _, result = self.summary(*pairs(1, 2, 3, 4))
        self.assertIn("无法解析 SVG", result)
        self.assertIn("存在端口不明", result)
        self.assertNotIn("缺图", result)
        self.assertIn("同端口重复图", result)

    def test_only_supported_ports_with_unambiguous_images_share_measurement(self):
        for name, pn in (("a", 1), ("b", 1), ("c", 2), ("d", 3), ("e", 4)):
            self.draw(name + ".svg", pn)
        _, result = self.summary(*pairs(1, 2, 3))
        self.assertIn("[F3] OTDR", result)
        self.assertNotIn("0-0-1-4", result)
        self.assertNotIn("e.svg", result)
        for ref in ("F1", "F2", "F4", "F5"):
            self.assertNotIn(f"[{ref}] OTDR", result)
        _, result = self.summary("--port", "0-0-1-3")
        self.assertNotIn("Nodes fields=", result)

    def test_conflicting_capability_and_wavelength_missing(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        self.ports((1, None, True), (2, 1310, True), (2, 1310, False), (3, 1550, None))
        result = self.run_cli(self.folder, *pairs(1, 2, 3), "--no-cache")
        self.assertIn("预期波长待确认", result)
        self.assertIn("SFP 记录冲突", result)
        self.assertIn("能力待确认 2", result)
        self.assertIn("[F1] OTDR", result)
        self.assertNotIn("[F2] OTDR", result)
        self.assertFalse(list(self.cache.iterdir()))

    def test_no_images_and_failed_measurement(self):
        self.ports((1, 1331, True), (1, 1331, True))
        _, result = self.summary(*pairs(1))
        self.assertIn("缺图", result)
        self.assertIn("支持 OTDR 1 个", result)
        self.draw("a.svg", 1)
        self.opt.write_text("DSP OPTPATHQUALITYDET;\nRETCODE = 9", encoding="utf-8")
        _, result = self.summary(*pairs(1))
        self.assertIn("查询失败 retCode=9", result)
        self.assertIn("唯一匹配 1", result)
        self.assertNotIn("下行链路", result)

    def test_command_header_cannot_narrow_shared_scope(self):
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        for query in (":CN=0,SRN=0,SN=1,PN=1a", ":SRN=0,SN=1,PN=9", ":BBPINFO=0-0-1-2"):
            with self.subTest(query=query):
                self.command(query)
                _, result = self.summary(*pairs(1, 2))
                self.assertIn("[F1] OTDR", result)
                self.assertIn("[F2] OTDR", result)
                self.assertEqual(result.count("Nodes fields="), 1)

    def test_automatic_single_port_does_not_choose_peer_or_guess_ambiguous_ports(self):
        self.draw("one.svg", 1)
        self.ports((1, 1331, True), (1, 1331, True), (2, 1351, False))
        _, body = self.summary()
        self.assertIn("RESULT", body)
        self.assertIn("自动选择", body)
        self.assertIn("唯一候选 0-0-1-1 → F1", body)
        self.assertIn('["0-0-1-1",null,["1331",null]', body)
        self.assertIn("Nodes fields=", body)
        token, menu = self.summary("--inventory")
        self.assertIn("INVENTORY", menu)
        self.assertNotIn("Nodes fields=", menu)
        self.assertIn("清单不能补查", self.run_cli("--details", token, "EV001", details=True, expected=2))
        for other in [(2, 1351, None), (2, 1351, True), (1, 1531, False), (1, 1531, True)]:
            with self.subTest(other=other):
                self.ports((1, 1331, True), other)
                self.assertIn("INVENTORY", self.summary()[1])
        self.ports((1, 1331, True))
        self.draw("other.svg", 1)
        self.assertIn("INVENTORY", self.summary()[1])

    def test_table_mismatch_is_not_silently_bound_or_used_as_a_filter(self):
        self.draw("one.svg", 1)
        self.ports((1, 1331, True))
        original = self.opt.read_text(encoding="utf-8")
        self.opt.write_text("柜号  框号  槽号  端口号\n0  0  4  0\n(结果个数 = 1)\n" +
                            original + "BBP 0-0-1-9\n", encoding="utf-8")
        token, body = self.summary()
        self.assertIn("表格第2行 0-0-4-0，与所选 BBP 不一致", body)
        self.assertNotIn("0-0-1-9", body)
        self.assertIn("端口冲突", body)
        self.assertIn("未绑定", body)
        self.assertNotIn("Nodes fields=", body)
        self.assertIn("[F1] OTDR", body)
        self.assertIn("T001", self.run_cli("--details", token, "N01", "--only", "texts",
                                           "--fields", "text", details=True))
        for args in (("--shared",), ("--port", "P1"), ("--pair", "P1", "P2")):
            _, report = self.summary(*args)
            self.assertIn("端口差异", report)
            self.assertIn("共用本次探测", report)
            self.assertEqual(report.count("Nodes fields="), 1)
        self.opt.write_text(json.dumps(dict(bbpInfo="0-0-1-1", retCode=0, downlinkNodes=[])),
                            encoding="utf-8")
        _, report = self.summary("--optpath", self.opt.name)
        self.assertIn("OPTPATH JSON 0-0-1-1，与所选 BBP 一致", report)
        self.assertIn("downlinkNodes=[]", report)

    def test_distinct_state_layers_have_separate_endpoint_evidence(self):
        self.ports((1, 1331, True))
        body = '<g class="bbp"><text>0-0-1</text><text>1</text><text>1331nm</text></g>'
        body += '<g class="rru"><text>0-64-1-1 1271nm</text></g>'
        xml = '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400">'
        xml += f'<g class="otdr-detect NORMAL">{body}</g>'
        xml += f'<g class="otdr-detect DETECTING" display="none">{body}</g></svg>'
        (self.folder / "one.svg").write_text(xml, encoding="utf-8")
        _, report = self.summary("--pair", "P1", "P2")
        self.assertIn("[F1] GENERIC", report)
        self.assertNotIn("多个 BBP", report)
        self.assertIn('"otdr-detect NORMAL",true,["G003"],"0-0-1-1","1331",["T001","T002","T003"]', report)
        self.assertIn('"otdr-detect DETECTING",false,["G007"],"0-64-1-1","1271",["T008"]', report)

    def test_inventory_and_result_both_print_working_next_command(self):
        self.scripts = install(self.root / "test agent" / "skills") / "scripts"
        self.ports(*[(i, 1331, i == 1) for i in range(110)])
        self.draw("a.svg", 1)
        xml = '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(
            f'<text>文字编号{i}</text>' for i in range(300)) + '</svg>'
        (self.folder / "a.svg").write_text(xml, encoding="utf-8")
        for opts, mode in [(("--inventory",), "INVENTORY"), ((), "RESULT")]:
            first = self.run_cli(self.folder, *opts)
            token = first.split()[1]
            self.assertIn(mode + " | NEXT", first)
            self.assertIn(f" --page {token} 2", first)
            self.assertIn(f'"{self.scripts / "verify_case.py"}"', first)
            page2 = self.run_cli("--page", token, "2")
            self.assertIn("PAGE 2/", page2)
            self.assertIn(mode, page2)
            # NEXT must work outside the installation, even with a nearly full page.
            page = first
            while " | NEXT " in page.splitlines()[2]:
                hint = page.splitlines()[2].split(" | NEXT ", 1)[1]
                script, arguments = hint.split('" --page ')
                self.assertEqual(script, f'python -B "{self.scripts / "verify_case.py"}')
                command = [sys.executable, "-B", script.split('"')[1], "--page", *arguments.split()]
                env = dict(os.environ, TMPDIR=str(self.cache), TEMP=str(self.cache), TMP=str(self.cache))
                raw = subprocess.check_output(command, cwd=self.root, env=env)
                self.assertLessEqual(len(raw), 3800)
                page = raw.decode()
            self.assertRegex(page, r"PAGE (\d+)/\1\n")
            self.assertIn("不带 --resume", self.run_cli("--page", token, "2", "--resume", token, expected=2))
            if not opts:
                _, result = self.collect(first)
                self.assertIn("文字编号299", result)
                self.assertNotIn("PARTIAL", result)

    def test_long_optical_advice_is_not_replaced_by_a_preview(self):
        self.ports((1, 1331, True))
        self.draw("one.svg", 1)
        advice = "检测⚡" * 1500
        self.opt.write_text(json.dumps(dict(retCode=0, uplinkDiagnosis=[advice])), encoding="utf-8")
        _, result = self.summary("--optpath", self.opt.name)
        parts = [r.split(" ", 4)[4] for r in result.splitlines() if r.startswith("ROW ")]
        self.assertEqual(json.loads("".join(parts)), advice)
        self.assertNotIn("PARTIAL", result)

    def test_standalone_two_mml_one_script_call_across_pages(self):
        self.scripts = install(self.root / "独立 Agent" / "skills") / "scripts"
        self.draw("a.svg", 1)
        self.draw("b.svg", 2)
        self.sfp.unlink()
        (self.folder / "one.mml").write_text("DSP SFP;\nRETCODE = 0\nPRIVATE", encoding="utf-8")
        parser = self.scripts / "parse_sfp_mml_local.py"
        parser.write_text("""import sys, json
from pathlib import Path
assert Path(sys.argv[1]).name == "one.mml"
with Path('calls').open('a') as stream:
    stream.write('1')
bbp = [dict(cn=0,srn=0,sn=1,pn=i,wavelength=1331,otdr=(i in (1,2))) for i in range(148)]
rru = [dict(cn=0,srn=64,sn=1,pn=i,wavelength=1271,otdr=False) for i in (1,2)]
print(json.dumps(bbp + rru))
""", encoding="utf-8")
        inventory_token, inventory = self.summary()
        self.assertIn('["P150","0-64-1-2",false,"1271"]', inventory)
        self.assertNotIn("Nodes fields=", inventory)
        self.assertNotIn("[F1] OTDR", inventory)
        self.assertIn("PAGE 2/", self.run_cli("--page", inventory_token, "2"))
        token, result = self.collect(self.run_cli(
            "--resume", inventory_token, "--pair", "P2", "0-64-1-1", "--pair", "P3", "0-64-1-2"))
        self.assertNotIn("0-0-1-147", result)
        self.assertIn("[F1] OTDR", result)
        self.assertIn("[F2] OTDR", result)
        self.assertEqual(result.count("Nodes fields="), 1)
        self.assertIn("下行链路", result)
        self.assertEqual((self.scripts / "calls").read_text(), "1")
        self.draw("new.svg", 2)
        self.assertIn("已变化", self.run_cli("--page", token, "1", expected=2))


if __name__ == "__main__":
    unittest.main()
