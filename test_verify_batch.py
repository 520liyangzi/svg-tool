"""End-to-end batch review with synthetic cases and simulated reviewer answers."""
from html import unescape
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from install_skill import BASE, NAME, install


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def answer(number, verdict="PASS", rule="D-01", direction="UP"):
    expected = "DOWN" if verdict == "FAIL" else direction
    return {"id": f"C{number:04d}", "checks": [
        ["assembly", rule, verdict, expected, direction, "response[0].probeType"]]}


class BatchTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.folder = self.root / "案例 输入"
        self.out = self.root / "验收 输出"
        self.skill = BASE / "skills" / NAME

    def cli(self, *args):
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        script = self.skill / "scripts" / "verify_batch.py"
        result = subprocess.run([sys.executable, "-B", script, *args], env=env, cwd=self.root,
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def prepare(self, names, *options):
        cases = [dict(name=name, bbp=dict(cn=0, srn=0, sn=1, port=1),
                      rru=dict(cn=0, srn=64, sn=1, port=1), detectTime="2026-03-21 19:36:43",
                      down=[dict(nodeNumber=1, distance=i)]) for i, name in enumerate(names)]
        write_json(self.folder / "cases.json", {"cases": cases})
        self.cli("prepare", self.folder, "--out", self.out, "--size", "10", *options)
        return cases

    def submit(self, rows, batch="B001.jsonl"):
        (self.out / "answers" / batch).write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")

    def finish(self, *options):
        self.cli("finish", self.out, *options)
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["scope"], "assembly")
        self.assertEqual(report["total"], len(report["cases"]))
        self.assertTrue((self.out / "report.md").stat().st_size)
        return report["cases"]

    def test_installed_105_same_ports_bound_by_name_without_reordering_directions(self):
        self.skill = install(self.root / "standalone" / "skills")
        names = [f"PRIVATE-{i:03d}" for i in range(105, 0, -1)]
        responses = {}
        for i, name in enumerate(names):
            pair = [dict(probeType=direction, lineInfo=[dict(length=i)])
                    for direction in ("UP", "DOWN")]
            responses[name] = pair if i % 2 else pair[::-1]
        write_json(self.folder / "responses.json", dict(reversed(list(responses.items()))))
        cases = self.prepare(names)
        packets = sorted((self.out / "packets").glob("*.jsonl"))
        self.assertEqual([p.name for p in packets], [f"B{i:03d}.jsonl" for i in range(1, 12)])
        for batch, path in enumerate(packets):
            rows = read_rows(path)
            self.assertEqual(len(rows), 10 if batch < 10 else 5)
            self.assertNotIn("PRIVATE-", path.read_text(encoding="utf-8"))
            answers = []
            for i, row in enumerate(rows, batch * 10):
                self.assertEqual(row["id"], f"C{i + 1:04d}")
                self.assertNotIn("name", row["case"])
                self.assertEqual(row["case"]["down"], cases[i]["down"])
                self.assertEqual(row["response"], responses[names[i]])
                answers.append(answer(i + 1, direction=row["response"][0]["probeType"]))
            self.submit(reversed(answers), path.name)
        results = self.finish()
        self.assertEqual([(r["index"], r["name"], r["id"], r["status"]) for r in results],
                         [(i, name, f"C{i + 1:04d}", "PASS") for i, name in enumerate(names)])

    def test_labels_only_grade_the_review_and_never_change_actual_verdicts(self):
        names = ["bad", "good", "missed", "false-alarm", "unlabelled", "wrong-rule"]
        for name in names:
            write_json(self.folder / name / "response.json", [{"probeType": "UP"}])
        kb = self.root / "规则.md"
        kb.write_text("D-01 方向\nD-02 节点\n", encoding="utf-8")
        self.prepare(names, "--kb", kb)
        for row in read_rows(self.out / "packets" / "B001.jsonl"):
            self.assertNotIn("expected", row)
            self.assertNotIn("name", row["case"])
        self.submit([answer(1, "FAIL"), answer(2), answer(3), answer(4, "FAIL"),
                     answer(5, "FAIL"), answer(6, "FAIL", "D-02")])
        labels = self.root / "答案.json"
        write_json(labels, {"bad": ["D-01"], "good": [], "missed": ["D-01"],
                            "false-alarm": [], "wrong-rule": ["D-01"]})
        results = self.finish("--expectations", labels)
        self.assertEqual([(r["name"], r["status"], r["expected"], r["match"]) for r in results], [
            ("bad", "FAIL", ["D-01"], True), ("good", "PASS", [], True),
            ("missed", "PASS", ["D-01"], False), ("false-alarm", "FAIL", [], False),
            ("unlabelled", "FAIL", None, None), ("wrong-rule", "FAIL", ["D-01"], False)])
        markdown = (self.out / "report.md").read_text(encoding="utf-8")
        for value in ("bad", "D-01", "response[0].probeType"):
            self.assertIn(value, unescape(markdown))

    def test_status_rebuilds_only_unanswered_rows_and_does_not_lose_evidence(self):
        names = ["one", "two", "three"]
        write_json(self.folder / "responses.json", {name: [{"probeType": "UP"}] for name in names})
        self.prepare(names)
        packet = read_rows(self.out / "packets" / "B001.jsonl")
        self.submit([answer(3, "FAIL"), answer(1)])
        self.cli("status", self.out)
        self.assertEqual(read_rows(self.out / "todo" / "B001.jsonl"), [packet[1]])
        self.assertEqual([r["status"] for r in self.finish()], ["PASS", "PENDING", "FAIL"])
        self.submit([answer(3, "FAIL"), answer(1), answer(2, "UNKNOWN")])
        self.cli("status", self.out)
        self.assertFalse(any(read_rows(p) for p in (self.out / "todo").glob("*.jsonl")))
        self.assertEqual([r["status"] for r in self.finish()], ["PASS", "UNKNOWN", "FAIL"])

    def test_missing_response_and_duplicate_answer_do_not_hide_valid_rows(self):
        write_json(self.folder / "responses.json",
                   {"duplicate": [{"probeType": "UP"}], "valid": [{"probeType": "DOWN"}]})
        self.prepare(["missing", "duplicate", "valid"])
        self.submit([answer(2), answer(2), answer(3, direction="DOWN")])
        missing, duplicate, valid = self.finish()
        self.assertEqual(missing["status"], "BLOCKED")
        self.assertTrue(missing["issues"])
        self.assertNotEqual(duplicate["status"], "PASS")
        self.assertTrue(duplicate["issues"])
        self.assertEqual((valid["name"], valid["status"]), ("valid", "PASS"))
        self.assertTrue(valid["checks"])
        self.assertTrue(valid["files"])

    def test_rules_need_full_coverage_and_are_locked(self):
        plan = self.root / "plan.json"
        write_json(plan, {"assembly": ["D-01", "D-02"]})
        write_json(self.folder / "responses.json", {"A": [{"probeType": "UP"}]})
        self.prepare(["A"], "--rules", plan)
        self.submit([answer(1)])
        self.cli("status", self.out)
        self.assertIn("D-02", (self.out / "gaps.json").read_text(encoding="utf-8"))
        self.assertEqual(self.finish()[0]["status"], "PENDING")
        self.submit([answer(1, rule=["D-01", "D-02"])])
        row, = self.finish()
        self.assertEqual((row["status"], len(row["checks"])), ("PASS", 2))
        write_json(plan, {"assembly": ["D-01"]})
        with self.assertRaisesRegex(AssertionError, "变化"):
            self.cli("status", self.out)

    def test_full_mode_requires_two_stages_and_actual_svg(self):
        self.skill = install(self.root / "standalone" / "skills")
        write_json(self.folder / "responses.json", {"A": [{"probeType": "UP"}], "B": []})
        (self.folder / "A").mkdir()
        shutil.copyfile(BASE / "examples" / "verify" / "otdr" / "actual.svg",
                        self.folder / "A" / "actual.svg")
        self.prepare(["A", "B"], "--with-svg")
        a, b = read_rows(self.out / "packets" / "B001.jsonl")
        self.assertIn("下行链路", a["svg"]["summary"])
        self.assertIsNone(b["svg"])
        detail = subprocess.run([sys.executable, "-B", self.skill / "scripts" / "verify_svg.py",
                                 "--details", a["svg"]["token"], "ROOT", "--only", "canvas"],
                                capture_output=True, check=True, encoding="utf-8")
        self.assertIn("ROOT", detail.stdout)
        def submit_and_read(rows):
            self.submit(rows)
            self.cli("finish", self.out)
            report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
            return [c["status"] for c in report["cases"]]
        first, second = answer(1), answer(2)
        second["checks"].append(["svg", "P-01", "PASS", "应有画布", "有", "ROOT"])
        self.assertEqual(submit_and_read([first, second]), ["PENDING", "PENDING"])
        first["checks"].append(["svg", "P-01", "PASS", "应有画布", "有", "ROOT"])
        second["checks"][1] = ["svg", "P-01", "UNKNOWN", "应有画布", "缺图", "无实图"]
        self.assertEqual(submit_and_read([first, second]), ["PASS", "UNKNOWN"])

    def test_large_case_is_not_truncated_and_clashing_inputs_are_blocked(self):
        value = "光纤弯折" * 1500
        write_json(self.folder / "responses.json", {"results": [
            {"name": "large", "response": [{"value": value}]},
            {"name": "bad", "response": {"error": "bad request"}},
            {"name": "conflict", "response": []}]})
        write_json(self.folder / "conflict" / "response.json", [])
        self.prepare(["large", "bad", "conflict", "dup", "dup", "../ignore"], "--max-bytes", "500")
        one, = read_rows(self.out / "packets" / "B001.jsonl")
        two, = read_rows(self.out / "packets" / "B002.jsonl")
        self.assertEqual(one["response"][0]["value"], value)
        self.assertEqual(two["response"]["error"], "bad request")
        self.assertEqual([c["status"] for c in self.finish()], ["PENDING"] * 2 + ["BLOCKED"] * 4)


if __name__ == "__main__":
    unittest.main()
