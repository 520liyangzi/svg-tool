#!/usr/bin/env python3
"""Capture route summaries once, then project selected evidence from a short-lived snapshot."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
from xml.etree import ElementTree as ET
import zipfile

import detail_pages
from detail_pages import dumps
from event_hosts import attach_hosts

TTL_SECONDS = 1800
PREFIX = "topology-verify-v1-"
TABLES = ("nodes", "icons", "texts", "events", "links", "shapes", "groups", "checks", "diagnostics", "canvas")
MAX_SUMMARY = 3800  # Total stdout bytes, including the token and all files.


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def snapshot_path(token, suffix=".json"):
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("快照编号无效")
    return Path(tempfile.gettempdir()) / (PREFIX + token + suffix)


def save_snapshot(records, *, case=None):
    token = secrets.token_hex(16)
    path = snapshot_path(token)
    now = time.time()
    # Never touch anything except our own expired snapshots.
    for p in path.parent.glob(PREFIX + "*"):
        if not re.fullmatch(PREFIX + r"[a-f0-9]{32}\.(?:json|pages)", p.name):
            continue
        try:
            st = p.lstat()
            if hasattr(os, "getuid") and st.st_uid != os.getuid():
                continue
            if now - st.st_mtime > TTL_SECONDS and not p.is_symlink():
                p.unlink()
        except OSError:
            pass
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            snapshot = dict(created=now, files=records)
            if case is not None:
                snapshot["case"] = case
            out.write(dumps(snapshot))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return token


def check_inputs(created, inputs, *, snapshot_file=None):
    if time.time() - created > TTL_SECONDS:
        if snapshot_file is not None:
            snapshot_file.unlink(missing_ok=True)
        raise ValueError("快照已过期，请重新提取摘要")
    for source, version in inputs.items():
        if stamp(Path(source)) != version:
            raise ValueError("输入已变化，请重新验图")


def snapshot_inputs(snapshot):
    inputs = {item["source"]: item["stamp"] for item in snapshot["files"].values()}
    inputs.update(snapshot.get("case", {}).get("inputs", {}))
    return inputs


def load_snapshot(token, *, include_case=False):
    path = snapshot_path(token)
    if not path.is_file() or path.is_symlink():
        raise ValueError("找不到快照，请重新提取摘要")
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    # A second command checks metadata only. Never open or parse the source again.
    check_inputs(snapshot["created"], snapshot_inputs(snapshot), snapshot_file=path)
    return snapshot if include_case else snapshot["files"]


def capture(doc, data, graph):
    """Index only the selected scope. Keep full compact data-info, including global buttons."""
    from otdr_routes import switch_flag
    tables = {name: {} for name in TABLES}
    # The root SVG may be indexed as a group or an icon. Give layout checks a stable selector.
    tables["canvas"]["ROOT"] = {key: doc.root.get(key) for key in ("width", "height", "viewBox", "style")
                                if key in doc.root.attrib}
    for section in ("icons", "texts", "events", "links", "shapes", "groups"):
        tables[section] = {r["uid"]:r for r in data[section]}
    for group in data["group_tree"]:
        uid = group["uid"]
        tables["groups"][uid] = dict(doc.by_id[uid], group=group)
    tables["checks"] = {f"C{i:03}":r for i,r in enumerate(data["checks"],1)}
    for event in tables["events"].values():
        event["switch"] = switch_flag(event)
    if graph:
        tables["nodes"] = graph["nodes"]
        tables["diagnostics"] = {f"D{i:02}":r for i,r in enumerate(graph["diagnostics"],1)}
        # Preserve both the original icon and an explicitly marked inference.
        for uid, icon in graph["icons"].items():
            tables["icons"][uid] = dict(tables["icons"][uid], template=icon["template"],
                                         templateSource=icon["source"], dataIcon=icon["dataIcon"])
    attach_hosts(tables, doc)
    return tables


def bad_bindings(tables):
    """Lead with resolvable selectors even when a long summary gets shortened."""
    for uid, check in tables["checks"].items():
        if check["code"] != "bad_data_info":
            continue
        event = tables["events"].get(check.get("event"))
        if event:
            host = event["host"]
            parent = host.get("ancestor", {})
            context = {"layer": host.get("layer"), "ancestor": parent.get("semantic"),
                       "host": host.get("semantic") or "身份未知", "source": host["source"]}
            label = dumps({key: value for key, value in context.items() if value})
            yield f'{uid} bad_data_info → {event["uid"]} → {event["owner"]} {label}'


def generic_rows(data):
    """Surface bindings and labels before geometry. Never expand button dialog payloads."""
    from otdr_routes import switch_flag
    summary = data["summary"]
    yield dumps({k:summary[k] for k in ("canvas","scope","group_count","icon_count","event_count",
                                        "text_count","link_candidates","shape_count","checks") if k in summary})
    for g in data["group_tree"]:
        if g["is_layer"] or "otdr-detect" in g["class_name"].split():
            yield g["uid"]+"="+g["label"]
    multi_layer = summary["layer_count"] > 1
    yield "events fields=uid,owner,type,key,label,switch"+(",layer" if multi_layer else "")+" rows"
    for e in data["events"]:
        label = e["label"] if e["label"] != e["key"] else ""
        cells = [e["uid"],e["owner"],e["type"],e["key"],label,switch_flag(e)]
        yield dumps(cells + [e.get("layer")] if multi_layer else cells)
    for table, fields in (("texts", "uid,text,anchor,hidden"),
                          ("links", "uid,source,target,start,end"),
                          ("icons", "uid,group_uid,icon,state,hidden,bbox"),
                          ("shapes", "uid,group_uid,tag,bbox")):
        if data[table]:
            if multi_layer:
                fields += ",layer"
            yield table+" fields="+fields+" rows"
            keys = fields.split(",")
            for row in data[table]:
                yield dumps([row.get(k) for k in keys])


def bounded(text, budget):
    """Prefer whole lines. Keep long values in the snapshot, never imply full coverage."""
    if len(text.encode("utf-8")) <= budget:
        return text
    notice = "PARTIAL 仅按需补查缺项"
    remaining = budget - len(notice.encode("utf-8"))
    kept = []
    for line in text.splitlines():
        encoded = line.encode("utf-8")
        size = len(encoded) + 1
        if size <= remaining:
            kept.append(line)
            remaining -= size
        elif remaining >= 80:
            # Keep the selector even if this single label is larger than the budget.
            preview = encoded[:min(100,remaining-16)].decode("utf-8","ignore")+"…PARTIAL"
            kept.append(preview)
            remaining -= len(preview.encode("utf-8")) + 1
    return "\n".join([*kept,notice])


def render(summaries, token, budget):
    header = "SNAPSHOT "+token+"\n" if token else ""
    if budget is not None:
        available = budget - len(header) - 1 - 2*(len(summaries)-1)
        if available // len(summaries) < 110:
            return header+f"PARTIAL 共 {len(summaries)} 张图，按图号及字段补查"
        # A small file leaves its unused allowance for larger files in the same call.
        summaries = summaries.copy()
        by_size = sorted(range(len(summaries)), key=lambda i: len(summaries[i].encode()))
        for done, idx in enumerate(by_size):
            summaries[idx] = bounded(summaries[idx], available // (len(summaries)-done))
            available -= len(summaries[idx].encode("utf-8"))
    return header + "\n\n".join(summaries)


def summarize(doc, data, catalog, full=False):
    from otdr_routes import ai_text, read_graph
    try:
        graph = read_graph(doc, catalog, data=data)
        text = ai_text(graph, brief=not full)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        # Recognition is optional. An unsupported layout still has a valid Inspector.
        from scan import scan_data
        if full or sum(len(data[k]) for k in ("group_tree","icons","events","texts","checks")) < 24:
            result = scan_data(doc, data, batch=True)
            text = dumps(result)
            if full or (result["complete"] and len(text.encode()) <= 2600):
                return "GENERIC", str(exc) + "\n" + text, None
        return "GENERIC", str(exc) + "\n" + "\n".join(generic_rows(data)), None
    summary = data["summary"]
    context = dict(canvas=summary["canvas"], checks=summary["checks"])
    if "scope" in summary:
        context["scope"] = summary["scope"]
    return "OTDR", dumps(context) + "\n" + text, graph


def inspect_files(paths, group, full=False, *, tolerate_bad_svg=False, file_refs=None):
    # Snapshot queries do not import the SVG parser or report generators.
    from scan import Inspector, Source, resolve_group, scope_data
    from otdr_routes import catalog_for, restrict_dialogs
    prepared = []
    for path in paths:
        path = Path(path).absolute()
        before = stamp(path)
        try:
            doc = Inspector(Source(path))
        except (ET.ParseError, ValueError, OSError, OverflowError, RecursionError):
            if not tolerate_bad_svg:
                raise
            prepared.append((path, before, None, None))
            continue
        if stamp(path) != before:
            raise ValueError("读取期间文件发生变化，请重新提取")
        data = scope_data(doc, resolve_group(doc,group)) if group else doc.data
        restrict_dialogs(data)
        prepared.append((path, before, doc, data))
    catalog = catalog_for([doc for _,_,doc,_ in prepared if doc is not None])
    summaries, records = [], {}
    for i,(path,version,doc,data) in enumerate(prepared, 1):
        ref = file_refs[i-1] if file_refs is not None else f"F{i}"
        if doc is None:
            summaries.append(f"[{ref}] INVALID {path.name} 无法解析 SVG")
            records[ref] = dict(source=str(path), stamp=version, file=path.name, sha256=None,
                                mode="INVALID", scope=None, tables={name:{} for name in TABLES})
            continue
        mode, text, graph = summarize(doc, data, catalog, full)
        tables = capture(doc, data, graph)
        summaries.append("\n".join([f"[{ref}] {mode} {doc.source.name}", *bad_bindings(tables), text]))
        records[ref] = dict(source=str(path), stamp=version, file=doc.source.name,
                            sha256=doc.source.hash, mode=mode, scope=data["summary"].get("scope"),
                            tables=tables)
    return summaries, records


MISSING = object()


def lookup(row, field):
    # tables[].path uses JS-style indices, while CLI paths also accept rows.0.status.
    for key in re.sub(r"\[([0-9]+)\]", r".\1", field).split("."):
        if isinstance(row, dict) and key in row:
            row = row[key]
        elif isinstance(row, list) and key.isdecimal() and int(key) < len(row):
            row = row[int(key)]
        else:
            return MISSING
    return row


def project(row, fields):
    if not fields:
        return row
    # A projection such as rows[].status keeps the original row order and indices.
    result, arrays = {}, {}
    for field in fields:
        name, wildcard, child = field.partition("[].")
        if wildcard:
            if not name or not child or name in fields:
                raise ValueError("请指定数组子字段，如 rows[].status，不要同时选择整个数组")
            arrays.setdefault(name, []).append(child)
        else:
            value = lookup(row, name)
            if value is not MISSING:
                result[name] = value
    for name, columns in arrays.items():
        values = lookup(row, name)
        if isinstance(values, list):
            result[name] = [project(item, columns) for item in values]
    return result


def field_paths(value, prefix=""):
    """Describe observable leaves, not their values. Collapse repeated row schemas."""
    if isinstance(value, dict) and value:
        for key, child in value.items():
            yield from field_paths(child, f"{prefix}.{key}" if prefix else key)
    elif isinstance(value, list) and value:
        for child in value:
            if isinstance(child, dict) and child:
                yield from field_paths(child, prefix + "[]")
            else:
                yield prefix
    else:
        yield prefix


def selected_row(name, row, fields, paths):
    if paths:
        return sorted(set(field_paths(row)))
    result = project(row, fields)
    if fields and name == "events":
        # Return actual keys, including both locations if an exporter sets both.
        extra = []
        if "disable" in fields:
            extra.extend(("data.buttonDesc.disable", "data.buttonDesc.buttonDesc.disable"))
        if "text" in fields:
            extra.extend(("data.text", "data.messageTipDesc.text", "data.buttonDesc.text",
                          "data.buttonDesc.buttonDesc.text"))
        if extra:
            result.update(project(row, extra))
    return result


def select_tables(tables, keys, only, fields, paths=False):
    wanted = {name:set() for name in TABLES}
    # A g with data-icon can be both a group and an icon.
    for key in keys:
        if key in tables:
            wanted[key].update(tables[key])
            continue
        found = False
        for name, rows in tables.items():
            if key in rows:
                wanted[name].add(key)
                found = True
        if not found:
            raise ValueError("当前图及范围内无此编号或分类 " + key)
    # A category used as a positional selector is global. Gxxx --only texts
    # requests just the group's descendants, retaining original layer and UID.
    groups = set(keys).intersection(tables["groups"])
    parts = set(only or ()).intersection(("texts", "icons", "links", "shapes"))
    if groups and parts:
        stack = list(groups)
        while stack:
            for child in tables["groups"][stack.pop()].get("group", {}).get("children", []):
                if child in tables["groups"] and child not in groups:
                    groups.add(child)
                    stack.append(child)
        for name in parts:
            wanted[name].update(uid for uid, row in tables[name].items() if row.get("group_uid") in groups)
    for uid in wanted["nodes"]:
        node = tables["nodes"][uid]
        for name in ("icons","texts","links","events"):
            wanted[name].update(node[name])
        if only and "groups" in only:
            wanted["groups"].update(m["owner"] for m in node["markers"])
            wanted["groups"].update(tables["icons"][i]["group_uid"] for i in node["icons"])
    for uid in wanted["icons"]:
        row = tables["icons"][uid]
        for event_id in row["events"] + row["ancestor_events"]:
            # Group-level buttons are available by EV id or via the events table.
            event = tables["events"].get(event_id)
            if event and event["type"] != "button":
                wanted["events"].add(event_id)
    for uid in wanted["groups"]:
        wanted["events"].update(tables["groups"].get(uid,{}).get("direct_events",[]))
    result = {}
    for name, rows in tables.items():
        if only and name not in only:
            continue
        if only or wanted[name] or name in keys:
            result[name] = {k:selected_row(name,row,fields,paths) for k,row in rows.items() if k in wanted[name]}
    return result


def details(records, selectors, only=None, fields=None, paths=False):
    if only and not set(only).issubset(TABLES):
        raise ValueError("--only 仅支持 " + ",".join(TABLES))
    chosen = {}
    for arg in selectors:
        for item in arg.split(","):
            if ":" in item:
                scope, key = item.split(":",1)
            elif len(records) == 1:
                scope, key = next(iter(records)), item
            else:
                raise ValueError("多图必须使用 F1:N02 F2:EV001 等带图号的编号")
            if scope not in records:
                raise ValueError("图号无效 " + scope)
            chosen.setdefault(scope, set()).add(key)
    result = {}
    for idx, keys in chosen.items():
        entry = records[idx]
        result[idx] = {} if only else {k:entry[k] for k in ("file","scope","mode","sha256")}
        result[idx].update(select_tables(entry["tables"], keys, only, fields, paths))
    return result


def emit_details(result, args, snapshot):
    output = dumps(result)
    budget = args.max_bytes or (MAX_SUMMARY if args.paths or args.page is not None or args.all_pages else None)
    if not budget or len(output.encode()) + 1 <= budget:
        if args.page not in (None, 1):
            raise ValueError("补查页码无效")
        print(output)
        return
    batches = detail_pages.paginate(result, budget)
    total = len(batches)
    if args.all_pages:
        for number, batch in enumerate(batches, 1):
            print(detail_pages.render_page(batch, number, total))
        return
    number = args.page if args.page is not None else 1
    if not 1 <= number <= total:
        raise ValueError("补查页码无效")
    token = None
    if snapshot is not None and args.page is None and not args.no_cache:
        # Project and split once. Next reads seek directly to the requested batch.
        token = secrets.token_hex(16)
        try:
            inputs = snapshot_inputs(snapshot)
            parent = snapshot_path(args.details)
            inputs[str(parent)] = stamp(parent)
            detail_pages.save_pages(snapshot_path(token, ".pages"), batches, snapshot["created"], inputs)
        except OSError:
            # Read-only environments can repeat the identical selection with --page N.
            token = None
    print(detail_pages.render_page(batches[number-1], number, total, token))


def main():
    p = argparse.ArgumentParser(description="优先输出 OTDR 链路摘要，按需选择字段并自动分批补查",
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="""先填 SNAPSHOT 后的结果编号 TOKEN，再填图内编号。
  verify_svg.py --details TOKEN EV005 --only events --paths
  verify_svg.py --details TOKEN N02 N05 --only events --fields owner,switch --max-bytes 3800
  verify_svg.py --details TOKEN G010 --only texts --fields text,hidden --max-bytes 3800
  verify_svg.py --next CURSOR
