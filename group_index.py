"""Index drawing groups in XML order. No business class names are reserved."""
from collections import Counter
import json

from reader import tag

PARTS = ("icons", "events", "texts", "links", "shapes")


def build_groups(doc):
    """Keep all drawing g nodes, including those already tracked as icons."""
    tree = doc.data["group_tree"] = []
    groups = doc.group_by_uid = {}
    occurrences = Counter()
    # Inspector registers parents before children, and owners before events.
    for uid, row in doc.by_id.items():
        parent = doc.by_id.get(row.get("owner") or row.get("parent"), {})
        owner = parent.get("group_uid")
        layer = parent.get("layer")
        if row.get("tag") == "g":
            attrs = row["attrs"]
            cls = attrs.get("class", "")
            original = row["original_id"]
            name = attrs.get("data-name") or attrs.get("data-layer") or attrs.get("data-group")
            stable = attrs.get("data-instance-id") or attrs.get("data-business-id")
            label = cls.strip() or name or original or stable or attrs.get("data-icon") or "未命名组"
            if original and (cls.strip() or name):
                label += " · #" + original
            elif stable and (cls.strip() or name):
                label += " · " + stable
            entry = dict(uid=uid, label=label, class_name=cls, original_id=original,
                         parent=owner, children=[], depth=1, path=row["path"],
                         hidden=row["hidden"], is_layer=owner is None,
                         direct=dict.fromkeys(("groups",) + PARTS, 0))
            if owner is not None:
                group = groups[owner]
                group["children"].append(uid)
                group["direct"]["groups"] += 1
                entry["depth"] = group["depth"] + 1
            else:
                # Disambiguate repeated labels locally without baking absolute
                # sibling indices into the key of an unrelated named layer.
                layer = uid
                identity = (stable, original, tuple(sorted(set(cls.split()))), name)
                occurrences[identity] += 1
                occurrence = occurrences[identity]
                entry["key"] = json.dumps([*identity, occurrence], ensure_ascii=False,
                                          separators=(",", ":"))
                if occurrence > 1 or label == "未命名组":
                    entry["label"] += " · " + str(occurrence)
            tree.append(entry)
            groups[uid] = entry
            owner = uid
        top = groups.get(layer, {})
        row.update(group_uid=owner, layer=layer, layer_key=top.get("key", ""),
                   layer_label=top.get("label", ""), layer_path=top.get("path", ""))
    for section in PARTS:
        for row in doc.data[section]:
            if row["group_uid"]:
                groups[row["group_uid"]]["direct"][section] += 1
    for group in reversed(tree):
        total = group["stats"] = group["direct"].copy()
        for child in group["children"]:
            for key, value in groups[child]["stats"].items():
                total[key] += value


def resolve_group(doc, selector):
    """Resolve an exact UID/path, #id, plain id, full class or one class token."""
    if not isinstance(selector, str) or not selector.strip():
        raise ValueError("请提供分组编号、路径、ID 或 class")
    selector = selector.strip()
    if selector in doc.group_by_uid:
        return selector
    def match(row):
        if selector.startswith("/"):
            return row["path"] == selector
        if selector.startswith("#"):
            return row["original_id"] == selector[1:]
        classes = row["class_name"].split()
        return (selector == row["original_id"] or selector in classes
                or selector.split() == classes)
    hits = [g["uid"] for g in doc.data["group_tree"] if match(g)]
    if not hits:
        raise ValueError("未找到分组 " + selector)
    if len(hits) > 1:
        raise ValueError(f"匹配 {len(hits)} 个分组，请指定编号或完整路径（"
                         + "、".join(hits[:12]) + "）")
    return hits[0]


def scope_data(doc, uid):
    """Return original records in one subtree. Preserve whole-file locators."""
    if uid not in doc.group_by_uid:
        raise ValueError("分组编号无效")
    group = doc.group_by_uid[uid]
    path = group["path"]
    def inside(value):
        return value == path or value.startswith(path + "/")
    data = {key: [r for r in doc.data[key] if inside(r["path"])]
            for key in PARTS + ("groups", "group_tree")}
    data["checks"] = []
    for check in doc.data["checks"]:
        if "paths" in check:
            paths = [p for p in check["paths"] if inside(p)]
            if paths:
                data["checks"].append(dict(check, paths=paths, path=paths[0],
                                           local_count=len(paths)))
        elif inside(check["path"]):
            data["checks"].append(check)
    summary = data["summary"] = doc.summary(data)
    counts = Counter(tag(n) for n in doc.nodes[uid].iter())
    depth = max(doc.paths[n].count("/") for n in doc.nodes[uid].iter()) - path.count("/") + 1
    summary.update(nodes=sum(counts.values()), tags=dict(counts), max_depth=depth,
                   scope={k: group[k] for k in ("uid", "label", "path", "depth", "hidden")})
    return data
