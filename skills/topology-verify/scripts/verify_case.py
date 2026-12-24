#!/usr/bin/env python3
"""Verify one unambiguous case or an explicitly selected set of diagrams."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys

from case_files import discover
from otdr_baseline_chain import read_report as read_baseline
from parse_opt_path_mml import NODE_FIELDS, parse
from optpath_ports import extract_ports
from port_scope import compare_ports, index_ports, inventory, resolve_targets, selected_images, single_target
from sfp_input import read_sfp
from verify_svg import MAX_SUMMARY, bounded, dumps, inspect_files, load_snapshot, save_snapshot, stamp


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


def baseline_input(path, issue=None):
    if issue:
        return dict(hasBaseline=None, chain=None, reason=issue)
    if not path:
        return dict(hasBaseline=False, chain=[], reason="本次未使用基线")
    report = read_baseline(path)
    report["file"] = Path(path).name
    return report


def baseline_lines(report):
    """One shared input per run. Keep long chains in independently readable JSON rows."""
    chain = report["chain"]
    size = 32
    if not chain or len(chain) <= size:
        yield "BASELINE " + dumps(report)
        return
    for start in range(0, len(chain), size):
        yield "BASELINE " + dumps(dict(report, start=start, total=len(chain), chain=chain[start:start+size]))


def endpoint(index, address):
    """Use measured SFP values only. The inferred MUX peer is not a measured wavelength."""
    if address is None:
        return None
    cn, srn, sn, port = map(int, address.split("-"))
    row = index.get(address, {})
    return dict(cn=cn, srn=srn, sn=sn, port=port, wavelength=row.get("wave"),
                isOtdr=row.get("support"))


def case_inputs(index, targets, facts, issues, base, *, detect_time, case_name, chain_type):
    """Project the parsed current measurement once, independent of diagram content."""
    data = {}
    if base["hasBaseline"] is not False:
        data["baseline"] = base["chain"]
    if facts is not None:
        for key, name in (("downlinkNodes", "down"), ("uplinkNodes", "up"),
                          ("downlinkDiagnosis", "downDiag"), ("uplinkDiagnosis", "upDiag")):
            rows = facts[key]
            if rows is None:
                if key in issues and issues[key] != "未提供本次节点表":
                    data[name] = None
                continue
            if key.endswith("Nodes"):
                rows = [{k: row[k] for k in NODE_FIELDS if k != "type" and k in row} for row in rows]
            data[name] = rows
        if not any(k in data for k in ("up", "down")):
            # Only explicit --no-optpath may produce a case with no measurement at all.
            data.update(down=None, up=None)
    return [dict(name=case_name or "BBP_" + t.bbp, chainType=chain_type, detectTime=detect_time,
                 bbp=endpoint(index, t.bbp), rru=endpoint(index, t.rru), **data) for t in targets]


def write_cases(destination, cases):
    path = Path(destination).expanduser()
    payload = json.dumps({"cases": cases}, ensure_ascii=False, allow_nan=False, indent=2)
    try:
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload + "\n")
    except FileExistsError:
        raise ValueError("导出文件已存在，请为本轮 cases.json 选择新路径") from None
    return path.resolve()


def drawing_lines(refs, records, summaries):
    """Only reuse identical displayed rows. Keep every file's label and port differences."""
    summaries = dict(zip(records, summaries))
    base_ref, base = None, None
    for ref in refs:
        summary = summaries[ref]
        header, *rows = summary.splitlines()
        if records[ref]["mode"] == "OTDR":
            if base is None:
                base_ref, base = ref, rows
            elif len(rows) == len(base):
                # Avoid implying that different bindings, templates or hidden details match.
                changes = []
                for old, new in zip(base, rows):
                    if old == new:
                        continue
                    key = re.match(r"(?:下行链路|上行链路|共用图线|方向待定|N[0-9]+ T[0-9]+=)", new)
                    if not key or not old.startswith(key[0]):
                        break
                    changes.append(new)
                else:
                    yield header
                    yield f"其余摘要行同 {base_ref}" if changes else f"摘要行同 {base_ref}"
                    yield from changes
                    continue
        yield header
        yield from rows


def port_sources(text, targets):
    """Keep provenance separate from the five measurement fields and diagram matching."""
    origins = {}
    for mark in extract_ports(text):
        origins.setdefault((mark["source"], mark["port"]), mark["line"])
    selected = {t.bbp for t in targets}
    sources = {"table": "表格", "json": "JSON", "command": "命令回显"}
    lines, conflict = [], False
    for (source, port), line in origins.items():
        loc = sources[source] + (f"第{line}行" if line else "")
        different = port not in selected
        note = "与所选 BBP 不一致" if different else (
            "属于所选 BBP 之一" if len(selected) > 1 else "与所选 BBP 一致")
        if source == "command":
            note += "，仅作来源提示"
        elif different:
            conflict = True
        lines.append(f"OPTPATH {loc} {port}，{note}")
    return lines, conflict


