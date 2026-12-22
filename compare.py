"""Semantic diff. UIDs are only locators, never a key for matching across files."""
from collections import defaultdict
from hashlib import sha256
import json
from reader import tag, decode_events
from inspector import local_attrs


def digest(val):
    return sha256(json.dumps(val, sort_keys=True, ensure_ascii=False,
                             separators=(",",":")).encode()).hexdigest()


def residual(node):
    """Skeleton for catching otherwise omitted group changes and paint order."""
    attrs = dict(node.attrib)
    if "data-info" in attrs:
        attrs["data-info"] = decode_events(attrs["data-info"])
    # Suppress indentation and attribute-order noise. Keep sibling order, CSS,
    # template internals, and otherwise unmodelled attributes in the signature.
    return digest((tag(node),attrs,(node.text or "").strip(),(node.tail or "").strip(),
                   [residual(c) for c in node]))


def event_ref(e):
    return [e["type"],e["key"]]


def local_path(row):
    """Keep XML paths relative to the layer, even if layers have been reordered."""
    path = row["path"]
    base = row.get("layer_path")
    if base and (path == base or path.startswith(base + "/")):
        return "." + path[len(base):]
    return path


def show(doc, section, row):
    if section=="canvas":
        return row
    if section=="events":
        owner = doc.by_id[row["owner"]]
        binding = owner.get("instance") or owner.get("original_id") or owner.get("attrs",{}).get("class")
        return {"data":row["data"],"binding":binding or local_path(row),"index":row["index"]}
    out = {k:row[k] for k in ("attrs","state","hidden","instance","matrix","bbox","anchor")
           if k in row}
    if section=="icons":
        out["icon"] = row["icon"]
        out["events"] = [event_ref(doc.by_id[u]) for u in row["events"]]
        if row.get("parent_icon"):
            out["parent_icon"] = doc.by_id[row["parent_icon"]]["icon"]
    if section=="texts":
        out.update(text=row["text"],spans=row["spans"])
    for k in ("fingerprint","target_fingerprint","start","end"):
        if k in row:
            out[k] = row[k]
    if row.get("direct_events") and section!="icons":
        out["events"] = [event_ref(doc.by_id[u]) for u in row["direct_events"]]
    return out


ABSENT = object()


def fields(old,new,tolerance,prefix=""):
    if isinstance(old,dict) and isinstance(new,dict):
        for key in sorted(set(old)|set(new)):
            yield from fields(old.get(key,ABSENT),new.get(key,ABSENT),tolerance,
                              prefix+"."+key if prefix else key)
        return
    if isinstance(old,list) and isinstance(new,list) and prefix not in ("bbox","matrix","start","end","anchor"):
        for k in range(max(len(old),len(new))):
            yield from fields(old[k] if k<len(old) else ABSENT,new[k] if k<len(new) else ABSENT,
                              tolerance,f"{prefix}[{k}]")
        return
    if old == new and type(old) is type(new):
        return
    if tolerance>0 and prefix in ("bbox","anchor","start","end","matrix") and isinstance(old,list) and isinstance(new,list):
        if len(old)==len(new) and all(abs(x-y)<=tolerance for x,y in zip(old,new)):
            return
    item = {"field":prefix,"before":None if old is ABSENT else old,"after":None if new is ABSENT else new}
    if old is ABSENT or new is ABSENT:
        item["absent"] = "before" if old is ABSENT else "after"
    yield item


def key_for(doc,r,section,stage):
    if section=="canvas":
        return "canvas"
    if section=="events":
        if stage=="event_key" and r["key"] is not None:
            return r["type"],r["key"]
        if stage=="event_owner":
            o = doc.by_id[r["owner"]]
            return (r["type"],r["key"],o.get("instance") or o.get("original_id") or local_path(r),r["index"])
        return
    role = (r.get("icon") if section=="icons" else r["tag"],r.get("state"))
    identity = r.get("instance") or r["original_id"]
    if stage=="stable" and identity:
        return (identity,r["tag"],r["state"])
    if stage=="stable_role" and identity:
        return identity,role
    if stage=="stable_path" and identity:
        return identity,local_path(r)
    if identity:
        return
    if section=="icons":
        event_ids = tuple((doc.by_id[u]["type"],doc.by_id[u]["key"]) for u in r["events"]
                          if doc.by_id[u]["type"]!="button" and doc.by_id[u]["key"])
        role = (role,event_ids)
        if stage=="event_role" and event_ids:
            return role
    if stage=="endpoints" and section=="links" and r["source"] and r["target"]:
        return r["source"],r["target"]
    if stage=="geometry":
        loc = r.get("anchor") or r.get("bbox") or r.get("start")
        if loc is not None:
            return role,tuple(loc),tuple(r.get("end") or ())
    if stage=="same_text" and section=="texts":
        return role,r["text"]
    if stage=="role" and section=="icons":
        return role
    if stage=="path":
        return role,local_path(r)


