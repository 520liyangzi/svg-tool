"""Synthetic DSP SFP replies exercise the bundled parser and its standalone CLI."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parent / "skills/topology-verify/scripts/parse_sfp_mml.py"
with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
    from parse_sfp_mml import parse_dsp_sfp


ZH = """DSP SFP;
RETCODE = 0
查询光电模块动态信息
柜号  框号  槽号  端口号  在位状态  波长(0.01纳米)  功能是否支持
1  2  3  4  在位  133100  光路质量探测功能：支持
1  2  3  5  不在位  NULL  NULL
1  2  3  6  在位  127125  光路质量探测功能:不支持
1  2  3  7  在位  NULL  NULL
(结果个数 = 4)
"""
EXPECTED = [
    {"cn-sn-rn-port": "1-2-3-4", "supportOtdr": True, "waveLength": 1331},
    {"cn-sn-rn-port": "1-2-3-6", "supportOtdr": False, "waveLength": 1271.25},
    {"cn-sn-rn-port": "1-2-3-7", "supportOtdr": False, "waveLength": None},
]


class ParseSfpTests(unittest.TestCase):
    def test_chinese_record_contract(self):
        rows = parse_dsp_sfp(ZH)
        self.assertEqual(rows, EXPECTED)
        self.assertIs(type(rows[0]["waveLength"]), int)
        self.assertIs(type(rows[1]["waveLength"]), float)
        for row in rows:
            self.assertIs(type(row["supportOtdr"]), bool)

    def test_english_reordered_columns_and_embedded_spaces(self):
        reply = """Display SFP Module Dynamic Information
Cabinet No.  Slot No.  Subrack No.  Port No.  Vendor  Installed Status  Function Support  Wavelength
1  3  2  4  HG GENUINE  In Position  OPTICAL_PATH_QUALITY_DETECTION: SUPPORT  133100
1  3  2  5  NULL  Not In Position  NULL  NULL
1  3  2  6  HG GENUINE  In Position  OPTICAL_PATH_QUALITY_DETECTION:NOTSUPPORT  127125
(Number of results = 3)
"""
        self.assertEqual(parse_dsp_sfp(reply), EXPECTED[:2])

    def test_compact_stdin(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPT, "--compact"],
                                input=ZH.encode("utf-8"), capture_output=True, check=True)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertEqual(json.loads(result.stdout), EXPECTED)

    def test_gbk_file_to_utf8_json(self):
        with tempfile.TemporaryDirectory() as temp:
            src, dst = Path(temp) / "端口 回显.txt", Path(temp) / "结果.json"
            src.write_bytes(ZH.encode("gbk"))
            result = subprocess.run([sys.executable, "-B", SCRIPT, src, "-o", dst],
                                    capture_output=True, check=True)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(json.loads(dst.read_text(encoding="utf-8")), EXPECTED)


if __name__ == "__main__":
    unittest.main()
