"""Scan a document once. XML paths and UIDs point into the original document."""
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET
import re
from geom import geometry
from group_index import build_groups
from templates import fingerprint
from reader import tag, compact, event_header, event_payload, XLINK, walk_tables, visibility_attrs

DEFS = set("defs symbol marker mask clipPath pattern filter linearGradient radialGradient".split())
PRIMITIVES = set("path polyline line polygon circle rect ellipse image foreignObject".split())
URL = re.compile(r"""url\(\s*['"]?#([^)\s'"]+)['"]?\s*\)""")
NUMERIC = set("x y width height cx cy rx ry r x1 y1 x2 y2 opacity stroke-width viewBox transform d".split())
SECTIONS = ("icons","events","texts","links","shapes","groups","checks")
PREFIXES = dict(icons="E",events="EV",texts="T",links="L",shapes="S",groups="G")


def local_attrs(n):
    return {k:v for k,v in n.attrib.items() if k not in ("data-info","d","points")
            and not v.startswith("data:")}


def hidden(n):
    props = visibility_attrs(n)
    def prop(k):
        return props.get(k, n.get(k, "")).strip().lower()
    return (prop("display") == "none" or prop("visibility") in ("hidden", "collapse")
            or bool(re.fullmatch(r"[+-]?(?:0+(?:\.0*)?|\.0+)%?", prop("opacity"))))


def stable_id(n):
    return n.get("data-instance-id") or n.get("data-business-id")


def name_for(n):
    return (n.get("data-icon") or "").strip()


