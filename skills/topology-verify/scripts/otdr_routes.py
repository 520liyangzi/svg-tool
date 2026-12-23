#!/usr/bin/env python3
"""Offline OTDR route extractor for separate rows or a shared MUX trunk.
Use verify_svg.py for summary-first verification with cached detail lookup.
python -B otdr_routes.py a.zip b.zip [--format summary|ai|json] [--group NORMAL]
"""
import argparse
from collections import defaultdict
import html
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET
import zipfile

from scan import Inspector, Source, resolve_group, scope_data
from reader import walk_tables


def num(value):
    return int(value) if float(value).is_integer() else round(float(value), 6)


def plain(value):
    return html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", str(value))).strip()


_OTHER_PERIOD = re.compile(r"上(?:一)?次|前(?:一)?次|\b(?:previous|last)\b", re.I)
_OTHER_KEY = re.compile(r"previous(?:downlink|uplink)(?:nodes|diagnosis)$", re.I)


def restrict_dialogs(data):
    """Filter before producing either the summary or the indexed fallback evidence."""
    def trim(value):
        if isinstance(value, dict):
            return {k:trim(v) for k,v in value.items() if not _OTHER_KEY.fullmatch(k)}
        if not isinstance(value,list):
            return value
        keep = []
        skip_table = False
        for item in value:
            if isinstance(item,dict):
                tag = item.get("type")
                if tag in ("text","title","heading"):
                    skip_table = bool(_OTHER_PERIOD.search(plain(item.get("data",""))))
                    if skip_table:
                        continue
                if tag == "table" and (skip_table or _OTHER_PERIOD.search(plain(item.get("title","")))):
                    continue
            keep.append(trim(item))
        return keep

    for event in data["events"]:
        if event["type"] == "__invalid__":
            # Raw undecodable text cannot be filtered by dialog or period.
            event["data"] = {"type": "__invalid__"}
            event["tables"] = []
            continue
        clean = trim(event["data"])
        if clean != event["data"]:
            event["data"] = clean
            event["tables"] = [{"path":k, "rows":len(v["data"])} for k,v in walk_tables(clean)]


def cell(row, key):
    obj = row.get(key)
    return plain(obj.get("value", "") if isinstance(obj, dict) else obj or "")


def diagnostics(events):
    """Keep each dialog's rows in launch order. Never turn table rows into drawn nodes."""
    tables = []
    for ev in events:
        button = ev["data"].get("buttonDesc") or {}
        action = button.get("action") or {}
        content = (action.get("dialogDesc") or {}).get("content") or []
        header = ""
        for index, item in enumerate(content):
            if item.get("type") == "text":
                header = plain(item.get("data", ""))
            if item.get("type") != "table":
                continue
            table = item.get("data", {})
            if not any(c.get("key") == "otdrDetailPosition" for c in table.get("columns", [])):
                continue
            direction = ("down" if re.search(r"->|→", header) else
                         "up" if re.search(r"<-|←", header) else "unknown")
            rows = []
            for i, r in enumerate(table.get("data", []), 1):
                p = cell(r, "otdrDetailPosition")
                position = num(p) if re.fullmatch(r"\d+(?:\.\d+)?", p) else None
                rows.append(dict(row=i, kind=cell(r, "otdrDetailType"), position=position,
                                 status=cell(r, "otdrDetailStatus"), loss=cell(r, "otdrLoss"),
                                 reflectivity=cell(r, "otdrReflectivity"),
                                 isFault=(r.get("otdrDetailType") or {}).get("isFault")))
            tables.append(dict(direction=direction, header=header, button=ev["uid"],
                               contentIndex=index, rows=rows, spans=table_spans(rows)))
    return tables


def table_spans(rows):
    """Between non-fiber landmarks, keep the differences in measured, not screen, order."""
    if any(r["position"] is None for r in rows):
        return []
    if any(a["position"] > b["position"] for a,b in zip(rows,rows[1:])):
        return []
    spans = []
    landmarks = [j for j,r in enumerate(rows) if r["kind"]!="光纤"]
    for a,b in zip(landmarks,landmarks[1:]):
        stops = [r["position"] for r in rows[a:b+1]]
        spans.append(dict(startRow=a+1,endRow=b+1,lengthM=num(stops[-1]-stops[0]),
                          partsM=[num(q-p) for p,q in zip(stops,stops[1:])],
                          faultRows=[r["row"] for r in rows[a+1:b] if r["isFault"]]))
    return spans


