#!/usr/bin/env python3
"""Offline inspection and comparison of SVG and single-SVG ZIP files."""
import argparse
from copy import copy
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
import zipfile

from reader import Source, parse_xml, preview, walk_tables
from group_index import resolve_group, scope_data
from group_svg import extract_group
from inspector import Inspector
from compare import compare
from report import render_report
from single import render_single


def dumps(obj, pretty=False):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2 if pretty else None,
                      separators=None if pretty else (",",":"))


def args_parser():
    p = argparse.ArgumentParser(description="SVG 结构解析和字段对比 · 支持 SVG 或单图 ZIP")
    commands = ["summary","icons","find","events","tables","texts","links","shapes","tree",
                "detail","search","check","export","diff","layers","groups","extract"]
    p.add_argument("command",choices=commands)
    p.add_argument("file",help="SVG 或仅含一个 SVG 的 ZIP")
    p.add_argument("other",nargs="?",help="diff 对比的第二个文件")
    p.add_argument("-o","--output",help="保存 JSON，extract 则写入 SVG 或 XML")
    p.add_argument("--html",help="export 或 diff 的离线 HTML 报告路径")
    p.add_argument("--id",help="解析编号，例如 E001、EV003、G005")
    p.add_argument("--group",help="限定分组及其子树，按解析编号、路径、#id、class 或单个类名选择")
    p.add_argument("--depth",type=int,help="groups 相对深度，选中组为 0，下一层为 1")
    p.add_argument("--reveal",action="store_true",help="提取 SVG 或导出 HTML 时解除选中组和祖先的显式隐藏")
    p.add_argument("--icon",help="模板名，按 data-icon 精确过滤")
    p.add_argument("--state",choices=["static","active","other"])
    p.add_argument("--type",help="事件类型，例如 messageTip、toggle 或 button")
    p.add_argument("--keyword",help="全文检索或过滤，不区分大小写")
    p.add_argument("--section",choices=["icons","events","texts","links","shapes","canvas","structure"])
    p.add_argument("--kind",choices=["added","removed","modified"],help="diff 变更类型")
    p.add_argument("--raw",action="store_true",help="detail 附加 XML 与原始事件，extract 仅提取 g 片段")
    p.add_argument("--full",action="store_true",help="列表输出完整记录及字段差异")
    p.add_argument("--fields",help="列表仅显示指定顶层字段，多个用英文逗号分隔")
    p.add_argument("--limit",type=int,default=20,help="列表条数上限，0 为不限")
    p.add_argument("--offset",type=int,default=0)
    p.add_argument("--pretty",action="store_true",help="缩进 JSON")
    p.add_argument("--fail-on-change",action="store_true",help="diff 有差异返回 1")
    p.add_argument("--strict",action="store_true",help="存在检查告警或错误时返回 1")
    return p


GROUP_FIELDS = "uid label parent depth hidden is_layer class_name original_id path children direct stats"
BRIEF = {
    "groups": GROUP_FIELDS,
    "layers": GROUP_FIELDS,
    "icons":"uid group_uid layer_label icon instance state bbox events texts context_texts",
    "events":"uid group_uid layer_label owner type key label icons tables recovered",
    "texts":"uid group_uid layer_label text anchor icon parent",
    "tree":"uid group_uid layer_label tag parent icon state children direct_events",
    "links":"uid group_uid layer_label tag source target evidence start end",
    "shapes":"uid group_uid layer_label tag bbox",
    "tables":"event group_uid layer_label title path rows",
    "search":"uid group_uid layer_label tag type icon key label text path",
    "diff":"section kind layer_label label before_uid after_uid match"
}


def brief(cmd,row):
    if cmd=="check":
        return {k:v for k,v in row.items() if k!="paths"}
    if cmd not in BRIEF:
        return row
    result = {k:row[k] for k in BRIEF[cmd].split() if k in row and row[k] not in (None,[])}
    for k,v in list(result.items()):
        if isinstance(v,str) and len(v)>180:
            result[k] = v[:180]+"…"
            result["truncated"] = True
        if isinstance(v,list) and len(v)>30:
            result[k] = v[:30]
            result[k+"_count"] = len(v)
    if cmd=="diff":
        delta=row["changes"]
        result["fields_changed"]=len(delta)
        result["fields"]=[]
        for x in delta[:5]:
            entry={"field":x["field"]}
            for k in ("before","after"):
                if len(dumps(x[k]))<125:
                    entry[k]=x[k]
            result["fields"].append(entry)
    return result


