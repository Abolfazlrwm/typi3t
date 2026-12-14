import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client import history  # noqa: E402


class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "history.json"

    def test_newest_entry_comes_first(self):
        history.append_entry("اول", path=self.path)
        second = history.append_entry("دوم", path=self.path)

        entries = history.load_entries(path=self.path)
        self.assertEqual([entry["text"] for entry in entries], ["دوم", "اول"])
        self.assertEqual(entries[0]["id"], second["id"])
        self.assertEqual(entries[0]["status"], "done")
        self.assertGreater(entries[0]["ts"], 0)

    def test_empty_text_is_ignored(self):
        self.assertIsNone(history.append_entry("   ", path=self.path))
        self.assertEqual(history.load_entries(path=self.path), [])

    def test_old_entries_are_dropped(self):
        for index in range(5):
            history.append_entry("متن %d" % index, path=self.path)
        entries = history.load_entries(path=self.path)
        self.assertEqual(len(entries), 5)

        for index in range(10):
            history.append_entry(
                "اضافه %d" % index, path=self.path, max_entries=3
            )
        entries = history.load_entries(path=self.path)
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["text"], "اضافه 9")

    def test_delete_and_clear(self):
        first = history.append_entry("یک", path=self.path)
        second = history.append_entry("دو", path=self.path)

        self.assertTrue(history.delete_entry(first["id"], path=self.path))
        entries = history.load_entries(path=self.path)
        self.assertEqual([entry["id"] for entry in entries], [second["id"]])
        self.assertFalse(history.delete_entry("missing", path=self.path))

        self.assertEqual(history.clear_entries(path=self.path), 1)
        self.assertEqual(history.load_entries(path=self.path), [])

    def test_long_text_is_truncated(self):
        entry = history.append_entry(
            "ب" * (history.MAX_TEXT_CHARS + 50), path=self.path
        )
        self.assertEqual(len(entry["text"]), history.MAX_TEXT_CHARS)

    def test_corrupt_file_is_treated_as_empty(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(history.load_entries(path=self.path), [])
        history.append_entry("تازه", path=self.path)
        self.assertEqual(
            [entry["text"] for entry in history.load_entries(path=self.path)],
            ["تازه"],
        )

    def test_environment_override_selects_the_file(self):
        custom = Path(self.tmp.name) / "custom.json"
        with mock.patch.dict(os.environ, {"TYPI3T_HISTORY": str(custom)}):
            history.append_entry("از env")
            self.assertTrue(custom.is_file())
            self.assertEqual(history.load_entries()[0]["text"], "از env")

    def test_broken_entries_are_skipped(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "entries": [
                        {"text": "خوب", "ts": 1},
                        {"text": "", "ts": 2},
                        {"nope": True},
                        "bad",
                    ],
                }
            ),
            encoding="utf-8",
        )
        entries = history.load_entries(path=self.path)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["text"], "خوب")
        self.assertTrue(entries[0]["id"])


if __name__ == "__main__":
    unittest.main()
