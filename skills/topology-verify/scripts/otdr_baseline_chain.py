#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 OTDR 基线 JSON 的 LineInfo 还原 BBP 到 RRU 的节点、光纤交错数组。

    python otdr_baseline_chain.py baseline.json
    python otdr_baseline_chain.py baseline.json --pretty
    python otdr_baseline_chain.py --report < baseline.json
"""
import argparse
import json
import math
from pathlib import Path
import sys


INVALID_MUX_IDS = {255, 4294967295}
HOP_ARRAY_KEY = "LineInfo.AttrInfo.HopCountAndLengthArray"
HOP_LENGTH_KEY = "LineInfo.AttrInfo.HopCountAndLengthArray.HopCountAndLengthInfo.LineLength"
MUX1_KEY = "LineInfo.NodeID1.MuxID1"
MUX2_KEY = "LineInfo.NodeID2.MuxID2"


class BaselineError(ValueError):
    """只传递字段和错误类型，避免向验图摘要带入未筛选的原文。"""


def _mux_id(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        return int(value)
    return None


def _hops(line):
    return line.get(HOP_ARRAY_KEY) or []


def _add_connectors_and_fibers(fibers, nodes, line, warnings=None):
    """每跳一根光纤，只在同一条线缆的相邻两跳间插入连接器。"""
    hops = _hops(line)
    if not isinstance(hops, list) or not hops:
        raise BaselineError("所选线缆缺少有效的跳数数组")
    missing = []
    for hop in hops:
        if not isinstance(hop, dict):
            raise BaselineError("光纤跳记录不是对象")
        if HOP_LENGTH_KEY not in hop:
            missing.append(len(fibers) * 2 + 1)
        length = hop.get(HOP_LENGTH_KEY, 0)
        if isinstance(length, str) and length.strip().isascii() and length.strip().isdecimal():
            length = int(length)
        if (type(length) not in (int, float) or length < 0
                or (isinstance(length, float) and not math.isfinite(length))):
            raise BaselineError("LineLength 必须是非负数")
        fibers.append({"type": "FIBER", "length": length})
    if missing and warnings is not None:
        warnings.append(f"chain 下标 {missing[:6]}（共 {len(missing)} 处）缺少 LineLength，默认 0，长度待确认")
    for _ in range(len(hops) - 1):
        nodes.append({"type": "CONNECTOR", "length": 0})


def build_nodes_and_fibers(baseline, *, warnings=None):
    """按 setNodesAndFibers 的三段顺序选线，不从端口或图面猜板位。"""
    if not isinstance(baseline, dict) or not isinstance(baseline.get("LineInfo"), list):
        raise BaselineError("缺少 LineInfo 数组或格式不符")
    lines = baseline["LineInfo"]
    if not lines:
        return [], []
    if any(not isinstance(line, dict) for line in lines):
        raise BaselineError("LineInfo 包含非对象记录")
    nodes = [{"type": "BBP", "length": 0}]
    fibers = []
    mux_id = None
    used = set()
    for stage in range(3):
        # 首、末段要求非空跳数。中段按原脚本取 ID 相符的第一条记录。
        candidates = []
        for idx, line in enumerate(lines):
            start = _mux_id(line.get(MUX1_KEY))
            matches = start in INVALID_MUX_IDS if stage == 0 else start == mux_id
            if matches and (stage == 1 or _hops(line)):
                candidates.append(idx)
        if not candidates:
            if stage == 0:
                raise BaselineError("未找到含光纤跳数的 BBP 首段")
            raise BaselineError("MUX 后续线缆缺失，链路未到达 RRU")
        idx = candidates[0]
        if idx in used:
            raise BaselineError("线缆重复引用，无法确认基线链路")
        used.add(idx)
        if len(candidates) > 1 and warnings is not None:
            warnings.append(f"第{stage+1}段有多个候选，按顺序取 LineInfo[{idx}]，未核实板位")
        line = lines[idx]
        _add_connectors_and_fibers(fibers, nodes, line, warnings)
        # Java 第三段直接落 RRU。前两段由 MuxID2 决定是否继续。
        mux_id = _mux_id(line.get(MUX2_KEY))
        if stage < 2:
            if mux_id is None:
                raise BaselineError("所选线缆的 MuxID2 缺失或格式不符")
            if mux_id not in INVALID_MUX_IDS:
                nodes.append({"type": "MUX", "length": 0})
                continue
        elif mux_id not in INVALID_MUX_IDS and warnings is not None:
            warnings.append("第三段 MuxID2 不是已知终止值，按三段规则追加 RRU，末端归属待确认")
        nodes.append({"type": "RRU", "length": 0})
        break
    return nodes, fibers


def assemble_full_chain(nodes, fibers):
    """按 node[0], fiber[0], node[1], fiber[1] 交错还原链路。"""
    chain = []
    for i, node in enumerate(nodes):
        chain.append(node)
        if i < len(fibers):
            chain.append(fibers[i])
    return chain


def parse_baseline(baseline, *, warnings=None):
    return assemble_full_chain(*build_nodes_and_fibers(baseline, warnings=warnings))


def read_report(path):
    """只输出基线状态、结构化链路及必要的解析提示。None 表示标准输入。"""
    try:
        raw = Path(path).read_bytes() if path is not None else sys.stdin.buffer.read()
        data = json.loads(raw.decode("utf-8-sig"))
        warnings = []
        chain = parse_baseline(data, warnings=warnings)
        report = dict(hasBaseline=bool(chain), chain=chain)
        if not chain:
            report["reason"] = "LineInfo 为空"
        if warnings:
            report["warnings"] = warnings
        return report
    except BaselineError as exc:
        reason = str(exc)
    except json.JSONDecodeError as exc:
        reason = f"基线 JSON 格式错误（第{exc.lineno}行，第{exc.colno}列）"
    except (ValueError, RecursionError, OSError, OverflowError):
        reason = "无法读取有效的 UTF-8 基线 JSON"
    return dict(hasBaseline=None, chain=None, reason=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?", type=Path, help="基线 JSON，省略时从标准输入读取")
    parser.add_argument("--pretty", action="store_true", help="缩进输出")
    parser.add_argument("--report", action="store_true", help="返回含 hasBaseline、chain 和解析提示的验图结果")
    args = parser.parse_args()
    report = read_report(args.file)
    if not args.report:
        if report["hasBaseline"] is None:
            print(report["reason"], file=sys.stderr)
            return 2
        for warning in report.get("warnings", []):
            print(warning, file=sys.stderr)
    print(json.dumps(report if args.report else report["chain"], ensure_ascii=False,
                     allow_nan=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
