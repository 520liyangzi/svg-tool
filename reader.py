"""Offline SVG input, safe preview and compact parsing of data-info JSON."""
import base64
from copy import deepcopy
import hashlib
import html
import json
from pathlib import Path
import re
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from templates import fingerprint

ET.register_namespace("", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
LIMIT = 32 * 1024 * 1024
XLINK = "{http://www.w3.org/1999/xlink}href"


def tag(node):
    return node.tag.rsplit("}", 1)[-1]


def parse_xml(raw):
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8-sig")
    if "\0" in raw or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I):
        raise ValueError("仅支持 UTF-8 SVG，禁止 DTD 或实体声明")
    root = ET.fromstring(raw)
    if tag(root) != "svg":
        raise ValueError("根节点必须为 svg")
    stack = [(root, 1)]
    count = 0
    while stack:
        n, depth = stack.pop()
        count += 1
        if depth > 110 or count > 180000:
            raise ValueError("SVG 嵌套过深或节点过多")
        stack.extend((c, depth+1) for c in n)
    return root


def read_zip(file):
    """Accept a local path or binary file object, never extract to disk."""
    with ZipFile(file) as archive:
        members = [m for m in archive.infolist() if m.filename.lower().endswith(".svg")
                   and not m.filename.startswith("__MACOSX/") and not m.is_dir()]
        if len(members) != 1:
            raise ValueError("每个 ZIP 应仅含一张 SVG，多个文件请先解压后指定文件")
        entry = members[0]
        if entry.flag_bits & 1:
            raise ValueError("不支持加密 ZIP，请先解压后上传 SVG")
        if entry.file_size > LIMIT:
            raise ValueError("单张 SVG 不得超过 32 MiB")
        with archive.open(entry) as f:
            raw = f.read(LIMIT+1)
        if len(raw) > LIMIT:
            raise ValueError("单张 SVG 不得超过 32 MiB")
        return entry.filename.replace(chr(92), "/").rsplit("/", 1)[-1], raw


class Source:
    def __init__(self, path):
        p = Path(path)
        if p.suffix.lower() == ".zip":
            name, raw = read_zip(p)
        else:
            name = p.name
            with p.open("rb") as f:
                raw = f.read(LIMIT+1)
        self._load(name, raw)

    @classmethod
    def from_bytes(cls, name, raw):
        obj = cls.__new__(cls)
        obj._load(name, raw)
        return obj

    def _load(self, name, raw):
        self.name = name
        if len(raw) > LIMIT:
            raise ValueError("单张 SVG 不得超过 32 MiB")
        self.size = len(raw)
        self.hash = hashlib.sha256(raw).hexdigest()
        self.root = parse_xml(raw)


# Some exported attributes double the JSON escapes around SVG/HTML attributes.
# Restrict recovery to quote delimiters inside markup, never paths or plain text.
_TAG = re.compile(r"<[A-Za-z_][^<>]*>")
_EXTRA_QUOTE = re.compile(r'(?<!\\)(?:\\{2}|\\{4})"')


def _event_candidates(value):
    yield value
    if "&" in value:
        yield html.unescape(value)
    if "%" in value:
        yield unquote(value)


def _event_json(candidate):
    try:
        return json.loads(candidate, parse_constant=reject_constant), None
    except json.JSONDecodeError:
        if r'\\"' not in candidate or "<" not in candidate:
            raise
        repaired = _TAG.sub(lambda tag: _EXTRA_QUOTE.sub(lambda _: r'\"', tag[0]), candidate)
        if repaired == candidate:
            raise
        return json.loads(repaired, parse_constant=reject_constant), repaired


def event_payload(value):
    """Return the events plus a corrected JSON string only for recovered attributes."""
    for candidate in _event_candidates(value):
        try:
            obj, recovered = _event_json(candidate)
            if isinstance(obj, str):
                obj, recovered = _event_json(obj)
        except (ValueError, RecursionError):
            continue
        items = obj if isinstance(obj, list) else [obj]
        if items and all(isinstance(item, dict) for item in items):
            return items, recovered
    return [{"type": "__invalid__", "value": value}], None