class Inspector:
    def __init__(self, source):
        self.source = source
        self.root = root = source.root
        self.data = {k:[] for k in SECTIONS}
        self.by_id, self.nodes, self.paths, self.raw_events = {}, {}, {}, {}
        self.ids = defaultdict(list)
        self.refs = []
        self.counts = Counter()
        self.depth = 0
        self.uid_for = {}
        self.view = None
        self.index(root, "/svg[1]", 1)
        for key, nodes in self.ids.items():
            if len(nodes) > 1:
                self.check(nodes[0],"duplicate_id",f"ID {key} 出现 {len(nodes)} 次",
                           count=len(nodes), paths=[self.paths[n] for n in nodes], id=key)
        for n,ref,attr,raw in self.refs:
            if ref not in self.ids:
                self.check(n,"missing_ref",f"{attr}={raw[:130]}，未找到本地定义 #{ref}",id=ref,attribute=attr,value=raw)
        self.visit(root, None, None, None, None, (), False, None)
        self.relate()
        order = {"bad_data_info":0, "recovered_data_info":0, "missing_ref":1, "duplicate_id":8, "missing_icon":9}
        self.data["checks"].sort(key=lambda r:(r["level"]!="ERROR",order.get(r["code"],5)))
        build_groups(self)
        self.data["summary"] = self.summary()

    def check(self,n,code,message,level="WARNING",**extra):
        self.data["checks"].append(dict(code=code,level=level,message=message,
                                        path=self.paths[n],**extra))

    def index(self,n,path,depth):
        self.paths[n] = path
        self.depth = max(self.depth,depth)
        self.counts[tag(n)] += 1
        if n.get("id"):
            self.ids[n.get("id")].append(n)
        for k,v in n.attrib.items():
            if k == "data-info":
                continue
            if k in ("href",XLINK) and v.startswith("#"):
                self.refs.append((n,v[1:],k,v))
            if "url(" in v:
                self.refs.extend((n,r,k,v) for r in URL.findall(v))
            if k in NUMERIC and re.search(r"(?<![a-z])(?:nan|infinity)(?![a-z])",v,re.I):
                self.check(n,"non_finite",f"{k} 存在 NaN 或 Infinity","ERROR")
            if k in ("width","height") and re.match(r"^-\d",v.strip()):
                self.check(n,"negative_size",f"{k} 为负数","ERROR")
        seq = Counter()
        for c in n:
            key = tag(c)
            seq[key] += 1
            self.index(c,f"{path}/{key}[{seq[key]}]",depth+1)

    def add(self,section,n,**row):
        rows = self.data[section]
        uid = f"{PREFIXES[section]}{len(rows)+1:03d}"
        item = dict(uid=uid,path=self.paths[n],**row)
        rows.append(item)
        self.by_id[uid], self.nodes[uid] = item,n
        if section!="events":
            self.uid_for[n] = uid
        return item

    def read_events(self,n,owner):
        result = []
        events, recovered = event_payload(n.get("data-info"))
        if recovered is not None:
            self.check(n, "recovered_data_info",
                       "原始 data-info 不能直接按 JSON 读取。已兼容解析内嵌标签的转义引号，实际点击需在原端验证。",
                       owner=owner)
        for index,obj in enumerate(events):
            typ,key,label = event_header(obj)
            if typ=="__invalid__":
                self.check(n,"bad_data_info","data-info 非有效 JSON 对象或非空对象数组","ERROR")
            elif typ=="unknown":
                self.check(n,"unknown_event","事件未声明 type")
            obj_small = compact(obj)
            item = self.add("events",n,type=typ,key=key,label=label,owner=owner,
                            icons=[],index=index,data=obj_small,
                            tables=[{"path":p,"rows":len(t["data"])} for p,t in walk_tables(obj_small)])
            if recovered is not None:
                item["recovered"] = True
            self.raw_events[item["uid"]] = obj
            result.append(item["uid"])
        return result

    def visit(self,n,ctx,parent,icon,state,owners,is_hidden,instance):
        kind = tag(n)
        if kind in DEFS or kind in ("title","desc","metadata","script","style"):
            return
        state = next((s for s in n.get("class","").split() if s in ("static","active")),state)
        is_hidden = is_hidden or hidden(n)
        instance = stable_id(n) or instance
        ctx,geo = geometry(n,ctx)
        if n is self.root:
            self.view = geo["bbox"]
        if geo.get("error"):
            self.check(n,"geometry",geo["error"])
        attrs = local_attrs(n)
        props = dict(tag=kind,original_id=n.get("id"),instance=instance,
                     parent=parent,state=state,hidden=is_hidden,attrs=attrs)
        has_info = "data-info" in n.attrib
        name = name_for(n)
        href = n.get("href") or n.get(XLINK,"")
        use_ref = None
        if kind=="use" and href.startswith("#") and len(self.ids.get(href[1:],[]))==1:
            use_ref = self.ids[href[1:]][0]
        row = None
        if name or kind=="use" or (kind=="svg" and n is not self.root):
            method = "data-icon" if name else "missing"
            if not name and use_ref is not None and name_for(use_ref):
                name,method = name_for(use_ref),"use"
            if not name:
                self.check(n,"missing_icon","该子图缺少 data-icon，保留为未标记实例")
            row = self.add("icons",n,**props,icon=name or "(unmarked)",source=method,
                           parent_icon=icon,events=[],ancestor_events=[],texts=[],context_texts=[],
                           fingerprint=fingerprint(n),bbox=geo["bbox"],matrix=geo["matrix"],
                           anchor=geo["anchor"],geometry_status=geo["status"])
            if use_ref is not None:
                row["target_fingerprint"] = fingerprint(use_ref)
            if geo["bbox"] and self.view:
                x,y,w,h = geo["bbox"]
                a,b,u,v = self.view
                if x+w<a or y+h<b or x>a+u or y>b+v:
                    self.check(n,"outside_view","整个子图视口位于根 viewBox 外",uid=row["uid"])
            icon = row["uid"]
        elif kind=="text":
            text = "".join(n.itertext())
            row = self.add("texts",n,**props,text=text,icon=icon,anchor=geo["anchor"],
                           spans=[{"text":"".join(t.itertext()),"attrs":local_attrs(t)}
                                  for t in n.iter() if tag(t)=="tspan"])
            if icon:
                self.by_id[icon]["texts"].append(row["uid"])
            if re.search(r"\b(?:undefined|null|nan)\b|\$\{|\{\{",text,re.I):
                self.check(n,"text_placeholder","文本含疑似占位符或空值",uid=row["uid"])
        elif kind in PRIMITIVES and (not icon or has_info or n.get("data-source")):
            pts = n.get("d",n.get("points",""))
            candidate = (kind in ("line","polyline") or (kind=="path" and
                         (n.get("data-source") or (not pts.strip().lower().endswith("z")
                         and (n.get("stroke") or "stroke:" in n.get("style",""))))))
            section = "links" if candidate else "shapes"
            row = self.add(section,n,**props,bbox=geo["bbox"],matrix=geo["matrix"],
                           start=geo["start"],end=geo["end"],icon=icon,
                           fingerprint=fingerprint(n),source=n.get("data-source"),
                           target=n.get("data-target"))
            if candidate:
                row["evidence"] = "explicit" if row["source"] and row["target"] else "geometry_only"
        elif kind in ("g","svg","a") or has_info:
            if kind=="g" or not icon or has_info or n.get("id") or n.get("class") or len(n):
                row = self.add("groups",n,**props,icon=icon,matrix=geo["matrix"])
        if row:
            parent = row["uid"]
            row["children"] = []
            if row["parent"]:
                self.by_id[row["parent"]]["children"].append(parent)
            if has_info:
                evs = self.read_events(n,parent)
                row["direct_events"] = evs
                owners = owners+(tuple(evs),)
                if icon and row["uid"] != icon:
                    for ev in evs:
                        self.by_id[ev]["containing_icon"] = icon
            if parent==icon and owners:
                row["events"] = list(owners[-1])
                row["ancestor_events"] = [ev for group in owners[:-1] for ev in group]
                for ev in row["events"]:
                    self.by_id[ev]["icons"].append(icon)
            elif kind=="text" and owners:
                row["events"] = list(owners[-1])
        for child in n:
            self.visit(child,ctx,parent,icon,state,owners,is_hidden,instance)

    def relate(self):
        # Sibling labels are context, never silently promoted to owned text.
        for g in self.data["groups"]:
            primary = [self.by_id[u] for u in g["children"] if u.startswith("E")]
            if len(primary)==1:
                primary[0]["context_texts"] = [u for u in g["children"] if u.startswith("T")]
            events = [self.by_id[x] for x in g.get("direct_events",[])]
            tips = [x for x in events if x["type"]=="messageTip"]
            toggles = [x for x in events if x["type"]=="toggle"]
            if len(tips)==len(toggles)==1 and tips[0]["key"] and toggles[0]["key"]:
                if tips[0]["key"] != toggles[0]["key"]:
                    self.check(self.nodes[g["uid"]],"pair_key","同组提示 ID 和切换键不同，请核对协议",
                               uid=g["uid"])
        for obj in self.data["events"]:
            if obj["type"]=="toggle" and obj.get("icons"):
                states = {self.by_id[u]["state"] for u in obj["icons"]}
                if len(states & {"static","active"})==1:
                    self.check(self.nodes[obj["uid"]],"state_pair","切换组仅识别到一种状态，请核对是否缺少分支",uid=obj["uid"])
        if not any(self.data[k] for k in ("icons","links","texts","shapes")):
            self.check(self.root,"empty","没有发现受支持的可绘制节点")

    def summary(self, data=None):
        if data is None:
            data = self.data
        icons,events = data["icons"],data["events"]
        return dict(file=self.source.name,bytes=self.source.size,
                    canvas={k:self.root.get(k) for k in ("width","height","viewBox")},
                    group_count=len(data["group_tree"]),
                    layer_count=sum(g["is_layer"] for g in data["group_tree"]),
                    nodes=sum(self.counts.values()),tags=dict(self.counts),max_depth=self.depth,
                    icons=dict(Counter(i["icon"] for i in icons)),icon_count=len(icons),
                    icon_sources=dict(Counter(i["source"] for i in icons)),
                    states=dict(Counter(i["state"] or "other" for i in icons)),
                    explicitly_hidden=sum(i["hidden"] for i in icons),
                    event_groups=len({e["owner"] for e in events}),
                    event_types=dict(Counter(e["type"] for e in events)),event_count=len(events),
                    text_count=len(data["texts"]),link_candidates=len(data["links"]),
                    shape_count=len(data["shapes"]),checks=dict(Counter(c["code"] for c in data["checks"])))

    def detail(self,uid,raw=False):
        if uid not in self.by_id:
            raise ValueError("未找到解析编号 "+uid)
        row = self.by_id[uid]
        obj = dict(row)
        if uid in self.group_by_uid:
            obj["group"] = self.group_by_uid[uid]
        u = row.get("parent") or row.get("owner")
        ancestors = []
        while u:
            ancestors.append(u)
            u = self.by_id[u].get("parent")
        obj["ancestors"] = ancestors
        if raw:
            obj["xml"] = ET.tostring(self.nodes[uid],encoding="unicode")
            if uid in self.raw_events:
                obj["raw_data"] = self.raw_events[uid]
        return obj
