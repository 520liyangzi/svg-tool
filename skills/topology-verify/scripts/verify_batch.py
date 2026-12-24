#!/usr/bin/env python3
"""Prepare independent OTDR review batches, resume gaps and score completed reviews."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

from batch_report import render_report
from verify_svg import inspect_files, save_snapshot, stamp


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("JSON 含重复键 " + key)
        obj[key] = value
    return obj


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def line(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"


def write(path, text):
    # The report directory belongs to this run. Never edit the case files or agent answers.
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def safe_name(name):
    return (isinstance(name, str) and bool(name.strip()) and name == name.strip()
            and not name.endswith(".") and not any(c in name for c in '/\\:\0')
            and all(c.isprintable() for c in name))


def input_path(root, *parts):
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("不使用输入中的符号链接")
    if not path.resolve().is_relative_to(root):
        raise ValueError("输入超出案例目录")
    return path


def remember(path, versions):
    versions[str(path)] = stamp(path)
    return str(path)


def aggregate(data):
    """Accept name -> response or a results array with explicit names. Never zip by order."""
    if isinstance(data, dict) and set(data) == {"results"}:
        data = data["results"]
    if isinstance(data, dict):
        return data
    if not isinstance(data, list):
        raise ValueError("responses.json 应按 name 提供响应")
    out = {}
    for item in data:
        if not isinstance(item, dict) or not safe_name(item.get("name")) or "response" not in item:
            raise ValueError("响应列表的每条记录都需要 name 和 response")
        if item["name"] in out:
            raise ValueError("响应列表包含重复 name")
        out[item["name"]] = item["response"]
    return out


def evidence(root, source, item, row, combined, versions, with_svg):
    name, files = row["name"], row["files"]
    response = input_path(root, name, "response.json")
    if response.is_file():
        if name in combined:
            raise ValueError("同名响应同时出现在目录和汇总文件中")
        files["response"] = remember(response, versions)
        actual = read(response)
    elif name in combined:
        files["response"] = str(source)
        actual = combined[name]
    else:
        raise ValueError("未找到实际响应")
    # A real, structured rejection can itself be the subject of an assembly test.
    if not (isinstance(actual, list) or (isinstance(actual, dict) and "error" in actual)):
        raise ValueError("响应应为完整数组或含 error 的实际拒绝结果")
    # Do not expose scenario names or self-check labels in the review packets.
    fields = ("chainType", "detectTime", "bbp", "rru", "baseline", "down", "up", "downDiag", "upDiag")
    packet = dict(id=row["id"], case={k: item[k] for k in fields if k in item}, response=actual)
    for label, filename in (("sfp", "sfp.txt"), ("optpath", "optpath.txt"), ("baseline", "baseline.json")):
        for path in (input_path(root, name, filename), input_path(root, filename)):
            if path.is_file():
                files[label] = remember(path, versions)
                break
    if with_svg:
        svg = input_path(root, name, "actual.svg")
        if not svg.is_file():
            packet["svg"] = None
            row["issues"].append("未提供 SVG，仅可核对组装或按已审规则确认无需绘图")
        else:
            files["svg"] = remember(svg, versions)
            summaries, records = inspect_files([svg], None, tolerate_bad_svg=True)
            row["svgMode"] = records["F1"]["mode"]
            packet["svg"] = dict(summary=summaries[0], token=save_snapshot(records))
    return line(packet)


def rule_ids(path, scope, versions):
    """An optional coverage list, not a second implementation of business logic."""
    if not path:
        return {}
    path = path.expanduser().resolve()
    remember(path, versions)
    plan = read(path)
    stages = {"assembly", "svg"} if scope == "full" else {"assembly"}
    if not isinstance(plan, dict) or set(plan) != stages:
        raise ValueError("规则清单需包含本轮各阶段的规则编号数组")
    for rules in plan.values():
        if not isinstance(rules, list) or not rules or not all(
                isinstance(s, str) and s.strip() == s and s for s in rules) or len(set(rules)) != len(rules):
            raise ValueError("请提供非空、无重复项的规则编号数组")
    return plan


def prepare(args):
    root = args.folder.expanduser().resolve()
    source = input_path(root, "cases.json")
    versions = {}
    remember(source, versions)
    data = read(source)
    cases = data.get("cases") if isinstance(data, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError("cases.json 需要非空 cases 数组")
    names = [x.get("name") if isinstance(x, dict) else None for x in cases]
    counts = Counter(n.casefold() for n in names if safe_name(n))
    combined = {}
    responses = input_path(root, "responses.json")
    if responses.is_file():
        remember(responses, versions)
        combined = aggregate(read(responses))
    unused = sorted(set(combined) - {n for n in names if safe_name(n)})
    warnings = ["没有对应 case 的响应 " + n for n in unused]
    knowledge = [remember(path.expanduser().resolve(), versions) for path in args.kb]
    scope = "full" if args.with_svg else "assembly"
    rules = rule_ids(args.rules, scope, versions)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    for sub in ("packets", "answers", "todo"):
        (out / sub).mkdir()
    rows, batches = [], []
    chunk, used = [], 0

    def flush():
        if chunk:
            batch = f"B{len(batches)+1:03d}"
            write(out / "packets" / (batch + ".jsonl"), "".join(chunk))
            batches.append(batch)
            chunk.clear()

    for i, (name, item) in enumerate(zip(names, cases)):
        row = dict(index=i, id=f"C{i+1:04d}", name=name if safe_name(name) else f"cases[{i}]",
                   files={"input": str(source)}, issues=[], batch=None)
        rows.append(row)
        try:
            if not safe_name(name) or counts[name.casefold()] != 1:
                raise ValueError("name 缺失、重复或不能用作单个目录名")
            raw = evidence(root, responses, item, row, combined, versions, args.with_svg)
        except (OSError, ValueError, RecursionError, OverflowError) as exc:
            row["issues"].append(str(exc))
            continue
        size = len(raw.encode())
        if chunk and (len(chunk) >= args.size or used + size > args.max_bytes):
            flush()
            used = 0
        row["batch"] = f"B{len(batches)+1:03d}"
        chunk.append(raw)
        used += size
    flush()
    for batch in batches:
        remember(out / "packets" / (batch + ".jsonl"), versions)
    manifest = dict(scope=scope, rules=rules, knowledge=knowledge, batches=batches,
                    cases=rows, warnings=warnings, versions=versions)
    write(out / "manifest.json", line(manifest))
    return progress(out)


def answers(path, ids, warnings):
    rows = defaultdict(list)
    if not path.is_file():
        return rows
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").split("\n"), 1):
        if not raw.strip():
            continue
        try:
            entry = json.loads(raw, object_pairs_hook=unique)
            if not isinstance(entry, dict) or entry.get("id") not in ids:
                raise ValueError()
            rows[entry["id"]].append(entry.get("checks"))
        except (TypeError, ValueError, RecursionError):
            warnings.append(f"{path.name} 第 {number} 行格式错误或编号不在本批")
    return rows


def judge(row, reviews, scope, rules):
    """Only complete, unambiguous judgments may leave the work queue."""
    if len(reviews) != 1:
        if reviews:
            row["issues"].append("重复答案，请合并为一条")
        return "PENDING"
    submitted = reviews[0]
    stages = {"assembly", "svg"} if scope == "full" else {"assembly"}
    if not isinstance(submitted, list) or not submitted:
        row["issues"].append("缺少逐项结论")
        return "PENDING"
    checks = []
    for check in submitted:
        if not isinstance(check, list) or len(check) != 6:
            row["issues"].append("检查项必须为六列数组")
            return "PENDING"
        stage, ids, state, expected, actual, evidence = check
        ids = ids if isinstance(ids, list) else [ids]
        if (not ids or not all(isinstance(v, str) and v.strip() for v in
                               (stage, state, expected, actual, evidence, *ids))
                or stage not in stages or state not in ("PASS", "FAIL", "UNKNOWN", "NA")
                or (len(ids) > 1 and state not in ("PASS", "NA"))):
            row["issues"].append("检查项的阶段、状态或六列格式错误")
            return "PENDING"
        checks.extend([stage, rid, state, expected, actual, evidence] for rid in ids)
    if {c[0] for c in checks} != stages:
        row["issues"].append("缺少阶段结论")
        return "PENDING"
    for stage, ids in rules.items():
        seen = {c[1] for c in checks if c[0] == stage}
        if seen != set(ids):
            row["issues"].append(stage + " 规则漏验或编号有误 " + ", ".join(sorted(seen ^ set(ids))))
            return "PENDING"
    if row.get("svgMode") in (None, "INVALID") and any(c[0] == "svg" and c[2] == "PASS" for c in checks):
        row["issues"].append("SVG 缺失或不可解析，不能判定绘图通过")
        return "PENDING"
    row["checks"] = checks
    states = {c[2] for c in checks}
    if "FAIL" in states:
        return "FAIL"
    if "UNKNOWN" in states or not states - {"NA"}:
        return "UNKNOWN"
    return "PASS"


def read_key(path):
    key = read(path) if path else {}
    if not isinstance(key, dict) or not all(
            isinstance(v, list) and all(isinstance(r, str) and r.strip() for r in v) for v in key.values()):
        raise ValueError("答案文件格式应为 name 到预期错误规则编号数组的映射")
    return key


def progress(out, *, finish=False, expectations=None):
    manifest = read(out / "manifest.json")
    for filename, version in manifest["versions"].items():
        if stamp(Path(filename)) != version:
            raise ValueError("输入或知识库已变化，请新建批次重新核对 " + Path(filename).name)
    key = read_key(expectations)
    warnings = manifest["warnings"]
    cases = manifest["cases"]
    warnings.extend("未找到对应案例的预期 " + n for n in sorted(set(key) - {r["name"] for r in cases}))
    grouped = defaultdict(dict)
    for row in cases:
        row.update(status="BLOCKED", checks=[], expected=key.get(row["name"]), match=None)
        if row["batch"]:
            grouped[row["batch"]][row["id"]] = row
    todo = {}
    for batch, members in grouped.items():
        filename = batch + ".jsonl"
        reviews = answers(out / "answers" / filename, members, warnings)
        pending = set()
        for ident, row in members.items():
            row["status"] = judge(row, reviews.get(ident, []), manifest["scope"], manifest["rules"])
            if row["status"] == "PENDING":
                pending.add(ident)
            if row["expected"] is not None and row["status"] in ("PASS", "FAIL"):
                failures = {c[1] for c in row["checks"] if c[2] == "FAIL"}
                if not any(c[2] == "UNKNOWN" for c in row["checks"]):
                    expected = set(row["expected"])
                    row["match"] = expected == failures
                    row["missed"] = sorted(expected - failures)
                    row["unexpected"] = sorted(failures - expected)
        dest = out / "todo" / filename
        if pending:
            todo[batch] = len(pending)
            with (out / "packets" / filename).open(encoding="utf-8") as stream:
                write(dest, "".join(raw for raw in stream if json.loads(raw)["id"] in pending))
        else:
            dest.unlink(missing_ok=True)
    summary = dict(total=len(cases), scope=manifest["scope"], batches=len(grouped),
                   counts=dict(Counter(row["status"] for row in cases)), todo=todo,
                   warnings=len(warnings))
    gaps = [dict(id=r["id"], batch=r["batch"], issues=r["issues"])
            for r in cases if r["status"] == "PENDING" and r["issues"]]
    write(out / "gaps.json", line(gaps))
    if finish:
        summary["labels"] = dict(Counter("unscored" if r["match"] is None else
                                         "matched" if r["match"] else "mismatched"
                                         for r in cases if r["expected"] is not None))
        summary["missedCases"] = sum(bool(r.get("missed")) for r in cases)
        summary["unexpectedCases"] = sum(bool(r.get("unexpected")) for r in cases)
        result = dict(**summary, cases=cases, knowledge=manifest["knowledge"], rules=manifest["rules"])
        result["warnings"] = warnings
        write(out / "report.json", line(result))
        write(out / "report.md", render_report(result))
    return summary


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("请使用正整数")
    return number


def main():
    cli = argparse.ArgumentParser(description="按案例分批核对 OTDR，业务判定由本地 AI 和已审规则完成")
    sub = cli.add_subparsers(dest="action", required=True)
    start = sub.add_parser("prepare", help="准备批次，不读取预期答案")
    start.add_argument("folder", type=Path, help="包含 cases.json 和实际响应的目录")
    start.add_argument("--out", type=Path, required=True, help="本轮新的输出目录")
    start.add_argument("--kb", action="append", type=Path, default=[], help="锁定审核规则文件，可重复指定")
    start.add_argument("--rules", type=Path, help="可选，按阶段列出应核规则 ID，漏验自动退回待办")
    start.add_argument("--with-svg", action="store_true", help="同时批量提取实际 SVG 摘要和补查快照")
    start.add_argument("--size", type=positive, default=10, help="每批最多案例数，默认 10")
    start.add_argument("--max-bytes", type=positive, default=65536, help="按字节切批，单例不拆分")
    for cmd, desc in (("status", "检查进度并只列出待办"), ("finish", "汇总报告，可选对照答案")):
        parser = sub.add_parser(cmd, help=desc)
        parser.add_argument("out", type=Path)
        if cmd == "finish":
            parser.add_argument("--expectations", type=Path, help="可选，按案例名列出的预期错误规则列表")
    args = cli.parse_args()
    try:
        summary = (prepare(args) if args.action == "prepare"
                   else progress(args.out, finish=args.action == "finish",
                                 expectations=getattr(args, "expectations", None)))
        print(line(summary), end="")
    except (OSError, ValueError, RecursionError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
