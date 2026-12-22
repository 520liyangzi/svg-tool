"""Make an independent SVG from a selected drawing group, in root coordinates."""
from collections import deque
from copy import deepcopy
import re
from xml.etree import ElementTree as ET

from reader import XLINK, tag


_SVG = "{http://www.w3.org/2000/svg}"
_RESOURCES = frozenset(("defs", "style", "symbol", "clipPath", "filter", "pattern",
                        "linearGradient", "radialGradient", "mask", "marker"))
_URL = re.compile(r"""url\(\s*['"]?#([^\s)'"]+)['"]?\s*\)""", re.I)
_HIDDEN_CSS = re.compile(
    r"(^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)"
    r"|opacity\s*:\s*[+-]?(?:0+(?:\.0*)?|\.0+)%?)\s*(?:!\s*important\s*)?(?=;|$)",
    re.I)
_HIDDEN_OPACITY = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)%?")


def _reveal(node):
    """Only remove explicit hiding declarations. Do not change child branches."""
    for k, values in (("display", ("none",)), ("visibility", ("hidden", "collapse"))):
        if node.get(k, "").strip().lower() in values:
            node.attrib.pop(k)
    if _HIDDEN_OPACITY.fullmatch(node.get("opacity", "").strip()):
        node.attrib.pop("opacity")
    if "style" in node.attrib:
        style = _HIDDEN_CSS.sub("", node.get("style")).strip(" ;\n\r\t")
        if style:
            node.set("style", style)
        else:
            node.attrib.pop("style")


def _refs(node):
    """Return only local graphic references. Ignore event contents."""
    for attr, value in node.attrib.items():
        if attr.startswith("data-"):
            continue
        if attr in ("href", XLINK) and value.startswith("#"):
            yield value[1:]
        yield from _URL.findall(value)
    if tag(node) == "style" and node.text:
        yield from _URL.findall(node.text)


def _include_refs(doc, result):
    """Bring in unique local references defined outside the retained branch."""
    included = set()
    pending = deque()

    def collect(tree):
        for n in tree.iter():
            if n.get("id"):
                included.add(n.get("id"))
            pending.extend(_refs(n))

    collect(result)
    extra = None
    while pending:
        key = pending.popleft()
        candidates = doc.ids.get(key, ())
        if key in included or len(candidates) != 1:
            continue  # Never guess when the original drawing reused this ID.
        target = candidates[0]
        if tag(target) in ("script", "foreignObject"):
            continue
        if extra is None:
            extra = ET.Element(_SVG+"defs")
            result.insert(0, extra)
        item = deepcopy(target)
        item.tail = None
        for n in item.iter():
            n.attrib.pop("data-info", None)
        extra.append(item)
        collect(item)


def extract_group(doc, uid, reveal=False):
    """Return a new SVG containing one g, its context and shared resources.

    The XML is reserialized, not sanitized. Render browser previews through
    reader.preview. The original Inspector and its tree are never modified.
    """
    node = doc.nodes.get(uid)
    if node is None or tag(node) != "g" or doc.uid_for.get(node) != uid:
        raise ValueError("请选择有效的 g 分组编号")
    parents = {c: p for p in doc.root.iter() for c in p}
    selected = deepcopy(node)
    selected.tail = None
    if reveal:
        _reveal(selected)
    while node is not doc.root:
        ancestor = parents[node]
        container = ET.Element(ancestor.tag, ancestor.attrib)
        # Keep inherited formatting and transforms, but do not duplicate actions
        # bound to an outer layer in the exported group.
        container.attrib.pop("data-info", None)
        if reveal:
            _reveal(container)
        for child in ancestor:
            if child is node:
                container.append(selected)
            elif tag(child) in _RESOURCES:
                shared = deepcopy(child)
                shared.tail = None
                container.append(shared)
        selected, node = container, ancestor
    if selected.tag == "svg":
        selected.tag = _SVG+"svg"
    _include_refs(doc, selected)
    return ET.tostring(selected, encoding="unicode")