def decode_events(value):
    return event_payload(value)[0]


def reject_constant(value):
    raise ValueError(value)


def compact(value):
    """Keep nested JSON, replace embedded SVG/base64 assets with signatures."""
    if isinstance(value, list):
        return [compact(v) for v in value]
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    if isinstance(value, str):
        if value.lstrip().startswith("<svg"):
            try:
                s = parse_xml(value)
                return {"$svg": fingerprint(s), "data-icon": s.get("data-icon"),
                        "viewport": [s.get(a) for a in ("width","height","x","y","transform")]}
            except (ValueError, ET.ParseError):
                pass
        if value.startswith("data:") and len(value) > 120:
            return {"$data": hashlib.sha256(value.encode()).hexdigest(), "length": len(value)}
    return value


def event_header(obj):
    typ = str(obj.get("type", "unknown"))
    desc = obj.get(typ+"Desc")
    desc = desc if isinstance(desc, dict) else {}
    label = desc.get("text") or desc.get("title") or obj.get("message") or obj.get("text")
    key = obj.get("id")
    if key is None and typ == "toggle":
        key = desc.get("filterValue") or obj.get("groupId")
    if key is None and typ == "button":
        key = desc.get("title")
    return typ, str(key) if key is not None else None, str(label or key or typ)


def walk_tables(value, loc=""):
    if isinstance(value, dict):
        if isinstance(value.get("columns"), list) and isinstance(value.get("data"),list):
            yield loc, value
        for k, item in value.items():
            yield from walk_tables(item, loc+"."+k if loc else k)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from walk_tables(item, f"{loc}[{i}]")


def visibility_attrs(node):
    """Recognize inline visibility without applying arbitrary user CSS."""
    props = {}
    for decl in node.get("style", "").split(";"):
        key, _, value = decl.partition(":")
        key = key.strip().lower()
        if key in ("display", "visibility", "opacity"):
            props[key] = re.sub(r"\s*!\s*important\s*$", "", value.strip(), flags=re.I).lower()
    return props


def preview(root):
    """Whitelist passive SVG primitives. No HTML, scripts, CSS, foreign refs or events."""
    allowed = set(("svg g defs symbol title desc rect circle line ellipse polygon polyline "
                   "path text tspan linearGradient radialGradient stop filter feFlood feGaussianBlur "
                   "feBlend feColorMatrix feOffset feMerge feMergeNode clipPath mask pattern").split())
    attrs = set(("id d x y dx dy width height viewBox preserveAspectRatio transform x1 y1 x2 y2 "
                 "cx cy r rx ry points font-size font-weight font-family text-anchor dominant-baseline "
                 "alignment-baseline stroke fill fill-rule clip-rule opacity stroke-width stroke-linejoin "
                 "stroke-linecap stroke-opacity stroke-dasharray fill-opacity offset gradientUnits "
                 "gradientTransform stop-color stop-opacity filter filterUnits mask maskUnits clip-path "
                 "in in2 stdDeviation result values type flood-color flood-opacity display visibility").split())
    svg = deepcopy(root)
    def clean(e):
        e.attrib.update(visibility_attrs(e))
        for k,v in list(e.attrib.items()):
            if (k not in attrs or any(c in v for c in ("\\", "/", "@", ":", ";"))
                    or ("url" in v.lower() and not re.fullmatch(r"url\(#[\w.-]+\)", v))):
                del e.attrib[k]
        paired = any("static" in c.get("class","").split() for c in e)
        for child in list(e):
            if (tag(child) not in allowed or
                    (paired and "active" in child.get("class","").split())):
                e.remove(child)
            else:
                clean(child)
    clean(svg)
    if svg.get("viewBox"):
        svg.attrib.pop("height",None)
        svg.attrib.pop("width",None)
    return "data:image/svg+xml;base64,"+base64.b64encode(ET.tostring(svg)).decode("ascii")
