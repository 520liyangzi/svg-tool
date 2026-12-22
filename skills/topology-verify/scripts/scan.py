"""Read-only SVG evidence, as a bounded batch or a short preview."""
import argparse
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
import zipfile


def find_tool():
    here = Path(__file__).resolve().parent
    if (here / "svg_tool.py").is_file():
        return here
    # In the svg-tool working tree the CLI is already present at the root.
    if here.parent.parent.name == "skills" and (here.parents[2] / "svg_tool.py").is_file():
        return here.parents[2]
    sys.exit("找不到 svg_tool.py。请在 svg-tool 工程内使用本技能，或用 install_skill.py 安装完整副本。")


sys.path.insert(0, str(find_tool()))
from svg_tool import (Inspector, Source, args_parser, dumps, listing,
                      resolve_group, scope_data)


# Use the CLI's own field selection and pagination. A row's UID and path
# refer to the original file even if a nested branch is selected.
SECTIONS = {
    "groups": "uid,parent,label,original_id,depth,hidden,path",
    "icons": "uid,group_uid,instance,icon,state,hidden,events,ancestor_events,bbox,geometry_status",
    "events": "uid,group_uid,owner,type,key,label",
    "texts": "uid,group_uid,text,anchor,hidden",
    "links": "uid,group_uid,source,target,start,end,evidence",
    "shapes": "uid,group_uid,tag,bbox",
    "check": "code,level,path,message"
}


# Keep column names once per table. Use the existing reader's event data,
# including the original array index and owner, rather than a tip preview.
BATCH_FIELDS = {
    "groups": "uid,parent,label,original_id,hidden",
    "icons": SECTIONS["icons"] + ",parent_icon,parent,tag",
    "events": "uid,group_uid,owner,index,containing_icon,data,path",
    "texts": SECTIONS["texts"] + ",icon,events,parent",
    "links": SECTIONS["links"] + ",hidden,tag,parent",
    "shapes": SECTIONS["shapes"] + ",hidden,parent",
    "check": SECTIONS["check"]
}
ROW_BUDGET = 64 * 1024


def batch_tables(data):
    remaining = ROW_BUDGET
    tables = {}
    complete = True
    for section, names in BATCH_FIELDS.items():
        source = {"groups": "group_tree", "check": "checks"}.get(section, section)
        records = data[source]
        if not records:
            continue
        fields = names.split(",")
        rows = []
        table = tables[section] = dict(total=len(records), fields=fields, rows=rows)
        for record in records:
            row = [record.get(key) for key in fields]
            size = len(dumps(row).encode("utf-8")) + 1
            if size > remaining:
                table["next_offset"] = len(rows)
                complete = False
                break
            remaining -= size
            rows.append(row)
    return dict(complete=complete, tables=tables)


def scan(path, selector=None, limit=8, *, batch=False):
    doc = Inspector(Source(path))
    data = scope_data(doc, resolve_group(doc, selector)) if selector else doc.data
    return scan_data(doc, data, limit, batch=batch)


def scan_data(doc, data, limit=8, *, batch=False):
    """Use the same parsed document for route recognition and generic fallback."""
    path = doc.source.name
    summary = data["summary"]
    out = {k: summary[k] for k in ("file", "canvas", "scope", "layer_count", "group_count",
                                    "icon_count", "event_count", "text_count", "link_candidates",
                                    "shape_count", "checks") if k in summary}
    if batch:
        out.update(batch_tables(data))
        return out
    parser = args_parser()
    for section, fields in SECTIONS.items():
        opts = parser.parse_args([section, "--limit", str(limit), "--fields", fields, "--", str(path)])
        chunk = listing(doc, opts, data)
        if not chunk["total"]:
            continue
        for row in chunk["items"]:
            # A long text, ancestor list, or class must never look complete.
            for key, value in list(row.items()):
                if isinstance(value, (str, list)):
                    cap = 160 if isinstance(value, str) else 10
                    if len(value) > cap:
                        row[key] = value[:cap]
                        row.setdefault("truncated", []).append(key)
        out[section] = dict(total=chunk["total"], items=chunk["items"])
        if chunk["more"]:
            out[section]["next_offset"] = chunk["returned"]
    return out


def main():
    parser = argparse.ArgumentParser(description="用 svg-tool 提取分组、图元、事件、文本、几何与告警")
    parser.add_argument("file", type=Path)
    parser.add_argument("--group", help="只看该分组及子组，沿用原图编号")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--limit", type=int, default=8, help="每类预览条数，1–50，默认 8")
    mode.add_argument("--batch", action="store_true", help="一次取出紧凑表和事件内容，超出行预算时标出续读偏移")
    args = parser.parse_args()
    if not 1 <= args.limit <= 50:
        parser.error("--limit 取值为 1 到 50")
    try:
        print(dumps(scan(args.file, args.group, args.limit, batch=args.batch)))
    except (ValueError, ET.ParseError, OSError, zipfile.BadZipFile, RuntimeError, OverflowError) as exc:
        print(dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
