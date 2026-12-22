"""Offline CLI regression tests using only synthetic MML replies."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from install_skill import BASE, NAME, install


SCRIPT = Path("scripts") / "parse_opt_path_mml.py"
PARSER = BASE / "skills" / NAME / SCRIPT
DETAIL = """本次下行光路质量探测详细信息
节点编号  节点类型  故障类型  距离(m)  反射率(dB)  损耗(dB)
1  连接器  无  105  -42.00  0.00
"""
DIAGNOSIS = """本次上行光路质量探测诊断结果分析
故障原因及处理建议
检查连接器 A
(结果个数 = 1)
"""
SUCCESS = "RETCODE = 0\n"
ONE = "(结果个数 = 1)\n"


class OptPathMmlTests(unittest.TestCase):
    def invoke(self, reply, *args, parser=PARSER, expected=0):
        result = subprocess.run([sys.executable, "-B", str(parser), *args],
                                input=reply, encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        if not expected:
            return json.loads(result.stdout)

    def test_chinese_stdin_exact_schema(self):
        actual = self.invoke(SUCCESS + DETAIL + ONE + DIAGNOSIS)
        self.assertEqual(actual, {
            "retCode": 0,
            "downlinkNodes": [dict(nodeNumber=1, type="下行", nodeType="连接器", faultType="无",
                                   distance=105, reflectivity="-42.00", loss="0.00")],
            "uplinkNodes": [], "downlinkDiagnosis": [], "uplinkDiagnosis": ["检查连接器 A"],
            "previousDownlinkNodes": [], "previousUplinkNodes": [],
            "previousDownlinkDiagnosis": [], "previousUplinkDiagnosis": [],
        })

    def test_english_file_in_installed_skill(self):
        reply = """RETCODE = 0
Current Downlink Optical Path Quality Detection Details
Node Number  Node Type  Fault Type  Distance(m)  Reflectivity(dB)  Loss(dB)
2  Optical Connector  No Fault  0  --  1.20
(Number of results = 1)
Previous Uplink Optical Path Quality Detection Diagnosis Result Analysis
Fault Cause and Handling Suggestions
Check connector A
Check connector B
(Number of results = 2)
"""
        with tempfile.TemporaryDirectory() as tmp:
            parser = install(Path(tmp) / "本地 Agent") / SCRIPT
            source = Path(tmp) / "光路 回显.txt"
            source.write_text(reply, encoding="utf-8")
            data = self.invoke("", source, "--verify", parser=parser)
        self.assertEqual(data, self.invoke(reply, "--verify"))
        self.assertEqual(data["downlinkNodes"], [
            dict(nodeNumber=2, type="下行", nodeType="Optical Connector", faultType="No Fault",
                 distance=0, reflectivity="--", loss="1.20")])
        key = "previousUplinkDiagnosis"
        self.assertEqual(data[key], ["Check connector A", "Check connector B"])
        self.assertEqual(data["sections"][key]["declared"], 2)
        self.assertEqual(data["sections"][key]["rowLines"], [8, 9])

    def test_previous_uplink_nodes_derive_direction_from_title(self):
        previous = DETAIL.replace("本次下行", "上次上行")
        data = self.invoke(SUCCESS + DETAIL + ONE + previous + ONE)
        self.assertEqual(data["previousUplinkNodes"], [dict(data["downlinkNodes"][0], type="上行")])

    def test_missing_count_preserves_next_section(self):
        data = self.invoke(SUCCESS + DETAIL + DIAGNOSIS, "--verify")
        self.assertIsNone(data["sections"]["downlinkNodes"]["declared"])
        self.assertEqual(data["sections"]["downlinkNodes"]["rowLines"], [4])
        self.assertEqual(data["uplinkDiagnosis"], ["检查连接器 A"])
        self.assertEqual(data["sections"]["uplinkDiagnosis"]["rowLines"], [7])
        self.assertTrue(data["warnings"])

    def test_empty_section_is_present(self):
        empty = "本次上行光路质量探测详细信息\n(结果个数 = 0)\n"
        data = self.invoke(SUCCESS + empty, "--verify")
        self.assertEqual(set(data["sections"]), {"uplinkNodes"})
        self.assertEqual(data["sections"]["uplinkNodes"]["declared"], 0)
        self.assertEqual(data["sections"]["uplinkNodes"]["rowLines"], [])
        self.assertEqual(data["uplinkNodes"], [])
        self.assertEqual(data["downlinkNodes"], [])

    def test_count_mismatch_and_invalid_distance(self):
        mismatch = self.invoke(SUCCESS + DETAIL + "(结果个数 = 2)\n", "--verify")
        self.assertEqual(mismatch["sections"]["downlinkNodes"]["declared"], 2)
        self.assertEqual(len(mismatch["downlinkNodes"]), 1)
        self.assertTrue(mismatch["warnings"])
        invalid = self.invoke(SUCCESS + DETAIL.replace("105", "bad") + ONE, "--verify")
        self.assertEqual(invalid["downlinkNodes"], [])
        self.assertTrue(invalid["warnings"])

    def test_missing_and_nonzero_return_codes(self):
        missing = self.invoke(DIAGNOSIS, "--verify")
        self.assertIsNone(missing["retCode"])
        self.assertTrue(missing["warnings"])
        self.assertEqual(self.invoke("RETCODE = 17\n" + DIAGNOSIS)["retCode"], 17)

    def test_refuses_to_merge_replies(self):
        self.invoke(SUCCESS + DETAIL + ONE + SUCCESS + DIAGNOSIS, expected=2)


if __name__ == "__main__":
    unittest.main()