def page(cmd,items,args):
    if args.keyword:
        items = [i for i in items if args.keyword.casefold() in dumps(i).casefold()]
    total = len(items)
    items = items[args.offset:args.offset+args.limit if args.limit else None]
    if args.fields:
        keys = [k.strip() for k in args.fields.split(",")]
        items = [{k:row[k] for k in keys if k in row} for row in items]
    elif not args.full:
        items = [brief(cmd,i) for i in items]
    return dict(total=total,offset=args.offset,returned=len(items),more=args.offset+len(items)<total,items=items)


def listing(doc,args,data):
    cmd = "icons" if args.command=="find" else args.command
    scope = data["summary"].get("scope")
    if cmd in ("groups","layers"):
        rows = data["group_tree"]
        if cmd=="layers":
            rows = [r for r in rows if r["is_layer"]]
        if args.depth is not None:
            base = scope["depth"] if scope else 0
            rows = [r for r in rows if r["depth"] <= base + args.depth]
    elif cmd in ("search","tree"):
        rows = list(doc.by_id.values())
        if scope:
            path = scope["path"]
            rows = [r for r in rows if r["path"]==path or r["path"].startswith(path + "/")]
        if cmd=="tree":
            rows = [r for r in rows if "tag" in r]
    elif cmd in ("events","tables"):
        rows = data["events"]
        if args.type:
            rows=[e for e in rows if e["type"]==args.type]
        if args.id:
            r=doc.by_id[args.id]
            related = r.get("events",[])+r.get("ancestor_events",[])+r.get("direct_events",[])
            rows=[e for e in rows if e["uid"]==args.id or e["uid"] in related or
                  e["owner"]==args.id or e.get("containing_icon")==args.id]
        if args.icon or args.state:
            targets={i["uid"] for i in data["icons"] if (not args.icon or i["icon"]==args.icon)
                     and (not args.state or (i["state"] or "other")==args.state)}
            rows=[e for e in rows if set(e["icons"]) & targets or e.get("containing_icon") in targets]
        if cmd=="tables":
            rows=[dict(event=e["uid"],group_uid=e["group_uid"],layer_label=e["layer_label"],
                       title=e["label"],path=path,rows=len(t["data"]),table=t)
                  for e in rows for path,t in walk_tables(e["data"])]
    else:
        rows=data["checks" if cmd=="check" else cmd]
    if cmd not in ("events","tables"):
        if args.icon:
            rows=[r for r in rows if r.get("icon")==args.icon]
        if args.state:
            rows=[r for r in rows if (r.get("state") or "other")==args.state]
        if args.id:
            rows=[r for r in rows if r.get("uid")==args.id or r.get("parent")==args.id or
                  r.get("icon")==args.id or r.get("path")==doc.by_id[args.id]["path"]]
    return page(cmd,rows,args)


def save(path,content,exclusive=False):
    out = Path(path)
    out.parent.mkdir(exist_ok=True,parents=True)
    with out.open("x" if exclusive else "w",encoding="utf-8") as stream:
        stream.write(content)


def html_compare(a,b,diff):
    return render_report(a.data,b.data,diff,preview(a.root),preview(b.root))


