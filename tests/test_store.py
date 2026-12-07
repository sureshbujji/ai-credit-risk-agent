"""Tests for the atomic JSON store and append-only audit log."""

import json
import tempfile
import unittest
from pathlib import Path

from creditriskagent.store import AuditLog, JsonStore


class TestJsonStore(unittest.TestCase):
    def test_save_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "state.json")
            store.save({"a": [1, 2, 3]})
            self.assertEqual(store.load(), {"a": [1, 2, 3]})

    def test_load_missing_returns_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "missing.json")
            self.assertIsNone(store.load())
            self.assertEqual(store.load(default={}), {})

    def test_load_corrupt_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                JsonStore(path).load()

    def test_save_is_atomic_no_temp_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "state.json")
            store.save({"x": 1})
            store.save({"x": 2})
            leftovers = [p for p in Path(tmp).iterdir()
                         if p.name.startswith(".store-")]
            self.assertEqual(leftovers, [])
            self.assertEqual(store.load(), {"x": 2})

    def test_save_creates_parent_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonStore(Path(tmp) / "a" / "b" / "state.json")
            store.save({"ok": True})
            self.assertTrue(store.path.exists())


class TestAuditLog(unittest.TestCase):
    def test_append_and_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = AuditLog(Path(tmp) / "audit.jsonl")
            rec = log.append({"action": "ingest", "applications": 3})
            self.assertEqual(rec["seq"], 1)
            self.assertIn("at", rec)
            entries = log.read_all()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["action"], "ingest")

    def test_seq_increments(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = AuditLog(Path(tmp) / "audit.jsonl")
            log.append({"action": "a"})
            log.append({"action": "b"})
            self.assertEqual([e["seq"] for e in log.read_all()], [1, 2])

    def test_read_missing_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = AuditLog(Path(tmp) / "audit.jsonl")
            self.assertEqual(log.read_all(), [])
            self.assertEqual(log.count(), 0)

    def test_entries_are_json_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            log = AuditLog(path)
            log.append({"action": "approve", "approver": "Dana"})
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["approver"], "Dana")


if __name__ == "__main__":
    unittest.main()