def center(item):
    x, y, w, h = item["bbox"]
    return num(x + w/2), num(y + h/2)


def envelope(items):
    if not items:
        return None
    boxes = [item["bbox"] for item in items]
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    return [num(x), num(y), num(max(b[0]+b[2] for b in boxes)-x), num(max(b[1]+b[3] for b in boxes)-y)]


def dist(text):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*m\s*", text, re.I)
    return num(m[1]) if m else None


def catalog_for(docs):
    catalog = defaultdict(set)
    for doc in docs:
        for r in doc.data["icons"]:
            if r["source"] == "data-icon":
                catalog[r["fingerprint"]].add(r["icon"])
    return catalog


def read_graph(doc, catalog, group=None, *, data=None):
    if data is None:
        data = scope_data(doc, resolve_group(doc, group)) if group else doc.data
    issues = []
    by = doc.by_id
    layers = [g for g in data["group_tree"] if "otdr-detect" in g["class_name"].split()]
    if len(layers) > 1:
        raise ValueError("多个 OTDR 图层需按分组区分，不合并不同图层")
    icon_map, text_map, links, events = {}, {}, {}, {}
    for r in data["icons"]:
        real = r["icon"] if r["source"] == "data-icon" else None
        candidates = catalog.get(r["fingerprint"], set())
        template = real or (next(iter(candidates)) if len(candidates) == 1 else None)
        if not template or not r["bbox"]:
            raise ValueError(f'{r["uid"]} 缺可确认模板或坐标。旧图可与含 data-icon 的图同时传入。')
        icon_map[r["uid"]] = dict(uid=r["uid"], group=r["group_uid"], dataIcon=real,
              template=template, source="data-icon" if real else "uniqueFingerprint",
              state=r["state"], bbox=list(map(num, r["bbox"])), hidden=r["hidden"],
              instance=r.get("instance"), path=r["path"])
    for r in data["texts"]:
        text_map[r["uid"]] = dict(text=r["text"], anchor=r["anchor"], group=r["group_uid"],
                                  hidden=r.get("hidden", False), path=r["path"])
    for r in data["links"]:
        if not r["start"] or not r["end"]:
            raise ValueError("缺连线端点，无法判定方向")
        markers = {k:r["attrs"][k] for k in ("marker-start","marker-mid","marker-end")
                   if k in r["attrs"]}
        links[r["uid"]] = dict(start=r["start"], end=r["end"], group=r["group_uid"],
                              dash=r["attrs"].get("stroke-dasharray"), markers=markers, path=r["path"])
    for r in data["events"]:
        item = {k:r[k] for k in ("uid","owner","path","index","type","key")}
        if r["type"] == "button":
            desc = r["data"].get("buttonDesc", {})
            item.update(title=desc.get("title"), action=desc.get("action", {}).get("type"),
                        disable=desc.get("disable"))
        else:
            item["data"] = r["data"]
        events[r["uid"]] = item

    def ancestors(uid):
        while uid:
            yield uid
            uid = by[uid].get("parent")

    def nearby_text(uid):
        for ancestor in ancestors(uid):
            t = [child for child in by[ancestor].get("children", []) if child in text_map]
            if t:
                return t
        return []

    def labels(refs):
        return [text_map[t]["text"] for t in refs]

    anchors = [i for i in icon_map.values() if i["state"] != "active" and not i["template"].startswith("fault_icon")]
    ports = [i for i in anchors if i["template"].startswith("otdr_port")]
    anchors = [i for i in anchors if i not in ports]
    anchors.sort(key=lambda i: center(i)[0])
    if (sum(i["template"].startswith("bbp_") for i in anchors) != 1 or
        sum(i["template"].startswith("rru_") for i in anchors) != 1):
        raise ValueError("未识别唯一的 BBP 和 RRU")
    if not anchors[0]["template"].startswith("bbp_") or not anchors[-1]["template"].startswith("rru_"):
        raise ValueError("仅支持左 BBP 右 RRU 的横向布局")
    def node(kind, title, icons=(), texts=(), paths=()):
        return dict(kind=kind, title=title, icons=[i["uid"] for i in icons],
                    texts=list(texts), links=list(paths), events=[], markers=[], segmentM=[],
                    box=envelope(icons))

    def device(icon, kind):
        ids = nearby_text(icon["uid"])
        # An icon identifies the device kind, not its wavelength-dependent caption.
        return node(kind, kind.upper(), [icon], ids)

    left, right = device(anchors[0], "bbp"), device(anchors[-1], "rru")
    for port in ports:
        left["icons"].append(port["uid"])
        left["texts"].extend(t for t in nearby_text(port["uid"]) if t not in left["texts"])
    levels = sorted({center(i)[1] for i in anchors if i["template"].startswith("fiber_")})
    if not 1 <= len(levels) <= 2:
        raise ValueError("无法确定单排或双排光纤，需单独核实布局")
    shared = len(levels)==1 and sum(i["template"].startswith("mux_") for i in anchors) == 2
    bands = {y:[] for y in levels}
    for icon in anchors[1:-1]:
        kind = icon["template"].split("_")[0]
        if kind not in ("mux","connector","fiber"):
            raise ValueError("暂不认识的主体图标 " + icon["template"])
        level = min(levels, key=lambda y: abs(center(icon)[1]-y))
        if len(levels)>1 and abs(center(icon)[1]-level)>icon["bbox"][3]/2:
            raise ValueError("图元无法唯一归入光纤行")
        row = bands[level]
        if kind!="fiber":
            row.append(device(icon, kind))
            continue
        uid = icon["uid"]
        refs = [t for t in nearby_text(uid) if dist(text_map[t]["text"]) is not None]
        branch = by.get(icon["group"], {}).get("parent")
        if (branch and row and row[-1]["kind"] == "fiber"
                and by.get(icon_map[row[-1]["icons"][0]]["group"], {}).get("parent") == branch):
            fiber = row[-1]
            fiber["icons"].append(uid)
            fiber["texts"].extend(refs)
            fiber["box"] = envelope([icon_map[i] for i in fiber["icons"]])
        else:
            fiber = node("fiber", "光纤", [icon], refs)
            row.append(fiber)
        if len(refs)!=1:
            issues.append(f"{uid} 未识别唯一长度标注")
        fiber["segmentM"].append(dist(text_map[refs[0]]["text"]) if len(refs)==1 else None)

    routes = []
    for y,row in bands.items():
        if not row:
            continue
        first,last = row[0]["box"], row[-1]["box"]
        x0,x1 = first[0],last[0]+last[2]
        left_paths, right_paths, flow = [],[],set()
        for uid, link in links.items():
            a,b = link["start"],link["end"]
            if shared:
                if max(a[0],b[0]) <= first[0]+first[2]:
                    left_paths.append(uid)
                elif min(a[0],b[0])>=last[0]:
                    right_paths.append(uid)
            else:
                if any(abs(px-x0)<0.01 and abs(py-y)<0.01 for px,py in (a,b)):
                    left_paths.append(uid)
                elif any(abs(px-x1)<0.01 and abs(py-y)<0.01 for px,py in (a,b)):
                    right_paths.append(uid)
                else:
                    continue
                flow.add("down" if a[0]<b[0] else "up")
        def outer(paths, xlo, xhi):
            refs = [k for k,t in text_map.items() if t["anchor"] and xlo<t["anchor"][0]<xhi
                    and dist(t["text"]) is not None] if shared else []
            dashed = any(links[p]["dash"] for p in paths)
            if not refs and not dashed:
                return None
            e = node("span" if refs else "gap", "光纤" if refs else "虚线", texts=refs, paths=paths)
            points = [links[p][end] for p in paths for end in ("start","end")]
            if points:
                _, ys = zip(*points)
                e["box"] = [num(xlo), num(min(ys)), num(xhi-xlo), num(max(ys)-min(ys))]
            else:
                e["box"] = [num(xlo), num(y), num(xhi-xlo), 0]
            if refs:
                e["segmentM"] = [dist(t) for t in labels(refs)] if len(refs)==1 else [None]
            return e
        lead = outer(left_paths,left["box"][0]+left["box"][2],x0)
        tail = outer(right_paths,x1,right["box"][0])
        direction = "shared" if shared else next(iter(flow)) if len(flow)==1 else "unknown"
        sequence = [left] + ([lead] if lead else []) + row + ([tail] if tail else []) + [right]
        routes.append(dict(direction=direction, y=y, sequence=sequence, leftLinks=left_paths,rightLinks=right_paths))
    order = {"down":0,"up":1,"shared":2,"unknown":3}
    routes.sort(key=lambda r:order[r["direction"]])
    nodes = {}
    for route in routes:
        if route["direction"]=="unknown":
            issues.append("连线方向证据不足，未强行归类上下行")
        for n in route["sequence"]:
            if "id" not in n:
                uid = "N%02d" % (len(nodes)+1)
                nodes[uid] = n
                n["id"] = uid
                seg = n["segmentM"]
                if seg and None not in seg:
                    n["lengthM"] = num(sum(seg))
        route["sequence"] = [n["id"] for n in route["sequence"]]

    # Only visible, unambiguous text is evidence of a connector name. In particular
    # a mux can show wavelengths without any caption. Do not synthesize one.
    caption_owners = defaultdict(set)
    devices = [n for n in nodes.values() if n["kind"] in ("mux", "connector")]
    for n in devices:
        n["captionRefs"] = [uid for uid in n["texts"]
                            if not text_map[uid]["hidden"]
                            and re.search("连接器|合分波器", text_map[uid]["text"])]
        for uid in n["captionRefs"]:
            caption_owners[uid].add(n["id"])
    for n in devices:
        refs = n["captionRefs"]
        if len(refs) == 1 and len(caption_owners[refs[0]]) == 1:
            n["title"] = text_map[refs[0]]["text"]
            n["captionId"] = refs[0]
        else:
            n["title"] = n["kind"] + "图元[名称待确认]"
            n["captionId"] = None

    owners = defaultdict(list)
    for ev in data["events"]:
        if ev["type"]!="button":
            owners[ev["owner"]].append(ev)
    bindings = defaultdict(list)
    for icon in icon_map.values():
        for ancestor in ancestors(icon["uid"]):
            if ancestor in owners:
                bindings[ancestor].append(icon)
    main_nodes = {i:n["id"] for n in nodes.values() for i in n["icons"]}
    for owner, pairs in owners.items():
        bound = bindings[owner]
        tips = [p for p in pairs if p["type"]=="messageTip"]
        toggles = [p for p in pairs if p["type"]=="toggle"]
        if not bound:
            issues.append(owner + " 事件无绑定图元")
            continue
        badge = next((i for i in bound if i["template"].startswith("fault_icon") and i["state"]!="active"),bound[0])
        x,y = center(badge)
        candidates = [nodes[k] for k in {main_nodes[i["uid"]] for i in bound if i["uid"] in main_nodes}]
        if not candidates:
            candidates = [n for n in nodes.values() if n["kind"] in ("fiber","span")
                 and n["box"][0]<=x<=n["box"][0]+n["box"][2]
                 and abs(y-n["box"][1]-n["box"][3]/2)<=badge["bbox"][3]]
        if len(candidates)!=1:
            issues.append(owner+" 无法唯一匹配业务节点")
            continue
        n = candidates[0]
        if (len(tips)!=1 or len(toggles)!=1 or not tips[0]["key"]
                or tips[0]["key"]!=toggles[0]["key"]):
            issues.append(owner+" 的提示和切换键需核对")
        reason = tips[0]["data"].get("messageTipDesc",{}).get("text") if tips else None
        ids = [p["uid"] for p in pairs]
        n["events"].extend(ids)
        n["icons"].extend(i["uid"] for i in bound if i["uid"] not in n["icons"])
        n["markers"].append(dict(x=x, y=y, icon=badge["uid"], owner=owner, text=reason,
                            key=tips[0]["key"] if tips else None, events=ids))

    for n in nodes.values():
        n["markers"].sort(key=lambda r:r["x"])
    for route in routes:
        path = [nodes[uid] for uid in route["sequence"]]
        route["labeledM"] = num(sum(n.get("lengthM",0) for n in path))
        route["unlabeledGap"] = any(n["kind"]=="gap" for n in path)
        if route["direction"] in ("down","up"):
            for n in path[1:-1]:
                for m in n["markers"]:
                    prefix = str(m["key"]).split("_")[0].lower()
                    if prefix in ("up","down") and prefix!=route["direction"]:
                        issues.append(m["owner"]+" 的事件前缀与行方向冲突")
    unused = set(icon_map) - {i for n in nodes.values() for i in n["icons"]}
    if unused:
        issues.append("未分配图元 " + ",".join(sorted(unused)))
    diag = diagnostics(data["events"])
    raw_text = "\n".join([t["text"] for t in text_map.values()] +
                         [json.dumps(event["data"], ensure_ascii=False) for event in data["events"]])
    fields = {"处理建议": r"处理建议|诊断建议|handling suggestions|diagnos(?:is|tic) advice",
              "detectTime": r"detectTime|探测时间|检测时间",
              "bbpInfo": r"bbpInfo", "ADDITION": r"\bADDITION\b", "UNKNOW": r"\bUNKNOW\b"}
    absent = [k for k,v in fields.items() if not re.search(v, raw_text, re.I)]
    return dict(file=doc.source.name, canvas=data["summary"]["canvas"],
          order="BBP→RRU", diagnosticsOrder="发端起算", units="根 SVG 用户坐标，距离 m",
          groups=[dict(uid=g["uid"],label=g["label"]) for g in data["group_tree"]
                  if g["is_layer"] or g["class_name"].startswith("otdr-detect")],
          counts=dict(icons=len(icon_map), inferred=sum(not i["dataIcon"] for i in icon_map.values()),
                      events=len(events), nodes=len(nodes), bindings=len(owners)),
          routes=routes, nodes=nodes, icons=icon_map, texts=text_map, links=links, events=events,
          buttons=[k for k,e in events.items() if e["type"]=="button"], diagnostics=diag,
          noExplicitLabel=absent, notes=issues)


