"""Offline CLI regressions using only synthetic MML replies and business JSON."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from install_skill import BASE, NAME, install


SCRIPT = Path("scripts") / "parse_opt_path_mml.py"
PARSER = BASE / "skills" / NAME / SCRIPT
MODES = ((), ("--verify",))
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
NODE = dict(nodeNumber=1, type="下行", nodeType="连接器", faultType="无",
            distance=105, reflectivity="-42.00", loss="0.00")
NO_SECTIONS = dict(retCode=0, downlinkNodes=None, uplinkNodes=None,
                   downlinkDiagnosis=None, uplinkDiagnosis=None)
CURRENT = dict(NO_SECTIONS, downlinkNodes=[NODE], uplinkDiagnosis=["检查连接器 A"])


class OptPathMmlTests(unittest.TestCase):
    def invoke(self, reply, *args, parser=PARSER, expected=0):
        result = subprocess.run([sys.executable, "-B", str(parser), *args],
                                input=reply, encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected:
            self.assertEqual(result.stdout, "")
        elif "--check" not in args:
            self.assertEqual(result.stderr, "")
        return result.stdout, result.stderr

    def assert_reply(self, reply, expected):
        for args in MODES:
            with self.subTest(args=args):
                stdout, _ = self.invoke(reply, *args)
                self.assertEqual(json.loads(stdout), expected)

    def assert_isolated(self, clean, variants, expected):
        # Compare everything available to the downstream verifier, including diagnostics.
        for args in MODES:
            reference = self.invoke(clean, *args)
            self.assertEqual(json.loads(reference[0]), expected)
            for label, reply in variants.items():
                with self.subTest(args=args, variant=label):
                    self.assertEqual(self.invoke(reply, *args), reference)

    def test_chinese_stdin_exact_schema(self):
        self.assert_reply(SUCCESS + DETAIL + ONE + DIAGNOSIS, CURRENT)

    def test_node_count_preserves_every_fault_row_in_both_modes(self):
        numbers = [1, 2, 3, 4, 4, 4, 4, 5, 6, 7, 8, 9]
        reply = SUCCESS + "本次下行光路质量探测详细信息\n"
        for i, number in enumerate(numbers):
            kind = "光纤  光纤弯折" if number == 4 else "连接器  无"
            reply += f"{number}  {kind}  {997+i}  -42.00  0.00\n"
        reply += "(结果个数 = 9)\n本次上行光路质量探测详细信息\n"
        reply += "".join(f"{i}  连接器  无  {i*50}  --  --\n" for i in range(1, 9))
        reply += "(结果个数 = 8)\n"
        for args in MODES:
            stdout, stderr = self.invoke(reply, *args, "--check")
            self.assertEqual(stderr, "")
            result = json.loads(stdout)
            down = result["downlinkNodes"]
            self.assertEqual([r["nodeNumber"] for r in down], numbers)
            self.assertEqual([r["distance"] for r in down if r["nodeNumber"] == 4],
                             [1000, 1001, 1002, 1003])
            self.assertEqual([r["nodeNumber"] for r in result["uplinkNodes"]], list(range(1, 9)))

    def test_either_node_count_is_valid_but_diagnosis_counts_rows_only(self):
        reply = SUCCESS + DETAIL + ONE + """Current Uplink Optical Path Quality Detection Details
31  Optical Fiber  Bend  10  --  --
7   Optical Fiber  Bend  20  --  --
31  Optical Fiber  Bend  30  --  --
(Number of results = {count})
"""
        advice = DIAGNOSIS.replace("检查连接器 A", "检查连接器 A\n检查连接器 A")
        for count in (2, 3):
            stdout, stderr = self.invoke(reply.format(count=count) + advice, "--verify", "--check")
            result = json.loads(stdout)
            self.assertEqual([r["nodeNumber"] for r in result["uplinkNodes"]], [31, 7, 31])
            self.assertIsNone(result["uplinkDiagnosis"])
            self.assertEqual(stderr.split()[0], "uplinkDiagnosis")
        stdout, stderr = self.invoke(reply.format(count=4) + DIAGNOSIS, "--verify", "--check")
        self.assertEqual(json.loads(stdout), CURRENT)
        for item in ("uplinkNodes", "结果计数为 4", "实际解析 3 行", "2 个不同节点编号"):
            self.assertIn(item, stderr)

    def test_unicode_padding_tabs_and_collapsed_chinese_table(self):
        for space in ("\u00a0\u00a0", "\u3000\u3000", " \u2002", "\t", " \t  ", " "):
            with self.subTest(space=repr(space)):
                detail = DETAIL.replace("  ", space)
                reply = SUCCESS + detail + "---\u00a0\u00a0---\n--- " + ONE + DIAGNOSIS
                self.assert_reply(reply, CURRENT)

    def test_english_multiword_columns_and_prefixed_counts(self):
        reply = """RETCODE = 0
