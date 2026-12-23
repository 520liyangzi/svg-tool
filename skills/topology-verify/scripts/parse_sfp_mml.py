#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析 DSP SFP（查询光电模块动态信息 / Display SFP Module Dynamic Information）MML 回显。

中英文表头均输出 cn-sn-rn-port（柜号-框号-槽号-端口号）、supportOtdr、
waveLength（0.01 纳米原值除以 100，单位纳米，NULL 时为 None）。跳过不在位端口。

用法
    python parse_sfp_mml.py input.txt
    python parse_sfp_mml.py input.txt -o out.json
    python parse_sfp_mml.py --compact < input.txt
"""

import argparse
import json
import re
import sys

# 单个空格可能属于字段，例如 HG GENUINE、In Position。
FIELD_SEP = re.compile(r"\s{2,}|\t")
COUNT = re.compile(r"[(（]\s*(?:结果个数|Number\s+of\s+results)\s*[=＝]\s*(\d+)\s*[)）]", re.I)
COLUMNS = {
    "cabinet":    ("柜号",           "cabinet no."),
    "subrack":    ("框号",           "subrack no."),
    "slot":       ("槽号",           "slot no."),
    "port":       ("端口号",         "port no."),
    "status":     ("在位状态",       "installed status"),
    "wavelength": ("波长",           "wavelength"),
    "function":   ("功能是否支持",   "function support"),
}
ADDRESS = ("cabinet", "subrack", "slot", "port")
EMPTY_WAVES = ("", "NULL", "N/A", "-", "--")


def is_header(line):
    low = line.lower()
    return (("柜号" in line and "波长" in line) or
            ("cabinet no." in low and "wavelength" in low))


def build_index(headers):
    """按中英文列名定位，允许不同版本调整列序。"""
    low_headers = [h.strip().lower() for h in headers]
    index = {}
    for key, (zh, en) in COLUMNS.items():
        index[key] = next((i for i, h in enumerate(low_headers) if zh in h or en in h), None)
    return index


def is_in_position(status):
    return status.strip().lower() not in ("不在位", "not in position")


def parse_otdr_support(func_text):
    """仅检查光路质量探测功能，不能使用其他功能的支持状态。"""
    text = (func_text or "").strip()
    m = re.search(r"光路质量探测功能\s*[:：]\s*(不支持|支持)", text)
    if m:
        return m.group(1) == "支持"
    m = re.search(r"OPTICAL_PATH_QUALITY_DETECTION\s*[:：]\s*(NOTSUPPORT|SUPPORT)",
                  text, re.IGNORECASE)
    return bool(m and m.group(1).upper() == "SUPPORT")


def parse_wavelength(raw):
    """波长原值单位 0.01 纳米，NULL 或非法值返回 None。"""
    try:
        value = int((raw or "").strip())
    except ValueError:
        return None
    return value // 100 if value % 100 == 0 else value / 100


def build_record(fields, index):
    def get(key):
        i = index.get(key)
        return fields[i].strip() if i is not None and i < len(fields) else ""

    if any(not get(k) for k in ADDRESS) or not is_in_position(get("status")):
        return None
    return {
        "cn-sn-rn-port": "-".join(get(k) for k in ADDRESS),
        "supportOtdr": parse_otdr_support(get("function")),
        "waveLength": parse_wavelength(get("wavelength")),
    }


def parse_dsp_sfp(text, *, strict=False):
    """独立使用时跳过坏行并告警。验图时拒绝把残缺的表当作完整端口清单。"""
    headers = None
    records = []
    row_count = 0
    for number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if headers is None:
            if is_header(line):
                headers = FIELD_SEP.split(line)
                index = build_index(headers)
                if strict and any(index[k] is None for k in (*ADDRESS, "function")):
                    raise ValueError("DSP SFP 表头缺少端口或功能是否支持列")
            continue
        count = COUNT.match(line)
        if count:
            # 结果个数包含不在位的物理端口。
            if strict and int(count[1]) != row_count:
                raise ValueError(f"DSP SFP 结果个数为 {count[1]}，实际读取 {row_count} 行")
            return records
        if not line or re.fullmatch(r"[-=─━—－＝_\s]+", line):
            continue
        if line.startswith("---"):
            break
        fields = FIELD_SEP.split(line)
        row_count += 1
        if len(fields) != len(headers):
            # 不在位的端口可能省略末尾全部模块属性。
            status = index["status"]
            if status is not None and status < len(fields) and not is_in_position(fields[status]):
                continue
            message = f"DSP SFP 第 {number} 行有 {len(fields)} 列，表头有 {len(headers)} 列"
            if strict:
                raise ValueError(message)
            print("WARNING: 跳过行，" + message, file=sys.stderr)
            continue
        record = build_record(fields, index)
        if record is not None:
            # Standalone output keeps its three fields. Verification must distinguish
            # malformed input from an absent peer before applying the MUX fallback.
            if strict and index["wavelength"] is not None:
                raw_wave = fields[index["wavelength"]].strip()
                if raw_wave.upper() not in EMPTY_WAVES and not re.fullmatch(r"[0-9]+", raw_wave):
                    record["invalidWavelength"] = True
            records.append(record)
    if strict and not row_count:
        raise ValueError("DSP SFP 未识别到端口数据或明确的零条结果")
    return records


def decode_text(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gbk", errors="replace")


def read_text(path):
    with open(path, "rb") as f:
        return decode_text(f.read())


def main():
    parser = argparse.ArgumentParser(description="解析 DSP SFP MML 回显（中英文适配）")
    parser.add_argument("input", nargs="?", help="MML 回显文件路径，缺省从标准输入读取")
    parser.add_argument("-o", "--output", help="结果输出文件路径，缺省打印到标准输出")
    parser.add_argument("--compact", action="store_true", help="输出紧凑 JSON（不缩进）")
    args = parser.parse_args()

    text = read_text(args.input) if args.input else decode_text(sys.stdin.buffer.read())
    records = parse_dsp_sfp(text)
    result = json.dumps(records, ensure_ascii=False, indent=None if args.compact else 4)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(result + "\n")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(result)


if __name__ == "__main__":
    main()