def run(args):
    cmd=args.command
    if (cmd=="diff") != bool(args.other):
        raise ValueError("diff 必须给出两个文件，其他命令只需一个文件")
    if args.html and cmd not in ("diff","export"):
        raise ValueError("--html 仅用于 export 或 diff")
    if args.group is not None and cmd=="diff":
        raise ValueError("diff 对比完整图。若只对比分组，请先用 extract 分别导出两个 SVG")
    if args.depth is not None and (cmd!="groups" or args.depth<0):
        raise ValueError("--depth 仅用于 groups，且不得为负数")
    if cmd=="extract" and args.group is None:
        raise ValueError("extract 需要 --group")
    if args.reveal and not (args.group and ((cmd=="extract" and not args.raw)
                                            or (cmd=="export" and args.html))):
        raise ValueError("--reveal 需要 --group，且仅适用于完整 SVG 提取或 export --html")
    if args.limit<0 or args.offset<0:
        raise ValueError("limit 和 offset 不得为负数")
    if cmd=="detail" and not (args.id or args.group):
        raise ValueError("detail 需要 --id 或 --group")
    if cmd=="search" and not args.keyword:
        raise ValueError("search 需要 --keyword")
    paths=[Path(f).resolve() for f in [args.file,args.other] if f]
    for name in (args.output,args.html):
        if not name:
            continue
        path=Path(name).resolve()
        if cmd=="extract" and path.suffix.lower() not in (".svg",".xml"):
            raise ValueError("请为 extract 指定新的 .svg 或 .xml 文件")
        if path in paths or (cmd!="extract" and path.suffix.lower() in (".svg",".zip")) or any(
                path.exists() and f.exists() and path.samefile(f) for f in paths):
            raise ValueError("请指定独立的输出路径，禁止覆盖 SVG、ZIP 或重复写入同一文件")
        paths.append(path)
    doc=Inspector(Source(args.file))
    uid=resolve_group(doc,args.group) if args.group is not None else None
    data=scope_data(doc,uid) if uid else doc.data
    if args.id:
        if args.id not in doc.by_id:
            raise ValueError("未找到解析编号 "+args.id)
        if uid:
            path=data["summary"]["scope"]["path"]
            target=doc.by_id[args.id]["path"]
            if target!=path and not target.startswith(path+"/"):
                raise ValueError("解析编号不在所选分组内 "+args.id)
    issues=bool(data["checks"])
    changed=False
    if cmd=="summary":
        result=data["summary"]
    elif cmd=="extract":
        if args.raw:
            group=copy(doc.nodes[uid])
            group.tail=None
            xml=ET.tostring(group,encoding="unicode")
        else:
            xml=extract_group(doc,uid,args.reveal)
        if args.output:
            save(args.output,xml+"\n",exclusive=True)
            print(dumps(dict(saved=args.output,scope=data["summary"]["scope"]),args.pretty))
        else:
            print(xml)
        return int(args.strict and issues)
    elif cmd=="export":
        result=data
        if args.html:
            root=parse_xml(extract_group(doc,uid,args.reveal).encode("utf-8")) if uid else doc.root
            save(args.html,render_single(data,preview(root)))
            if not args.output:
                result=dict(summary=data["summary"])
    elif cmd=="detail":
        result=doc.detail(args.id or uid,args.raw)
    elif cmd=="diff":
        other=Inspector(Source(args.other))
        issues=issues or bool(other.data["checks"])
        diff=compare(doc,other)
        changed=bool(diff["changes"])
        if args.html:
            save(args.html,html_compare(doc,other,diff))
        if args.output:
            result=diff
        else:
            rows=diff["changes"]
            if args.section:
                rows=[r for r in rows if r["section"]==args.section]
            if args.kind:
                rows=[r for r in rows if r["kind"]==args.kind]
            result={k:v for k,v in diff.items() if k!="changes"}
            result["changes"]=page("diff",rows,args)
        result["checks"]=[x.data["summary"]["checks"] for x in (doc,other)]
    else:
        result=listing(doc,args,data)
    if args.output:
        save(args.output,dumps(result,True)+"\n")
        result=dict(saved=args.output)
        if cmd=="diff":
            result["change_count"]=diff["change_count"]
    if args.html:
        result["html"]=args.html
    print(dumps(result,args.pretty))
    return int((args.fail_on_change and changed) or (args.strict and issues))


def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args=args_parser().parse_args()
    try:
        return run(args)
    except (ValueError,ET.ParseError,OSError,zipfile.BadZipFile,RuntimeError,OverflowError) as exc:
        print(dumps({"error":str(exc)}),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
