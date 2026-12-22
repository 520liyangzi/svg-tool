"""Local workbench history. Connections are never shared by HTTP worker threads."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from reader import LIMIT


_SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL, kind TEXT NOT NULL, createdAt TEXT NOT NULL,
    count INTEGER NOT NULL, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS slots (
    slot TEXT PRIMARY KEY,
    id INTEGER NOT NULL REFERENCES history(id) ON DELETE CASCADE,
    image_index INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS template (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, html TEXT NOT NULL, createdAt TEXT NOT NULL
);
"""
_FIELDS = "id, source, kind, createdAt, count"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _integer(value, low=0, high=2**63-1):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("记录编号、图片序号或分页参数无效")
    return value


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_record(p):
    if not _text(p.get("source")) or p.get("kind") not in ("svg", "zip", "json", "manual", "edit"):
        raise ValueError("请提供有效的数据来源和类型")
    body, names = p.get("body"), p.get("names")
    if not isinstance(body, list) or not body:
        raise ValueError("请提供非空的 List<TopoData> 数组")
    count = 0
    for group in body:
        if not isinstance(group, dict) or not isinstance(group.get("data"), list):
            raise ValueError("data 需要是图片数组")
        if group.get("legend") is not None and not isinstance(group["legend"], list):
            raise ValueError("legend 需要是数组")
        for item in group["data"]:
            if not isinstance(item, dict) or not _text(item.get("image")):
                raise ValueError("每张图片的 image 都需要填写 SVG 原文")
            if item.get("additionalInfo") is not None and not isinstance(item["additionalInfo"], list):
                raise ValueError("additionalInfo 需要是数组")
            count += 1
    if not count or not isinstance(names, list) or len(names) != count or not all(map(_text, names)):
        raise ValueError("请为每张图片提供对应的文件名")
    _integer(p.get("index", 0), high=count-1)
    return count


def _total(db):
    return db.execute("SELECT COUNT(*) FROM history").fetchone()[0]


def _state(db):
    prefs = dict(db.execute("SELECT key, value FROM settings"))
    slots = {"A": None, "B": None}
    for slot, record, index in db.execute("SELECT slot, id, image_index FROM slots"):
        slots[slot] = {"id": record, "index": index}
    template = db.execute("SELECT name, html, createdAt FROM template WHERE id=1").fetchone()
    return {"active": prefs.get("active", "A"), "mode": prefs.get("mode", "auto"),
            "slots": slots, "template": dict(template) if template else None, "total": _total(db)}


def _listing(db, p):
    offset = _integer(p.get("offset", 0))
    limit = _integer(p.get("limit", 20), 1, 100)
    query = p.get("query", "")
    if not isinstance(query, str):
        raise ValueError("搜索内容需要是字符串")
    # Literal substring search, including names containing SQL wildcards.
    where, params = "", ()
    if query:
        db.create_function("casefold", 1, str.casefold)
        where, params = " WHERE instr(casefold(source), ?) > 0", (query.casefold(),)
    total = db.execute("SELECT COUNT(*) FROM history" + where, params).fetchone()[0]
    rows = db.execute("SELECT " + _FIELDS + " FROM history" + where
                      + " ORDER BY id DESC LIMIT ? OFFSET ?", params + (limit, offset))
    return {"total": total, "items": [dict(r) for r in rows]}


def _assign(db, slot, record, index):
    if record is None:
        if _integer(index) != 0:
            raise ValueError("空图不能指定图片序号")
        db.execute("DELETE FROM slots WHERE slot=?", (slot,))
        return
    row = db.execute("SELECT count FROM history WHERE id=?", (_integer(record, 1),)).fetchone()
    if not row:
        raise ValueError("历史记录不存在，请刷新列表")
    _integer(index, high=row[0]-1)
    db.execute("INSERT OR REPLACE INTO slots VALUES (?, ?, ?)", (slot, record, index))


def _template(db, p):
    if "html" in p and p["html"] is None:
        db.execute("DELETE FROM template WHERE id=1")
        return {}
    html = p.get("html")
    if not _text(p.get("name")) or not isinstance(html, str) or "${topoData}" not in html:
        raise ValueError("请提供带 ${topoData} 占位符的 HTML 模板及文件名")
    if len(html.encode("utf-8")) > LIMIT:
        raise ValueError("模板超过 32 MiB")
    created = _now()
    db.execute("INSERT OR REPLACE INTO template VALUES (1, ?, ?, ?)", (p["name"], html, created))
    return {"createdAt": created}


class LocalStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass  # Do not change the owner's existing permissions or mtime.
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.executescript(_SCHEMA)

    def handle(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("请求体必须为 JSON 对象")
        action, slot = payload.get("action"), payload.get("slot")
        if action in ("save", "assign", "activate") and slot not in ("A", "B"):
            raise ValueError("请选择图 A 或图 B")
        if action == "save":
            count = _validate_record(payload)
            # Preserve optional and extension fields without storing derived previews.
            content = json.dumps({"body": payload["body"], "names": payload["names"]},
                                 ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            # A consistent listing/state snapshot or one atomic write and its slot update.
            db.execute("BEGIN" if action in ("state", "list", "get") else "BEGIN IMMEDIATE")
            if action == "state":
                return _state(db)
            if action == "list":
                return _listing(db, payload)
            if action == "template":
                return _template(db, payload)
            if action == "save":
                info = dict(source=payload["source"], kind=payload["kind"],
                            count=count, createdAt=_now())
                cursor = db.execute(
                    "INSERT INTO history(source,kind,count,createdAt,content) VALUES (?,?,?,?,?)",
                    (info["source"], info["kind"], count, info["createdAt"], content))
                _assign(db, slot, cursor.lastrowid, payload.get("index", 0))
                return dict(info, id=cursor.lastrowid, total=_total(db))
            if action == "get":
                record = _integer(payload.get("id"), 1)
                row = db.execute("SELECT " + _FIELDS + ", content FROM history WHERE id=?",
                                 (record,)).fetchone()
                if not row:
                    raise ValueError("历史记录不存在，请刷新列表")
                item = dict(row)
                item.update(json.loads(item.pop("content")))
                return item
            if action == "delete":
                record = _integer(payload.get("id"), 1)
                if not db.execute("DELETE FROM history WHERE id=?", (record,)).rowcount:
                    raise ValueError("历史记录不存在，请刷新列表")
                return {"total": _total(db)}
            if action == "assign" and "id" in payload:
                _assign(db, slot, payload["id"], payload.get("index", 0))
            elif action == "activate":
                db.execute("INSERT OR REPLACE INTO settings VALUES ('active', ?)", (slot,))
            elif action == "mode" and payload.get("mode") in ("auto", "literal"):
                db.execute("INSERT OR REPLACE INTO settings VALUES ('mode', ?)", (payload["mode"],))
            else:
                raise ValueError("历史操作或参数无效")
            return {}
