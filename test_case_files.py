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

    def test_names_without_headers(self):
        self.write("sfp.txt", "RETCODE = 0")
        for name in ("mml.txt", "optpath-01.txt"):
            opt = self.write(name, "RETCODE = 0")
            self.assertEqual(discover(self.folder)["optical"], opt)
            opt.unlink()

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