=== Current Uplink Optical Path Quality Detection Details ===
------　　------　　------
2	Optical Connector	No Fault	0	--	1.20
Total (Number  of results = 1)
"""
        node = dict(nodeNumber=2, type="上行", nodeType="Optical Connector", faultType="No Fault",
                    distance=0, reflectivity="--", loss="1.20")
        self.assert_reply(reply, dict(NO_SECTIONS, uplinkNodes=[node]))
        self.assert_reply(reply.replace("\t", " "), NO_SECTIONS)

    def test_direction_comes_from_title_even_if_advice_mentions_other_nodes(self):
        advice = DIAGNOSIS.replace("检查连接器 A", "下行节点2、4")
        detail = DETAIL.replace("  ", "\u3000\u3000") + "汇总（结果个数＝1）\n"
        self.assert_reply(SUCCESS + advice + detail, dict(CURRENT, uplinkDiagnosis=["下行节点2、4"]))
        # A damaged next heading must not lend the preceding table its count.
        for heading in ("本次上行光路质量探测详细…", "Current Uplink Optical Path Quality Detection Det…"):
            with self.subTest(heading=heading):
                reply = SUCCESS + DETAIL + heading + "\n" + ONE + advice
                self.assert_reply(reply, dict(NO_SECTIONS, uplinkDiagnosis=["下行节点2、4"]))

    def test_check_keeps_stdout_and_explains_only_missing_or_invalid_sections(self):
        uplink = DETAIL.replace("下行", "上行") + ONE
        for args in MODES:
            cases = [
                (DETAIL + ONE, "uplinkNodes", "未提供本次节点表"),
                (DETAIL + uplink, "downlinkNodes", "缺少有效的结果计数"),
                (DETAIL + "(结果个数 = 2)\n" + uplink, "downlinkNodes", "实际解析 1 行"),
                (DETAIL.replace("连接器", "私密  内容") + ONE + uplink, "downlinkNodes", "六列"),
                (DETAIL.replace("  ", " ").replace("105", "1_5") + ONE + uplink, "downlinkNodes", "整数"),
                (DETAIL + ONE + uplink + DIAGNOSIS.replace("= 1", "= 2"), "uplinkDiagnosis", "实际解析 1 行"),
            ]
            for section, field, reason in cases:
                with self.subTest(args=args, field=field, reason=reason):
                    reply = SUCCESS + section
                    stdout, stderr = self.invoke(reply, *args, "--check")
                    self.assertEqual(stdout, self.invoke(reply, *args)[0])
                    self.assertIsNone(json.loads(stdout)[field])
                    self.assertEqual(len(stderr.splitlines()), 1)
                    self.assertTrue(stderr.startswith(field), stderr)
                    self.assertIn(reason, stderr)
                    self.assertNotIn("私密", stderr)
            self.assertEqual(self.invoke(SUCCESS + DETAIL + ONE + uplink, *args, "--check")[1], "")

    def test_check_cannot_expose_history_or_line_locations(self):
        history = "上 一 次上行光路质量探测详细信息\n1  历史  无  bad  --  --\n汇总" + ONE
        incomplete = SUCCESS + DETAIL
        reference = self.invoke(incomplete, "--verify", "--check")
        self.assertEqual(self.invoke(incomplete + history * 2, "--verify", "--check"), reference)
        self.assertIn("downlinkNodes 缺少", reference[1])
        self.assertIn("uplinkNodes 未提供", reference[1])
        self.assertNotRegex(reference[1], r"\d|历史|bad|Diagnosis")
        missing = self.invoke(SUCCESS, "--check")
        self.assertEqual(self.invoke(SUCCESS + history, "--check"), missing)
        self.assertEqual(missing[1].count("未提供本次节点表"), 2)
        self.assertEqual(self.invoke(json.dumps(dict(NO_SECTIONS, previousDownlinkNodes=[NODE])),
                                     "--check"), missing)
        broken = self.invoke('{"retCode": 0,\n "previousDownlinkDiagnosis": ["历史",}', "--check", expected=2)
        self.assertNotRegex(broken[1], r"\d|历史|previous")

    def test_english_file_in_installed_skill(self):
        reply = """RETCODE = 0
