"""Read visible BBP or RRU labels without inferring a port pairing."""
from collections import defaultdict
import re


_ENDPOINTS = {
    side: (re.compile(rf"(?<![a-z]){side}(?![a-z])(?:\s*侧)?", re.I),
           re.compile(rf"{opposite}|mux|合分波器|诊断|dialog", re.I))
    for side, opposite in (("bbp", "rru"), ("rru", "bbp"))
}
_VALUE = re.compile(
    r"(?<![0-9./-])(?:"
    r"(?:(?:端口号?|port|柜框槽)\s*[:：=]?\s*)?(?P<address>[0-9]{1,8}(?:\s*[-/]\s*[0-9]{1,8}){2,3})|"
    r"(?:端口号?|port)\s*[:：=]?\s*(?P<index>[0-9]{1,8})|"
    r"(?:(?P<label>波长|wavelength|λ)\s*(?:[（(]nm[）)])?\s*[:：=]?\s*)?"
    r"(?:(?P<placeholder>NULL)(?![a-z])|"
    r"(?P<number>[0-9]{1,6}(?:\.[0-9]+)?)(?P<unit>\s*(?:nm|纳米))?)"
    r")(?![0-9./-])", re.I)


def _generic(groups, icons, texts, endpoint, excluded):
    """Use explicit group, icon or text labels. Never infer a side by position."""
    target, other = set(), set()

    def mark(owner, name):
        if excluded.search(name):
            other.add(owner)
        elif endpoint.search(name):
            target.add(owner)

    for uid, row in groups.items():
        mark(uid, row.get("group", {}).get("label", ""))
    parents = {uid:r.get("group", {}).get("parent") for uid,r in groups.items()}
    labeled = {r.get("group_uid") for r in texts.values()}
    for row in icons.values():
        owner = row.get("group_uid")
        # An icon may be wrapped in an otherwise empty group.
        while owner not in labeled and parents.get(owner):
            owner = parents[owner]
        mark(owner, row["icon"])
    # A text label cannot override an enclosing mux or the opposite device.
    excluded_groups = other.copy()
    for row in texts.values():
        mark(row.get("group_uid"), row["text"])

    def ancestors(owner):
        while owner is not None:
            yield owner
            owner = parents.get(owner)

    # Keep distinct endpoint groups separate, even if each shows only half the label.
    excluded_groups.update(other - target)
    roots = {g for g in target if target.isdisjoint(ancestors(parents.get(g)))
             and excluded_groups.isdisjoint(ancestors(g))}
    selected = set()
    for uid, row in texts.items():
        owner = row.get("group_uid")
        path = set(ancestors(owner)) if owner else {None}
        if path & target and not path & other:
            selected.add(uid)
        elif endpoint.search(row["text"]) and not path & excluded_groups:
            # A flat group may contain labels for several devices.
            selected.add(uid)
    return selected, roots


def _read_labels(texts, scope, side, require_wave):
    endpoint, excluded = _ENDPOINTS[side]
    fields = dict(board=set(), index=set(), wave=set())
    evidence, issues = [], []
    for uid, row in texts.items():
        if uid not in scope or excluded.search(row["text"]):
            continue
        text = endpoint.sub(" ", " ".join(row["text"].split()))
        if _VALUE.sub("", text).strip(" \t\n\r,，;；:：=()（）/"):
            continue
        for m in _VALUE.finditer(text):
            if m["address"]:
                parts = [str(int(p)) for p in re.split("[-/]", m["address"])]
                fields["board"].add("-".join(parts[:3]))
                if len(parts) == 4:
                    fields["index"].add(parts[3])
            elif m["index"]:
                fields["index"].add(str(int(m["index"])))
            elif m["placeholder"]:
                # A visible label is evidence for U-03. Keep it distinct from JSON null.
                fields["wave"].add(m["placeholder"])
            elif m["label"] or m["unit"] or re.fullmatch(r"[0-9]{4}(?:\.[0-9]+)?", m["number"]):
                whole, _, decimal = m["number"].partition(".")
                fields["wave"].add((str(int(whole)) + "." + decimal.rstrip("0")).rstrip("."))
            elif len(m["number"]) <= 3 and m["number"].isdigit():
                fields["index"].add(str(int(m["number"])))
            else:
                continue
            if not evidence or evidence[-1] != uid:
                evidence.append(uid)

    def unique(key, label):
        values = fields[key]
        if len(values) == 1:
            return next(iter(values))
        if key == "wave" and not values and not require_wave:
            return None
        issues.append(side.upper() + " " + label + ("标注冲突" if values else "缺少可确认的标注"))

    board, index = unique("board", "柜框槽"), unique("index", "端口")
    return dict(port=board + "-" + index if board and index else None,
                wavelength=unique("wave", "波长"), evidence=evidence, issues=issues)


