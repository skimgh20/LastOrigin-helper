"""화면(tkinter) 테스트. 디스플레이/tkinter가 없으면 건너뛴다.

Windows CI(디스플레이 있는 tkinter)에서 실제로 돌고, 디스플레이가 없는
리눅스 환경에서는 건너뛴다. 순수 로직은 tests/test_viewmodel.py 가 따로 검증한다.
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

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

from lastorigin_helper import capture, storage, updater, viewmodel

HTML_URL = "https://github.com/skimgh20/LastOrigin-helper/releases/tag/v9.9.9"
FAKE_RELEASE = updater.ReleaseInfo(
    tag="v9.9.9", version="9.9.9",
    asset_url="https://github.com/skimgh20/LastOrigin-helper/releases/download/"
              "v9.9.9/LastOrigin-Helper.exe",
    asset_size=123, asset_digest="", html_url=HTML_URL)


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
        try:
            cls.app.after_cancel(cls.app._auto_update_after)
        except Exception:
            pass
        cls.app.update_idletasks()
        try:
            cls.app.after_cancel(cls.app._guide_after)
        except Exception:
            pass

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "app"):
            cls.app.destroy()
        app_module.settings_path = cls._orig_settings_path
        cls.tmp.cleanup()

    # ---------- 공통 ----------
    def test_five_tabs(self):
        self.assertEqual(self.app.notebook.index("end"), 5)
        labels = [self.app.notebook.tab(i, "text") for i in range(5)]
        for word in ("인식", "도감", "제조식", "자율전투", "가이드"):
            self.assertTrue(any(word in label for label in labels), word)

    def test_default_target_is_auto_and_phone_link_available(self):
        # 새 설정 파일이므로 기본 캡처 대상은 '자동 탐지'
        self.assertEqual(self.app._current_target(), capture.TARGET_AUTO)
        self.assertTrue(any("휴대폰과 연결" in label
                            for label in app_module.TARGET_LABEL_LIST))
        self.assertTrue(any("자동 탐지" in label
                            for label in app_module.TARGET_LABEL_LIST))

    def test_header_buttons(self):
        self.assertIn("사용법", self.app.usage_button.cget("text"))
        self.assertIn("업데이트", self.app.update_button.cget("text"))

    def test_selected_tab_is_saved(self):
        import json
        try:
            self.app.notebook.select(2)
            self.app.save_settings()
            with open(self.settings_file, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved.get("tab"), 2)
            self.assertEqual(saved.get("settings_version"),
                             app_module.storage.SETTINGS_VERSION)
        finally:
            self.app.notebook.select(0)
            self.app.save_settings()

    # ---------- 인식 탭 ----------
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

    def test_manual_placeholder_does_not_lookup(self):
        self.app.manual_var.set(app_module.MANUAL_PLACEHOLDER)
        self.app._manual_rank()
        self.assertIn("먼저", self.app.capture_status.cget("text"))

    def test_capture_status_is_full_width_and_wraps_wide(self):
        try:
            self.app.capture_status.configure(
                text="휴대폰과 연결 창이 최소화돼 있어. 작업 표시줄에서 창을 복원한 뒤 다시 캡처해줘.")
            self.app.update()
            self.assertEqual(str(self.app.capture_status.pack_info().get("fill")), "x")
            wraplength = int(self.app.capture_status.cget("wraplength"))
            self.assertGreater(wraplength, 300)
        finally:
            self.app.capture_status.configure(text="아직 캡처한 화면이 없어.")
            self.app.update()

    def test_window_picker_lists_windows_and_saves_choice(self):
        import json
        fake_windows = [
            (101, "휴대폰과 연결", "ApplicationFrameWindow", 900, 800, True),
            (102, "휴대폰 화면 - Galaxy S26", "ApplicationFrameWindow", 420, 800, False),
            (103, "메모장", "Notepad", 400, 300, False),
        ]
        try:
            with mock.patch.object(app_module.capture, "list_windows",
                                   return_value=fake_windows):
                self.app.target_var.set(capture.TARGET_LABELS[capture.TARGET_WINDOW])
                self.app._on_target_changed()
                self.assertTrue(self.app.window_pick_row.winfo_manager())
                values = list(self.app.window_pick_box.cget("values"))
                self.assertEqual(len(values), 3)
                self.assertIn("휴대폰 화면", values[0])
                self.app.window_choice_var.set(values[0])
                self.app._on_window_chosen()
            self.assertEqual(self.app._selected_window_hwnd, 102)
            with open(self.settings_file, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["window_hwnd"], 102)
            self.assertEqual(saved["target"], "window")
            with mock.patch.object(app_module.capture, "capture_target",
                                   side_effect=capture.CaptureError("테스트")) as cap_t:
                self.app._capture()
            self.assertEqual(cap_t.call_args.kwargs.get("window_hwnd"), 102)
        finally:
            self.app.target_var.set(app_module.TARGET_LABEL_LIST[0])
            self.app._on_target_changed()
            self.app._selected_window_hwnd = 0
            self.app._selected_window_title = ""

    def test_manual_unit_lookup(self):
        self.app.manual_var.set("콘스탄챠 S2")
        self.app._manual_rank()
        self.assertIn("콘스탄챠 S2", self.app.pick_label.cget("text"))
        self.assertIn("01:50", self.app.result_summary_label.cget("text"))
        text = self.app.capture_result.get("1.0", "end")
        self.assertIn("01:50", text)
        self.assertIn("제조 시간", text)

    def test_manual_time_lookup(self):
        self.app.manual_var.set("04:30")
        self.app._manual_rank()
        self.assertIn("04:30", self.app.pick_label.cget("text"))
        text = self.app.capture_result.get("1.0", "end")
        self.assertIn("A-6 이오", text)

    def test_mini_mode_updates(self):
        self.app._enter_mini()
        try:
            self.app.manual_var.set("출력 강화 회로 RE")
            self.app._manual_rank()
            self.assertIn("출력 강화 회로 RE", self.app.mini_pick.cget("text"))
        finally:
            self.app._exit_mini()
        self.assertFalse(self.app.mini_mode)

    # ---------- 도감 탭 ----------
    def test_search_tab_finds(self):
        self.app.query_var.set("라비아타")
        self.app.run_search()
        self.assertGreater(len(self.app.search_results), 0)
        self.assertIn("결과", self.app.search_count_label.cget("text"))
        children = self.app.search_tree.get_children()
        self.assertEqual(len(children), len(self.app.search_results))
        first_name = self.app.search_tree.set(children[0], "name")
        self.assertIn("라비아타", first_name)
        detail = self.app.search_detail.get("1.0", "end")
        self.assertIn("라비아타", detail)

    def test_search_tree_has_five_columns(self):
        self.assertEqual(tuple(self.app.search_tree.cget("columns")),
                         tuple(viewmodel.SEARCH_COLUMN_KEYS))

    def test_search_kind_chip_filters(self):
        self.app.query_var.set(app_module.SEARCH_PLACEHOLDER)
        self.app._set_kind("전투원")
        try:
            self.assertTrue(self.app.search_results)
            self.assertTrue(all(r["kind"] == "전투원" for r in self.app.search_results))
            self.app._set_kind("장비")
            self.assertTrue(all(r["kind"] == "장비" for r in self.app.search_results))
        finally:
            self.app._set_kind("전체")

    def test_search_is_realtime_bound(self):
        bindings = self.app.search_entry.bind()
        self.assertTrue(any("<KeyRelease>" in b for b in bindings), bindings)

    # ---------- 제조식 탭 ----------
    def test_manufacturing_tab_shows_table(self):
        self.app._set_mfg_section("all")
        banner = self.app.mfg_banner.cget("text")
        self.assertIn("확정 저격식", banner)
        self.assertIn("확률", banner)
        children = self.app.mfg_tree.get_children()
        self.assertGreater(len(children), 10)
        names = [self.app.mfg_tree.set(i, "name") for i in children]
        self.assertTrue(any("범용식" in name for name in names))
        self.assertIn("부품", self.app.mfg_heading_label.cget("text"))
        self.assertEqual(tuple(self.app.mfg_tree.cget("columns")),
                         tuple(viewmodel.MFG_COLUMN_KEYS))

    def test_manufacturing_section_filter(self):
        try:
            self.app._set_mfg_section("equipment")
            children = self.app.mfg_tree.get_children()
            self.assertTrue(children)
            kinds = [self.app.mfg_tree.set(i, "kind") for i in children]
            self.assertTrue(all(k.lstrip("▌").startswith("장비") or k == "출처"
                                for k in kinds), kinds)
            self.app._set_mfg_section("normal")
            kinds = [self.app.mfg_tree.set(i, "kind")
                     for i in self.app.mfg_tree.get_children()]
            self.assertTrue(any(k.lstrip("▌").startswith("일반") for k in kinds))
            self.assertFalse(any(k.lstrip("▌").startswith("특수") for k in kinds))
            self.app._set_mfg_section("special")
            kinds = [self.app.mfg_tree.set(i, "kind")
                     for i in self.app.mfg_tree.get_children()]
            self.assertTrue(any(k.lstrip("▌").startswith("특수") for k in kinds))
        finally:
            self.app._set_mfg_section("all")

    def test_manufacturing_copy_ratio(self):
        self.app._set_mfg_section("all")
        target = None
        for iid in self.app.mfg_tree.get_children():
            if self.app.mfg_tree.set(iid, "name") == "SS 2% 범용식":
                target = iid
                break
        self.assertIsNotNone(target)
        self.app.mfg_tree.selection_set(target)
        self.app._on_mfg_select()
        self.assertEqual(str(self.app.mfg_copy_button.cget("state")), "normal")
        self.assertIn("부품 400 / 영양 300 / 전력 300",
                      self.app.mfg_detail_label.cget("text"))
        self.app._copy_mfg_ratio()
        self.assertIn("복사", self.app.mfg_copy_status.cget("text"))
        self.app._set_mfg_section("all")

    # ---------- 자율전투 탭 ----------
    def test_auto_tab_x3_x5_summary(self):
        try:
            self.app._set_auto_speed("x3")
            self.app._set_auto_material("")
            self.assertEqual(self.app.auto_summary_label.cget("text"),
                             "내 배속 x3 추천: 682 + 낙원 3-4s + 78")
            self.assertIn("18개", self.app.auto_summary_sub.cget("text"))
            children = self.app.auto_tree.get_children()
            self.assertEqual(len(children), 18)
            stages = [self.app.auto_tree.set(i, "stage") for i in children]
            self.assertIn("932", stages)
            self.assertIn("낙원 3-4", stages)
            self.assertEqual(tuple(self.app.auto_tree.cget("columns")),
                             tuple(viewmodel.AUTO_COLUMN_KEYS))
            self.app._set_auto_speed("x5")
            self.assertEqual(self.app.auto_summary_label.cget("text"),
                             "내 배속 x5 추천: 932 + 낙원 3-4s")
        finally:
            self.app._set_auto_speed("x3")
            self.app._set_auto_material("")

    def test_auto_tab_material_sort_top3(self):
        try:
            self.app._set_auto_speed("x5")
            self.app._set_auto_material("red_chip")
            children = self.app.auto_tree.get_children()
            self.assertEqual(self.app.auto_tree.set(children[0], "stage"), "성역 3-1")
            tags = self.app.auto_tree.item(children[0], "tags")
            self.assertTrue(any(t.startswith("top") for t in tags), tags)
            second_tags = self.app.auto_tree.item(children[1], "tags")
            self.assertTrue(any(t.startswith("top") for t in second_tags), second_tags)
            self.assertIn("빨칩", self.app.auto_summary_sub.cget("text"))
            self.assertIn("▼", self.app.auto_tree.heading("red_chip", "text"))
            # 거지런 조합 표도 재료 기준 정렬
            combo_children = self.app.auto_combo_tree.get_children()
            self.assertEqual(len(combo_children), 9)
            self.assertEqual(self.app.auto_combo_tree.set(combo_children[0], "combo"),
                             "932 + 낙원")
            self.app._set_auto_material("jeoljak")
            sub = self.app.auto_sub_notebook
            self.assertEqual(sub.index(sub.select()), 1)
        finally:
            self.app._set_auto_speed("x3")
            self.app._set_auto_material("")

    def test_auto_header_sort_toggles_and_blanks_last(self):
        try:
            self.app._set_auto_material("")
            alloy_idx = list(viewmodel.AUTO_COLUMN_KEYS).index("alloy")
            self.app._sort_auto_by("alloy")
            self.assertIn("▼", self.app.auto_tree.heading("alloy", "text"))
            children = self.app.auto_tree.get_children()
            self.assertEqual(self.app.auto_tree.set(children[0], "stage"), "별밤 3-1")
            last_values = self.app.auto_tree.item(children[-1], "values")
            self.assertEqual(str(last_values[alloy_idx]), "·")
            # 다시 누르면 오름차순
            self.app._sort_auto_by("alloy")
            self.assertIn("▲", self.app.auto_tree.heading("alloy", "text"))
            children = self.app.auto_tree.get_children()
            first_values = self.app.auto_tree.item(children[0], "values")
            self.assertEqual(str(first_values[alloy_idx]), "74")
            last_values = self.app.auto_tree.item(children[-1], "values")
            self.assertEqual(str(last_values[alloy_idx]), "·")
        finally:
            self.app._set_auto_material("")

    def test_auto_row_select_detail(self):
        try:
            self.app._set_auto_speed("x3")
            self.app._set_auto_material("")
            target = None
            for iid in self.app.auto_tree.get_children():
                if self.app.auto_tree.set(iid, "stage") == "682":
                    target = iid
                    break
            self.assertIsNotNone(target)
            self.app.auto_tree.selection_set(target)
            self.app._on_auto_select()
            detail = self.app.auto_detail_label.cget("text")
            self.assertIn("[682]", detail)
            self.assertIn("베이스", detail)
        finally:
            self.app._set_auto_material("")

    def test_auto_sub_tabs(self):
        self.assertEqual(self.app.auto_sub_notebook.index("end"), 3)
        self.assertGreaterEqual(len(self.app.auto_jeoljak_tree.get_children()), 3)
        notes = self.app.auto_notes_text.get("1.0", "end")
        self.assertIn("베로니카", notes)

    # ---------- 사용법 팝업 ----------
    def test_usage_popup(self):
        win = self.app.show_usage()
        try:
            win.update_idletasks()
            self.assertIn("사용법", win.title())
            texts = " ".join(str(label.cget("text")) for label in win._usage_labels)
            for needle in ("30초", "인식하기", "휴대폰과 연결", "USB 디버깅",
                           "제조식", "자율전투", "가이드", "100% 확정 저격식", "매크로"):
                self.assertIn(needle, texts, needle)
        finally:
            win.destroy()
            self.app._usage_win = None

    # ---------- 가이드 탭 ----------
    def test_guide_tab_cards_and_filter_chips(self):
        try:
            self.app._set_guide_section("all")
            self.assertEqual(len(self.app.guide_cards_frame.winfo_children()), 7)
            self.assertEqual(tuple(self.app.guide_chip_buttons.keys()),
                             ("all", "start", "alltime", "catchup", "return", "auto", "faq", "mid"))
            self.assertEqual(self.app.guide_heading_label.cget("text"), "전체 · 섹션 7/7")
            self.app._set_guide_section("faq")
            self.assertEqual(len(self.app.guide_cards_frame.winfo_children()), 1)
            self.assertEqual(self.app.guide_heading_label.cget("text"), "FAQ · 섹션 1/7")
            self.app._set_guide_section("mid")
            self.assertEqual(len(self.app.guide_cards_frame.winfo_children()), 1)
            self.assertEqual(self.app.guide_heading_label.cget("text"),
                             "중반목표 · 섹션 1/7")
            self.app._set_guide_section("alltime")
            cards = self.app.guide_cards_frame.winfo_children()
            self.assertEqual(len(cards), 1)
            self.assertEqual(self.app.guide_heading_label.cget("text"),
                             "올타임 · 섹션 1/7")
            self.assertEqual(self._guide_source_button_count(cards[0]), 6)
        finally:
            self.app._set_guide_section("all")

    def _guide_source_button_count(self, widget):
        count = 0
        for child in widget.winfo_children():
            if isinstance(child, app_module.ttk.Button):
                if str(child.cget("text")).startswith("출처 열기"):
                    count += 1
                    continue
            count += self._guide_source_button_count(child)
        return count

    def test_guide_checklist_toggle_saves_and_clears(self):
        try:
            self.app.clear_guide_checks()
            self.assertEqual(len(self.app.guide_vars), 9)
            self.assertIn("0 / 9", self.app.guide_progress_label.cget("text"))
            self.app.guide_vars["patrol"].set(True)
            self.app._on_guide_check()
            self.assertIn("1 / 9", self.app.guide_progress_label.cget("text"))
            state = storage.load_guide_state(self.app.guide_file, self.app._guide_date,
                                             list(self.app.guide_vars))
            self.assertEqual(state["checked"], ["patrol"])
            self.app.load_guide_state()
            self.assertTrue(self.app.guide_vars["patrol"].get())
            self.app.clear_guide_checks()
            self.assertEqual(len(self.app.guide_checked), 0)
            self.assertIn("0 / 9", self.app.guide_progress_label.cget("text"))
        finally:
            self.app.clear_guide_checks()

    def test_guide_checklist_resets_after_9am_kst(self):
        import datetime
        kst = datetime.timezone(datetime.timedelta(hours=9))
        try:
            self.app.clear_guide_checks()
            self.app.load_guide_state(datetime.datetime(2026, 12, 30, 8, 0, tzinfo=kst))
            self.assertEqual(self.app._guide_date, "2026-12-29")
            self.app.guide_vars["boss"].set(True)
            self.app._on_guide_check()
            self.app.load_guide_state(datetime.datetime(2026, 12, 30, 8, 30, tzinfo=kst))
            self.assertTrue(self.app.guide_vars["boss"].get())
            self.app.load_guide_state(datetime.datetime(2026, 12, 30, 9, 0, tzinfo=kst))
            self.assertEqual(self.app._guide_date, "2026-12-30")
            self.assertFalse(self.app.guide_vars["boss"].get())
            self.assertIn("0 / 9", self.app.guide_progress_label.cget("text"))
            self.assertIn("2026-12-30", self.app.guide_date_label.cget("text"))
        finally:
            self.app.load_guide_state()
            self.app.clear_guide_checks()

    def test_guide_source_link_opens_only_http(self):
        with mock.patch.object(app_module.webbrowser, "open") as opened:
            self.assertTrue(self.app._open_guide_source(
                "https://arca.live/b/lastorigin/120070036"))
            opened.assert_called_once()
            self.assertFalse(self.app._open_guide_source("javascript:alert(1)"))
            self.assertFalse(self.app._open_guide_source("file:///c:/x"))
            self.assertEqual(opened.call_count, 1)

    # ---------- 자동 업데이트 ----------
    def test_update_banner_and_source_run_fallback(self):
        check = updater.UpdateCheck(
            "update", release=FAKE_RELEASE,
            message="새 버전 v9.9.9 가 나왔어. (지금 v0.1.1)")
        try:
            self.app._handle_update_check(check, manual=False)
            self.assertTrue(self.app.update_banner.winfo_manager())
            self.assertIn("v9.9.9", self.app.update_banner_label.cget("text"))
            with mock.patch.object(app_module.updater, "is_frozen", return_value=False), \
                    mock.patch.object(app_module.updater, "open_release_page") as opened, \
                    mock.patch.object(app_module.messagebox, "showinfo") as info:
                self.app._start_update(FAKE_RELEASE)
            opened.assert_called_once_with(HTML_URL)
            info.assert_called_once()
        finally:
            self.app._hide_update_banner()
            self.app._pending_release = None
        self.assertEqual(self.app.update_banner.winfo_manager(), "")

    def test_auto_check_failure_is_silent(self):
        check = updater.UpdateCheck("error", message="업데이트 확인 실패")
        with mock.patch.object(app_module.messagebox, "showinfo") as info, \
                mock.patch.object(app_module.messagebox, "showwarning") as warn:
            self.app._handle_update_check(check, manual=False)
            self.app._handle_update_check(updater.UpdateCheck("latest", message="최신"), manual=False)
        info.assert_not_called()
        warn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
