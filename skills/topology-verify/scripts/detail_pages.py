"""Lossless, byte-bounded pages for an already projected detail query."""
import json
import os
import re


def dumps(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _size(text):
    return len(text.encode("utf-8"))


def _envelope(page, total, token):
    last = page == total
    following = f"{token}.{page+1}" if token else page+1
    return dict(page=page, pages=total, complete=last, next=None if last else following, items=[])


def render_page(batch, number, total, token=None):
    # The items have already been encoded and measured, including JSON escaping.
    return dumps(_envelope(number, total, token))[:-2] + batch + "]}"


class _LongPath(Exception):
    """Even one key or atomic literal cannot fit with its path."""


class _Batches:
    """Fit whole objects first and use remaining space for the next rows or text."""

    def __init__(self, limit):
        self.limit = self.room = limit
        self.pages = []
        self.pending = []

    def flush(self):
        if self.pending:
            self.pages.append(",".join(self.pending))
            self.pending = []
            self.room = self.limit

    def add(self, item):
        size = _size(item)
        if size > self.room:
            self.flush()
        self.pending.append(item)
        self.room -= size + 1  # reserve the comma before a following item

    def split(self, path, value):
        item = dumps(dict(path=path, value=value))
        if _size(item) <= self.limit:
            self.add(item)
        elif isinstance(value, (dict, list)) and value:
            self.group(path, value)
        elif isinstance(value, str) and value:
            self.text(path, value)
        else:
            raise _LongPath()

    def group(self, path, value):
        """Coalesce adjacent keys or rows without losing absolute array indices."""
        array = isinstance(value, list)
        entries = enumerate(value) if array else value.items()
        end = "]}" if array else "}}"
        parts = []
        for key, child in entries:
            pair = dumps(child) if array else dumps(key) + ":" + dumps(child)
            size = _size(pair)
            if parts and used + 1 + size > self.room:
                self.add(prefix + ",".join(parts) + end)
                parts = []
            if not parts:
                template = dict(path=path, start=key, value=[]) if array else dict(path=path, value={})
                prefix = dumps(template)[:-2]
                used = _size(prefix) + 2
            if used + size > self.limit:
                self.split(path+[key], child)
                continue
            if used + size > self.room:
                self.flush()
            used += size + bool(parts)
            parts.append(pair)
        if parts:
            self.add(prefix + ",".join(parts) + end)

    def text(self, path, value, *, encoded=False):
        start = 0
        while start < len(value):
            item = dict(path=path, start=start, value="")
            if encoded:
                item["encoding"] = "json"
            overhead = _size(dumps(item))
            if self.limit - overhead < 6:
                raise _LongPath()
            if self.room - overhead < 6:
                self.flush()
            room = self.room - overhead
            # A JSON-escaped character takes 1..6 bytes. Avoid rescanning the tail.
            low, high = min(room // 6, len(value)-start), min(room, len(value)-start)
            while low < high:
                n = (low + high + 1) // 2
                if _size(dumps(value[start:start+n])) - 2 <= room:
                    low = n
                else:
                    high = n - 1
            item["value"] = value[start:start+low]
            self.add(dumps(item))
            start += low


def paginate(result, budget):
    """Reserve space for the longest cursor, the envelope and stdout newline."""
    header = _envelope(999999998, 999999999, "0"*32)
    limit = budget - _size(dumps(header)) - 1
    batches = _Batches(limit)
    try:
        batches.split([], result)
    except _LongPath:
        # Even a key may exceed a page. Preserve the projected JSON as text.
        batches = _Batches(limit)
        batches.text([], dumps(result), encoded=True)
    batches.flush()
    return batches.pages


def save_pages(path, batches, created, inputs):
    """Index only the remaining projected pages, not a second copy of the snapshot."""
    offsets, offset = [], 0
    for batch in batches[1:]:
        offsets.append(offset)
        offset += _size(batch) + 1
    header = dumps(dict(created=created, inputs=inputs, offsets=offsets))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(header + "\n")
            for batch in batches[1:]:
                out.write(batch + "\n")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def read_page(cursor, path_for, validate):
    match = re.fullmatch(r"([a-f0-9]{32})\.([1-9][0-9]{0,8})", cursor)
    if not match:
        raise ValueError("补查游标无效")
    token, number = match[1], int(match[2])
    path = path_for(token, ".pages")
    if path.is_symlink() or not path.is_file():
        raise ValueError("补查分页不可用，请用原快照重新提交所需字段")
    with path.open("rb") as stream:
        header = json.loads(stream.readline())
        validate(header["created"], header["inputs"])
        total = len(header["offsets"]) + 1
        if not 2 <= number <= total:
            raise ValueError("补查页码无效")
        stream.seek(header["offsets"][number-2], os.SEEK_CUR)
        line = stream.readline()
        if not line.endswith(b"\n"):
            raise ValueError("补查分页不完整，请用原快照重新提交所需字段")
        return render_page(line[:-1].decode("utf-8"), number, total, token)
