"""Trace SVG events to their actual XML owners within the captured scope."""
from collections import defaultdict, deque
from functools import lru_cache


# Evidence previews stay small even for container events. Full element attributes
# and text are available by UID in the original snapshot tables.
_LIMIT = 6
_WIDTH = 120
_LABELS = ("data-name", "aria-label", "data-business-id", "data-instance-id",
           "id", "title", "data-icon", "class", "data-group")
_STATES = {"static", "active", "otdr-detect", "normal", "detecting"}


def _preview(value):
    return value if len(value) <= _WIDTH else value[:_WIDTH] + "…"


def _identity(row, title):
    attrs = row["attrs"]
    values = {k: attrs[k].strip() for k in _LABELS if attrs.get(k, "").strip()}
    if title:
        values["title"] = title
    result = {k: _preview(v) for k, v in values.items()}
    for key in _LABELS:
        value = values.get(key)
        if key == "class" and value:
            value = " ".join(token for token in value.split() if token.lower() not in _STATES)
        if value and len(value) <= _WIDTH:
            result.update(semantic=value, source=key)
            break
    return result


def attach_hosts(tables, doc=None):
    """Add structural evidence without reading event payloads to recover identity."""
    events = tables["events"]
    if not events:
        return
    elements = {}
    for section in ("groups", "icons", "texts", "shapes", "links"):
        elements.update(tables[section])
    owners = {event["owner"] for event in events.values()}
    node_ids = defaultdict(list)
    for node_id, node in tables["nodes"].items():
        for event_id in node["events"]:
            node_ids[event_id].append(node_id)

    @lru_cache(None)
    def title(uid):
        # Inspector omits title nodes. Read direct titles from its in-memory
        # tree only, never the whole document or nested controls' content.
        if doc is not None:
            for child in doc.nodes[uid]:
                if child.tag.rsplit("}", 1)[-1] == "title" and child.text:
                    return child.text.strip()
        return elements[uid]["attrs"].get("title", "").strip()

    ancestry = {}

    def ancestor(uid):
        # Stop at the scope boundary. The document root describes the whole
        # diagram, so its ID or title cannot identify a particular control.
        chain = []
        while uid in elements and uid not in ancestry:
            row = elements[uid]
            if row["path"] == "/svg[1]":
                break
            chain.append(uid)
            info = _identity(row, title(uid))
            if "semantic" in info:
                ancestry[uid] = dict(uid=uid, **info)
                break
            uid = row["parent"]
        result = ancestry.get(uid)
        for item in chain:
            ancestry[item] = result
        return result

    def owned(uid):
        # Direct-event boundaries partition the tree. Nested controls, siblings
        # and document-wide buttons cannot supply one another's captions.
        stack = [uid]
        while stack:
            current = stack.pop()
            row = elements[current]
            yield current, row
            if row["path"] != "/svg[1]":
                stack.extend(k for k in reversed(row["children"]) if k in elements and k not in owners)

    @lru_cache(None)
    def host_for(owner):
        row = elements[owner]
        host = dict(owner=owner, tag=row["tag"], parent=row["parent"], path=row["path"],
                    layer=row["layer"], layer_label=_preview(row["layer_label"]),
                    hidden=row["hidden"], icons=[], texts=[])
        host.update(_identity(row, title(owner)))
        if row["path"] == "/svg[1]":
            # Retain the document's own metadata without assigning it to an
            # anonymous global button.
            host.update(semantic=None, source="unknown")
        context = ancestor(row["parent"])
        if context:
            host["ancestor"] = context

        def add(kind, uid, key, value, hidden):
            refs = host.setdefault(kind, [])
            if len(refs) < _LIMIT:
                refs.append(dict(uid=uid, hidden=hidden, **{key: _preview(value) if value else None}))
            else:
                extra = host.setdefault("omitted", {})
                extra[kind] = extra.get(kind, 0) + 1

        for uid, item in owned(owner):
            if uid in tables["icons"]:
                # Never substitute a <use> reference or inferred template.
                add("icons", uid, "dataIcon", item["attrs"].get("data-icon"), item["hidden"])
            if uid in tables["texts"] and item["text"].strip():
                add("texts", uid, "text", item["text"].strip(), item["hidden"])
            if uid != owner and title(uid):
                add("titles", uid, "title", title(uid), item["hidden"])

        if "semantic" not in host:
            host.update(semantic=None, source="unknown")
            for kind, key in (("titles", "title"), ("texts", "text"), ("icons", "dataIcon")):
                # A prefix or an ambiguous sample cannot identify a control.
                if kind in host.get("omitted", {}):
                    break
                candidates = {r[key]: r["uid"] for r in host.get(kind, []) if r[key] and not r["hidden"]}
                if candidates:
                    if len(candidates) == 1:
                        value, uid = next(iter(candidates.items()))
                        if len(value) <= _WIDTH:
                            host.update(semantic=value, source="data-icon" if kind == "icons" else key,
                                        sourceUid=uid)
                    break
        return host

    invalid = defaultdict(deque)
    for uid, event in events.items():
        host = event["host"] = dict(host_for(event["owner"]), nodes=node_ids.get(uid, []))
        if event["type"] == "__invalid__":
            invalid[event["path"]].append(uid)
        elif event["type"] == "button":
            desc = event["data"].get("buttonDesc")
            if isinstance(desc, dict) and not desc.get("title"):
                desc = desc.get("buttonDesc")
            if isinstance(desc, dict) and isinstance(desc.get("title"), str):
                # An action's declared title is separate from the drawn host.
                host["buttonTitle"] = _preview(desc["title"])

    for check in tables["checks"].values():
        if check["code"] == "bad_data_info" and invalid.get(check["path"]):
            uid = invalid[check["path"]].popleft()
            check.update(event=uid, owner=events[uid]["owner"])
