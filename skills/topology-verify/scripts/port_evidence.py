"""Read visible BBP or RRU labels without inferring a port pairing."""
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


def _generic(tables, texts, endpoint, excluded):
    """Use explicit group, icon or text labels. Never infer a side by position."""
    groups = tables.get("groups", {})
    target, other = set(), set()

    def mark(owner, name):
        if excluded.search(name):
            other.add(owner)
        elif endpoint.search(name):
            target.add(owner)

    for uid, row in groups.items():
        if not row.get("hidden"):
            mark(uid, row.get("group", {}).get("label", ""))
    parents = {uid:r.get("group", {}).get("parent") for uid,r in groups.items()}
    labeled = {r.get("group_uid") for r in texts.values()}
    for row in tables.get("icons", {}).values():
        if not row.get("hidden"):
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
    roots = {g for g in target if target.isdisjoint(ancestors(parents.get(g)))}
    if len(roots) > 1:
        return None
    excluded_groups.update(other - target)
    selected = set()
    for uid, row in texts.items():
        owner = row.get("group_uid")
        path = set(ancestors(owner)) if owner else {None}
        if path & target and not path & other:
            selected.add(uid)
        elif endpoint.search(row["text"]) and not path & excluded_groups:
            # A flat group may contain labels for several devices.
            selected.add(uid)
    return selected


def extract_port(record, side="bbp", *, require_wave=True):
    """Return independently confirmed fields and the text IDs supporting or disputing them."""
    side = side.lower()
    if side not in _ENDPOINTS:
        raise ValueError("端点类型必须是 BBP 或 RRU")
    endpoint, excluded = _ENDPOINTS[side]
    tables = record["tables"]
    texts = {uid:r for uid,r in tables["texts"].items() if not r.get("hidden")}
    nodes = list(tables.get("nodes", {}).values())
    if nodes:
        matches = [n for n in nodes if n["kind"] == side]
        shared = {t for n in nodes if n["kind"] != side for t in n["texts"]}
        scope = {t for n in matches for t in n["texts"]} - shared if len(matches) <= 1 else None
    else:
        scope = _generic(tables, texts, endpoint, excluded)
    if scope is None:
        return dict(port=None, wavelength=None, evidence=[], issues=[f"多个 {side.upper()}，归属待确认"])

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
