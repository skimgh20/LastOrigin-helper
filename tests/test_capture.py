"""캡처: PC 게임 창 선택, scrcpy 미러링 창 선택, ADB 모킹, 읽기 전용."""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import capture, imaging


def png_of(w=4, h=3):
    rgb = bytes((i * 17) % 256 for i in range(w * h * 3))
    return imaging.PixelImage(w, h, rgb).to_png()


def fake_image(w=4, h=3):
    return imaging.PixelImage(w, h, bytes([1, 2, 3] * (w * h)))


class WindowPickTest(unittest.TestCase):
    def test_game_window(self):
        windows = [
            (1, "Last Origin", "UnityWndClass", 1920, 1080, False),
            (2, "scrcpy - 라스트오리진 미러링", "SDL_app", 400, 800, False),
            (3, "Chrome", "Chrome_WidgetWin_1", 1200, 900, False),
        ]
        info = capture.pick_target_window_info(windows, capture.TARGET_GAME)
        self.assertEqual(info["hwnd"], 1)

    def test_scrcpy_window_used_for_phone_target(self):
        windows = [
            (1, "Last Origin", "UnityWndClass", 1920, 1080, False),
            (2, "SM-S942N", "SDL_app", 400, 800, False),
        ]
        info = capture.pick_target_window_info(windows, capture.TARGET_SCRCPY)
        self.assertEqual(info["hwnd"], 2)

    def test_game_title_variants(self):
        for title in ("Last Origin", "LastOrigin", "라스트오리진", "라스트 오리진"):
            self.assertTrue(capture.is_game_title(title), title)
        for title in ("Google Chrome", "메모장", "scrcpy - 라스트오리진 미러링"):
            self.assertFalse(capture.is_game_title(title), title)

    def test_browser_tab_titled_game_is_ignored(self):
        windows = [
            (9, "Last Origin 위키 - Chrome", "Chrome_WidgetWin_1", 1200, 900, False),
        ]
        self.assertIsNone(capture.pick_game_window_info(windows))

    def test_iconic_preferred_last(self):
        windows = [
            (1, "Last Origin", "UnityWndClass", 1920, 1080, True),
            (2, "Last Origin", "UnityWndClass", 800, 450, False),
        ]
        info = capture.pick_game_window_info(windows)
        self.assertEqual(info["hwnd"], 2)
        self.assertFalse(info["iconic"])

    def test_mirror_window_excludes_console(self):
        windows = [(1, "scrcpy", "ConsoleWindowClass", 80, 30, False)]
        self.assertIsNone(capture.pick_mirror_window_info(windows))

    def test_no_window_returns_none(self):
        self.assertIsNone(capture.pick_game_window_info([]))
        self.assertIsNone(capture.pick_mirror_window_info([(1, "메모장", "Notepad", 100, 100, False)]))

    def test_phone_link_title_variants(self):
        for title in ("휴대폰과 연결", "Phone Link", "Link to Windows", "SM-S942N - 휴대폰과 연결"):
            self.assertTrue(capture.is_phone_link_title(title), title)
        for title in ("Last Origin", "메모장", "scrcpy - 라스트오리진 미러링", ""):
            self.assertFalse(capture.is_phone_link_title(title), title)

    def test_phone_link_window_pick(self):
        windows = [
            (1, "Last Origin", "UnityWndClass", 1920, 1080, False),
            (2, "휴대폰과 연결", "ApplicationFrameWindow", 900, 800, False),
            (3, "Chrome", "Chrome_WidgetWin_1", 1200, 900, False),
        ]
        info = capture.pick_target_window_info(windows, capture.TARGET_PHONE_LINK)
        self.assertEqual(info["hwnd"], 2)
        self.assertEqual(capture.pick_game_window_info(windows)["hwnd"], 1)

    def test_phone_link_english_and_browser_excluded(self):
        windows = [
            (1, "Phone Link - Chrome", "Chrome_WidgetWin_1", 1200, 900, False),
            (2, "Phone Link", "WinUIDesktopWin32WindowClass", 800, 700, False),
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertEqual(info["hwnd"], 2)
        self.assertIsNone(capture.pick_phone_link_window_info([
            (1, "Phone Link - Edge", "Chrome_WidgetWin_1", 1200, 900, False),
        ]))
        self.assertIsNone(capture.pick_phone_link_window_info([
            (1, "라스트 오리진 PC 헬퍼 v0.1.1", "TkTopLevel", 1000, 800, False),
            (2, "scrcpy - 라스트오리진 미러링", "SDL_app", 400, 800, False),
        ]))

    def test_phone_link_iconic_prefers_restored(self):
        windows = [
            (1, "휴대폰과 연결", "ApplicationFrameWindow", 900, 800, True),
            (2, "휴대폰과 연결", "ApplicationFrameWindow", 600, 500, False),
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertEqual(info["hwnd"], 2)
        self.assertFalse(info["iconic"])

    def test_phone_link_is_not_game_window(self):
        windows = [(1, "Last Origin - 휴대폰과 연결", "ApplicationFrameWindow", 900, 800, False)]
        self.assertIsNone(capture.pick_game_window_info(windows))

    # ---------- v0.1.2: Phone Link 다중 창 버그 수정 ----------
    def test_phone_link_picks_visible_large_window_over_minimized_stub(self):
        """최소화된 스텁 창과 보이는 실제 창 2개가 함께 있을 때 보이는 큰 창을 고른다."""
        windows = [
            (10, "휴대폰과 연결", "ApplicationFrameWindow", 900, 800, True),     # 최소화된 스텁
            (11, "휴대폰과 연결", "ApplicationFrameWindow", 480, 620, False),    # 보이는 작은 창
            (12, "휴대폰과 연결", "ApplicationFrameWindow", 560, 900, False),    # 보이는 큰 창
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertEqual(info["hwnd"], 12)
        self.assertFalse(info["iconic"])

    def test_phone_link_picks_visible_mirror_window_when_background_is_minimized(self):
        windows = [
            (10, "휴대폰과 연결", "ApplicationFrameWindow", 1200, 900, True),     # 숨은/최소화 백그라운드
            (11, "휴대폰 화면 - Galaxy S26", "ApplicationFrameWindow", 420, 800, False),
            (12, "SM-S931N", "WinUIDesktopWin32WindowClass", 400, 780, False),
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertEqual(info["hwnd"], 11)
        self.assertFalse(info["iconic"])

    def test_phone_link_mirror_title_beats_bigger_generic_window(self):
        windows = [
            (10, "휴대폰과 연결", "ApplicationFrameWindow", 1100, 800, False),  # Phone Link 앱 본창
            (11, "휴대폰 화면", "ApplicationFrameWindow", 420, 800, False),        # 실제 폰 화면
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertEqual(info["hwnd"], 11)

    def test_phone_link_all_iconic_reports_minimized(self):
        windows = [
            (10, "휴대폰과 연결", "ApplicationFrameWindow", 900, 800, True),
            (11, "휴대폰 화면", "ApplicationFrameWindow", 420, 800, True),
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertTrue(info["iconic"])

    def test_phone_link_new_title_hints(self):
        for title in ("휴대폰 화면", "Phone screen", "Galaxy S26", "휴대폰 화면 - Galaxy S26"):
            self.assertTrue(capture.is_phone_link_title(title), title)
        self.assertTrue(capture.is_phone_link_title("휴대폰과 연결 - Galaxy S26"))
        # scrcpy 기본 제목(모델명)은 제목만으로는 Phone Link가 아니다
        self.assertFalse(capture.is_phone_link_title("SM-S942N"))
        self.assertFalse(capture.is_phone_link_title("Last Origin"))

    def test_phone_link_identified_by_process_name(self):
        # 제목에 힌트가 없어도 PhoneExperienceHost/CrossDevice 프로세스면 Phone Link 후보다
        windows = [
            (1, "메모장", "Notepad", 800, 600, False, "notepad.exe"),
            (2, "세로 화면", "ApplicationFrameWindow", 420, 820, False, "PhoneExperienceHost.exe"),
        ]
        info = capture.pick_phone_link_window_info(windows)
        self.assertEqual(info["hwnd"], 2)
        self.assertEqual(info["proc"], "PhoneExperienceHost.exe")
        cross = [(3, "연결됨", "CrossDeviceResumeWindow", 600, 800, False, "CrossDevice.exe")]
        self.assertEqual(capture.pick_phone_link_window_info(cross)["hwnd"], 3)

    def test_phone_link_model_title_not_sdl_scrcpy(self):
        # SDL_app(scrcpy 미러링)은 제목이 모델명이어도 Phone Link로 잡지 않는다.
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, False, "scrcpy.exe")]
        self.assertIsNone(capture.pick_phone_link_window_info(windows))

    def test_window_picker_entries_order_and_label(self):
        windows = [
            (1, "메모장", "Notepad", 400, 300, False),
            (2, "휴대폰 화면", "ApplicationFrameWindow", 420, 800, False),
            (3, "휴대폰과 연결", "ApplicationFrameWindow", 900, 700, True),
            (4, "   ", "Empty", 100, 100, False),
        ]
        entries = capture.window_picker_entries(windows)
        self.assertEqual([e["hwnd"] for e in entries], [2, 1, 3])
        self.assertIn("휴대폰 화면", entries[0]["label"])
        self.assertIn("420×800", entries[0]["label"])
        self.assertIn("최소화", entries[2]["label"])
        self.assertEqual(capture.pick_window_by_hwnd(windows, 3)["title"], "휴대폰과 연결")
        self.assertIsNone(capture.pick_window_by_hwnd(windows, 99))
        self.assertIsNone(capture.pick_window_by_hwnd(windows, 0))
        self.assertIsNone(capture.pick_window_by_hwnd(windows, "junk"))

    def test_window_picker_entries_empty(self):
        self.assertEqual(capture.window_picker_entries([]), [])
        self.assertEqual(capture.window_picker_entries(None), [])


class CaptureTargetTest(unittest.TestCase):
    def test_full_target(self):
        img = fake_image()
        out, label = capture.capture_target(capture.TARGET_FULL, full_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "전체 화면")

    def test_game_target_uses_game_capture(self):
        img = fake_image()
        out, label = capture.capture_target(capture.TARGET_GAME, game_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "PC 게임 창")

    def test_game_target_propagates_error(self):
        def boom():
            raise capture.CaptureError("PC 게임 창을 못 찾았어.")
        with self.assertRaises(capture.CaptureError):
            capture.capture_target(capture.TARGET_GAME, game_capture=boom)

    def test_scrcpy_target_uses_mirror_smart(self):
        img = fake_image()
        out, label = capture.capture_target(
            capture.TARGET_SCRCPY,
            windows=[(1, "scrcpy - 라스트오리진 미러링", "SDL_app", 400, 800, False)],
            mirror_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "미러링 창")

    def test_legacy_target_steam_alias(self):
        self.assertEqual(capture.TARGET_STEAM, capture.TARGET_GAME)

    def test_phone_link_target(self):
        img = fake_image()
        out, label = capture.capture_target(capture.TARGET_PHONE_LINK,
                                            phone_link_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "휴대폰과 연결 창")
        self.assertIn("휴대폰과 연결", capture.TARGET_LABELS[capture.TARGET_PHONE_LINK])
        self.assertIn("Phone Link", capture.TARGET_LABELS[capture.TARGET_PHONE_LINK])

    def test_phone_link_target_propagates_error(self):
        def boom():
            raise capture.CaptureError("휴대폰과 연결 창을 못 찾았어.")
        with self.assertRaises(capture.CaptureError):
            capture.capture_target(capture.TARGET_PHONE_LINK, phone_link_capture=boom)

    def test_auto_target_prefers_game_then_phone_link(self):
        img = fake_image()
        out, label = capture.capture_target(
            capture.TARGET_AUTO, game_capture=lambda: img,
            phone_link_capture=lambda: (_ for _ in ()).throw(AssertionError("should not")))
        self.assertIs(out, img)
        self.assertEqual(label, "PC 게임 창")
        out2, label2 = capture.capture_target(
            capture.TARGET_AUTO,
            game_capture=lambda: (_ for _ in ()).throw(capture.CaptureError("no game")),
            phone_link_capture=lambda: img)
        self.assertIs(out2, img)
        self.assertEqual(label2, "휴대폰과 연결 창")

    def test_auto_target_falls_through_to_full_screen(self):
        img = fake_image()
        out, label = capture.capture_target(
            capture.TARGET_AUTO,
            game_capture=lambda: (_ for _ in ()).throw(capture.CaptureError("no game")),
            phone_link_capture=lambda: (_ for _ in ()).throw(capture.CaptureError("no link")),
            windows=[], mirror_capture=lambda: (_ for _ in ()).throw(capture.CaptureError("no mirror")),
            adb_capture=lambda p: (_ for _ in ()).throw(capture.CaptureError("no adb")),
            find_adb=lambda p: "", full_capture=lambda: img)
        self.assertIs(out, img)
        self.assertEqual(label, "전체 화면")

    def test_auto_target_all_fail_gives_guidance(self):
        def fail(msg):
            def inner(*_a, **_k):
                raise capture.CaptureError(msg)
            return inner
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_target(
                capture.TARGET_AUTO, game_capture=fail("게임 없음"),
                phone_link_capture=fail("연결 없음"), windows=[],
                mirror_capture=fail("미러링 없음"), adb_capture=fail("adb 없음"),
                find_adb=lambda p: "", full_capture=fail("전체 실패"))
        message = str(ctx.exception)
        self.assertIn("캡처할 창을 못 찾았어", message)
        self.assertIn("휴대폰과 연결", message)
        self.assertIn("전체 실패", message)

    def test_target_labels_include_new_targets(self):
        self.assertIn("자동 탐지", capture.TARGET_LABELS[capture.TARGET_AUTO])
        self.assertEqual(capture.TARGET_AUTO, "auto")
        self.assertEqual(capture.TARGET_PHONE_LINK, "phone_link")
        self.assertIn("창", capture.TARGET_LABELS[capture.TARGET_WINDOW])
        self.assertIn("직접 고르기", capture.TARGET_LABELS[capture.TARGET_WINDOW])

    def test_window_target_requires_selection(self):
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_target(capture.TARGET_WINDOW)
        self.assertIn("골라", str(ctx.exception))
        with self.assertRaises(capture.CaptureError) as ctx2:
            capture.capture_target(capture.TARGET_WINDOW, window_hwnd=7,
                                   windows=[(1, "메모장", "Notepad", 400, 300, False)])
        self.assertIn("못 찾았어", str(ctx2.exception))


class AdbTest(unittest.TestCase):
    def setUp(self):
        fd, self.adb = tempfile.mkstemp(suffix="adb")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.adb)

    def test_validate_adb_args_only_allows_screencap(self):
        self.assertEqual(capture.validate_adb_args(("exec-out", "screencap", "-p")),
                         ("exec-out", "screencap", "-p"))
        for bad in (("shell", "input", "tap", "1", "2"),
                    ("shell", "input", "keyevent", "3"),
                    ("shell", "input", "text", "hello"),
                    ("shell", "screencap", "-p"),
                    ("exec-out", "screencap"),
                    ("devices",)):
            with self.assertRaises(ValueError, msg=str(bad)):
                capture.validate_adb_args(bad)

    def test_build_adb_command(self):
        cmd = capture.build_adb_command(self.adb)
        self.assertEqual(cmd, [self.adb, "exec-out", "screencap", "-p"])

    def test_capture_via_adb_success(self):
        fake = mock.Mock(returncode=0, stdout=png_of(5, 4), stderr=b"")
        with mock.patch.object(subprocess, "run", return_value=fake) as run:
            img = capture.capture_via_adb(self.adb)
        self.assertEqual((img.width, img.height), (5, 4))
        called = run.call_args[0][0]
        self.assertEqual(called[1:], ["exec-out", "screencap", "-p"])

    def test_capture_via_adb_rejects_control_args_before_running(self):
        with mock.patch.object(subprocess, "run") as run:
            with self.assertRaises(capture.CaptureError):
                capture.capture_via_adb(self.adb, args=("shell", "input", "tap", "1", "1"))
        run.assert_not_called()

    def test_capture_via_adb_missing_file(self):
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_via_adb("/no/such/adb")
        self.assertIn("ADB를 못 찾았어", str(ctx.exception))

    def test_capture_via_adb_not_png(self):
        fake = mock.Mock(returncode=0, stdout=b"garbage", stderr=b"")
        with mock.patch.object(subprocess, "run", return_value=fake):
            with self.assertRaises(capture.CaptureError):
                capture.capture_via_adb(self.adb)

    def test_capture_via_adb_error_messages(self):
        cases = {
            b"error: no devices/emulators found": "기기가 없어",
            b"error: device unauthorized": "USB 디버깅 허용",
            b"error: device offline": "offline",
            b"error: more than one device/emulator": "여러 대",
        }
        for stderr, expect in cases.items():
            fake = mock.Mock(returncode=1, stdout=b"", stderr=stderr)
            with mock.patch.object(subprocess, "run", return_value=fake):
                with self.assertRaises(capture.CaptureError) as ctx:
                    capture.capture_via_adb(self.adb)
            self.assertIn(expect, str(ctx.exception))

    def test_capture_via_adb_timeout(self):
        with mock.patch.object(subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("adb", 6)):
            with self.assertRaises(capture.CaptureError) as ctx:
                capture.capture_via_adb(self.adb)
        self.assertIn("초 안에 끝나지 않았어", str(ctx.exception))


class MirrorSmartTest(unittest.TestCase):
    def test_iconic_uses_adb_first(self):
        img = fake_image(2, 2)
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, True)]
        out, label = capture.capture_mirror_smart(
            windows=windows, allow_adb=True,
            window_capture=lambda: (_ for _ in ()).throw(AssertionError("창 캡처하면 안 됨")),
            adb_capture=lambda path: img,
            find_adb=lambda path: "/adb")
        self.assertIs(out, img)
        self.assertIn("ADB", label)

    def test_iconic_without_adb_gives_guidance(self):
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, True)]
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_mirror_smart(windows=windows, allow_adb=True,
                                         adb_capture=lambda p: fake_image(),
                                         find_adb=lambda p: "")
        self.assertIn("최소화", str(ctx.exception))

    def test_window_capture_failure_falls_back_to_adb(self):
        img = fake_image(2, 2)
        windows = [(1, "scrcpy - 라스트오리진 미러링", "SDL_app", 400, 800, False)]

        def fail():
            raise capture.CaptureError("창 캡처 실패")

        out, label = capture.capture_mirror_smart(
            windows=windows, allow_adb=True, window_capture=fail,
            adb_capture=lambda p: img, find_adb=lambda p: "/adb")
        self.assertIs(out, img)
        self.assertIn("ADB", label)

    def test_adb_disabled_keeps_window_only(self):
        img = fake_image(2, 2)
        windows = [(1, "SM-S942N", "SDL_app", 400, 800, True)]
        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_mirror_smart(
                windows=windows, allow_adb=False,
                window_capture=lambda: (_ for _ in ()).throw(
                    capture.CaptureError("창이 최소화돼 있어.")),
                adb_capture=lambda p: img, find_adb=lambda p: "/adb")
        self.assertIn("최소화", str(ctx.exception))

    def test_no_fallback_when_both_fail(self):
        windows = [(1, "scrcpy - 라스트오리진 미러링", "SDL_app", 400, 800, False)]

        def fail():
            raise capture.CaptureError("창 캡처 실패")

        def adb_fail(path):
            raise capture.CaptureError("ADB 실패")

        with self.assertRaises(capture.CaptureError) as ctx:
            capture.capture_mirror_smart(windows=windows, allow_adb=True,
                                         window_capture=fail, adb_capture=adb_fail,
                                         find_adb=lambda p: "/adb")
        self.assertIn("ADB", str(ctx.exception))


class ScrcpyPathTest(unittest.TestCase):
    def test_only_scrcpy_exe_allowed(self):
        tmp = tempfile.TemporaryDirectory()
        safe = os.path.join(tmp.name, "scrcpy.exe")
        other = os.path.join(tmp.name, "notepad.exe")
        for p in (safe, other):
            with open(p, "wb") as f:
                f.write(b"x")
        try:
            self.assertTrue(capture.is_scrcpy_path(safe))
            self.assertFalse(capture.is_scrcpy_path(other))
            self.assertFalse(capture.is_scrcpy_path(""))
        finally:
            tmp.cleanup()

    def test_scrcpy_args_readonly(self):
        args = capture.scrcpy_args()
        self.assertIn("--no-control", args)
        self.assertEqual(args[args.index("--window-title") + 1],
                         capture.MIRROR_WINDOW_TITLE)
        self.assertIn("라스트오리진", capture.MIRROR_WINDOW_TITLE)


if __name__ == "__main__":
    unittest.main()