def _visible_in_layer(row, layer, groups, icons):
    if not row.get("hidden"):
        return True
    if not groups.get(layer, {}).get("hidden"):
        return False
    # The inspector stores inherited visibility. Enable just the state root,
    # leaving descendants with their own display:none etc. excluded.
    from inspector import hidden
    while row and row.get("uid") != layer:
        if hidden(row.get("attrs", {})):
            return False
        parent = row.get("parent")
        row = groups.get(parent) or icons.get(parent)
    return bool(row)


def _layer_tables(tables):
    """Partition by the inspector's root g UID. Never join labels from different roots."""
    groups, icons = tables.get("groups", {}), tables.get("icons", {})
    layers = defaultdict(lambda: dict(groups={}, icons={}, texts={}))
    for section, rows in (("groups", groups), ("icons", icons), ("texts", tables["texts"])):
        for uid, row in rows.items():
            layer = row.get("layer")
            if _visible_in_layer(row, layer, groups, icons):
                layers[layer][section][uid] = row
    return layers


def _generic_port(tables, side, require_wave):
    endpoint, excluded = _ENDPOINTS[side]
    groups = tables.get("groups", {})
    role = side.upper()
    multiple = f"多个 {role}，归属待确认"
    visible, layers, issues = [], [], []
    names = set()
    observed = {"port": set(), "wavelength": set()}
    for uid, part in _layer_tables(tables).items():
        scope, roots = _generic(**part, endpoint=endpoint, excluded=excluded)
        if not roots:
            continue
        seen = _read_labels(part["texts"], scope, side, require_wave)
        if len(roots) > 1:
            seen.update(port=None, wavelength=None, issues=[multiple])
        root = groups.get(uid, {})
        label = root.get("group", {}).get("label", "")
        shown = not root.get("hidden")
        if shown:
            visible.append(seen)
            # Ignore the inspector's occurrence suffix when distinguishing state names.
            if uid and label and not label.startswith("未命名组") and not endpoint.search(label):
                names.add(re.sub(r" · [0-9]+$", "", label))
        for key in observed:
            if seen[key] is not None:
                observed[key].add(seen[key])
        layers.append([uid, label, shown, sorted(r for r in roots if r), seen["port"],
                       seen["wavelength"], seen["evidence"], seen["issues"]])
        issues.extend(f"{uid or 'SVG'} {msg}" for msg in seen["issues"])

    result = visible[0].copy() if visible else _read_labels({}, set(), side, require_wave)
    if len(layers) < 2:
        if multiple in result["issues"]:
            result["evidence"] = []
        return result

    result["layers"] = layers
    result["evidence"] = [t for seen in visible for t in seen["evidence"]]
    # Distinct named states can repeat one endpoint. Two ordinary BBP/RRU
    # siblings (even with equal values) are still separate candidates.
    if len(visible) > 1 and len(names) != len(visible):
        result.update(port=None, wavelength=None, issues=[multiple, *issues])
        return result

    if not visible:
        issues.extend(result["issues"])
    for key, label in (("port", "端口"), ("wavelength", "波长")):
        if len(observed[key]) > 1:
            issues.append(f"{role} 跨图层{label}标注冲突")
        if len({seen[key] for seen in visible}) > 1:
            result[key] = None
    if not result["port"]:
        result["wavelength"] = None
    result["issues"] = issues
    return result


def extract_port(record, side="bbp", *, require_wave=True):
    """Return endpoint evidence, with per-layer observations for repeated GENERIC endpoints."""
    side = side.lower()
    if side not in _ENDPOINTS:
        raise ValueError("端点类型必须是 BBP 或 RRU")
    tables = record["tables"]
    nodes = list(tables.get("nodes", {}).values())
    if not nodes:
        return _generic_port(tables, side, require_wave)
    texts = {uid:r for uid,r in tables["texts"].items() if not r.get("hidden")}
    matches = [n for n in nodes if n["kind"] == side]
    if len(matches) > 1:
        return dict(port=None, wavelength=None, evidence=[], issues=[f"多个 {side.upper()}，归属待确认"])
    shared = {t for n in nodes if n["kind"] != side for t in n["texts"]}
    scope = {t for n in matches for t in n["texts"]} - shared
    return _read_labels(texts, scope, side, require_wave)
