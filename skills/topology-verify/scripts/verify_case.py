#!/usr/bin/env python3
"""List neutral SFP facts, then check only the confirmed BBP/RRU pairs."""
import argparse
from pathlib import Path
import re
import sys

from case_files import discover
from parse_opt_path_mml import NODE_FIELDS, parse
from port_scope import compare_ports, index_ports, inventory, resolve_targets, selected_images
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


def drawing_lines(refs, records, summaries):
    """Only reuse identical displayed rows. Keep every file's label and port differences."""
    summaries = dict(zip(records, summaries))
    base_ref, base = None, None
    for ref in refs:
        summary = summaries[ref]
        short = bounded(summary, MAX_SUMMARY - 128)
        header, *rows = short.splitlines()
        if records[ref]["mode"] == "OTDR" and short == summary:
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


def build_report(optical, images, index, targets):
    selected = selected_images(images, targets)
    text = optical.read_text(encoding="utf-8-sig")
    issues = {}
    try:
        facts = parse(text, issues=issues)
    except ValueError as exc:
        facts, error = None, str(exc)
    summaries, records = inspect_files(selected.values(), None, tolerate_bad_svg=True,
                                       file_refs=list(selected))
    lines, matched, scoped = compare_ports(index, records, targets)
    refs, reason = [], ""
    if facts is None:
        reason = "解析失败，" + error
    elif facts["retCode"] not in (0, None):
        reason = "查询失败 retCode=" + str(facts["retCode"])
    elif len(targets) == 1:
        reason = f"指定端口 {targets[0].bbp}"
        refs = list(matched.values())
    else:
        # The single configured result applies to every eligible, unambiguous diagram.
        # A port in the command echo is not a filter for this set.
        eligible = set(matched.values())
        refs = [ref for ref in records if ref in eligible]
        reason = "共用本次链路" if refs else "无唯一匹配的支持端口"
    lines.insert(1, f"OPTPATHQUALITYDET {reason} → " + (",".join(refs) or "未绑定，不套用链路"))
    if refs:
        lines.extend(optical_lines(facts, issues))
        lines.append('按规则核对名称。RRU 波长未知时跳过数值比对。图中 "NULL" 是可见文字，按适用规则另核对。')
        lines.extend(drawing_lines(refs, records, summaries))
    return lines, {ref: record for ref, record in records.items() if ref in scoped}


def paginate(lines):
    """Split on complete rows. Keep one figure or input identifier across page breaks."""
    pages, page, context = [], "", ""
    for line in lines:
        if line.startswith(("SFP [", "配对 [", "SVG [", "[F")) or line in (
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


def prepare(folder, *, sfp=None, optical=None):
    directory = Path(folder).expanduser().resolve()
    version = stamp(directory)
    files = discover(directory, sfp=sfp, optical=optical)
    sources = [files["sfp"], files["optical"], *files["images"]]
    inputs = {str(directory): version, **{str(p): stamp(p) for p in sources}}
    # No optical rows, diagram content or endpoint roles enter this first step.
    return dict(inputs=inputs, ports=read_sfp(files["sfp"]), optical=str(files["optical"]),
                images={f"F{i}": str(path) for i, path in enumerate(files["images"], 1)})


def verify(folder, *, sfp=None, optical=None, resume=None, pairs=(), port=None, cache=True):
    if resume:
        case = load_snapshot(resume, include_case=True).get("case", {})
        if "ports" not in case:
            raise ValueError("请用端口清单的编号继续，不能使用验图结果编号")
    else:
        case = prepare(folder, sfp=sfp, optical=optical)
    index = index_ports(case["ports"])
    images = {ref: Path(path) for ref, path in case["images"].items()}
    targets = resolve_targets(index, images, pairs, port)
    if targets:
        lines, records = build_report(Path(case["optical"]), images, index, targets)
        # Only the scoped result, not all SFP rows, belongs in the evidence snapshot.
        case = {"inputs": case["inputs"]}
    else:
        lines, records = list(inventory(index, images)), {}
    if any(stamp(Path(path)) != v for path, v in case["inputs"].items()):
        raise ValueError("读取期间目录输入发生变化，请重新验图")
    if not cache:
        return bounded("\n".join(lines), MAX_SUMMARY - 1)
    pages = paginate(lines)
    token = save_snapshot(records, case=dict(case, pages=pages))
    return render_page(token, pages, 1)


def main():
    p = argparse.ArgumentParser(description="按指定端口验图，未指定时仅列出 SFP 端口和图号")
    p.add_argument("folder", nargs="?", type=Path)
    p.add_argument("--sfp", type=Path, help="用户指定的 DSP SFP 文件，支持相对验图目录的路径")
    p.add_argument("--optpath", "--optical", dest="optical", type=Path,
                   help="用户指定的 DSP OPTPATHQUALITYDET 文件，支持相对验图目录的路径")
    p.add_argument("--resume", metavar="TOKEN", help="复用已确认范围所依据的端口清单")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--pair", action="append", nargs="+", default=[], metavar="ID",
                      help="BBP RRU [图号]，如 --pair P1 P2 F1。多对可重复指定")
    mode.add_argument("--port", nargs="+", metavar="ID", help="只验指定 BBP，可附图号，如 --port P1 F1")
    mode.add_argument("--page", nargs=2, metavar=("TOKEN", "N"), help="读取清单或结果的第 N 页")
    p.add_argument("--shared", action="store_true", help="兼容旧参数，不自动选择全部端口")
    p.add_argument("--no-cache", action="store_true", help="仅返回首轮节选，不写临时快照")
    args = p.parse_args()
    if (args.sfp or args.optical) and (args.page or args.resume):
        p.error("请在首次传入目录时指定文件，翻页和继续验图会复用原文件")
    if args.page:
        if args.folder or args.no_cache or args.resume or args.shared:
            p.error("请单独使用 --page TOKEN N")
    elif bool(args.folder) == bool(args.resume):
        p.error("请提供目录或 --resume TOKEN，二选一")
    elif args.resume and not (args.pair or args.port):
        p.error("--resume 需要 --pair BBP RRU [图号] 或 --port BBP [图号]")
    try:
        if args.page:
            token, n = args.page
            snapshot = load_snapshot(token, include_case=True)
            print(render_page(token, snapshot.get("case", {}).get("pages", []), int(n)))
        else:
            print(verify(args.folder, sfp=args.sfp, optical=args.optical, resume=args.resume,
                         pairs=args.pair, port=args.port, cache=not args.no_cache))
    except (OSError, ValueError, RuntimeError, OverflowError) as exc:
        print(dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
