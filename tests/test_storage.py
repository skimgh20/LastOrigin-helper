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
        self.assertEqual(cfg["target"], "auto")
        self.assertEqual(cfg["auto_speed"], "x3")
        self.assertEqual(cfg["auto_material"], "")
        self.assertEqual(cfg["tab"], 0)
        self.assertFalse(cfg["adb_capture"])
        self.assertTrue(cfg["topmost"])
        self.assertEqual(cfg["settings_version"], storage.SETTINGS_VERSION)
        cfg2 = storage.normalize_settings({"auto_speed": "x5", "auto_material": "red_chip",
                                           "geometry": "700x800+10+10"})
        self.assertEqual(cfg2["auto_speed"], "x5")
        self.assertEqual(cfg2["auto_material"], "red_chip")
        self.assertEqual(cfg2["geometry"], "700x800+10+10")

    def test_old_default_game_target_migrates_to_auto(self):
        # v0.1.0 설정(settings_version 없음)의 기본값 'game' → 새 기본 'auto'
        old = storage.normalize_settings({"target": "game"})
        self.assertEqual(old["target"], "auto")
        # v0.1.0 에서 직접 고른 다른 대상은 그대로 둔다
        self.assertEqual(storage.normalize_settings({"target": "scrcpy"})["target"], "scrcpy")
        self.assertEqual(storage.normalize_settings({"target": "full"})["target"], "full")
        # 새 버전에서 저장한 'game' 은 유지
        kept = storage.normalize_settings({"target": "game",
                                           "settings_version": storage.SETTINGS_VERSION})
        self.assertEqual(kept["target"], "game")

    def test_new_targets_accepted(self):
        for target in ("auto", "phone_link", "window", "game", "scrcpy", "full"):
            cfg = storage.normalize_settings({"target": target,
                                              "settings_version": storage.SETTINGS_VERSION})
            self.assertEqual(cfg["target"], target)

    def test_window_selection_settings_roundtrip(self):
        cfg = storage.normalize_settings({"target": "window", "window_hwnd": 123456,
                                          "window_title": "휴대폰 화면 - Galaxy S26"})
        self.assertEqual(cfg["target"], "window")
        self.assertEqual(cfg["window_hwnd"], 123456)
        self.assertEqual(cfg["window_title"], "휴대폰 화면 - Galaxy S26")
        bad = storage.normalize_settings({"window_hwnd": "nope", "window_title": 5})
        self.assertEqual(bad["window_hwnd"], 0)
        self.assertEqual(bad["window_title"], "")
        self.assertEqual(storage.normalize_settings({"window_hwnd": True})["window_hwnd"], 0)
        self.assertEqual(storage.normalize_settings({"window_hwnd": -3})["window_hwnd"], 0)

    def test_geometry_sanitize(self):
        self.assertEqual(storage.sanitize_geometry("600x650"), "600x650")
        self.assertEqual(storage.sanitize_geometry("300x200"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry("500x600"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry("junk"), storage.DEFAULT_GEOMETRY)
        self.assertEqual(storage.sanitize_geometry(None), storage.DEFAULT_GEOMETRY)

    def test_geometry_for_save_mini(self):
        self.assertEqual(storage.geometry_for_save("460x160", mini_mode=True,
                                                   normal_geometry="700x800"),
                         "700x800")
        self.assertEqual(storage.geometry_for_save("700x800", mini_mode=False), "700x800")


if __name__ == "__main__":
    unittest.main()
