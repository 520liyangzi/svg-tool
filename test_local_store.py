"""Generated inputs only. Every test runs in a fresh private directory."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from local_store import LocalStore


class LocalStoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "本机数据" / "history.sqlite3"
        self.store = LocalStore(self.path)
        self.record = dict(slot="B", source="拓扑.svg", kind="svg", index=1,
                           body=[{"legend": None, "data": [{"image": "<svg/>"}]},
                                 {"tag": "一", "data": [
                                     {"image": "<svg><text>二</text></svg>", "additionalInfo": None,
                                      "extra": {"flag": True}}]}],
                           names=["拓扑.svg", "拓扑.svg"])

    def call(self, action, **fields):
        return self.store.handle(dict(action=action, **fields))

    def test_restart_retains_template_records_slots_and_mode(self):
        self.assertEqual(self.call("state"), {"total": 0, "template": None,
                                             "slots": {"A": None, "B": None},
                                             "active": "A", "mode": "auto"})
        first = self.call("save", **self.record)
        self.assertEqual(first["count"], 2)
        self.assertEqual(self.call("state")["active"], "A")
        second = self.call("save", **dict(self.record, kind="manual", slot="A", index=0))
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["total"], 2)
        self.call("activate", slot="B")
        self.call("mode", mode="literal")
        template = {"name": "模板.html", "html": "<script>const t=${topoData};</script>"}
        uploaded = self.call("template", **template)
        self.store = LocalStore(self.path)
        state = self.call("state")
        self.assertEqual(state["template"], dict(template, **uploaded))
        self.assertEqual(state["mode"], "literal")
        self.assertEqual(state["active"], "B")
        self.assertEqual(state["slots"], {"A": {"id": second["id"], "index": 0},
                                          "B": {"id": first["id"], "index": 1}})
        for timestamp in (first["createdAt"], second["createdAt"], uploaded["createdAt"]):
            self.assertTrue(timestamp.endswith("Z"))
            datetime.fromisoformat(timestamp[:-1])
        restored = self.call("get", id=first["id"])
        self.assertEqual(restored["body"], self.record["body"])
        self.assertEqual(restored["names"], self.record["names"])
        self.assertEqual(restored["kind"], "svg")
        self.assertEqual(restored["createdAt"], first["createdAt"])

    def test_assign_delete_and_reopen_never_duplicate_data(self):
        saved = self.call("save", **self.record)
        key = saved["id"]
        self.call("assign", slot="B", id=None)
        self.assertEqual(self.call("state")["slots"], {"A": None, "B": None})
        self.call("assign", slot="A", id=key)
        self.call("assign", slot="B", id=key, index=1)
        self.assertEqual(self.call("state")["total"], 1)
        self.assertEqual(self.call("delete", id=key), {"total": 0})
        self.assertEqual(self.call("state")["slots"], {"A": None, "B": None})
        self.assertGreater(self.call("save", **self.record)["id"], key)
        for action in ("get", "delete", "assign"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.call(action, id=key, slot="A")

    def test_literal_search_pagination_and_metadata_only(self):
        names = ["拓扑_a", "X%Y", "拓扑_A", "MÜNCHEN", "X123Y"]
        for name in names:
            self.call("save", **dict(self.record, source=name, kind="json"))
        page = self.call("list", offset=1, limit=2)
        self.assertEqual(page["total"], 5)
        self.assertEqual([r["source"] for r in page["items"]], names[-2:-4:-1])
        self.assertEqual(set(page["items"][0]), {"id", "createdAt", "source", "kind", "count"})
        for query, hits in (("拓扑_a", 2), ("_", 2), ("x%y", 1), ("münchen", 1), ("' OR 1=1", 0)):
            with self.subTest(query=query):
                self.assertEqual(self.call("list", query=query)["total"], hits)

    def test_invalid_updates_leave_state_unchanged(self):
        saved = self.call("save", **self.record)
        self.call("template", html="${topoData}", name="模板")
        old = self.call("state")
        for change in (dict(names=[]), dict(names=["a", ""]), dict(index=True), dict(index=-1),
                       dict(body=[]), dict(body=[{"data": []}], names=[], index=0),
                       dict(slot="C"), dict(body=[{"data": [{"image": " "}]}], names=["a"], index=0),
                       dict(kind="other"), dict(body=[dict(self.record["body"][0], legend={}),
                                                       self.record["body"][1]]),
                       dict(body=[{"data": [{"image": "a", "additionalInfo": 1}]}],
                            names=["a"], index=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.call("save", **dict(self.record, **change))
        for action, fields in (("assign", {"slot": "B"}), ("activate", {"slot": None}),
                               ("assign", {"slot": "A", "id": saved["id"], "index": 2}),
                               ("template", {}), ("template", {"name": "bad", "html": "no token"}),
                               ("mode", {"mode": "other"}), ("delete", {"id": True}),
                               ("list", {"limit": 101}), ("list", {"offset": -2}),
                               ("get", {"id": 2**63}), ("unknown", {})):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.call(action, **fields)
        with patch("local_store.LIMIT", 12), self.assertRaises(ValueError):
            self.call("template", name="x", html="图${topoData}")
        self.assertEqual(self.call("state"), old)
        self.call("template", html=None)
        self.assertIsNone(self.call("state")["template"])
        self.assertEqual(self.call("state")["total"], 1)

    def test_failed_binding_rolls_back_new_record(self):
        self.call("save", **self.record)
        old = self.call("state")
        with patch("local_store._assign", side_effect=sqlite3.OperationalError("test")):
            with self.assertRaises(sqlite3.OperationalError):
                self.call("save", **self.record)
        self.assertEqual(self.call("state"), old)

    def test_concurrent_saves_allocate_distinct_immutable_records(self):
        def save(index):
            return self.call("save", **dict(self.record, source=str(index), kind="edit",
                                            slot="AB"[index % 2]))
        with ThreadPoolExecutor(max_workers=5) as workers:
            rows = list(workers.map(save, range(16)))
        self.assertEqual(len({row["id"] for row in rows}), 16)
        state = self.call("state")
        self.assertEqual(state["total"], 16)
        for i, slot in enumerate("AB"):
            self.assertEqual(state["slots"][slot]["id"], max(r["id"] for r in rows[i::2]))

    @unittest.skipIf(os.name == "nt", "Windows uses inherited ACLs")
    def test_new_files_private(self):
        self.assertEqual(self.path.parent.stat().st_mode & 0o077, 0)
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