目录清单和结果翻页请用 verify_case.py --page TOKEN 2""")
    p.add_argument("targets", nargs="*", help="SVG 或单图 ZIP。补查时为节点、图元、事件等编号或分类")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--details", metavar="TOKEN", help="只读取本次快照，可同时指定多个编号")
    mode.add_argument("--select", metavar="IDS", help="无法保存快照时，将多个编号以逗号分隔")
    mode.add_argument("--next", metavar="CURSOR", help="使用上批返回的 next 字符串读取下一批")
    paging = p.add_mutually_exclusive_group()
    paging.add_argument("--page", type=int, help="无分页缓存时，按原选择读取指定页")
    paging.add_argument("--all-pages", action="store_true", help="供本地程序一次读取全部批次，每行一个 JSON")
    p.add_argument("--group", help="仅验证指定的分组及其子树")
    p.add_argument("--no-cache", action="store_true", help="不写入新快照或补查分页")
    p.add_argument("--full", action="store_true", help="人工排查时展开原版长摘要")
    p.add_argument("--max-bytes", type=int, help="限制摘要或补查输出的 UTF-8 字节数，至少 512")
    p.add_argument("--only", help="只回传指定分类，如 events,texts")
    projection = p.add_mutually_exclusive_group()
    projection.add_argument("--fields", help="字段用逗号隔开，如 owner,data.buttonDesc.buttonDesc.disable 或 rows[].status")
    projection.add_argument("--paths", action="store_true", help="只列所选编号的可用字段路径，不含值")
    args = p.parse_intermixed_args()
    if args.next is not None:
        if (args.targets or args.group or args.no_cache or args.only or args.fields or args.paths or args.full
                or args.page is not None or args.all_pages or args.max_bytes is not None):
            p.error("--next 只接收游标，自动沿用原查询和字节上限")
    elif not args.targets:
        p.error("请提供 SVG 文件或补查编号，例如 --details TOKEN EV005 --only events --paths")
    if (args.page is not None or args.all_pages) and not (args.details or args.select):
        p.error("--page 和 --all-pages 仅用于 --details 或 --select")
    if args.full and (args.details or args.select or args.max_bytes is not None):
        p.error("--full 仅用于不限制字节数的摘要")
    if args.max_bytes is not None and args.max_bytes < 512:
        p.error("--max-bytes 至少为 512")
    if args.details and args.group:
        p.error("补查沿用原始范围，无需 --group")
    if (args.only or args.fields or args.paths) and not (args.details or args.select):
        p.error("--only、--fields 和 --paths 用于 --details 或 --select")
    for option in ("only", "fields"):
        raw = getattr(args, option)
        if raw is not None:
            values = list(dict.fromkeys(item.strip() for item in raw.split(",")))
            if "" in values:
                p.error(f"--{option} 不能包含空项")
            setattr(args, option, values)
    try:
        if args.next is not None:
            print(detail_pages.read_page(args.next, snapshot_path, check_inputs))
            return 0
        snapshot = None
        if args.details:
            if not re.fullmatch("[a-f0-9]{32}", args.details):
                raise ValueError("快照编号无效。--details 后先填 SNAPSHOT 的 32 位编号，再填 EV005 等图内编号")
            snapshot = load_snapshot(args.details, include_case=True)
            if "ports" in snapshot.get("case", {}):
                raise ValueError("清单不能补查图元。请先用 verify_case.py --resume TOKEN --port P1 F1 选图，再用 RESULT 编号")
            records = snapshot["files"]
        else:
            summaries, records = inspect_files(args.targets, args.group, args.full)
        if args.details or args.select:
            keys = args.targets if args.details else [args.select]
            result = details(records, keys, args.only, args.fields, args.paths)
            emit_details(result, args, snapshot)
        else:
            token = None
            if not args.no_cache:
                try:
                    token = save_snapshot(records)
                except OSError:
                    print("未保存临时快照，必要时用 --select 按字段补查。", file=sys.stderr)
            print(render(summaries, token, None if args.full else args.max_bytes or MAX_SUMMARY))
    except (ValueError, OSError, ET.ParseError, zipfile.BadZipFile, RuntimeError, OverflowError,
            KeyError, TypeError, AttributeError, IndexError) as exc:
        print(dumps({"error":str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    sys.exit(main())
