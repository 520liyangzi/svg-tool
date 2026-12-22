#!/usr/bin/env python3
"""从单条 DSP OPTPATHQUALITYDET 中英文回显或对应 JSON 提取本次验图输入。"""
import argparse
import json
from pathlib import Path
import re
import sys


RETCODE = re.compile(r"\bRETCODE\s*=\s*([+-]?\d+)\b", re.I)
COUNT = re.compile(r"^\(\s*(?:结果个数|Number of results)\s*=\s*(\d+)\s*\)", re.I)
COLUMNS = re.compile(r"(?: {2,}| *\t[ \t]*)")
CN = re.compile(r"^本次(下行|上行)光路质量探测(详细信息|诊断结果分析)$")
EN = re.compile(r"^Current (Downlink|Uplink) Optical Path Quality Detection "
                r"(Details|Diagnosis Result Analysis)$", re.I)
BOUNDARY = re.compile(r"^(?:上(?:一)?次|前(?:一)?次|previous\b|last\b)", re.I)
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


def from_mml(text):
    codes, sections = [], {}
    active = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or set(line) <= set("-= \t"):
            continue
        found = RETCODE.findall(line)
        if found:
            codes.extend(int(code) for code in found)
            active = None
            continue
        if BOUNDARY.match(line) or line.startswith(("---", "===")):
            active = None
            continue
        key = section_key(line)
        if key:
            if key in sections:
                raise ValueError(f"重复的 {key} 段，请按单条完整回显提供输入")
            sections[key] = None
            active, items, valid = key, [], True
            continue
        if active is None:
            continue
        count = COUNT.match(line)
        if count:
            if valid and int(count[1]) == len(items):
                sections[active] = items
            active = None
            continue
        if active.endswith("Nodes"):
            if not line[:1].isdigit() and not re.match(r"^[+-]\d", line):
                continue
            try:
                number, kind, fault, distance, reflectivity, loss = COLUMNS.split(line)
                items.append(dict(nodeNumber=int(number), type="下行" if active=="downlinkNodes" else "上行",
                                  nodeType=kind, faultType=fault, distance=int(distance),
                                  reflectivity=reflectivity, loss=loss))
            except ValueError:
                valid = False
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
                if not re.fullmatch(r"[+-]?\d+", str(fields[k]).strip()):
                    return None
                fields[k] = int(fields[k])
        result.append(fields)
    return result


def parse(mml_text, verify=False):
    """The same allowlist protects both interactive and verification output."""
    text = mml_text.lstrip("\ufeff \r\n\t")
    raw = json.loads(text) if text.startswith(("{","[")) else from_mml(text)
    if not isinstance(raw, dict) or not ({"retCode", *KEYS} & raw.keys()):
        raise ValueError("无法识别本次光路探测输入")
    code = raw.get("retCode")
    if isinstance(code,str) and re.fullmatch(r"[+-]?\d+", code.strip()):
        code = int(code)
    result = {"retCode": code if type(code) is int else None}
    for key in KEYS:
        result[key] = allowed_rows(key, raw.get(key))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="UTF-8 回显或 JSON，省略时读标准输入")
    parser.add_argument("--verify", action="store_true", help="紧凑输出本次验图的五个字段")
    args = parser.parse_args()
    try:
        text = args.file.read_text(encoding="utf-8-sig") if args.file else sys.stdin.read()
        result = parse(text)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False,
                         indent=None if args.verify else 2, separators=(",", ":") if args.verify else None))
    except (OSError, ValueError, RecursionError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