def build_report(optical, images, index, targets, *, automatic=False, shared=False,
                 baseline=None, baseline_issue=None, export=False, detect_time=None,
                 case_name=None, chain_type="CHAIN"):
    selected = selected_images(images, targets)
    text = optical.read_text(encoding="utf-8-sig") if optical else ""
    issues = {}
    try:
        facts = parse(text, issues=issues) if optical else None
    except ValueError as exc:
        facts, error = None, str(exc)
    summaries, records = inspect_files(selected.values(), None, tolerate_bad_svg=True,
                                       file_refs=list(selected))
    lines, matched, scoped = compare_ports(index, records, targets)
    sources, conflict = port_sources(text, targets)
    if automatic:
        basis = ("自动选择（单图、单份探测、SFP 唯一支持 OTDR，未推断 RRU）" if optical else
                 "自动选择（单图、无探测、SFP 唯一支持 OTDR，未推断 RRU）")
    else:
        basis = "用户指定范围"
    lines[1:1] = [basis + (" BBP " + targets[0].bbp if len(targets) == 1 else "，见配对表"), *sources]
    refs, reason = [], ""
    if not optical:
        reason = "已明确无本次探测结果"
        refs = list(matched.values())
    elif facts is None:
        reason = "解析失败，" + error
    elif facts["retCode"] not in (0, None):
        reason = "查询失败 retCode=" + str(facts["retCode"])
    elif automatic and conflict and not shared:
        reason = "端口冲突，链路归属待确认。仍核对图面和端口，确认共用后可加 --shared"
    elif len(targets) == 1:
        reason = ("唯一候选 " if automatic else "指定端口 ") + targets[0].bbp
        refs = list(matched.values())
    else:
        # The single configured result applies to every eligible, unambiguous diagram.
        # A port in the command echo is not a filter for this set.
        eligible = set(matched.values())
        refs = [ref for ref in records if ref in eligible]
        reason = "共用本次链路" if refs else "无唯一匹配的支持端口"
    if conflict and refs:
        how = "已指定 --shared" if shared else "按用户指定范围"
        reason = f"端口差异，{how}共用本次探测，不证明同端口。{reason}"
    lines.insert(2 + len(sources), f"OPTPATHQUALITYDET {reason} → " + (",".join(refs) or "未绑定，不套用链路"))
    base = baseline_input(baseline, baseline_issue)
    lines.extend(baseline_lines(base))
    cases = None
    if detect_time or export:
        lines.append("detectTime=" + dumps(detect_time))
    if export:
        if optical and (facts is None or facts["retCode"] not in (0, None)
                        or (automatic and conflict and not shared)):
            lines.append("未导出 cases.json，" + reason)
        else:
            cases = case_inputs(index, targets, facts, issues, base, detect_time=detect_time,
                                case_name=case_name, chain_type=chain_type)
            for row in cases:
                lines.append("CASE " + dumps([row["name"], row["chainType"]]))
    if facts is not None and (refs or cases):
        lines.extend(optical_lines(facts, issues))
    if refs:
        lines.append('按规则核对名称。RRU 波长未知时跳过数值比对。图中 "NULL" 是可见文字，按适用规则另核对。')
        lines.extend(drawing_lines(refs, records, summaries))
    elif (automatic and conflict) or export:
        lines.extend(drawing_lines([ref for ref in records if ref in scoped], records, summaries))
    return lines, {ref: record for ref, record in records.items() if ref in scoped}, cases


def page_rows(lines, room):
    """Preserve long measurement and label rows without breaking a UTF-8 character."""
    for row, line in enumerate(lines, 1):
        raw = line.encode()
        if len(raw) <= room:
            yield line
            continue
        offset = 0
        while offset < len(raw):
            part = raw[offset:offset + room].decode("utf-8", "ignore")
            yield f"ROW {row} BYTE {offset}/{len(raw)} " + part
            offset += len(part.encode())


def paginate(lines):
    """Split on complete rows. Keep one figure or input identifier across page breaks."""
    pages, page, context = [], "", ""
    # Reserve the absolute script path so NEXT works from the caller's directory.
    budget = MAX_SUMMARY - 180 - min(len(str(Path(__file__).resolve()).encode()), 1800)
    for line in page_rows(lines, budget - 270):
        if line.startswith(("MUX {", "BASELINE {")):
            context = ""
        elif line.startswith(("SFP [", "配对 [", "SVG [", "分层 [", "[F")) or line in (
                "downlinkNodes", "uplinkNodes", "downlinkDiagnosis", "uplinkDiagnosis"):
            context = line
        if page and len((page + "\n" + line).encode()) > budget:
            pages.append(page)
            page = context[:45] + " (续)" if context and line != context else ""
        page += ("\n" if page else "") + line
    if page:
        pages.append(page)
    return pages