def description(n, direction=None):
    # The same board is a single object in two visual paths. A direction-specific
    # badge on a board must not be repeated on the opposite path.
    markers = n["markers"]
    if n["kind"] in ("bbp", "rru") and direction in ("down", "up"):
        markers = [m for m in markers if str(m["key"]).split("_")[0].lower() == direction]
    faults = "/".join(str(m["text"] or "?") for m in markers)
    if n["kind"]=="gap":
        return "虚线(未标距离)"
    if n["kind"] in ("span","fiber"):
        segments = n["segmentM"]
        info = [str(n.get("lengthM","?"))+"m"]
        if len(segments)>1:
            info.append("/".join(str(k) if k is not None else "?" for k in segments)+"m")
        if faults:
            info.append(faults)
        return "F("+ "，".join(info)+")"
    caption = "[" + n["captionId"] + "]" if n.get("captionId") else ""
    return n["title"]+("("+faults+")" if faults else "")+caption


def table_text(t):
    return " → ".join(f'{r["kind"]}({r["position"]}m，{r["status"]})' for r in t["rows"])


def headline(d, brief=False):
    lines=[]
    names={"down":"下行链路","up":"上行链路","shared":"共用图线","unknown":"方向待定"}
    for r in d["routes"]:
        label=names[r["direction"]]
        path=[d["nodes"][uid] for uid in r["sequence"]]
        parts = [(n["id"]+" " if brief else "") + description(n,r["direction"]) for n in path]
        lines.append(f'{label}（标注合计 {r["labeledM"]}m）　'+" → ".join(parts))
    for j,t in enumerate(d["diagnostics"],1):
        label={"down":"下行","up":"上行"}.get(t["direction"],"未知方向")
        if brief and len(t["rows"]) > 1:
            lines.append(f'D{j:02} {t["button"]} {label}弹窗 {len(t["rows"])} 行')
            continue
        lines.append(f'{label}诊断（{t["header"]}，累计位置）　'+table_text(t))
    if not brief and d["noExplicitLabel"]:
        lines.append("图文与事件中未见明确标识　"+"、".join(d["noExplicitLabel"]))
    return lines


