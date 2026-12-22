#!/usr/bin/env python3
"""Batch-check BBP ports and wavelengths, and bind one optical result to its targets."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

from case_files import discover
from parse_opt_path_mml import NODE_FIELDS, parse
from port_evidence import extract_port
from sfp_input import port_id, read_sfp
from verify_svg import MAX_SUMMARY, bounded, dumps, inspect_files, load_snapshot, save_snapshot, stamp


def command_port(text):
    """Only use the command line for routing. Never mine result tables for port IDs."""
    header = re.split(r"\bRETCODE\s*=", text, maxsplit=1, flags=re.I)[0]
    matches = re.findall(r"(?im)^\s*DSP[ \t]+OPTPATHQUALITYDET[ \t]*[:：]([^;\r\n]*)", header)
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("光路命令不唯一，无法绑定端口")
    params = {}
    for k, value in re.findall(r"\b(CN|SRN|SN|PN|PORT|BBPINFO)\s*=\s*([^,，]*)", matches[0], re.I):
        if k.upper() in params:
            raise ValueError("光路命令中端口参数重复")
        value = value.strip()
        if len(value) >= 2 and value[0] in "'\"" and value[-1] == value[0]:
            value = value[1:-1]
        params[k.upper()] = value
    keys = ("CN", "SRN", "SN", "PN")
    candidates = [params[k] for k in ("BBPINFO", "PORT") if k in params]
    if any(k in params for k in keys):
        candidates.append("-".join(params.get(k, "") for k in keys))
    found = set(map(port_id, candidates))
    if None in found:
        raise ValueError("命令中的端口参数不完整或格式无效")
    if len(found) > 1:
        raise ValueError("光路命令中端口参数不一致")
    return next(iter(found), None)


def compare_ports(ports, records):
    """Keep SFP expectations independent from the images, including missing graphs."""
    sfp = defaultdict(list)
    for row in ports:
        pair = (row["supportOtdr"], row["wavelength"])
        if pair not in sfp[row["port"]]:
            sfp[row["port"]].append(pair)
    actual = {}
    images = defaultdict(list)
    for ref, record in records.items():
        if record["mode"] == "INVALID":
            seen = dict(port=None, wavelength=None, evidence=[], issues=["无法解析 SVG"])
        else:
            seen = extract_port(record)
        actual[ref] = seen
        images[seen["port"]].append(ref)

    expected, unknown, matched, lines = set(), set(), {}, []
    for port, observations in sfp.items():
        flags, waves = zip(*observations)
        capable = flags[0] if len(set(flags)) == 1 else None
        wave = waves[0] if len(set(waves)) == 1 else None
        problems = []
        if len(observations) > 1:
            problems.append("SFP 记录冲突 " + dumps(observations))
        targets = images.get(port, [])
        if capable is True:
            expected.add(port)
            if not wave:
                problems.append("预期波长待确认")
            if not targets:
                problems.append("未匹配，存在端口不明的图" if images.get(None) else "缺图")
            elif len(targets) == 1:
                matched[port] = targets[0]
        elif capable is False:
            if targets:
                problems.append("不支持 OTDR 却绘图")
        else:
            unknown.add(port)
            problems.append("OTDR 能力待确认")
        for ref in targets:
            seen = actual[ref]
            if capable and wave and seen["wavelength"] and wave != seen["wavelength"]:
                seen["issues"].append("波长不符，预期 " + wave + " nm")
        lines.append(dumps([port, capable, wave, targets, problems]))

    for ref, seen in actual.items():
        port = seen["port"]
        if port and port not in sfp:
            seen["issues"].append("SFP 未列出该端口")
        if port and len(images[port]) > 1:
            seen["issues"].append("同端口重复图")
    counts = (f"支持 OTDR {len(expected)} 个，能力待确认 {len(unknown)} 个，"
              f"SVG {len(records)} 张，唯一匹配 {len(matched)} 个")
    lines[:0] = [counts, "SFP [port,supportOtdr,wavelength(nm),图号,问题]"]
    lines.append("SVG [图号,文件,模式,BBP端口,图中波长(nm),文字编号,问题,checks]")
    for ref, seen in actual.items():
        record = records[ref]
        checks = Counter(c["code"] for c in record["tables"]["checks"].values())
        lines.append(dumps([ref, record["file"], record["mode"], seen["port"], seen["wavelength"],
                            seen["evidence"], seen["issues"], checks]))
    return lines, matched, expected, unknown


def bind(matched, expected, unknown, command, port, shared):
    if shared:
        return list(matched.values()), "按明确指定共用"
    if port and command and port != command:
        return [], f"指定端口 {port} 与光路命令 {command} 冲突"
    target = port or command
    reason = "指定端口" if port else "命令端口"
    if not target and len(expected) == 1 and not unknown:
        target = next(iter(expected))
        reason = "唯一支持端口"
    if not target:
        return [], "端口归属待确认" if expected or unknown else "无支持端口"
    return ([matched[target]] if target in matched else []), f"{reason} {target}"


def optical_lines(facts, issues):
    # Compact, lossless column order for the same five fields as the standalone parser.
    yield "retCode=" + dumps(facts["retCode"]) + "  Nodes fields=" + ",".join(NODE_FIELDS)
    for key, rows in facts.items():
        if key == "retCode":
            continue
        if not rows:
            yield key + "=" + dumps(rows)
        else:
            yield key
            for row in rows:
                yield dumps([row.get(f) for f in NODE_FIELDS] if key.endswith("Nodes") else row)
    if issues:
        yield "解析提示 " + dumps(issues)


def build_report(files, port=None, shared=False):
    ports = read_sfp(files["sfp"])
    text = files["optical"].read_text(encoding="utf-8-sig")
    issues = {}
    try:
        facts = parse(text, issues=issues)
        command = None if text.lstrip().startswith(("{", "[")) else command_port(text)
    except ValueError as exc:
        facts, error = None, str(exc)
    summaries, records = inspect_files(files["images"], None, tolerate_bad_svg=True)
    lines, matched, expected, unknown = compare_ports(ports, records)
    refs, reason = [], ""
    if facts is None:
        reason = "解析失败，" + error
    elif facts["retCode"] not in (0, None):
        reason = "查询失败 retCode=" + str(facts["retCode"])
    else:
        refs, reason = bind(matched, expected, unknown, command, port, shared)
    lines.insert(1, f"OPTPATHQUALITYDET {reason} → " + (",".join(refs) or "未绑定，不套用链路"))
    if refs:
        lines.extend(optical_lines(facts, issues))
        # Keep the route and event summary. Large drawings can still use --details.
        for ref, summary in zip(records, summaries):
            if ref in refs:
                lines.extend(bounded(summary, MAX_SUMMARY - 128).splitlines())
    return lines, records


def paginate(lines):
    """Split on complete rows. Keep one figure or input identifier across page breaks."""
    pages, page, context = [], "", ""
    for line in lines:
        if line.startswith(("SFP [", "SVG [", "[F")) or line in (
                "downlinkNodes", "uplinkNodes", "downlinkDiagnosis", "uplinkDiagnosis"):
            context = line
        chunk = bounded(line, MAX_SUMMARY - 300)
        if page and len((page + "\n" + chunk).encode()) > MAX_SUMMARY - 96:
            pages.append(page)
            page = context[:45] + " (续)" if context and line != context else ""
        page += ("\n" if page else "") + chunk
    if page:
        pages.append(page)
    return pages


def render_page(token, pages, number):
    if not 1 <= number <= len(pages):
        raise ValueError("目录摘要页码无效")
    return f"SNAPSHOT {token}\nPAGE {number}/{len(pages)}\n" + pages[number-1]


def verify(folder, port=None, shared=False, cache=True):
    directory = Path(folder).expanduser().resolve()
    version = stamp(directory)
    files = discover(directory)
    inputs = {str(directory): version, **{str(files[k]): stamp(files[k]) for k in ("sfp", "optical")}}
    lines, records = build_report(files, port, shared)
    if any(stamp(Path(path)) != v for path, v in inputs.items()):
        raise ValueError("读取期间目录输入发生变化，请重新验图")
    if not cache:
        return bounded("\n".join(lines), MAX_SUMMARY - 1)
    pages = paginate(lines)
    token = save_snapshot(records, case={"inputs": inputs, "pages": pages})
    return render_page(token, pages, 1)


def main():
    p = argparse.ArgumentParser(description="核对同一目录的 DSP SFP、DSP OPTPATHQUALITYDET 和多张 SVG")
    p.add_argument("folder", nargs="?", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--port", help="明确指定探测端口，格式为柜-框-槽-端口")
    mode.add_argument("--shared", action="store_true", help="已确认多个端口共用同一份光路明细")
    mode.add_argument("--page", nargs=2, metavar=("TOKEN", "N"), help="读取同次目录验证的第 N 页")
    p.add_argument("--no-cache", action="store_true", help="仅返回首轮节选，不写临时快照")
    args = p.parse_args()
    if args.port is not None and not port_id(args.port):
        p.error("请提供完整的柜号-框号-槽号-端口号")
    if (args.page and (args.folder or args.no_cache)) or (not args.page and not args.folder):
        p.error("请提供目录或单独使用 --page TOKEN N")
    try:
        if args.page:
            token, n = args.page
            snapshot = load_snapshot(token, include_case=True)
            print(render_page(token, snapshot.get("case", {}).get("pages", []), int(n)))
        else:
            print(verify(args.folder, port_id(args.port), args.shared, not args.no_cache))
    except (OSError, ValueError, RuntimeError, OverflowError) as exc:
        print(dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
