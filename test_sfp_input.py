"""Contract tests for the local DSP SFP adapter, using only synthetic inputs."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from install_skill import BASE, MODULES, NAME, RESOURCES, install


with patch.object(sys, "path", [str(BASE / "skills" / NAME / "scripts"), *sys.path]):
    import sfp_input


class SfpInputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "样例 目录"
        self.folder.mkdir()
        self.source = self.folder / "DSP SFP.mml"

    def test_explicit_fields_aliases_and_unknowns(self):
        rows = [{"CN": 0, "SRN": 1, "SN": 2, "PN": 3, "wave_length_nm": "1331.00 nm",
                 "otdr_supported": "YES", "secret": "discard"},
                {"端口号": "00/01/02/04", "波长": "1271.50 纳米", "是否支持OTDR探测": "否"},
                {"bbpInfo": "0-1-2-5", "wave": "1331", "supportOTDR": "unknown"},
                {"portKey": "0-1-2-6", "wavelength": "N/A", "isSupportOtdr": 1}]
        self.assertEqual(sfp_input.normalize({"retCode": 0, "ports": rows}), [
            dict(port="0-1-2-3", wavelength="1331", supportOtdr=True),
            dict(port="0-1-2-4", wavelength="1271.5", supportOtdr=False),
            dict(port="0-1-2-5", wavelength="1331", supportOtdr=None),
            dict(port="0-1-2-6", wavelength=None, supportOtdr=True),
        ])
        self.assertEqual(sfp_input.normalize({"0-0-0-0": {"otdr": 0}}),
                         [dict(port="0-0-0-0", wavelength=None, supportOtdr=False)])
        self.assertEqual(sfp_input.normalize({"ports": []}), [])

    def test_invalid_payloads_do_not_mean_zero_eligible_ports(self):
        for data in ({"retCode": -1, "ports": []}, {"retCode": 0}, {"ports": "?"}, None,
                     {"ports": {"0-0-1-1": {"port": "0-0-1-2"}}},
                     [None], [{"port": "0-0-1", "wavelength": 1331, "supportOtdr": True}]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                sfp_input.normalize(data)

    def test_fallback_requires_explicit_columns_and_ignores_input_scripts(self):
        (self.folder / "parse_sfp_mml.py").write_text("raise RuntimeError()", encoding="utf-8")
        with patch.object(sfp_input, "LOCAL_PARSER", self.root / "absent.py"):
            self.source.write_text("DSP SFP;\nRETCODE = 0\n柜号  框号  槽号  端口号  波长  支持OTDR\n"
                                   "0  1  2  3  1331 nm  支持\n(结果个数 = 1)\n1  2\n", encoding="utf-8-sig")
            self.assertEqual(sfp_input.read_sfp(self.source),
                             [dict(port="0-1-2-3", wavelength="1331", supportOtdr=True)])
            for bad in ("端口  波长\n0-1-2-3  1331", "端口  波长  支持OTDR\n0-1-2-3  1331",
                        "端口  波长  支持OTDR\n0-1-2-3  1331  否\n(结果个数 = 2)",
                        "RETCODE = 1\nport|wavelength|otdr\n0-1-2-3|1331|yes"):
                self.source.write_text(bad, encoding="utf-8")
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    sfp_input.read_sfp(self.source)

    def test_preparsed_json_skips_parser_and_rejects_malformed_result(self):
        path = self.folder / "sfp.json"
        with patch.object(sfp_input, "LOCAL_PARSER", Path(__file__)), \
                patch.object(subprocess, "run", side_effect=AssertionError("unexpected child")):
            path.write_text('[{"port":"0-1-2-3","wavelength":1331,"supportOtdr":true}]',
                            encoding="utf-8-sig")
            self.assertEqual(sfp_input.read_sfp(path),
                             [dict(port="0-1-2-3", wavelength="1331", supportOtdr=True)])
            path.write_text("not-json", encoding="utf-8")
            with self.assertRaises(ValueError):
                sfp_input.read_sfp(path)

    def test_parser_failure_never_falls_back_to_table_or_leaks_logs(self):
        self.source.write_text("port|wavelength|otdr\n0-1-2-3|1331|yes", encoding="utf-8")
        parser = self.root / "parse_sfp_mml.py"
        with patch.object(sfp_input, "LOCAL_PARSER", parser):
            for code in ("print('private data')", "raise RuntimeError('private data')"):
                parser.write_text(code, encoding="utf-8")
                with self.assertRaises(ValueError) as error:
                    sfp_input.read_sfp(self.source)
                self.assertNotIn("private data", str(error.exception))

    def test_private_parser_install_update_and_run(self):
        # Use a separate checkout so a developer's private script is never executed.
        project = self.root / "本地 工程"
        for name in [*(Path("skills") / NAME / p for p in RESOURCES), *MODULES]:
            (project / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE / name, project / name)
        parser = project / "local" / "parse_sfp_mml.py"
        parser.parent.mkdir()
        parser.write_text("raise RuntimeError('obsolete')", encoding="utf-8")
        (parser.parent / "other.py").write_text("raise RuntimeError()", encoding="utf-8")
        self.source.write_text("合成 SFP", encoding="utf-8")
        with patch("install_skill.BASE", project):
            scripts = install(self.root / "测试 Agent" / "skills") / "scripts"
            self.assertEqual((scripts / parser.name).read_bytes(), parser.read_bytes())
            self.assertFalse((scripts / "other.py").exists())
            parser.write_text("""import sys, json
from pathlib import Path
assert len(sys.argv) == 2 and Path(sys.argv[1]).read_text(encoding='utf-8') == '合成 SFP'
with Path(__file__).with_name('calls').open('a') as f:
    f.write('1')
print('private log', file=sys.stderr)
print(json.dumps([dict(port='0-1-2-3', wavelength=1331, supportOtdr=True, extra='private')]))
""", encoding="utf-8")
            install(scripts.parent.parent, update=True)
            parser.unlink()
            install(scripts.parent.parent, update=True)
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c",
                                 "import sys,json,sfp_input; from pathlib import Path; "
                                 "print(json.dumps(sfp_input.read_sfp(Path(sys.argv[1]))))", self.source],
                                cwd=scripts, encoding="utf-8", capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout),
                         [dict(port="0-1-2-3", wavelength="1331", supportOtdr=True)])
        self.assertEqual(result.stderr, "")
        self.assertEqual((scripts / "calls").read_text(), "1")


if __name__ == "__main__":
    unittest.main()
