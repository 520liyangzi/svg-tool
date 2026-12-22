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

TTL_SECONDS = 1800
PREFIX = "topology-verify-v1-"
TABLES = ("nodes", "icons", "texts", "events", "links", "shapes", "groups", "checks", "diagnostics")
MAX_SUMMARY = 24 * 1024


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def snapshot_path(token):
    if not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("快照编号无效")
    return Path(tempfile.gettempdir()) / (PREFIX + token + ".json")


def save_snapshot(records):
    token = secrets.token_hex(16)
    path = snapshot_path(token)
    now = time.time()
    # Never touch anything except our own expired snapshots.
    for p in path.parent.glob(PREFIX + "*.json"):
        if not re.fullmatch(PREFIX + r"[a-f0-9]{32}\.json", p.name):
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
            out.write(dumps(dict(created=now, files=records)))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return token


def load_snapshot(token):
    path = snapshot_path(token)
    if not path.is_file() or path.is_symlink():
        raise ValueError("找不到快照，请重新提取摘要")
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    if time.time() - snapshot["created"] > TTL_SECONDS:
        path.unlink(missing_ok=True)
        raise ValueError("快照已过期，请重新提取摘要")
    # A second command checks metadata only. Never open or parse the source again.
    for idx, item in snapshot["files"].items():
        if item["stamp"] != stamp(Path(item["source"])):
            raise ValueError(idx + " 原文件已变化，请重新提取摘要")
    return snapshot["files"]


def capture(doc, data, graph):
    """Index only the selected scope. Keep full compact data-info, including global buttons."""
    tables = {name: {} for name in TABLES}
    for section in ("icons", "texts", "events", "links", "shapes", "groups"):
        tables[section] = {r["uid"]:r for r in data[section]}
    for group in data["group_tree"]:
        uid = group["uid"]
        tables["groups"][uid] = dict(doc.by_id[uid], group=group)
    tables["checks"] = {f"C{i:03}":r for i,r in enumerate(data["checks"],1)}
    if graph:
        tables["nodes"] = graph["nodes"]
        tables["diagnostics"] = {f"D{i:02}":r for i,r in enumerate(graph["diagnostics"],1)}
        # Preserve both the original icon and an explicitly marked inference.
        for uid, icon in graph["icons"].items():
            tables["icons"][uid] = dict(tables["icons"][uid], template=icon["template"],
                                         templateSource=icon["source"], dataIcon=icon["dataIcon"])
    return tables


def summarize(doc, data, catalog):
    from otdr_routes import ai_text, read_graph
    try:
        graph = read_graph(doc, catalog, data=data)
        text = ai_text(graph)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        # Recognition is optional. An unsupported layout still has a valid Inspector.
        from scan import scan_data
        result = scan_data(doc, data, batch=True)
        return "GENERIC", str(exc) + "\n" + dumps(result), None
    summary = data["summary"]
    context = dict(canvas=summary["canvas"], checks=summary["checks"])
    if "scope" in summary:
        context["scope"] = summary["scope"]
    if len(text.encode("utf-8")) > MAX_SUMMARY:
        text = "摘要过长，未返回逐节点内容。请批量读取 nodes 及所需字段，勿据此判通过。\n" + dumps(
            dict(counts=graph["counts"], routes=graph["routes"], notes=graph["notes"]))
    return "OTDR", text + "\n" + dumps(context), graph


def inspect_files(paths, group):
    # Snapshot queries do not import the SVG parser or report generators.
    from scan import Inspector, Source, resolve_group, scope_data
    from otdr_routes import catalog_for, restrict_dialogs
    prepared = []
    for path in paths:
        path = Path(path).absolute()
        before = stamp(path)
        doc = Inspector(Source(path))
        if stamp(path) != before:
            raise ValueError("读取期间文件发生变化，请重新提取")
        data = scope_data(doc, resolve_group(doc,group)) if group else doc.data
        restrict_dialogs(data)
        prepared.append((path, before, doc, data))
    catalog = catalog_for([doc for _,_,doc,_ in prepared])
    summaries, records = [], {}
    for i,(path,version,doc,data) in enumerate(prepared, 1):
        ref = f"F{i}"
        mode, text, graph = summarize(doc, data, catalog)
        summaries.append(f"[{ref}] {mode} {doc.source.name}\n{text}")
        records[ref] = dict(source=str(path), stamp=version, file=doc.source.name,
                            sha256=doc.source.hash, mode=mode, scope=data["summary"].get("scope"),
                            tables=capture(doc, data, graph))
    return summaries, records


def project(row, fields):
    if not fields:
        return row
    # The enclosing dictionary already names the UID. Missing paths stay absent.
    result = {}
    for field in fields:
        part = row
        for key in field.split("."):
            if isinstance(part, dict) and key in part:
                part = part[key]
            elif isinstance(part, list) and key.isdecimal() and int(key) < len(part):
                part = part[int(key)]
            else:
                break
        else:
            result[field] = part
    return result


def select_tables(tables, keys, only, fields):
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
            result[name] = {k:project(row,fields) for k,row in rows.items() if k in wanted[name]}
    return result


def details(records, selectors, only=None, fields=None):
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
        result[idx].update(select_tables(entry["tables"], keys, only, fields))
    return result


def main():
    p = argparse.ArgumentParser(description="优先输出 OTDR 链路摘要，按需一次补查多个对象")
    p.add_argument("targets", nargs="+", help="SVG 或单图 ZIP。补查时为节点、图元、事件等编号或分类")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--details", metavar="TOKEN", help="只读取本次快照，可同时指定多个编号")
    mode.add_argument("--select", metavar="IDS", help="无法保存快照时，将多个编号以逗号分隔，一次取齐")
    p.add_argument("--group", help="仅验证指定的分组及其子树")
    p.add_argument("--no-cache", action="store_true", help="只输出摘要，不落盘")
    p.add_argument("--only", help="只回传指定分类，如 events,texts")
    p.add_argument("--fields", help="按 UID 只回传逗号分隔的字段路径")
    args = p.parse_args()
    if args.details and (args.group or args.no_cache):
        p.error("补查沿用原始范围，无需 --group 或 --no-cache")
    if (args.only or args.fields) and not (args.details or args.select):
        p.error("--only 和 --fields 用于 --details 或 --select")
    try:
        if args.details:
            records = load_snapshot(args.details)
        else:
            summaries, records = inspect_files(args.targets, args.group)
        if args.details or args.select:
            keys = args.targets if args.details else [args.select]
            print(dumps(details(records, keys, args.only.split(",") if args.only else None,
                                args.fields.split(",") if args.fields else None)))
        else:
            if not args.no_cache:
                try:
                    token = save_snapshot(records)
                except OSError:
                    print("未保存临时快照，必要时用 --select 一次补查。", file=sys.stderr)
                else:
                    print("SNAPSHOT " + token)
            print("\n\n".join(summaries))
    except (ValueError, OSError, ET.ParseError, zipfile.BadZipFile, RuntimeError, OverflowError,
            KeyError, TypeError, AttributeError, IndexError) as exc:
        print(dumps({"error":str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