Current Downlink Optical Path Quality Detection Details
Node Number  Node Type  Fault Type  Distance(m)  Reflectivity(dB)  Loss(dB)
2  Optical Connector  No Fault  0  --  1.20
(Number of results = 1)
Previous Uplink Optical Path Quality Detection Diagnosis Result Analysis
Fault Cause and Handling Suggestions
Discard this suggestion
(Number of results = 1)
Current Uplink Optical Path Quality Detection Diagnosis Result Analysis
Fault Cause and Handling Suggestions
Check connector A
Check connector B
(Number of results = 2)
"""
        node = dict(nodeNumber=2, type="下行", nodeType="Optical Connector", faultType="No Fault",
                    distance=0, reflectivity="--", loss="1.20")
        expected = dict(NO_SECTIONS, downlinkNodes=[node],
                        uplinkDiagnosis=["Check connector A", "Check connector B"])
        with tempfile.TemporaryDirectory() as tmp:
            parser = install(Path(tmp) / "本地 Agent") / SCRIPT
            source = Path(tmp) / "光路 回显.txt"
            source.write_text(reply, encoding="utf-8-sig")
            for args in MODES:
                with self.subTest(args=args):
                    output = self.invoke("", source, *args, parser=parser)
                    self.assertEqual(output, self.invoke(reply, *args))
                    self.assertEqual(json.loads(output[0]), expected)

    def test_missing_count_preserves_next_section(self):
        self.assert_reply(SUCCESS + DETAIL + DIAGNOSIS, dict(CURRENT, downlinkNodes=None))

    def test_empty_section_is_distinct_from_missing(self):
        empty = "本次上行光路质量探测详细信息\n(结果个数 = 0)\n"
        empty += "本次下行光路质量探测诊断结果分析\n(结果个数 = 0)\n"
        self.assert_reply(SUCCESS + empty, dict(NO_SECTIONS, uplinkNodes=[], downlinkDiagnosis=[]))

    def test_bad_counts_and_distances_invalidate_only_the_affected_section(self):
        bad_row = "2  连接器  无  bad  -42.00  0.00\n"
        for section in (DETAIL + "(结果个数 = 2)\n", DETAIL + "(结果个数 = bad)\n",
                        DETAIL.replace("105", "bad") + ONE, DETAIL + bad_row + ONE):
            with self.subTest(section=section):
                self.assert_reply(SUCCESS + section + DIAGNOSIS, dict(CURRENT, downlinkNodes=None))
        self.assert_reply(SUCCESS + DETAIL + ONE + DIAGNOSIS.replace("= 1", "= 0"),
                          dict(CURRENT, uplinkDiagnosis=None))

    def test_missing_and_nonzero_return_codes(self):
        self.assert_reply(DIAGNOSIS, dict(CURRENT, retCode=None, downlinkNodes=None))
        self.assert_reply("RETCODE = 17\n" + DIAGNOSIS, dict(CURRENT, retCode=17, downlinkNodes=None))

    def test_refuses_to_merge_replies(self):
        history = DIAGNOSIS.replace("本次", "上一次").replace("检查连接器 A", "历史建议")
        for reply in (SUCCESS + DETAIL + ONE + SUCCESS + DIAGNOSIS,
                      "RETCODE = 0  RETCODE = 1\n" + DIAGNOSIS):
            for args in MODES:
                with self.subTest(args=args, reply=reply):
                    output = self.invoke(reply, *args, expected=2)
                    self.assertIn("RETCODE", output[1].upper())
                    self.assertEqual(self.invoke(reply + history * 2, *args, expected=2), output)

    def test_history_cannot_change_the_verification_input(self):
        head = SUCCESS + DETAIL + ONE
        tail = DETAIL.replace("下行", "上行") + ONE + DIAGNOSIS + DIAGNOSIS.replace("上行", "下行")
        expected = dict(CURRENT, uplinkNodes=[dict(NODE, type="上行")],
                        downlinkDiagnosis=["检查连接器 A"])
        previous = (DETAIL + ONE + tail).replace("本次", "上次").replace("105", "998877")
        previous = previous.replace("检查连接器 A", "历史建议 B")
        broken = previous.replace("上次", "上一次").replace("998877", "非法距离").replace(ONE, "")
        english = """Previous Uplink Optical Path Quality Detection Details