def render_page(token, case, number):
    pages = case.get("pages", [])
    if not 1 <= number <= len(pages):
        raise ValueError("目录摘要页码无效")
    mode = "INVENTORY" if "ports" in case else "RESULT"
    header = f"SNAPSHOT {token}\nPAGE {number}/{len(pages)}\n{mode}"
    body = "\n" + pages[number-1]
    if number < len(pages):
        hint = f' | NEXT python -B "{Path(__file__).resolve()}" --page {token} {number+1}'
        # Preserve the output limit even under a deeply nested installation.
        if len((header + hint + body).encode()) + 1 > MAX_SUMMARY:
            hint = f" | NEXT python -B verify_case.py --page {token} {number+1}"
        header += hint
    return header + body


def prepare(folder, *, sfp=None, optical=None, baseline=None, no_baseline=False, no_optpath=False):
    directory = Path(folder).expanduser().resolve()
    version = stamp(directory)
    files = discover(directory, sfp=sfp, optical=optical, baseline=baseline,
                     no_baseline=no_baseline, no_optpath=no_optpath)
    sources = [files["sfp"], *files["images"]]
    if files["optical"]:
        sources.append(files["optical"])
    if "baseline" in files:
        sources.append(files["baseline"])
    inputs = {str(directory): version, **{str(p): stamp(p) for p in sources}}
    # No optical rows, diagram content or endpoint roles enter this first step.
    return dict(inputs=inputs, ports=read_sfp(files["sfp"]),
                optical=str(files["optical"]) if files["optical"] else None,
                baseline=str(files["baseline"]) if "baseline" in files else None,
                baseline_issue=files.get("baseline_issue"),
                images={f"F{i}": str(path) for i, path in enumerate(files["images"], 1)})


def verify(folder, *, sfp=None, optical=None, baseline=None, no_baseline=False, resume=None,
           pairs=(), port=None, cache=True, inventory_only=False, shared=False,
           no_optpath=False, detect_time=None, export_cases=None, case_name=None, chain_type="CHAIN"):
    if resume:
        case = load_snapshot(resume, include_case=True).get("case", {})
        if "ports" not in case:
            raise ValueError("请用端口清单的编号继续，不能使用验图结果编号")
    else:
        case = prepare(folder, sfp=sfp, optical=optical, baseline=baseline,
                       no_baseline=no_baseline, no_optpath=no_optpath)
    if detect_time is not None:
        try:
            fmt = "%Y-%m-%d %H:%M:%S"
            if datetime.strptime(detect_time, fmt).strftime(fmt) != detect_time:
                raise ValueError()
        except ValueError:
            raise ValueError("detectTime 格式应为 YYYY-MM-DD HH:MM:SS，请提供实际探测时间") from None
        if case.get("detectTime") not in (None, detect_time):
            raise ValueError("探测时间与清单不一致，请确认本次输入")
        case["detectTime"] = detect_time
    detect_time = case.get("detectTime")
    index = index_ports(case["ports"])
    images = {ref: Path(path) for ref, path in case["images"].items()}
    targets = resolve_targets(index, images, pairs, port)
    candidate = single_target(index, images) if not (targets or inventory_only) else None
    if candidate:
        targets = [candidate]
    cases = None
    if targets:
        if case_name and len(targets) != 1:
            raise ValueError("--case-name 仅用于单个案例，多端口请分别命名或使用默认名称")
        opt = Path(case["optical"]) if case["optical"] else None
        lines, records, cases = build_report(
            opt, images, index, targets, automatic=bool(candidate), shared=shared,
            baseline=case.get("baseline"), baseline_issue=case.get("baseline_issue"),
            export=bool(export_cases), detect_time=detect_time, case_name=case_name, chain_type=chain_type)
        # Only the scoped result, not all SFP rows, belongs in the evidence snapshot.
        case = {"inputs": case["inputs"]}
    else:
        lines, records = list(inventory(index, images)), {}
        if detect_time:
            lines.append("detectTime=" + dumps(detect_time))
        if not case["optical"]:
            lines.append("已指定无本次探测回显")
        if export_cases:
            lines.append("尚未选口，未导出。选口后在 --resume 命令中指定 --export-cases")
        if case.get("baseline"):
            lines.append("基线文件 " + dumps(Path(case["baseline"]).name) + "（选口后解析）")
        elif case.get("baseline_issue"):
            lines.append("基线待确认 " + dumps(case["baseline_issue"]))
    if any(stamp(Path(path)) != v for path, v in case["inputs"].items()):
        raise ValueError("读取期间目录输入发生变化，请重新验图")
    if cases is not None:
        path = write_cases(export_cases, cases)
        lines.insert(1, "已导出 " + dumps(path.name) + f"（{len(cases)} 个案例）")
        # Creating a new file in the case directory changes its own directory stamp.
        if str(path.parent) in case["inputs"]:
            case["inputs"][str(path.parent)] = stamp(path.parent)
        case["inputs"][str(path)] = stamp(path)
    if not cache:
        return bounded("\n".join(lines), MAX_SUMMARY - 1)
    case["pages"] = paginate(lines)
    token = save_snapshot(records, case=case)
    return render_page(token, case, 1)


