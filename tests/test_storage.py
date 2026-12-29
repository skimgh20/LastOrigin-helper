"""설정 저장·복구·정규화 테스트."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import storage


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "sub", "settings.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_and_load(self):
        self.assertTrue(storage.save_json(self.path, {"target": "scrcpy", "tab": 2}))
        self.assertEqual(storage.load_json(self.path, {}), {"target": "scrcpy", "tab": 2})
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_backup_created_on_second_save(self):
        storage.save_json(self.path, {"tab": 1})
        storage.save_json(self.path, {"tab": 2})
        self.assertTrue(os.path.exists(self.path + ".bak"))
        with open(self.path + ".bak", encoding="utf-8") as f:
            self.assertIn('"tab": 1', f.read())

    def test_corrupt_main_recovers_from_backup(self):
        storage.save_json(self.path, {"tab": 1})
        storage.save_json(self.path, {"tab": 2})
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        self.assertEqual(storage.load_json(self.path, {}), {"tab": 1})

    def test_missing_returns_default(self):
        self.assertEqual(storage.load_json(self.path, {"a": 1}), {"a": 1})

    def test_corrupt_file_does_not_overwrite_good_backup(self):
        storage.save_json(self.path, {"tab": 1})
        storage.save_json(self.path, {"tab": 2})
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("broken")
        storage.save_json(self.path, {"tab": 3})
        self.assertEqual(storage.load_json(self.path + ".bak", {}), {"tab": 1})

    def test_normalize_settings(self):
        cfg = storage.normalize_settings({"target": "bad", "auto_speed": "x9",
                                          "auto_material": "nope", "tab": 99,
                                          "adb_capture": False})
        self.assertEqual(cfg["target"], "game")
        self.assertEqual(cfg["auto_speed"], "x3")
        self.assertEqual(cfg["auto_material"], "")
        self.assertEqual(cfg["tab"], 0)
        self.assertFalse(cfg["adb_capture"])
        self.assertTrue(cfg["topmost"])
        cfg2 = storage.normalize_settings({"auto_speed": "x5", "auto_material": "red_chip",
                                           "geometry": "700x800+10+10"})
        self.assertEqual(cfg2["auto_speed"], "x5")
        self.assertEqual(cfg2["auto_material"], "red_chip")
        self.assertEqual(cfg2["geometry"], "700x800+10+10")

    def test_geometry_sanitize(self):
        self.assertEqual(storage.sanitize_geometry("500x600"), "500x600")
        self.assertEqual(storage.sanitize_geometry("300x200"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry("junk"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry(None), storage.DEFAULT_GEOMETRY)

    def test_geometry_for_save_mini(self):
        self.assertEqual(storage.geometry_for_save("460x160", mini_mode=True,
                                                   normal_geometry="700x800"),
                         "700x800")
        self.assertEqual(storage.geometry_for_save("700x800", mini_mode=False), "700x800")


if __name__ == "__main__":
    unittest.main()