3  History Only  Fault  invalid  --  --
(Number of results = 72)
Previous Downlink Optical Path Quality Detection Diagnosis Result Analysis
Old advice
(Number of results = bad)
"""
        self.assert_isolated(head + tail, {
            "历史在前": SUCCESS + previous + DETAIL + ONE + tail,
            "历史在后": head + tail + previous,
            "修改并重复历史": head + previous.replace("998877", "753951") + previous + tail,
            "历史无计数": head + broken + broken + tail,
            "英文历史计数损坏": head + english + english + tail,
        }, expected)
        self.assert_isolated(SUCCESS, {"仅历史": SUCCESS + previous + broken + english}, NO_SECTIONS)

    def test_history_cannot_supply_a_missing_current_count(self):
        # The first count after the incomplete section belongs to a different period.
        incomplete = SUCCESS + DIAGNOSIS.removesuffix(ONE)
        continuation = DETAIL + ONE
        variants = {}
        for heading in ("上一次下行光路质量探测诊断结果分析", "上次下行光路质量探测诊断…",
                        "Previous Uplink Optical Path Quality Detection Details"):
            variants[heading] = incomplete + heading + "\n过期建议\n(结果个数 = 3)\n" + continuation
        self.assert_isolated(incomplete + continuation, variants, dict(CURRENT, uplinkDiagnosis=None))

    def test_json_allowlist_applies_to_both_directions_and_each_node(self):
        current = dict(CURRENT, uplinkNodes=[dict(NODE, type="上行")], downlinkDiagnosis=[])
        variants = {}
        for value in ("历史建议 A", {"deep": ["历史建议 B"]}):
            extra = dict(previousDownlinkNodes=[value], previousUplinkNodes=[value],
                         previousDownlinkDiagnosis=[value], previousUplinkDiagnosis=[value],
                         warnings=[value], sections={"downlinkNodes": {"rowLines": [99]}},
                         detectTime=value, bbpInfo=value, raw=value)
            dirty = dict(current, **extra)
            for key in ("downlinkNodes", "uplinkNodes"):
                dirty[key] = [dict(current[key][0], **extra)]
            variants[str(value)] = json.dumps(dirty, ensure_ascii=False)
        self.assert_isolated(json.dumps(current), variants, current)

    def test_json_missing_fields_are_not_filled_from_history(self):
        reply = dict(uplinkNodes=[], previousDownlinkNodes=[NODE], previousUplinkDiagnosis=["历史建议"])
        self.assert_reply(json.dumps(reply), dict(NO_SECTIONS, retCode=None, uplinkNodes=[]))

    def test_json_does_not_pass_nested_objects_as_scalar_values(self):
        hidden = {"previousDownlinkDiagnosis": ["历史建议"]}
        reply = dict(CURRENT, downlinkNodes=[dict(NODE, loss=hidden)],
                     uplinkDiagnosis=[hidden], downlinkDiagnosis=["保留本次建议"])
        self.assert_reply(json.dumps(reply), dict(NO_SECTIONS, downlinkDiagnosis=["保留本次建议"]))

    def test_json_invalid_distance_invalidates_only_its_direction(self):
        reply = dict(CURRENT, downlinkNodes=[NODE, dict(NODE, nodeNumber=2, distance="bad")])
        self.assert_reply(json.dumps(reply), dict(CURRENT, downlinkNodes=None))


if __name__ == "__main__":
    unittest.main()
