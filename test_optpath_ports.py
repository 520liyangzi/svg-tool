"""Synthetic DSP OPTPATHQUALITYDET metadata, independent of the five optical fields."""
import json
import sys
import unittest
from unittest.mock import patch

from install_skill import BASE, NAME


with patch.object(sys, "path", [str(BASE / "skills" / NAME / "scripts"), *sys.path]):
    from optpath_ports import extract_ports
    from parse_opt_path_mml import parse


def evidence(number, port="0-0-1-0", source="table"):
    return dict(port=port, source=source, line=number)


class OptpathPortTests(unittest.TestCase):
    def test_port_headers_with_both_devices_and_current_after_history(self):
        text = ("历史探测结果\nBBP端口：0-0-4-0\n本次探测结果\n"
                "|BBP柜号|BBP框号|BBP槽号|BBP端口号|RRU柜号|RRU框号|RRU槽号|RRU端口号|\n"
                "|---|---|---|---|---|---|---|---|\n|0|0|1|0|0|200|1|2|")
        self.assertEqual(extract_ports(text), [evidence(6)])
        self.assertEqual(extract_ports("上次结果\n本次BBP端口：0-0-1-0"), [evidence(2)])

    def test_unfinished_advice_never_absorbs_a_historical_port(self):
        for title in ("历史探测结果", "Historical Detection", "History"):
            text = f"本次下行光路质量探测诊断结果分析\n{title}\nBBP端口：0-9-9-8\n(结果个数 = 2)"
            self.assertIsNone(parse(text)["downlinkDiagnosis"])
            self.assertEqual(extract_ports(text), [])

    def test_explicit_address_columns_and_physical_row_numbers(self):
        for header in ("柜号 框号 槽号 端口号", "柜号 框号 槽号 光口号",
                       "BBP柜号  BBP框号 BBP槽号  BBP光口号",
                       "Cabinet No. Subrack No. Slot No. Port No.", "CN SRN SN PN"):
            with self.subTest(header=header):
                text = "\ufeff\r\nRETCODE = 0\r\n" + header + "\n----\n0 0 001 00\n0 0 1 2\n(结果个数 = 2)"
                self.assertEqual(extract_ports(text), [evidence(5), evidence(6, "0-0-1-2")])
        text = "探测时间  槽号  框号  柜号  光口号\n2026-03-11 11:11:11  1  0  0  0"
        self.assertEqual(extract_ports(text), [evidence(2)])

    def test_combined_addresses_and_local_side_only(self):
        for label in ("BBP", "BBP端口", "BBP 端口号", "BBP Port No.", "CN-SRN-SN-PN", "BBPINFO",
                      "柜号-框号-槽号-端口号", "BBP端口信息", "本端光口号"):
            for sep in ("：", " = ", " ", "\n"):
                with self.subTest(label=label, sep=sep):
                    self.assertEqual(extract_ports(label + sep + "00/0/1/0"),
                                     [evidence(2 if sep == "\n" else 1)])
        for header in ("RRU端口  BBP端口", "RRU Port No.  BBP Port No.", "| RRU | BBP |"):
            with self.subTest(header=header):
                self.assertEqual(extract_ports(header + "\n| 0-64-2-2 | 0-0-1-0 |"), [evidence(2)])

    def test_preserve_each_source_instead_of_choosing_a_port(self):
        for command in ("DSP OPTPATHQUALITYDET:CN=0, SRN=0,SN=01,PN=0;",
                        "%%/*001*/DSP OPTPATHQUALITYDET:BBPINFO=\"0-0-1-0\";%%",
                        "dsp optpathqualitydet:BBPINFO=0-0-01-0,MODE=ALL;"):
            with self.subTest(command=command):
                text = command + "\nRETCODE = 0\nBBP端口：0-0-1-9\nBBP 0-0-1-0"
                self.assertEqual(extract_ports(text), [evidence(1, source="command"),
                                                       evidence(3, "0-0-1-9"), evidence(4)])

    def test_top_level_json_only_and_parser_contract(self):
        for bbp in ("0-0-01-0", dict(cn=0, srn=0, sn=1, pn=0), {"port": "0-0-1-0"}):
            text = json.dumps(dict(retCode=0, bbpInfo=bbp, previousBbpInfo="1-1-1-1",
                                   uplinkNodes=[{"distance": 41, "bbpInfo": "7-7-7-7"}],
                                   previous={"bbpInfo": "9-9-9-9"}, rruInfo="0-88-1-0",
                                   downlinkDiagnosis=["BBP 2-2-2-2"]))
            self.assertEqual(extract_ports(text), [evidence(None, source="json")])
            self.assertEqual(parse(text), dict(retCode=0, uplinkNodes=[{"distance": 41}],
                                                downlinkNodes=None, downlinkDiagnosis=["BBP 2-2-2-2"],
                                                uplinkDiagnosis=None))
        for value in (None, ["0-0-1-0"], {"previous": "1-1-1-1"}, "旧值 0-0-1-0"):
            self.assertFalse(extract_ports(json.dumps(dict(retCode=0, bbpInfo=value))))
        self.assertFalse(extract_ports('{"retCode":0,"bbpInfo":"0-0-1-0",}'))

    def test_history_and_advice_cannot_lend_evidence(self):
        for history in ("上 一 次下行光路质量探测详细信息", "历史探测结果", "Previous Detection", "Last Uplink"):
            with self.subTest(history=history):
                reply = history + """
柜号 框号 槽号 端口号
0 0 1 5
(结果个数 = 1)
BBP端口：0-0-1-6
=== Current Uplink Optical Path Quality Detection Diagnosis Result Analysis ===
BBP 0-0-1-7
DSP OPTPATHQUALITYDET:BBPINFO=2-2-2-2;
(Number of results = 2)
本次下行光路质量探测诊断结果分析
BBP 0-0-1-8
(结果个数 = 1)
本次光路质量探测结果
BBP 0-0-1-0"""
                self.assertEqual(extract_ports(reply), [evidence(14)])

    def test_incomplete_command_and_unrelated_or_malformed_rows(self):
        for text in ("DSP OPTPATHQUALITYDET:CN=0,SRN=0,SN=1,PN=1a;",
                     "DSP OPTPATHQUALITYDET:SRN=0,SN=1,PN=1;",
                     "DSP OPTPATHQUALITYDET:RRUINFO=0-0-1-0;",
                     "DSP SFP:CN=0,SRN=0,SN=1,PN=0;\n柜号 框号 槽号 端口号\n0 0 1 0",
                     "建议执行 DSP OPTPATHQUALITYDET:BBPINFO=0-0-1-0;",
                     "复查 BBP端口：0-0-1-0", "BBP 0-0-1-0 请检查", "BBP 0 0 1 0",
                     "BBP 0-0-1-0-3", "BBP 0-0-1-0m", "0-0-1-0",
                     "节点编号 节点类型 故障类型 距离(m)\n1 BBP 无 0\n2 0 1 0",
                     "柜号 框号 槽号 距离(m)\n0 0 1 0", "柜号 框号 槽号 端口号\n0 0 1 0m",
                     "RRU端口：0-64-1-0", "RRU端口信息\n柜号 框号 槽号 端口号\n0 64 1 0",
                     "RRU端口信息\nCN-SRN-SN-PN=0-64-1-0"):
            with self.subTest(text=text):
                self.assertEqual(extract_ports(text), [])


if __name__ == "__main__":
    unittest.main()