def match_rows(a,b,section,left,right):
    if section=="events":
        stages = ["event_key","event_owner"]
    elif section=="canvas":
        stages = ["canvas"]
    else:
        stages = ["stable","stable_role","stable_path","event_role","endpoints","geometry",
                  "same_text","role","path"]
    unused = [set(range(len(left))),set(range(len(right)))]
    pairs = []
    for stage in stages:
        maps = []
        for doc,rows,indices in zip((a,b),(left,right),unused):
            keys = defaultdict(list)
            for i in sorted(indices):
                key = key_for(doc,rows[i],section,stage)
                if key is not None:
                    # Keep every matching stage, including geometry and fallback
                    # paths, inside its own layer. Reused event IDs are common.
                    layer = (rows[i].get("layer_key") or "") if section != "canvas" else ""
                    keys[(layer, key)].append(i)
            maps.append(keys)
        for k,x in maps[0].items():
            y = maps[1].get(k,[])
            if len(x)==len(y)==1:
                i,j=x[0],y[0]
                unused[0].remove(i)
                unused[1].remove(j)
                pairs.append((i,j,stage))
    for i,j,stage in sorted(pairs):
        yield left[i],right[j],stage
    for i in sorted(unused[0]):
        yield left[i],None,"unmatched"
    for j in sorted(unused[1]):
        yield None,right[j],"unmatched"


def label(section,r):
    if section=="events":
        return r["type"]+" · "+(r["key"] or r["label"])
    if section=="texts":
        return r["text"][:120]
    if section=="icons":
        return r["icon"]+(" · "+r["state"] if r["state"] else "")
    return r.get("tag",section)


def change(section,x,y,reason,delta):
    kind = "added" if x is None else "removed" if y is None else "modified"
    source = {} if section == "canvas" else (x or y)
    return dict(section=section,kind=kind,label=label(section,x or y),
                layer_key=source.get("layer_key") or "",layer_label=source.get("layer_label") or "",
                before_uid=(x or {}).get("uid"),after_uid=(y or {}).get("uid"),
                before_path=(x or {}).get("path"),after_path=(y or {}).get("path"),
                match=reason,changes=delta)


def compare(a,b,tolerance=0):
    changes = []
    counts = {}
    for section in ("canvas","events","icons","texts","links","shapes"):
        counter = dict(added=0,removed=0,modified=0,unchanged=0)
        left,right = ([local_attrs(d.root)] if section=="canvas" else d.data[section] for d in (a,b))
        for x,y,reason in match_rows(a,b,section,left,right):
            old = show(a,section,x) if x is not None else None
            new = show(b,section,y) if y is not None else None
            if x is None or y is None:
                delta = [dict(field="record",before=old,after=new)]
            else:
                delta = list(fields(old,new,tolerance))
            if delta:
                record = change(section,x,y,reason,delta)
                changes.append(record)
                counter[record["kind"]] += 1
            else:
                counter["unchanged"] += 1
        counts[section] = counter
    # Group order and definitions may affect presentation even if the named objects match.
    structure = [residual(d.root) for d in (a,b)]
    if structure[0]!=structure[1] and not changes:
        changes.append(change("structure",{"tag":"分组、顺序或样式"},{"tag":"结构"},"document",
                              [dict(field="structureHash",before=structure[0],after=structure[1])]))
        counts["structure"] = {"modified":1,"unchanged":0,"added":0,"removed":0}
    names = sorted(set(a.data["summary"]["icons"]) | set(b.data["summary"]["icons"]))
    amounts = {n:[d.data["summary"]["icons"].get(n,0) for d in (a,b)] for n in names}
    return dict(files=[a.source.name,b.source.name],summary=counts,
                byte_identical=a.source.hash==b.source.hash,
                structure_changed=structure[0]!=structure[1],
                icon_counts=amounts,change_count=len(changes),changes=changes)
