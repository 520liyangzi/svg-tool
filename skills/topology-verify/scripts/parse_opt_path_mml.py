#!/usr/bin/env python3
"""离线解析一条中英文 DSP OPTPATHQUALITYDET 回显，输入为 UTF-8 文件或 stdin。"""
import argparse
import json
from pathlib import Path
import re
import sys


RETCODE = re.compile(r"\bRETCODE\s*=\s*([+-]?\d+)\b", re.I)
COUNT = re.compile(r"^\(\s*(?:结果个数|Number of results)\s*=\s*(\d+)\s*\)", re.I)
COLUMNS = re.compile(r"(?: {2,}| *\t[ \t]*)")
CN = re.compile(r"^(本次|上次)(下行|上行)光路质量探测(详细信息|诊断结果分析)$")
EN = re.compile(r"^(Current|Previous) (Downlink|Uplink) Optical Path Quality Detection "
                r"(Details|Diagnosis Result Analysis)$", re.I)
ADVICE_HEADERS = {"故障原因及处理建议", "fault cause and handling suggestions"}
KEYS = ("downlinkNodes", "uplinkNodes", "downlinkDiagnosis", "uplinkDiagnosis")


def section_key(line):
    title = " ".join(line.split())
    match = CN.fullmatch(title) or EN.fullmatch(title)
    if not match:
        return None
    period, direction, kind = (part.lower() for part in match.groups())
    key = "downlink" if direction in ("下行", "downlink") else "uplink"
    key += "Nodes" if kind in ("详细信息", "details") else "Diagnosis"
    return "previous" + key[0].upper() + key[1:] if period in ("上次", "previous") else key


def read_result(text):
    """Keep source lines and counts separate from the business-oriented JSON."""
    lines = text.lstrip("\ufeff").splitlines()
    codes = [(i, int(m[1])) for i, line in enumerate(lines, 1) for m in RETCODE.finditer(line)]
    if len(codes) > 1:
        raise ValueError("存在多条 RETCODE，请按回显分别解析，避免混合不同探测批次")
    result = {"retCode": codes[0][1] if codes else None}
    result.update({key: [] for key in KEYS})
    result.update({"previous" + key[0].upper() + key[1:]: [] for key in KEYS})
    sections, warnings = {}, []
    if not codes:
        warnings.append("未找到有效 RETCODE，无法确认查询成功")
    active = None
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or set(line) <= set("-= \t"):
            continue
        key = section_key(line)
        if key:
            if key in sections:
                raise ValueError(f"第 {number} 行重复出现 {key}，请确认分页或探测批次")
            sections[key] = {"line": number, "declared": None, "rowLines": []}
            active = key
            continue
        if active is None:
            continue
        info = sections[active]
        count = COUNT.match(line)
        if count:
            info["declared"] = int(count[1])
            parsed = len(result[active])
            if parsed != info["declared"]:
                warnings.append(f"{active} 第 {number} 行声明 {count[1]} 条，实际解析 {parsed} 条")
            active = None
            continue
        if line.startswith(("---", "===")) or RETCODE.search(line):
            active = None
            continue
        if active.endswith("Nodes"):
            fields = COLUMNS.split(line)
            if not line[:1].isdigit() and not re.match(r"^[+-]\d", line):
                continue  # column headings
            try:
                if len(fields) != 6:
                    raise ValueError
                item = dict(nodeNumber=int(fields[0]),
                            type="下行" if "downlink" in active.lower() else "上行",
                            nodeType=fields[1], faultType=fields[2], distance=int(fields[3]),
                            reflectivity=fields[4], loss=fields[5])
            except ValueError:
                warnings.append(f"{active} 第 {number} 行列数、节点编号或距离无效，未计入")
                continue
        else:
            if " ".join(line.split()).lower() in ADVICE_HEADERS:
                continue
            item = line
        result[active].append(item)
        info["rowLines"].append(number)
    if not sections:
        warnings.append("未识别到光路质量探测段落")
    for key, info in sections.items():
        if info["declared"] is None:
            warnings.append(f"{key} 第 {info['line']} 行起缺少计数行，完整性待确认")
    return result, sections, warnings


def parse(mml_text, verify=False):
    result, sections, warnings = read_result(mml_text)
    if verify:
        result.update(sections=sections, warnings=warnings)
    else:
        for warning in warnings:
            print("[WARN] " + warning, file=sys.stderr)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="单条回显文件，省略时读标准输入")
    parser.add_argument("--verify", action="store_true", help="紧凑 JSON，另含段落、原始行号及告警")
    args = parser.parse_args()
    try:
        text = args.file.read_text(encoding="utf-8-sig") if args.file else sys.stdin.read()
        result = parse(text, verify=args.verify)
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    if args.verify:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