def switch_flag(event):
    """Use strict booleans. A missing value, null or string is never false."""
    pair = {"messageTip": ("S", "defaultShow"), "toggle": ("A", "defaultActive")}.get(event["type"])
    if not pair:
        return ""
    prefix, field = pair
    desc = event["data"].get(event["type"]+"Desc")
    value = desc.get(field) if isinstance(desc, dict) else None
    return prefix + ("1" if value is True else "0" if value is False else "?")


def ai_text(d, brief=False):
    def coords(box):
        return ",".join(str(num(x)) for x in box)
    def text_field(uid):
        item = d["texts"][uid]
        return uid + ("!" if item.get("hidden") else "") + "=" + item["text"]

    lines=[] if brief else [d["file"]+" | 图按 BBP→RRU，诊断按发端起算"]
    lines.extend(headline(d, brief))
    counts=d["counts"]
    lines.append("分组 "+" ".join(g["uid"]+"="+g["label"] for g in d["groups"])+
                 f' | {counts["nodes"]} 节点 {counts["icons"]} 图元 {counts["events"]} 事件')
    templates=list(dict.fromkeys(i["template"] for i in d["icons"].values()))
    index={t:str(j) for j,t in enumerate(templates,1)}
    lines.append("模板 "+" ".join(f"{j}={v}" for j,v in enumerate(templates,1))+
                 ("（含指纹推定）" if d["counts"]["inferred"] else ""))
    if not brief:
        lines.append("根坐标 x,y,w,h。图元=模板序号及状态(s/a)@框。*推定模板，!隐藏。事件为提示键及文字/切换键。")
        for r in d["routes"]:
            lines.append(r["direction"]+" "+" ".join(r["sequence"]))
    geometry = []
    shown = set()
    for uid,n in d["nodes"].items():
        parts=[uid] if brief else [uid,n["title"]]
        if n["segmentM"]:
            if not brief:
                parts.append("/".join(map(str,n["segmentM"]))+"m")
        else:
            parts.extend(text_field(t) for t in n["texts"])
        shown.update(n["texts"])
        for k in n["icons"]:
            i=d["icons"][k]
            state={"static":"s","active":"a"}.get(i["state"],"")
            status = ("" if i["dataIcon"] else "*") + ("!" if i["hidden"] else "")
            instance = "#"+i["instance"] if i["instance"] else ""
            parts.append(k+instance+"="+index[i["template"]]+state+status+"@"+coords(i["bbox"]))
        parts.extend(n["links"])
        for m in n["markers"]:
            e=[d["events"][k] for k in m["events"]]
            toggles=[ev["data"].get("toggleDesc",{}).get("filterValue") for ev in e if ev["type"]=="toggle"]
            tips=[ev for ev in e if ev["type"]=="messageTip"]
            same = len(tips)==1 and m["key"] is not None and toggles == [m["key"]]
            refs = [ev["uid"]+(f"[{flag}]" if brief and (flag := switch_flag(ev)) else "") for ev in e]
            marker = (m["owner"]+" "+"+".join(refs)+" "+str(m["key"])+" "+str(m["text"])+
                      ("/同键" if same else "/"+str(toggles)))
            if brief:
                lines.append(uid+" "+marker)
            else:
                parts.append(marker)
        if len(parts)>1:
            geometry.append(" ".join(parts))
    if brief:
        lines.extend("待核 "+text for text in d["notes"])
    lines.extend(geometry)
    extras = [text_field(k) for k in d["texts"] if k not in shown]
    if extras:
        lines.append("其他文本 "+" ".join(extras))
    used = {key for n in d["nodes"].values() for key in n["events"]} | set(d["buttons"])
    if len(used) < len(d["events"]):
        lines.append("未关联事件 "+" ".join(k for k in d["events"] if k not in used))
    if d["links"]:
        lines.append("连线 "+" ".join(k+"@"+coords(v["start"])+">"+coords(v["end"])+
                    (" 虚线" if v["dash"] else "")+
                    "".join(f" {a}={b}" for a,b in v["markers"].items()) for k,v in d["links"].items()))
    if d["buttons"]:
        lines.append("按钮 "+" ".join(k+"="+str(d["events"][k]["title"]) for k in d["buttons"]))
    if not brief:
        lines.extend("待核 "+text for text in d["notes"])
    return "\n".join(lines)


def extract(paths, group=None):
    docs = [Inspector(Source(path)) for path in paths]
    for doc in docs:
        restrict_dialogs(doc.data)
    catalog = catalog_for(docs)
    return [read_graph(doc,catalog,group) for doc in docs]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--group", help="限定单层，支持分组 UID 或唯一 class")
    p.add_argument("--format", choices=("summary","ai","json"), default="ai")
    args = p.parse_args()
    try:
        graphs = extract(args.files,args.group)
        if args.format=="json":
            print(json.dumps(graphs,ensure_ascii=False,separators=(",",":"),allow_nan=False))
        else:
            for d in graphs:
                print(ai_text(d) if args.format=="ai" else "\n".join([d["file"],*headline(d),*d["notes"]]))
                print()
    except (ValueError,OSError,ET.ParseError,zipfile.BadZipFile,RuntimeError,OverflowError,
            AttributeError,KeyError,TypeError) as exc:
        print(str(exc),file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
