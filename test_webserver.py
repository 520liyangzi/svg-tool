"""Offline tests. All inputs are generated in memory."""
import http.client
import html
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from zipfile import ZipFile

from local_store import LocalStore
from webserver import (Handler, HOST, HTML, JSON, ThreadingHTTPServer,
                       process)


SOURCE = """<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80">
<g data-info='[{"type":"messageTip","id":"p1","messageTipDesc":{"text":"已连接"}}]'>
<svg data-icon="port" width="10" height="10"><circle r="3"/></svg>
</g></svg>"""
OBJECT = {"svg": SOURCE, "name": "示例.svg"}


def pack(paths):
    output = io.BytesIO()
    with ZipFile(output, "w") as z:
        for path in paths:
            z.writestr(path, SOURCE.encode())
    return output.getvalue()


def sample(payload):
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class ApiTests(unittest.TestCase):
    def test_zip(self):
        media, raw = process("/api/zip", pack(["../测试/示例.svg", "__MACOSX/ignored.svg"]))
        self.assertEqual(media, JSON)
        self.assertEqual(json.loads(raw), OBJECT)
        with self.assertRaises(ValueError):
            process("/api/zip", pack(["a.svg", "b.svg"]))

    def test_inspect(self):
        media, raw = process("/api/inspect", sample(OBJECT))
        value = json.loads(raw)
        self.assertEqual(media, JSON)
        self.assertTrue(value['preview'].startswith("data:image/svg+xml;base64,"))
        self.assertEqual(value["data"]["summary"]["icons"], {"port":1})
        self.assertEqual(value["data"]["events"][0]["label"],"已连接")
        with self.assertRaises(ValueError):
            process("/api/inspect", b'{"svg":42}')

    def test_compat_only_rewrites_the_affected_xml_attributes(self):
        button = {"type":"button", "buttonDesc":{"title":"发起探测",
                  "icon":'<svg data-icon="launch"/>', "text":'<span class="status">启动</span>'},
                  "folder":"C:\\data\\", "value":"A & B"}
        clean = json.dumps(button, ensure_ascii=False)
        broken = clean.replace(r'=\"', r'=\\"').replace(r'\"/', r'\\"/').replace(r'\">', r'\\">')
        def make(value):
            return ("<?xml version='1.0'?><svg xmlns='http://www.w3.org/2000/svg'>"
                    "<!-- data-info='ignore' -->中文<![CDATA[data-info='skip']]>"
                    "<g title=\"other data-info='literal' >\" data-info = '"+value+"'/>"
                    '<g data-info="'+value+'"/><g data-info="not json"/><text>图例</text></svg>')
        source = make(html.escape(broken))
        report = json.loads(process("/api/inspect", sample({"svg":source}))[1])["data"]
        self.assertEqual(report["summary"]["checks"], {"recovered_data_info":2,"bad_data_info":1})
        self.assertTrue(report["events"][0]["recovered"])
        result = json.loads(process("/api/compat", sample({"svg":source}))[1])
        self.assertEqual(result, dict(svg=make(html.escape(clean)), recovered=2, invalid=1))
        again = json.loads(process("/api/compat", sample(result))[1])
        self.assertEqual(again, dict(result, recovered=0))

    def test_downloads(self):
        media, raw = process("/api/single", sample(OBJECT))
        self.assertEqual(media, HTML)
        self.assertIn(OBJECT["name"],raw)
        other = dict(OBJECT, svg=SOURCE.replace("已连接","未连接"))
        media, raw = process("/api/compare", sample({"a": OBJECT, "b":other}))
        value = json.loads(raw)
        self.assertEqual(media,JSON)
        self.assertEqual(value["diff"]["change_count"], 1)
        self.assertIn("未连接",value["html"])


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.server = ThreadingHTTPServer((HOST,0),Handler)
        except PermissionError:
            raise unittest.SkipTest("本机禁止绑定端口，已保留内存 API 测试")
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      kwargs={"poll_interval":0.05}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(2)

    def request(self,path,body=None,headers=None):
        connection = http.client.HTTPConnection(HOST,self.server.server_port,timeout=5)
        try:
            connection.request("GET" if body is None else "POST",path,body,headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_exposure(self):
        self.assertEqual(self.request("/examples/before.svg")[0],200)
        self.assertEqual(self.request("/../reader.py")[0],404)
        self.assertEqual(self.request("/reader.py")[0],404)
        for k,v in [("Origin","null"),("Host","not.local"),("Sec-Fetch-Site","cross-site")]:
            self.assertEqual(self.request("/api/inspect",sample(OBJECT),{k:v})[0],403)

    def test_post(self):
        api = {"Content-Type":JSON, "Origin":f"http://{HOST}:{self.server.server_port}"}
        status, raw = self.request("/api/inspect",sample(OBJECT),api)
        self.assertEqual(status,200)
        self.assertIn("preview",json.loads(raw))
        status, raw = self.request("/api/compat",sample(OBJECT),api)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw),dict(svg=SOURCE,recovered=0,invalid=0))
        self.assertEqual(self.request("/api/compat",sample({"svg":"<!DOCTYPE svg><svg/>"}),api)[0],400)
        status, raw = self.request("/api/zip",pack(["示例.svg"]),{"Content-Type":"application/octet-stream"})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw),OBJECT)

    def test_history_endpoints_and_origin(self):
        headers = {"Content-Type": JSON, "Origin": f"http://{HOST}:{self.server.server_port}"}
        state = sample({"action": "state"})
        self.assertEqual(self.request("/api/history", state, headers)[0], 503)
        self.assertEqual(self.request("/history.js")[0], 200)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"history.sqlite3"
            self.server.store = LocalStore(db)
            try:
                record = sample(dict(action="save", source="手动记录", kind="manual", slot="A",
                                     body=[{"data":[{"image":SOURCE}]}], names=["local.svg"]))
                for origin in ("null", "https://example.invalid"):
                    self.assertEqual(self.request("/api/history", record, dict(headers, Origin=origin))[0], 403)
                self.assertEqual(self.request("/api/history", record, {"Content-Type":"text/plain"})[0], 415)
                self.assertEqual(self.request("/api/history")[0], 404)
                self.assertEqual(self.request("/history.sqlite3")[0], 404)
                self.assertEqual(self.request("/api/history", sample({"action":"save"}), headers)[0], 400)
                status, raw = self.request("/api/history", record, headers)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(raw)["total"], 1)
                self.server.store = LocalStore(db)
                saved = json.loads(self.request("/api/history", state, headers)[1])
                self.assertEqual(saved["slots"]["A"]["id"], json.loads(raw)["id"])
                metadata = self.request("/api/history", sample({"action":"list"}), headers)[1]
                self.assertNotIn(b"data-info", metadata)
                self.assertIn("手动记录", metadata.decode())
            finally:
                del self.server.store

    def test_bad_request(self):
        content_type = {"Content-Type": JSON}
        for bad in [b'{"svg":"<svg>"}',b'{"svg":"<!DOCTYPE svg><svg/>"}',b'{}',b"not JSON"]:
            status,raw = self.request("/api/inspect",bad,content_type)
            self.assertEqual(status,400)
            self.assertIn("error",json.loads(raw))
        self.assertEqual(self.request("/api/inspect",sample(OBJECT),{"Content-Type":"text/plain"})[0],415)
        headers = dict(content_type, **{"Content-Length":"100000000"})
        self.assertEqual(self.request("/api/inspect",b"",headers)[0],413)


if __name__ == "__main__":
    unittest.main()
