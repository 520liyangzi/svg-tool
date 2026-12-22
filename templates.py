"""Identity hints for SVG templates. No OTDR device names or rules are assumed."""
import hashlib
import json
import re


_URL = re.compile(r"""url\(\s*['"]?#([^\s'")]+)['"]?\s*\)""")
_SVG = "{http://www.w3.org/2000/svg}"
_XLINK = "{http://www.w3.org/1999/xlink}href"


def _tag(tag):
    # Preserve non-SVG namespaces. Prefix spelling is already removed by ET.
    return tag[len(_SVG):] if tag.startswith(_SVG) else tag


def fingerprint(e):
    """Template signature for matching copies, not a pixel equality test.

    Root placement and instance metadata are compared separately. Local
    geometry, definitions, child order and internal reference targets matter.
    """
    ids = {}
    for node in e.iter():
        if node.get("id"):
            ids.setdefault(node.get("id"), len(ids))

    def ref(value):
        return "local:" + str(ids[value]) if value in ids else "external:" + value

    def norm(node):
        attrs = []
        for key, value in node.attrib.items():
            if key.startswith("data-") or key == "id":
                continue
            if node is e:
                if key in ("x", "y", "transform"):
                    continue
                if e.get("viewBox") and key in ("width", "height"):
                    continue
            if key == _XLINK:
                key = "href"
            if key == "href" and value.startswith("#"):
                value = "#" + ref(value[1:])
            elif key == "viewBox":
                value = " ".join(re.split(r"[\s,]+", value.strip()))
            elif "url(" in value:
                value = _URL.sub(lambda m: "url(#" + ref(m[1]) + ")", value)
            attrs.append((key, value))
        # Include child count so the flat preorder stream preserves nesting.
        tail = "" if node is e else (node.tail or "").strip()
        return (_tag(node.tag), len(node), sorted(attrs), (node.text or "").strip(), tail)

    hasher = hashlib.sha256()
    for node in e.iter():
        record = json.dumps(norm(node), ensure_ascii=False, separators=(",", ":"))
        hasher.update(record.encode("utf-8"))
        hasher.update(b"\n")
    return hasher.hexdigest()
