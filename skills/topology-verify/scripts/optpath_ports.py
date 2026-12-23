"""只取本次光路探测的端口证据。保留各来源和行号，由调用方处理冲突。"""
import json
import re

from case_files import COMMAND_LINE
from parse_opt_path_mml import COUNT, HISTORY, SEPARATOR
from sfp_input import PORT_FIELDS, port_id


CURRENT = re.compile(r"^(?:本\s*次\s*|current\s+)", re.I)
DIAGNOSIS = re.compile(r"诊断|处理建议|diagnosis|handling suggestions", re.I)
LABEL = (r"(?:BBP(?:\s*侧)?(?:\s*(?:(?:端口|光口)(?:号|信息)?|信息|info(?:rmation)?|"
         r"(?:optical\s+)?port(?:\s*(?:no\.?|info(?:rmation)?))?))?|CN-SRN-SN-PN|"
         r"柜号-框号-槽号-(?:端口|光口)号|本端(?:光口|端口)号?)")
INLINE = re.compile(LABEL + r"(?:\s*[:：=＝]\s*|\s+)([0-9][0-9/\s-]*)", re.I)
PARTS = ("cn", "srn", "sn", "pn")
NAMES = {name.lower(): key for key, names in zip(PARTS, PORT_FIELDS) for name in names}
NAMES.update({"光口号": "pn", "opticalportno": "pn"})


def _port(fields):
    return port_id("-".join(str(fields.get(key, "")) for key in PARTS))


def _command(params):
    fields = {}
    for item in params.strip(" :：;%；").split(","):
        key, _, value = item.partition("=")
        key, value = key.strip().lower(), value.strip()
        if key in fields or not re.fullmatch(r'''"[^"]*"|'[^']*'|[^"']*''', value):
            return []
        fields[key] = value.strip("\"'")
    return [p for p in (port_id(fields.get("bbpinfo")), _port(fields)) if p]


def _cells(line):
    return re.split(r"\s*\|\s*|\s{2,}|\t", line)


def _header(line):
    # Keep multi-word English column titles intact even after whitespace collapsing.
    if not re.search(r"BBP|本端|柜号|cabinet|\bCN\b", line, re.I):
        return None
    line = re.sub(r"\b((?:optical\s+)?port|cabinet|subrack|slot)\s+no\.?", r"\1No", line, flags=re.I)
    line = re.sub(r"(BBP|RRU)\s+(?=port|端口|光口|info|柜号|框号|槽号|cabinet|subrack|slot)", r"\1", line, flags=re.I)
    for names in (_cells(line), line.split()):
        if any(name[:1].isdigit() for name in names):
            return None
        normalized = [name.replace(" ", "").lower() for name in names]
        keys = [NAMES.get(re.sub(r"^bbp侧?", "", name)) for name in normalized]
        if "rru" in line.lower():
            keys = [key if name.startswith("bbp") else None for key, name in zip(keys, normalized)]
        if all(keys.count(k) == 1 for k in PARTS):
            return len(names), [keys.index(k) for k in PARTS]
        if "cn" in keys:
            continue
        combined = [i for i, name in enumerate(names) if re.fullmatch(LABEL, name, re.I)]
        if len(combined) == 1 and ("rru" not in line.lower() or names[combined[0]].lower().startswith("bbp")):
            return len(names), combined


def extract_ports(text):
    """Return all explicit input ports in source order. JSON has no physical row number."""
    text = text.lstrip("\ufeff")
    if text.lstrip().startswith(("{", "[")):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            # The optical parser reports this error. Never mine malformed JSON for port-like strings.
            return []
        info = data.get("bbpInfo") if isinstance(data, dict) else None
        if isinstance(info, dict):
            fields = {NAMES.get(k.lower()): v for k, v in info.items()}
            port = _port(fields) or port_id(info.get("port"))
        else:
            port = port_id(info)
        return [dict(port=port, source="json", line=None)] if port else []

    rows, header = [], None
    history = diagnosis = remote = False
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().strip("|").strip()
        if not line or SEPARATOR.fullmatch(line.replace("|", " ")):
            continue
        title = line.strip("-=─━—－＝_").strip()
        if HISTORY.match(title):
            history, header = True, None
        if CURRENT.match(title):
            line = CURRENT.sub("", title)
            if re.match(r"光路|探测结果|BBP|[上下]\s*行|(?:downlink|uplink|optical|detection)\b", line, re.I):
                history = diagnosis = remote = False
                header = None
        if history:
            continue
        if COUNT.search(line):
            header = None
            diagnosis = remote = False
            continue
        if DIAGNOSIS.search(line):
            diagnosis = True
            header = None
        if diagnosis:
            continue
        echo = COMMAND_LINE.match(line.upper())
        if echo:
            header = None
            remote = echo[1] != "OPTPATHQUALITYDET"
            if not remote:
                rows.extend(dict(port=p, source="command", line=number)
                            for p in _command(line[echo.end():]))
            continue
        if "BBP" in title.upper():
            remote = False
        elif title.upper().startswith("RRU"):
            remote = True
        if remote:
            header = None
            continue
        inline = INLINE.fullmatch(line)
        port = port_id(inline[1]) if inline else None
        if header and not port:
            width, columns = header
            cells = _cells(line)
            if len(cells) != width:
                cells = line.split()
            if len(cells) == width:
                port = port_id("-".join(cells[i] for i in columns))
        if port:
            rows.append(dict(port=port, source="table", line=number))
            if inline:
                header = None
            continue
        header = _header(line)
    return rows
