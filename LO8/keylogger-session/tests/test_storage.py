import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from keyboard_session.storage import export_json


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "session.json"

    def test_unicode_and_control_characters_round_trip(self):
        data = {"events": [{"key": "é🎹\n\t\""}]}
        export_json(data, self.path)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), data)
        self.assertIn("é", self.path.read_text(encoding="utf-8"))
        self.assertNotIn("\t", self.path.read_text(encoding="utf-8"))

    def test_failed_replace_preserves_existing_export_and_cleans_temp(self):
        self.path.write_text("original", encoding="utf-8")
        with patch("keyboard_session.storage.os.replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                export_json({"events": []}, self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "original")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_failed_sync_preserves_existing_file_and_cleans_temp(self):
        self.path.write_text("original", encoding="utf-8")
        with patch("keyboard_session.storage.os.fsync", side_effect=OSError("mock disk full")):
            with self.assertRaises(OSError):
                export_json({"events": []}, self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "original")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_non_serializable_data_does_not_touch_destination(self):
        self.path.write_text("original", encoding="utf-8")
        with self.assertRaises(TypeError):
            export_json({"events": [object()]}, self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "original")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    @unittest.skipUnless(os.name == "posix", "POSIX mode assertion")
    def test_posix_export_is_owner_only_even_when_replacing_broad_file(self):
        self.path.write_text("old", encoding="utf-8")
        self.path.chmod(0o644)
        export_json({"events": []}, self.path)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_missing_directory_does_not_write_elsewhere(self):
        with self.assertRaises(FileNotFoundError):
            export_json({"events": []}, self.path.parent / "missing" / "session.json")
        self.assertEqual(list(self.path.parent.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
