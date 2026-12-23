"""The same rule ownership must hold at every host concurrency limit."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

from install_skill import BASE, NAME, install


ENTRY = BASE / "skills" / NAME / "scripts" / "review_plan.py"
OWNERS = {
    "shared": {"2": "D-01~30"},
    "layout": {"1": "P-01~09", "4": "C-01~08", "11": "L-01~18"},
    "elements": {"5": "F-01~09", "6": "N-01~06", "9": "M-01~09"},
    "devices": {"3": "B-01~10", "7": "U-01~06", "8": "T-01~05"},
    "events": {"10": "E-01~19"},
}


class ReviewPlanTests(unittest.TestCase):
    def test_each_rule_has_one_owner_regardless_of_slots(self):
        plan = runpy.run_path(str(ENTRY))["plan"]
        lanes = ["layout", "elements", "devices", "events"]
        all_workers = [[lane] for lane in lanes]
        for slots in (0, 1, 2, 3, 4, 8):
            with self.subTest(slots=slots):
                result = plan(slots)
                self.assertNotIn("baselineLines", result)
                self.assertEqual(result["owners"], OWNERS)
                self.assertEqual(result["once"], "shared")
                expected = [["layout", "events"]] if slots == 1 else all_workers[:slots]
                self.assertEqual(result["subagents"], expected)
                self.assertEqual(result["coordinator"], lanes[1:3] if slots == 1 else lanes[slots:])
                order = [result["once"], *result["coordinator"]]
                order.extend(lane for worker in result["subagents"] for lane in worker)
                ids = []
                for lane in order:
                    for rule in result["owners"][lane].values():
                        start, end = rule.split("~")
                        ids.extend((start[0], n) for n in range(int(start[2:]), int(end)+1))
                self.assertEqual(len(ids), 129)
                self.assertEqual(len(set(ids)), 129)

    def test_index_only_routes_unambiguous_chapters_without_disclosing_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kb = root / "已审 规则.md"
            kb.write_text("# OTDR\n## 1. 公共\nPRIVATE\n## 第 2 章 数据\n### 2.1 映射\n"
                          "```md\n## 3. 伪标题\n```\n## 4、布局\n## 4. 重名\n"
                          "## 11. 坐标\nPRIVATE\n## 12. EX 示例\n## 13. Q 待确认\n"
                          "## 14. 基线\n## 15. 告警\n", encoding="utf-8-sig")
            installed = install(root / "skills") / "scripts" / ENTRY.name
            expected = {str(n): None for n in range(1, 12)}
            expected.update({"1": [2, 3], "2": [4, 8], "11": [11, 12]})
            for script in (ENTRY, installed):
                with self.subTest(script=script):
                    cmd = [sys.executable, "-B", script, "--slots", "3", "--kb", kb]
                    proc = subprocess.run(cmd, cwd=root, capture_output=True, check=True)
                    self.assertNotIn(b"PRIVATE", proc.stdout + proc.stderr)
                    result = json.loads(proc.stdout)
                    self.assertEqual(result["lines"], expected)
                    self.assertEqual(result["baselineLines"], [[15, 15]])
                    self.assertEqual(result["coordinator"], ["events"])

    def test_baseline_sections_include_children_once_and_keep_rule_ownership(self):
        plan = runpy.run_path(str(ENTRY))["plan"]
        kb = ("# OTDR\n## 1. 通用\n### 无基线绘制\nPRIVATE\n"
              "#### 有基线例外\n### 其他\n## 第 14 章 绘图\nPRIVATE\n"
              "### Baseline\n## 附录\n### BASELINE 绘制\nPRIVATE\n")
        result = plan(4, kb)
        self.assertEqual(result["baselineLines"], [[3, 5], [7, 9], [11, 12]])
        self.assertEqual(result["lines"]["1"], [2, 6])
        self.assertEqual(result["owners"], OWNERS)
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_baseline_requires_a_heading_outside_code(self):
        plan = runpy.run_path(str(ENTRY))["plan"]
        kb = ("# OTDR\n正文提及基线 baseline\n```md\n## 14. 绘图\n```\n"
              "~~~\n## 基线\n~~~\n    ## Baseline\n## 140. 其他\n")
        self.assertEqual(plan(1, kb)["baselineLines"], [])


if __name__ == "__main__":
    unittest.main()
