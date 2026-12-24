"""Synthetic folders only. Directory discovery never needs SVG content."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest


SCRIPT = Path(__file__).parent / "skills" / "topology-verify" / "scripts" / "case_files.py"
discover = runpy.run_path(str(SCRIPT))["discover"]


class CaseFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def write(self, name, value):
        path = self.folder / name
        path.write_text(value, encoding="utf-8")
        return path

    def test_commands_beat_names_and_ignore_docs_and_subfolders(self):
        sfp = self.write("optpath.LOG", "\ufeffdsp   sfp:PORT=1;")
        opt = self.write("sfp.mml", "DSP OPTPATHQUALITYDET;")
        self.write("知识库.txt", "DSP SFP;")
        self.write("rules.json", '{"ports":[]}')
        self.write("readme.txt", "DSP OPTPATHQUALITYDET;")
        self.write("run.py", "raise RuntimeError")
        (self.folder / "other").mkdir()
        self.write("other/sfp.txt", "DSP SFP;")
        self.write("other/ignore.svg", "")
        b = self.write("b.svg", "not XML")
        a = self.write("A.SVG", "")
        self.assertEqual(discover(str(self.folder)), dict(sfp=sfp, optical=opt, images=[a, b]))

    def test_json_with_ports_array_or_mapping_and_no_image(self):
        for ports in ([{"wavelength": 1310}], {"P1": {"supportOtdr": True}}):
            sfp = self.write("port.json", json.dumps({"ports": ports}))
            opt = self.write("data.JSON", '{"uplinkNodes":[]}')
            self.assertEqual(discover(self.folder), dict(sfp=sfp, optical=opt, images=[]))

    def test_headers_without_commands(self):
        self.write("one.txt", "光模块信息")
        self.write("two.txt", "本次上行光路质量探测详细信息")
        self.assertEqual(discover(self.folder)["sfp"].name, "one.txt")

    def test_baseline_selection_is_independent_of_explicit_mml_files(self):
        sfp = self.write("one.txt", "DSP SFP;")
        opt = self.write("two.txt", "DSP OPTPATHQUALITYDET;")
        default = self.write("BASELINE.JSON", "{}")
        self.assertEqual(discover(self.folder, sfp=sfp, optical=opt)["baseline"], default)
        second = self.write("基线.json", "{}")
        with self.assertRaisesRegex(ValueError, "--baseline"):
            discover(self.folder)
        self.assertEqual(discover(self.folder, baseline=second.name)["baseline"], second)
        self.assertNotIn("baseline", discover(self.folder, no_baseline=True))
        missing = discover(self.folder, baseline="missing.json")
        self.assertIn("不存在", missing["baseline_issue"])
        self.assertNotIn("baseline", missing)
        with self.assertRaisesRegex(ValueError, "同一文件"):
            discover(self.folder, sfp=sfp, optical=opt, baseline=sfp)

    def test_baseline_must_not_stand_in_for_missing_measurement(self):
        self.write("sfp.txt", "DSP SFP;")
        self.write("other.json", '{"retCode":0,"LineInfo":[]}')
        with self.assertRaisesRegex(ValueError, "OPTPATHQUALITYDET"):
            discover(self.folder)

    def test_explicitly_absent_optpath_never_reuses_old_measurements(self):
        sfp = self.write("ports.txt", "DSP SFP;")
        image = self.write("one.svg", "")
        expected = dict(sfp=sfp, optical=None, images=[image])
        self.assertEqual(discover(self.folder, no_optpath=True), expected)
        baseline = self.write("baseline.json", '{"LineInfo":[]}')
        self.write("old.txt", "DSP OPTPATHQUALITYDET;")
        old = self.write("other.json", '{"downlinkNodes":[]}')
        for selected in (None, sfp):
            self.assertEqual(discover(self.folder, sfp=selected, no_optpath=True),
                             dict(expected, baseline=baseline))
        with self.assertRaisesRegex(ValueError, "--no-optpath"):
            discover(self.folder, optical=old, no_optpath=True)

    def test_processed_cases_do_not_replace_a_missing_input(self):
        self.write("cases.json", '{"cases": [], "retCode": 0}')
        self.write("sfp_optpath.json", '{"cases": []}')
        with self.assertRaisesRegex(ValueError, "DSP SFP"):
            discover(self.folder, no_optpath=True)
        self.write("sfp.txt", "DSP SFP;")
        with self.assertRaisesRegex(ValueError, "OPTPATHQUALITYDET"):
            discover(self.folder)
        self.write("other.mml", "DSP OPTPATHQUALITYDET;")
        self.assertNotIn("baseline", discover(self.folder))

    def test_arbitrary_names_for_dynamic_information_and_parser_output(self):
        self.write("b.txt", "DSP OPTPATHQUALITYDET;")
        for name, value in (
            ("a.txt", "柜号  框号  槽号  端口号  波长  功能是否支持".encode("gbk")),
            ("a.log", b"Cabinet No.  Subrack No.  Slot No.  Port No.  Function Support  Wavelength"),
            ("a.json", b'[{"cn-sn-rn-port":"0-0-4-0","waveLength":1291,"supportOtdr":true}]'),
        ):
            path = self.folder / name
            path.write_bytes(value)
            self.assertEqual(discover(self.folder)["sfp"], path)
            path.unlink()

    def test_command_in_prose_does_not_override_an_actual_command(self):
        sfp = self.write("a.mml", "DSP SFP;\nRETCODE = 0\n备注：需另查 DSP OPTPATHQUALITYDET。")
        opt = self.write("b.mml", "DSP OPTPATHQUALITYDET:CN=0;\nRETCODE = 0\n建议执行 DSP SFP; 核实。")
        self.assertEqual(discover(self.folder), dict(sfp=sfp, optical=opt, images=[]))

    def test_sfp_capability_column_is_not_an_optical_result(self):
        sfp = self.write("one.log", "柜号  框号  槽号  端口号  光模块波长  是否支持OTDR光路质量探测\n"
                                   "0  0  1  2  1331  是")
        opt = self.write("two.log", "DSP OPTPATHQUALITYDET;")
        self.assertEqual(discover(self.folder), dict(sfp=sfp, optical=opt, images=[]))

    def test_optical_diagnosis_can_mention_received_power(self):
        sfp = self.write("one.log", "DSP SFP;")
        opt = self.write("two.log", "本次下行光路质量探测诊断结果分析\n建议检查接收光功率\n(结果个数 = 1)")
        self.assertEqual(discover(self.folder), dict(sfp=sfp, optical=opt, images=[]))

    def test_notes_mentioning_both_commands_are_not_a_reply(self):
        sfp = self.write("one.txt", "DSP SFP;")
        opt = self.write("two.txt", "DSP OPTPATHQUALITYDET;")
        self.write("notes.txt", "Compare DSP SFP and DSP OPTPATHQUALITYDET before rendering.")
        self.assertEqual(discover(self.folder), dict(sfp=sfp, optical=opt, images=[]))

    def test_optical_json_can_include_wavelength_metadata(self):
        sfp = self.write("one.json", '{"ports":[]}')
        opt = self.write("two.json", '{"downlinkNodes":[],"wavelength":1331}')
        self.assertEqual(discover(self.folder), dict(sfp=sfp, optical=opt, images=[]))

    def test_mixed_commands_identify_file_without_raw_reply(self):
        mixed = self.write("mixed.log", "DSP SFP;\nRETCODE = 0\n私密字段\n"
                                       "DSP OPTPATHQUALITYDET:CN=777;\nRETCODE = 0")
        with self.assertRaisesRegex(ValueError, "同一文件") as raised:
            discover(self.folder)
        message = str(raised.exception)
        self.assertIn(mixed.name, message)
        self.assertNotIn("私密字段", message)
        self.assertNotIn("CN=777", message)

    def test_names_without_headers(self):
        self.write("sfp.txt", "RETCODE = 0")
        for name in ("mml.txt", "optpath-01.txt"):
            opt = self.write(name, "RETCODE = 0")
            self.assertEqual(discover(self.folder)["optical"], opt)
            opt.unlink()

    def test_only_unspecified_role_is_detected(self):
        sfp = self.write("raw.txt", "DSP OPTPATHQUALITYDET;\nDSP SFP;")
        self.write("old.sfp.txt", "DSP SFP;")
        opt = self.write("two.txt", "%%/*001*/DSP OPTPATHQUALITYDET:CN=0;%%")
        self.assertEqual(discover(self.folder, sfp=sfp.name),
                         dict(sfp=sfp, optical=opt, images=[]))

    def test_only_infer_one_unlabelled_reply_and_reject_conflicts(self):
        self.write("sfp.json", "{}")
        self.write("notes.txt", "私密信息")
        self.write("other.log", "DSP OTHER;\nRETCODE = 0")
        with self.assertRaisesRegex(ValueError, "OPTPATHQUALITYDET"):
            discover(self.folder)
        log = self.write("raw.log", "RETCODE = 1")
        self.assertEqual(discover(self.folder)["optical"], log)
        self.write("another.txt", "RETCODE = 1")
        with self.assertRaisesRegex(ValueError, "无法唯一识别"):
            discover(self.folder)
        self.write("another.txt", "DSP SFP;\n私密信息")
        with self.assertRaisesRegex(ValueError, "多份 DSP SFP") as raised:
            discover(self.folder)
        self.assertNotIn("私密", str(raised.exception))
        self.write("another.txt", "DSP SFP;\nDSP OPTPATHQUALITYDET;")
        with self.assertRaisesRegex(ValueError, "同一文件"):
            discover(self.folder)


if __name__ == "__main__":
    unittest.main()