def main():
    p = argparse.ArgumentParser(description="按端口验图，解析可选的基线链路并选择 MUX。先选口用 --inventory，单图唯一支持口默认自动验图",
                                epilog="翻页只用 --page TOKEN 2。按清单选图用 --resume TOKEN --port P1 F1")
    p.add_argument("folder", nargs="?", type=Path)
    p.add_argument("--sfp", type=Path, help="用户指定的 DSP SFP 文件，支持相对验图目录的路径")
    measurement = p.add_mutually_exclusive_group()
    measurement.add_argument("--optpath", "--optical", dest="optical", type=Path,
                             help="指定 DSP OPTPATHQUALITYDET 文件，支持相对验图目录的路径")
    measurement.add_argument("--no-optpath", action="store_true", help="本次明确没有光路探测回显")
    p.add_argument("--detect-time", help="本次探测时间 YYYY-MM-DD HH:MM:SS，清单或选口时传入")
    p.add_argument("--export-cases", type=Path, help="选口后将组装输入写入新的 cases.json，建议用绝对路径")
    p.add_argument("--case-name", help="单案例导出名称，默认 BBP_端口号")
    p.add_argument("--chain-type", help="案例链路类型，默认 CHAIN")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--baseline", type=Path, help="本次共用的基线 JSON，默认识别 baseline.json、基线.json 或 otdr_baseline.json")
    source.add_argument("--no-baseline", action="store_true", help="忽略目录中的基线，按无基线验证")
    p.add_argument("--resume", metavar="TOKEN", help="复用已确认范围所依据的端口清单")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--inventory", dest="inventory_only", action="store_true", help="只列清单，不自动验图")
    mode.add_argument("--pair", action="append", nargs="+", default=[], metavar="ID",
                      help="BBP RRU [图号]，如 --pair P1 P2 F1。多对可重复指定")
    mode.add_argument("--port", nargs="+", metavar="ID", help="只验指定 BBP，可附图号，如 --port P1 F1")
    mode.add_argument("--page", nargs=2, metavar=("TOKEN", "N"), help="读取清单或结果的第 N 页")
    p.add_argument("--shared", action="store_true", help="允许唯一候选与不同端口共用本次探测，不扩大范围")
    p.add_argument("--no-cache", action="store_true", help="仅返回首轮节选，不写临时快照")
    args = p.parse_args()
    if (args.sfp or args.optical or args.baseline or args.no_baseline or args.no_optpath) and (args.page or args.resume):
        p.error("请在首次传入目录时指定文件，翻页和继续验图会复用原文件")
    if (args.case_name or args.chain_type) and not args.export_cases:
        p.error("--case-name 和 --chain-type 仅在 --export-cases 时使用")
    if args.page:
        if args.folder or args.no_cache or args.resume or args.shared or args.export_cases or args.detect_time:
            p.error("翻页只用 verify_case.py --page TOKEN 2，不带 --resume、目录或其他参数")
    elif bool(args.folder) == bool(args.resume):
        p.error("请提供目录或 --resume TOKEN，二选一")
    elif args.resume and not (args.pair or args.port):
        p.error("--resume 需要 --pair BBP RRU [图号] 或 --port BBP [图号]")
    try:
        if args.page:
            token, n = args.page
            snapshot = load_snapshot(token, include_case=True)
            print(render_page(token, snapshot.get("case", {}), int(n)))
        else:
            print(verify(args.folder, sfp=args.sfp, optical=args.optical, resume=args.resume,
                         no_optpath=args.no_optpath, detect_time=args.detect_time,
                         export_cases=args.export_cases, case_name=args.case_name, chain_type=args.chain_type or "CHAIN",
                         baseline=args.baseline, no_baseline=args.no_baseline,
                         pairs=args.pair, port=args.port, cache=not args.no_cache,
                         inventory_only=args.inventory_only, shared=args.shared))
    except (OSError, ValueError, RuntimeError, OverflowError) as exc:
        print(dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
