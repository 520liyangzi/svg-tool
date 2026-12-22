"""Local workbench. Only explicit history requests access the user's SQLite store."""
import argparse
import html
import io
import json
import re
import sqlite3
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat
from zipfile import BadZipFile
import zlib

from copy import copy

from compare import compare
from group_index import resolve_group, scope_data
from group_svg import extract_group
from inspector import Inspector
from local_store import LocalStore
from reader import LIMIT, Source, event_payload, parse_xml, preview, read_zip
from single import render_single
from svg_tool import dumps, html_compare

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
HOST = "127.0.0.1"
JSON = "application/json; charset=utf-8"
HTML = "text/html; charset=utf-8"
STATIC = {"/": (WEB/"index.html", HTML)}
for filename, media in (("index.html", HTML), ("app.css", "text/css; charset=utf-8"),
                        ("app.js", "text/javascript; charset=utf-8"),
                        ("groups.js", "text/javascript; charset=utf-8"),
                        ("history.js", "text/javascript; charset=utf-8"),
                        ("template.js", "text/javascript; charset=utf-8")):
    STATIC["/"+filename] = STATIC["/web/"+filename] = (WEB/filename, media)
for filename in ("before.svg", "after.svg", "layers.svg", "interactive.html"):
    STATIC["/examples/"+filename] = (BASE/"examples"/filename,
                                     HTML if filename.endswith(".html") else "image/svg+xml")
# Account for JSON string escaping and compare requests containing two images.
CAPS = {"/api/zip": LIMIT+2*1024**2, "/api/inspect": 2*LIMIT+65536,
        "/api/compat": 2*LIMIT+65536,
        "/api/history": 4*LIMIT+65536,
        "/api/group": 2*LIMIT+65536, "/api/single": 2*LIMIT+65536, "/api/compare": 4*LIMIT+65536}
ZIP_TYPES = {"application/octet-stream", "application/zip", "application/x-zip-compressed",
             "application/x-zip", "multipart/x-zip"}


def inspect_input(entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("svg"), str):
        raise ValueError("请提供 SVG 字符串")
    name = entry.get("name") or "topology.svg"
    if not isinstance(name, str) or len(name) > 2048:
        raise ValueError("文件名格式错误或过长")
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    return Inspector(Source.from_bytes(name, entry["svg"].encode("utf-8")))


_ATTRIBUTE = re.compile(rb"""\s+([^\s=]+)\s*=\s*("[^"]*"|'[^']*')""")


def compatible_preview(svg):
    """Patch just the recovered attribute values on a throwaway copy for the template."""
    if not isinstance(svg, str):
        raise ValueError("请提供 SVG 字符串")
    raw = svg.encode("utf-8")
    if len(raw) > LIMIT:
        raise ValueError("单张 SVG 不得超过 32 MiB")
    parse_xml(raw)  # Apply the same SVG, DTD and depth checks as the inspector.
    parser = expat.ParserCreate(encoding="utf-8")
    pieces, start, invalid = [], 0, 0

    def element(name, attrs):
        nonlocal start, invalid
        if "data-info" not in attrs:
            return
        events, fixed = event_payload(attrs["data-info"])
        if fixed is None:
            invalid += int(any(e.get("type") == "__invalid__" for e in events))
            return
        # Expat points at this opening tag. Skip other quoted attributes, including
        # any data-info lookalikes in their values. Preserve CDATA, prefixes and comments.
        for attr in _ATTRIBUTE.finditer(raw, parser.CurrentByteIndex):
            if attr[1] == b"data-info":
                pieces.extend((raw[start:attr.start(2)+1], html.escape(fixed).encode("utf-8")))
                start = attr.end(2)-1
                return
        raise ValueError("无法定位 data-info 属性")

    parser.StartElementHandler = element
    parser.Parse(raw, True)
    recovered = len(pieces)//2
    if recovered:
        pieces.append(raw[start:])
        svg = b"".join(pieces).decode("utf-8")
    return dict(svg=svg, recovered=recovered, invalid=invalid)


def process(path, raw):
    """Handle a validated endpoint without entering the filesystem."""
    if path == "/api/zip":
        name, svg = read_zip(io.BytesIO(raw))
        parse_xml(svg)
        return JSON, dumps({"name": name, "svg": svg.decode("utf-8-sig")})
    payload = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(payload, dict):
        raise ValueError("请求体必须为 JSON 对象")
    if path == "/api/compat":
        return JSON, dumps(compatible_preview(payload.get("svg")))
    if path == "/api/compare":
        a = inspect_input(payload.get("a"))
        b = inspect_input(payload.get("b"))
        diff = compare(a, b)
        diff["checks"] = [d.data["summary"]["checks"] for d in (a,b)]
        return JSON, dumps({"diff": diff, "html": html_compare(a,b,diff)})
    doc = inspect_input(payload)
    if path == "/api/group" or (path == "/api/single" and "group" in payload):
        uid = resolve_group(doc, payload.get("group"))
        reveal = payload.get("reveal", False)
        if not isinstance(reveal, bool):
            raise ValueError("reveal 只能为 true 或 false")
        data = scope_data(doc, uid)
        svg = extract_group(doc, uid, reveal=reveal)
        img = preview(parse_xml(svg))
        if path == "/api/single":
            return HTML, render_single(data, img)
        node = copy(doc.nodes[uid])
        node.tail = None
        return JSON, dumps(dict(data=data, preview=img, svg=svg, reveal=reveal,
                                xml=ET.tostring(node, encoding="unicode")))
    img = preview(doc.root)
    if path == "/api/single":
        return HTML, render_single(doc.data, img)
    if path == "/api/inspect":
        return JSON, dumps({"data": doc.data, "preview": img})
    raise ValueError("不支持的请求")


