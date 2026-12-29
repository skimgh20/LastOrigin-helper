"""화면(tkinter) 안내 테스트. 디스플레이/tkinter가 없으면 건너뛴다."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import tkinter as tk
    from lastorigin_helper import app as app_module
    _UI_IMPORT_ERROR = None
except Exception as _exc:  # ImportError, OSError(libtk 없음) 등
    tk = None
    app_module = None
    _UI_IMPORT_ERROR = _exc

from lastorigin_helper import capture


class AppUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if app_module is None:
            raise unittest.SkipTest(f"tkinter 사용 불가: {_UI_IMPORT_ERROR}")
        cls.tmp = tempfile.TemporaryDirectory()
        cls._orig_settings_path = app_module.settings_path
        cls.settings_file = os.path.join(cls.tmp.name, "settings.json")
        app_module.settings_path = lambda: cls.settings_file
        try:
            cls.app = app_module.LastOriginHelper()
        except tk.TclError:
            app_module.settings_path = cls._orig_settings_path
            raise unittest.SkipTest("디스플레이 없음")
        cls.app.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "app"):
            cls.app.destroy()
        app_module.settings_path = cls._orig_settings_path
        cls.tmp.cleanup()

    def test_four_tabs(self):
        self.assertEqual(self.app.notebook.index("end"), 4)

    def test_capture_guidance_when_no_window(self):
        if capture.is_windows():
            self.skipTest("윈도우에서는 실제 창 상태에 따라 달라짐")
        self.app._capture()
        self.assertIn("윈도우", self.app.capture_status.cget("text"))

    def test_ocr_without_image_shows_guidance(self):
        self.app.capture_image = None
        self.app._run_ocr()
        self.assertIn("먼저 캡처", self.app.capture_status.cget("text"))

    def test_save_without_capture(self):
        self.app.capture_image = None
        self.app._save_capture()
        self.assertIn("저장할 캡처가 없어", self.app.capture_status.cget("text"))

    def test_manual_unit_lookup(self):
        self.app.manual_var.set("콘스탄챠 S2")
        self.app._manual_rank()
        self.assertIn("콘스탄챠 S2", self.app.pick_label.cget("text"))
        text = self.app.capture_result.get("1.0", "end")
        self.assertIn("01:50", text)

    def test_manual_time_lookup(self):
        self.app.manual_var.set("04:30")
        self.app._manual_rank()
        self.assertIn("04:30", self.app.pick_label.cget("text"))
        text = self.app.capture_result.get("1.0", "end")
        self.assertIn("A-6 이오", text)

    def test_mini_mode_updates(self):
        self.app._enter_mini()
        self.app.manual_var.set("출력 강화 회로 RE")
        self.app._manual_rank()
        self.assertIn("출력 강화 회로 RE", self.app.mini_pick.cget("text"))
        self.app._exit_mini()

    def test_search_tab_finds(self):
        self.app.query_var.set("라비아타")
        self.app.run_search()
        self.assertGreater(len(self.app.search_results), 0)
        self.assertIn("결과", self.app.search_count_label.cget("text"))
        detail = self.app.search_detail.get("1.0", "end")
        self.assertIn("라비아타", detail)

    def test_manufacturing_tab_shows_disclaimer(self):
        self.app.show_manufacturing()
        text = self.app.mfg_text.get("1.0", "end")
        self.assertIn("확률", text)
        self.assertIn("범용식", text)

    def test_auto_tab_shows_recommendations(self):
        self.app.auto_speed_var.set("x5")
        self.app.auto_material_var.set("전체")
        self.app.refresh_auto()
        text = self.app.auto_text.get("1.0", "end")
        self.assertIn("932", text)
        self.assertIn("낙원 3-4", text)
        self.assertIn("x5", text)


if __name__ == "__main__":
    unittest.main()
