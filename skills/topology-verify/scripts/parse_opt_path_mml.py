#!/usr/bin/env python3
"""从单条 DSP OPTPATHQUALITYDET 中英文回显或对应 JSON 提取本次验图输入。"""
import argparse
import json
from pathlib import Path
import re
import sys


RETCODE = re.compile(r"\bRETCODE\s*=\s*([+-]?\d+)\b", re.I)
COUNT = re.compile(r"[(（]\s*(?:结果个数|Number\s+of\s+results)\s*[=＝]\s*(\d+)\s*[)）]", re.I)
COLUMNS = re.compile(r"\s{2,}|\t")
SEPARATOR = re.compile(r"[-=─━—－＝_\s]+")
INTEGER = re.compile(r"[+-]?\d+")
CN = re.compile(r"^本次(下行|上行)光路质量探测(详细信息|诊断结果分析)$")
EN = re.compile(r"^Current (Downlink|Uplink) Optical Path Quality Detection "
                r"(Details|Diagnosis Result Analysis)$", re.I)
HISTORY = re.compile(r"^(?:[上前]\s*(?:一\s*)?次|历史|previous\b|last\b|history\b|historical\b)", re.I)
BOUNDARY = re.compile(r"^(?:"
                      r"本\s*次\s*[上下]\s*行\s*光路质量探测(?:详|诊)|"
                      r"current\s+(?:downlink|uplink)\s+optical\s+path\b)", re.I)
ADVICE_HEADERS = {"故障原因及处理建议", "fault cause and handling suggestions"}
KEYS = ("downlinkNodes", "uplinkNodes", "downlinkDiagnosis", "uplinkDiagnosis")
NODE_FIELDS = ("nodeNumber", "type", "nodeType", "faultType", "distance", "reflectivity", "loss")


def section_key(line):
    title = " ".join(line.split()).rstrip("：: ")
    match = CN.fullmatch(title.replace(" ", "")) or EN.fullmatch(title)
    if not match:
        return None
    direction, kind = (part.lower() for part in match.groups())
    key = "downlink" if direction in ("下行", "downlink") else "uplink"
    return key + ("Nodes" if kind in ("详细信息", "details") else "Diagnosis")


def node_cells(line):
    cells = COLUMNS.split(line)
    if len(cells) < 6:
        # A copy may have collapsed the padding. Keep multiword English cells intact.
        compact = line.split()
        if len(compact) == 6 and re.search(r"[\u3400-\u9fff]", compact[1] + compact[2]):
            cells = compact
    return cells


def from_mml(text, issues=None):
    codes, sections = [], {}
    active = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or SEPARATOR.fullmatch(line):
            continue
        found = RETCODE.findall(line)
        if found:
            codes.extend(int(code) for code in found)
            active = None
            continue
        title = line.strip("-=─━—－＝_").strip()
        key = section_key(title)
        if key:
            if key in sections:
                raise ValueError(f"重复的 {key} 段，请按单条完整回显提供输入")
            sections[key] = None
            active, items, problem = key, [], None
            continue
        if HISTORY.match(title) or BOUNDARY.match(title):
            active = None
            continue
        if active is None:
            continue
        count = COUNT.search(line)
        if count:
            expected = int(count[1])
            if not problem and expected != len(items):
                mismatch = f"结果计数为 {expected}，实际解析 {len(items)} 行"
                if active.endswith("Nodes"):
                    # Some replies count distinct nodes. Keep every measurement in input order.
                    distinct = len({row["nodeNumber"] for row in items})
                    if expected != distinct:
                        problem = f"{mismatch}，含 {distinct} 个不同节点编号"
                else:
                    problem = mismatch
            if not problem:
                sections[active] = items
            elif issues is not None:
                issues[active] = problem
            active = None
            continue
        if line.startswith(("---", "===")):
            active = None
            continue
        if active.endswith("Nodes"):
            if not line[:1].isdigit() and not re.match(r"^[+-]\d", line):
                continue
            cells = node_cells(line)
            if len(cells) != 6:
                problem = "节点行未分成六列，请核对列间空白"
                continue
            number, kind, fault, distance, reflectivity, loss = cells
            if not INTEGER.fullmatch(number) or not INTEGER.fullmatch(distance):
                problem = "节点编号或距离不是整数"
                continue
            try:
                items.append(dict(nodeNumber=int(number), type="下行" if active == "downlinkNodes" else "上行",
                                  nodeType=kind, faultType=fault, distance=int(distance),
                                  reflectivity=reflectivity, loss=loss))
            except ValueError:
                problem = "节点编号或距离超出整数转换限制"
        elif " ".join(line.split()).lower() not in ADVICE_HEADERS:
            items.append(line)
    if len(codes) > 1:
        raise ValueError("存在多条 RETCODE，请按单条完整回显提供输入")
    return {"retCode": codes[0] if codes else None, **sections}


def allowed_rows(key, rows):
    if not isinstance(rows, list):
        return None
    if key.endswith("Diagnosis"):
        return rows if all(isinstance(row,str) for row in rows) else None
    result = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        fields = {k:row[k] for k in NODE_FIELDS if k in row}
        if not fields or any(isinstance(v, (dict,list)) for v in fields.values()):
            return None
        for k in ("nodeNumber", "distance"):
            if fields.get(k) is not None:
                if not INTEGER.fullmatch(str(fields[k]).strip()):
                    return None
                fields[k] = int(fields[k])
        result.append(fields)
    return result


def parse(mml_text, verify=False, *, issues=None):
    """The same allowlist protects both interactive and verification output."""
    text = mml_text.lstrip("\ufeff \r\n\t")
    is_json = text.startswith(("{","["))
    raw = json.loads(text) if is_json else from_mml(text, issues)
    if not isinstance(raw, dict) or not ({"retCode", *KEYS} & raw.keys()):
        raise ValueError("无法识别本次光路探测输入")
    code = raw.get("retCode")
    if isinstance(code,str) and INTEGER.fullmatch(code.strip()):
        code = int(code)
    result = {"retCode": code if type(code) is int else None}
    for key in KEYS:
        result[key] = allowed_rows(key, raw.get(key))
        if issues is None or result[key] is not None or key in issues:
            continue
        if not is_json and key in raw:
            issues[key] = "缺少有效的结果计数，请核对该段结尾"
        elif raw.get(key) is not None:
            issues[key] = ("节点格式无效，请核对编号、距离和各列类型" if key.endswith("Nodes")
                           else "诊断格式无效，请核对是否为字符串数组")
        elif key.endswith("Nodes"):
            issues[key] = "未提供本次节点表"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="UTF-8 回显或 JSON，省略时读标准输入")
    parser.add_argument("--verify", action="store_true", help="紧凑输出本次验图的五个字段")
    parser.add_argument("--check", action="store_true", help="在标准错误中提示本次节点表缺失或段解析失败的原因")
    args = parser.parse_args()
    try:
        text = args.file.read_text(encoding="utf-8-sig") if args.file else sys.stdin.read()
        issues = {} if args.check else None
        result = parse(text, issues=issues)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False,
                         indent=None if args.verify else 2, separators=(",", ":") if args.verify else None))
        if issues:
            for key in KEYS:
                if key in issues:
                    print(key, issues[key], file=sys.stderr)
    except (OSError, ValueError, RecursionError) as error:
        message = "JSON 格式无效" if args.check and isinstance(error, json.JSONDecodeError) else str(error)
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