class Handler(BaseHTTPRequestHandler):
    server_version = "SVG-Tool/1.3"
    timeout = 60

    def log_message(self, *args):
        # Do not retain filenames, query strings or any upload contents.
        pass

    def send_bytes(self, status, media, body):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def error_json(self, status, message):
        self.send_bytes(status, JSON, dumps({"error":message}).encode("utf-8"))

    def same_origin(self):
        port = self.server.server_port
        host = HOST if port == 80 else f"{HOST}:{port}"
        if self.headers.get("Host") != host:
            return False
        if self.headers.get("Origin") not in (None, "http://"+host):
            return False
        return self.headers.get("Sec-Fetch-Site") in (None,"none","same-origin")

    def do_GET(self):
        if not self.same_origin():
            return self.error_json(403, "请使用启动窗口显示的本机地址")
        path = self.path.partition("?")[0]
        if path == "/api/template":
            template = BASE/"templates"/"topology.html"
            try:
                if not template.is_file():
                    return self.send_bytes(204, JSON, b"")
                if template.stat().st_size > LIMIT:
                    return self.error_json(413,"模板超过 32 MiB")
                content = template.read_text(encoding="utf-8-sig")
                return self.send_bytes(200, JSON, dumps({"html":content}).encode("utf-8"))
            except (OSError, UnicodeError):
                return self.error_json(400,"请检查 templates/topology.html 是否可读并采用 UTF-8")
        if path == "/favicon.ico":
            return self.send_bytes(204, "image/x-icon", b"")
        if path not in STATIC:
            return self.error_json(404, "无法访问此资源")
        target, media = STATIC[path]
        try:
            self.send_bytes(200, media, target.read_bytes())
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass
        except OSError:
            self.error_json(404, "资源不存在，请先完整解压工具包")

    do_HEAD = do_GET

    def do_POST(self):
        if not self.same_origin():
            return self.error_json(403,"拒绝非本机页面请求")
        path = self.path.partition("?")[0]
        if path not in CAPS:
            return self.error_json(404,"未知接口")
        media = self.headers.get_content_type()
        if media not in (ZIP_TYPES if path=="/api/zip" else {"application/json"}):
            return self.error_json(415,"请使用 JSON 或二进制 ZIP 请求")
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths)!=1 or not lengths[0].isdigit()
                or len(lengths[0])>12 or not lengths[0].isascii()):
            return self.error_json(400,"请求大小无效")
        length = int(lengths[0])
        if length > CAPS[path]:
            if path == "/api/history":
                return self.error_json(413, "本次保存请求超过 128 MiB，请拆分导入")
            return self.error_json(413, "输入过大，单张 SVG 上限为 32 MiB，ZIP 上限为 34 MiB")
        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self.error_json(400,"上传不完整，请重试")
            if path == "/api/history":
                store = getattr(self.server, "store", None)
                if store is None:
                    return self.error_json(503, "本机记录库不可用，请检查启动窗口和数据目录权限")
                payload = json.loads(raw.decode("utf-8-sig"))
                content_type, value = JSON, dumps(store.handle(payload))
            else:
                content_type, value = process(path, raw)
            self.send_bytes(200, content_type, value.encode("utf-8"))
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError,TimeoutError):
            pass
        except (OSError, sqlite3.Error):
            self.error_json(503, "本机读写失败，请检查数据目录权限和剩余磁盘空间")
        except (BadZipFile, zlib.error, EOFError, NotImplementedError):
            self.error_json(400,"无法读取 ZIP，请确认压缩包完整且压缩格式受支持")
        except UnicodeError:
            self.error_json(400,"文件编码错误，请使用 UTF-8")
        except ET.ParseError as exc:
            self.error_json(400,f"SVG XML 格式错误（{exc}）")
        except (ValueError, RuntimeError, OverflowError) as exc:
            self.error_json(400,str(exc))
        except Exception:
            self.error_json(500,"解析失败，请检查数据格式并确认模板与当前版本兼容")


def main(argv=None):
    parser = argparse.ArgumentParser(description="在本机启动 SVG 拓扑图工具")
    parser.add_argument("--no-open", action="store_true", help="仅启动服务，不自动打开浏览器")
    parser.add_argument("--port", type=int, default=0, help="监听端口，默认由系统自动分配")
    parser.add_argument("--data-dir", type=Path, help="指定本机历史记录和模板目录，默认 ~/.svg-tool")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("端口须在 0 到 65535 之间")
    if not (WEB/"index.html").is_file():
        parser.error("缺少 web/index.html，请先完整解压工具包")
    try:
        httpd = ThreadingHTTPServer((HOST,args.port), Handler)
    except OSError as exc:
        parser.error(f"无法在本机启动服务，请检查端口或重新自动分配端口（{exc}）")
    with httpd:
        try:
            directory = args.data_dir.expanduser() if args.data_dir else Path.home()/".svg-tool"
            database = directory.resolve()/"history.sqlite3"
            httpd.store = LocalStore(database)
            print(f"本机模板和历史记录保存在 {database}", flush=True)
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            print(f"本机记录库不可用，本次会话无法保存更改。请检查 --data-dir。{exc}", file=sys.stderr)
        url = f"http://{HOST}:{httpd.server_port}/"
        print(f"SVG 拓扑图工具已启动\n{url}\n请保留此窗口。按 Ctrl+C 停止本地服务。", flush=True)
        if not args.no_open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__=="__main__":
    sys.exit(main())
