"""자동 업데이트 테스트: 버전 비교, API 파싱(모킹), 네트워크 오류, SHA-256 검증, 자산 누락."""

import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import updater

GOOD_URL = ("https://github.com/skimgh20/LastOrigin-helper/releases/download/"
            "v0.1.2/LastOrigin-Helper.exe")
HTML_URL = "https://github.com/skimgh20/LastOrigin-helper/releases/tag/v0.1.2"
EXE_BYTES = b"MZ" + bytes(range(64))


class FakeResponse:
    """urlopen 응답 대역. read(n) / geturl() / close() / with 문 지원."""

    def __init__(self, data=b"", url="", fail_after=None):
        self._data = data
        self._url = url
        self._pos = 0
        self._fail_after = fail_after

    def read(self, n=-1):
        if self._fail_after is not None and self._pos >= self._fail_after:
            raise OSError("connection reset")
        if n is None or n < 0:
            chunk = self._data[self._pos:]
        else:
            chunk = self._data[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk

    def geturl(self):
        return self._url

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def make_payload(tag="v0.1.2", asset_name="LastOrigin-Helper.exe", data=EXE_BYTES,
                 digest=None, url=GOOD_URL, size=None, html_url=HTML_URL):
    assets = []
    if asset_name is not None:
        asset = {"name": asset_name, "browser_download_url": url,
                 "size": len(data) if size is None else size}
        if digest is not None:
            asset["digest"] = digest
        assets.append(asset)
    return {"tag_name": tag, "html_url": html_url, "assets": assets}


def make_release(data=EXE_BYTES, digest=None, size=None, url=GOOD_URL):
    if digest is None:
        digest = "sha256:" + hashlib.sha256(data).hexdigest()
    return updater.ReleaseInfo(
        tag="v0.1.2", version="0.1.2", asset_url=url,
        asset_size=len(data) if size is None else size,
        asset_digest=digest, html_url=HTML_URL)


class VersionTest(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(updater.parse_version("v0.1.1"), (0, 1, 1))
        self.assertEqual(updater.parse_version("0.1.2"), (0, 1, 2))
        self.assertEqual(updater.parse_version(" v1.2.3-beta "), (1, 2, 3))
        self.assertIsNone(updater.parse_version(""))
        self.assertIsNone(updater.parse_version("nightly"))
        self.assertIsNone(updater.parse_version("1.x.0"))

    def test_is_newer(self):
        self.assertTrue(updater.is_newer("0.1.1", "0.1.0"))
        self.assertTrue(updater.is_newer("v0.2.0", "0.1.9"))
        self.assertTrue(updater.is_newer("1.0", "0.9.9"))
        self.assertFalse(updater.is_newer("0.1.1", "0.1.1"))
        self.assertFalse(updater.is_newer("0.1.1", "0.1.1.0"))
        self.assertFalse(updater.is_newer("0.1.0", "0.1.1"))
        self.assertFalse(updater.is_newer("bad", "0.1.0"))
        self.assertFalse(updater.is_newer("0.1.2", None))


class PayloadTest(unittest.TestCase):
    def test_release_from_payload(self):
        digest = "sha256:" + "a" * 64
        rel = updater._release_from_payload(make_payload(digest=digest))
        self.assertIsNotNone(rel)
        self.assertEqual(rel.tag, "v0.1.2")
        self.assertEqual(rel.version, "0.1.2")
        self.assertEqual(rel.asset_url, GOOD_URL)
        self.assertEqual(rel.asset_size, len(EXE_BYTES))
        self.assertEqual(rel.asset_digest, digest)
        self.assertEqual(rel.html_url, HTML_URL)

    def test_digest_uppercase_normalized_and_invalid_ignored(self):
        rel = updater._release_from_payload(make_payload(digest="SHA256:" + "B" * 64))
        self.assertEqual(rel.asset_digest, "sha256:" + "b" * 64)
        rel2 = updater._release_from_payload(make_payload(digest="md5:1234"))
        self.assertEqual(rel2.asset_digest, "")
        rel3 = updater._release_from_payload(make_payload(digest=None))
        self.assertEqual(rel3.asset_digest, "")

    def test_missing_asset_returns_none(self):
        self.assertIsNone(updater._release_from_payload(make_payload(asset_name=None)))
        self.assertIsNone(updater._release_from_payload(
            make_payload(asset_name="other.exe")))
        self.assertIsNone(updater._release_from_payload({}))
        self.assertIsNone(updater._release_from_payload(None))
        self.assertIsNone(updater._release_from_payload(make_payload(tag="nightly")))

    def test_untrusted_asset_url_rejected(self):
        self.assertIsNone(updater._release_from_payload(
            make_payload(url="http://github.com/skimgh20/LastOrigin-helper/releases/"
                             "download/v0.1.2/LastOrigin-Helper.exe")))
        self.assertIsNone(updater._release_from_payload(
            make_payload(url="https://evil.example.com/LastOrigin-Helper.exe")))
        self.assertIsNone(updater._release_from_payload(
            make_payload(url="https://github.com/other/repo/releases/download/"
                             "v0.1.2/LastOrigin-Helper.exe")))
        self.assertIsNone(updater._release_from_payload(
            make_payload(url="https://github.com/skimgh20/LastOrigin-helper/releases/"
                             "download/v0.1.2/other.exe")))

    def test_allowed_hosts(self):
        self.assertTrue(updater._is_allowed_url(GOOD_URL))
        self.assertTrue(updater._is_allowed_url(
            "https://objects.githubusercontent.com/abc/file"))
        self.assertTrue(updater._is_allowed_url(
            "https://release-assets.githubusercontent.com/abc/file"))
        self.assertFalse(updater._is_allowed_url("https://githubusercontent.com/x"))
        self.assertFalse(updater._is_allowed_url(""))
        self.assertFalse(updater._is_allowed_url("not a url"))

    def test_non_github_html_url_falls_back(self):
        rel = updater._release_from_payload(make_payload(html_url="javascript:alert(1)"))
        self.assertEqual(rel.html_url, updater.RELEASES_URL)


class CheckForUpdateTest(unittest.TestCase):
    def opener_for(self, payload=None, raw=None, error=None):
        def opener(request, timeout=None):
            self.assertIn("api.github.com", request.full_url)
            if error is not None:
                raise error
            body = raw if raw is not None else json.dumps(payload).encode("utf-8")
            return FakeResponse(body, url=request.full_url)
        return opener

    def test_update_available(self):
        digest = "sha256:" + "c" * 64
        check = updater.check_for_update(
            "0.1.1", opener=self.opener_for(make_payload(tag="v0.1.2", digest=digest)))
        self.assertEqual(check.status, "update")
        self.assertEqual(check.release.tag, "v0.1.2")
        self.assertEqual(check.release.asset_digest, digest)
        self.assertIn("v0.1.2", check.message)
        self.assertIn("0.1.1", check.message)

    def test_update_available_without_digest(self):
        check = updater.check_for_update(
            "0.1.1", opener=self.opener_for(make_payload(tag="v0.1.2", digest=None)))
        self.assertEqual(check.status, "update")
        self.assertEqual(check.release.asset_digest, "")

    def test_latest(self):
        check = updater.check_for_update(
            "0.1.1", opener=self.opener_for(make_payload(tag="v0.1.1")))
        self.assertEqual(check.status, "latest")
        self.assertIn("최신", check.message)

    def test_newer_current_than_release_is_latest(self):
        check = updater.check_for_update(
            "0.2.0", opener=self.opener_for(make_payload(tag="v0.1.2")))
        self.assertEqual(check.status, "latest")

    def test_404_no_release(self):
        err = urllib.error.HTTPError(updater.API_URL, 404, "Not Found", {}, io.BytesIO(b""))
        check = updater.check_for_update("0.1.1", opener=self.opener_for(error=err))
        self.assertEqual(check.status, "no_release")
        self.assertIn("릴리스", check.message)

    def test_http_error_is_safe(self):
        err = urllib.error.HTTPError(updater.API_URL, 500, "Server Error", {}, io.BytesIO(b""))
        check = updater.check_for_update("0.1.1", opener=self.opener_for(error=err))
        self.assertEqual(check.status, "error")
        self.assertIn("500", check.message)

    def test_network_error_is_safe(self):
        err = urllib.error.URLError("offline")
        check = updater.check_for_update("0.1.1", opener=self.opener_for(error=err))
        self.assertEqual(check.status, "error")
        self.assertIn("인터넷", check.message)

    def test_unexpected_error_is_safe(self):
        check = updater.check_for_update(
            "0.1.1", opener=self.opener_for(error=ValueError("boom")))
        self.assertEqual(check.status, "error")

    def test_bad_json_is_safe(self):
        check = updater.check_for_update("0.1.1", opener=self.opener_for(raw=b"{broken"))
        self.assertEqual(check.status, "error")

    def test_missing_asset_is_no_release(self):
        check = updater.check_for_update(
            "0.1.0", opener=self.opener_for(make_payload(tag="v0.1.2", asset_name=None)))
        self.assertEqual(check.status, "no_release")
        self.assertIn("LastOrigin-Helper.exe", check.message)

    def test_huge_response_is_safe(self):
        raw = b"x" * (updater.MAX_API_BYTES + 10)
        check = updater.check_for_update("0.1.1", opener=self.opener_for(raw=raw))
        self.assertEqual(check.status, "error")


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def opener_for(self, data=EXE_BYTES, final_url=GOOD_URL, error=None, fail_after=None):
        def opener(request, timeout=None):
            if error is not None:
                raise error
            return FakeResponse(data, url=final_url, fail_after=fail_after)
        return opener

    def test_download_success_with_digest(self):
        seen = []
        path = updater.download_update(
            make_release(), self.dir, opener=self.opener_for(),
            progress=lambda got, total: seen.append((got, total)))
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(os.path.dirname(path), self.dir)
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), EXE_BYTES)
        self.assertEqual(seen[-1], (len(EXE_BYTES), len(EXE_BYTES)))

    def test_sha256_mismatch_rejected_and_cleaned(self):
        release = make_release(digest="sha256:" + "0" * 64)
        with self.assertRaises(updater.UpdateError) as ctx:
            updater.download_update(release, self.dir, opener=self.opener_for())
        self.assertIn("SHA-256", str(ctx.exception))
        self.assertEqual(os.listdir(self.dir), [])

    def test_digest_absent_skips_hash_check(self):
        release = make_release(digest="")
        path = updater.download_update(release, self.dir, opener=self.opener_for())
        self.assertTrue(os.path.isfile(path))

    def test_valid_digest_with_uppercase_hex(self):
        digest = "sha256:" + hashlib.sha256(EXE_BYTES).hexdigest().upper()
        release = make_release(digest=digest)
        path = updater.download_update(release, self.dir, opener=self.opener_for())
        self.assertTrue(os.path.isfile(path))

    def test_size_mismatch_rejected(self):
        release = make_release(size=len(EXE_BYTES) + 100)
        with self.assertRaises(updater.UpdateError) as ctx:
            updater.download_update(release, self.dir, opener=self.opener_for())
        self.assertIn("끊겼", str(ctx.exception))
        self.assertEqual(os.listdir(self.dir), [])

    def test_oversized_release_rejected_before_download(self):
        release = make_release(size=updater.MAX_DOWNLOAD_BYTES + 1)
        called = []
        with self.assertRaises(updater.UpdateError):
            updater.download_update(release, self.dir,
                                    opener=lambda *a, **k: called.append(1))
        self.assertEqual(called, [])

    def test_stream_limit_enforced(self):
        release = make_release(size=4)
        with self.assertRaises(updater.UpdateError):
            updater.download_update(release, self.dir, opener=self.opener_for())
        self.assertEqual(os.listdir(self.dir), [])

    def test_not_exe_magic_rejected(self):
        data = b"PK" + b"0" * 20
        release = make_release(data=data)
        with self.assertRaises(updater.UpdateError) as ctx:
            updater.download_update(release, self.dir, opener=self.opener_for(data=data))
        self.assertIn("EXE", str(ctx.exception))
        self.assertEqual(os.listdir(self.dir), [])

    def test_bad_url_rejected(self):
        release = make_release(url="https://evil.example.com/LastOrigin-Helper.exe")
        with self.assertRaises(updater.UpdateError):
            updater.download_update(release, self.dir, opener=self.opener_for())

    def test_redirect_to_other_host_rejected(self):
        with self.assertRaises(updater.UpdateError):
            updater.download_update(make_release(), self.dir,
                                    opener=self.opener_for(final_url="https://evil.example.com/x"))
        self.assertEqual(os.listdir(self.dir), [])

    def test_connection_error_wrapped(self):
        with self.assertRaises(updater.UpdateError) as ctx:
            updater.download_update(
                make_release(), self.dir,
                opener=self.opener_for(error=urllib.error.URLError("offline")))
        self.assertIn("다운로드", str(ctx.exception))

    def test_read_error_cleans_partial_file(self):
        with self.assertRaises(updater.UpdateError):
            updater.download_update(
                make_release(), self.dir,
                opener=self.opener_for(fail_after=2))
        self.assertEqual(os.listdir(self.dir), [])


class ScriptTest(unittest.TestCase):
    def test_build_update_script_contents(self):
        bat = updater.build_update_script(
            r"C:\Users\me\AppData\Local\Temp\lastorigin-update-1\LastOrigin-Helper.exe.part.tmp",
            r"C:\Tools\Last Origin\LastOrigin-Helper.exe")
        self.assertIn('set "TARGET=C:\\Tools\\Last Origin\\LastOrigin-Helper.exe"', bat)
        self.assertIn('set "NEW=C:\\Users\\me\\AppData\\Local\\Temp\\lastorigin-update-1\\'
                      'LastOrigin-Helper.exe.part.tmp"', bat)
        self.assertIn('move /y "%NEW%" "%TARGET%"', bat)
        self.assertIn('start "" "%TARGET%"', bat)
        self.assertIn('del "%~f0"', bat)
        self.assertIn(":wait", bat)
        self.assertIn(":launch", bat)
        self.assertIn("\r\n", bat)
        bat.encode("ascii")  # cmd 기본 코드페이지에서 깨지지 않아야 한다

    def test_build_update_script_clears_inherited_env_before_start(self):
        bat = updater.build_update_script(
            r"C:\Temp\lastorigin-update-1\LastOrigin-Helper.exe.part.tmp",
            r"C:\Tools\Last Origin\LastOrigin-Helper.exe")
        start_idx = bat.index('start "" "%TARGET%"')
        launch_idx = bat.index(":launch")
        expected = {
            "_MEIPASS2", "_PYI_APPLICATION_HOME_DIR", "_PYI_ARCHIVE_FILE",
            "_PYI_PARENT_PROCESS_LEVEL", "_PYI_SPLASH_IPC", "PYTHONHOME", "PYTHONPATH",
        }
        self.assertEqual(set(updater.UPDATE_ENV_CLEAR_VARS), expected)
        for name in expected:
            line = f'set "{name}="'
            self.assertIn(line, bat)
            idx = bat.index(line)
            self.assertGreater(idx, launch_idx, line)
            self.assertLess(idx, start_idx, line)
        # 종료 대기·재시도 흐름은 그대로 유지된다
        self.assertIn('move /y "%NEW%" "%TARGET%" >nul 2>&1', bat)
        self.assertIn("if not errorlevel 1 goto launch", bat)
        self.assertIn("if %TRIES% GEQ 60 goto failed", bat)

    def test_write_update_script(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            script = updater.write_update_script(
                os.path.join(tmp.name, "new.exe"), r"C:\x\LastOrigin-Helper.exe",
                script_dir=tmp.name)
            self.assertTrue(script.endswith(".bat"))
            self.assertTrue(os.path.isfile(script))
            with open(script, "r", encoding="ascii") as fh:
                text = fh.read()
            self.assertIn("LastOrigin-Helper.exe", text)
        finally:
            tmp.cleanup()

    def test_target_exe_path_canonical_for_copy(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            canonical = os.path.join(tmp.name, "LastOrigin-Helper.exe")
            copy_name = os.path.join(tmp.name, "LastOrigin-Helper (2).exe")
            custom = os.path.join(tmp.name, "custom.exe")
            self.assertEqual(updater.target_exe_path(copy_name),
                             os.path.abspath(canonical))
            self.assertEqual(updater.target_exe_path(canonical),
                             os.path.abspath(canonical))
            self.assertEqual(updater.target_exe_path(custom), os.path.abspath(custom))
        finally:
            tmp.cleanup()


class ApplyUpdateTest(unittest.TestCase):
    def test_source_run_raises_with_release_page(self):
        release = make_release()
        with mock.patch.object(updater, "is_frozen", return_value=False):
            with self.assertRaises(updater.UpdateError) as ctx:
                updater.apply_update(release)
        self.assertIn("EXE", str(ctx.exception))
        self.assertIn(updater.RELEASES_URL, str(ctx.exception))

    def test_apply_with_exe_path_downloads_and_launches_bat(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            exe = os.path.join(tmp.name, "LastOrigin-Helper.exe")
            with open(exe, "wb") as fh:
                fh.write(b"old")
            release = make_release()
            fake_popen = mock.Mock(return_value=mock.Mock())

            def fake_opener(request, timeout=None):
                return FakeResponse(EXE_BYTES, url=GOOD_URL)

            with mock.patch.object(updater.tempfile, "mkdtemp",
                                   return_value=os.path.join(tmp.name, "work")) as mkd:
                os.makedirs(os.path.join(tmp.name, "work"))
                script = updater.apply_update(release, current_exe=exe,
                                              opener=fake_opener, popen=fake_popen)
            self.assertTrue(os.path.isfile(script))
            self.assertTrue(script.endswith(".bat"))
            self.assertEqual(os.path.dirname(script), os.path.join(tmp.name, "work"))
            args = fake_popen.call_args[0][0]
            self.assertEqual(args[0], "cmd")
            self.assertEqual(args[1], "/c")
            self.assertEqual(args[2], script)
            with open(script, "r", encoding="ascii") as fh:
                bat = fh.read()
            self.assertIn(exe, bat)
        finally:
            tmp.cleanup()

    def test_apply_update_strips_inherited_env_for_launch(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            exe = os.path.join(tmp.name, "LastOrigin-Helper.exe")
            with open(exe, "wb") as fh:
                fh.write(b"old")
            release = make_release()
            fake_popen = mock.Mock(return_value=mock.Mock())

            def fake_opener(request, timeout=None):
                return FakeResponse(EXE_BYTES, url=GOOD_URL)

            work = os.path.join(tmp.name, "work")
            os.makedirs(work)
            dirty = {
                "_MEIPASS2": r"C:\Users\vip\AppData\Local\Temp\_MEI00002d242",
                "_PYI_APPLICATION_HOME_DIR": r"C:\Users\vip\AppData\Local\Temp\_MEI00002d242",
                "_PYI_ARCHIVE_FILE": r"C:\Temp\_MEI00002d242\LastOrigin-Helper.exe",
                "_PYI_PARENT_PROCESS_LEVEL": "1",
                "_PYI_SPLASH_IPC": "0",
                "PYTHONHOME": r"C:\Temp\_MEI00002d242",
                "PYTHONPATH": r"C:\Temp\_MEI00002d242\base_library.zip",
                "LAST_ORIGIN_KEEP_ME": "1",
            }
            with mock.patch.object(updater.tempfile, "mkdtemp", return_value=work):
                with mock.patch.dict(os.environ, dirty):
                    updater.apply_update(release, current_exe=exe, opener=fake_opener,
                                         popen=fake_popen)
            env = fake_popen.call_args[1]["env"]
            for key in updater.UPDATE_ENV_CLEAR_VARS:
                self.assertNotIn(key, env)
            self.assertEqual(env.get("LAST_ORIGIN_KEEP_ME"), "1")
        finally:
            tmp.cleanup()

    def test_launch_failure_raises_update_error(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            exe = os.path.join(tmp.name, "LastOrigin-Helper.exe")
            release = make_release()

            def fake_opener(request, timeout=None):
                return FakeResponse(EXE_BYTES, url=GOOD_URL)

            work = os.path.join(tmp.name, "work")
            os.makedirs(work)
            with mock.patch.object(updater.tempfile, "mkdtemp", return_value=work):
                with self.assertRaises(updater.UpdateError) as ctx:
                    updater.apply_update(release, current_exe=exe, opener=fake_opener,
                                         popen=mock.Mock(side_effect=OSError("no cmd")))
            self.assertIn("릴리스 페이지", str(ctx.exception))
            leftovers = [n for n in os.listdir(work)]
            self.assertEqual(leftovers, [])
        finally:
            tmp.cleanup()

    def test_open_release_page(self):
        with mock.patch.object(updater.webbrowser, "open", return_value=True) as opened:
            self.assertTrue(updater.open_release_page(HTML_URL))
        opened.assert_called_once_with(HTML_URL)
        with mock.patch.object(updater.webbrowser, "open", return_value=True) as opened:
            updater.open_release_page("javascript:bad")
        opened.assert_called_once_with(updater.RELEASES_URL)
        with mock.patch.object(updater.webbrowser, "open", side_effect=RuntimeError("x")):
            self.assertFalse(updater.open_release_page(HTML_URL))


class LaunchEnvTest(unittest.TestCase):
    DIRTY_ENV = {
        "_MEIPASS2": r"C:\Users\vip\AppData\Local\Temp\_MEI00002d242",
        "_PYI_APPLICATION_HOME_DIR": r"C:\Users\vip\AppData\Local\Temp\_MEI00002d242",
        "_PYI_ARCHIVE_FILE": r"C:\Temp\_MEI00002d242\LastOrigin-Helper.exe",
        "_PYI_PARENT_PROCESS_LEVEL": "1",
        "_PYI_SPLASH_IPC": "0",
        "PYTHONHOME": r"C:\Temp\_MEI00002d242",
        "PYTHONPATH": r"C:\Temp\_MEI00002d242\base_library.zip",
        "pythonhome": "lowercase-dup",
    }

    def test_sanitized_update_env_strips_pyinstaller_and_python_vars(self):
        env = dict(self.DIRTY_ENV)
        env.update({"PATH": r"C:\Windows\System32", "SYSTEMROOT": r"C:\Windows",
                    "LAST_ORIGIN_KEEP_ME": "1"})
        clean = updater.sanitized_update_env(env)
        self.assertEqual(clean, {"PATH": r"C:\Windows\System32",
                                 "SYSTEMROOT": r"C:\Windows",
                                 "LAST_ORIGIN_KEEP_ME": "1"})
        # 원본 사전은 건드리지 않는다
        self.assertEqual(env, dict(self.DIRTY_ENV, **{"PATH": r"C:\Windows\System32",
                                                       "SYSTEMROOT": r"C:\Windows",
                                                       "LAST_ORIGIN_KEEP_ME": "1"}))
        for name, hit in (("_MEIPASS2", True), ("_PYI_ARCHIVE_FILE", True),
                          ("_mei12345", True), ("PYTHONSTARTUP", True),
                          ("PATH", False), ("TEMP", False), ("", False)):
            self.assertIs(updater.should_clear_update_env(name), hit, name)

    def test_launch_update_script_passes_clean_env(self):
        fake_popen = mock.Mock(return_value=mock.Mock())
        with mock.patch.dict(os.environ, dict(self.DIRTY_ENV, LAST_ORIGIN_KEEP_ME="1")):
            updater.launch_update_script("lastorigin-update-x.bat", popen=fake_popen)
        args, kwargs = fake_popen.call_args
        self.assertEqual(args[0], ["cmd", "/c", "lastorigin-update-x.bat"])
        env = kwargs["env"]
        for key in updater.UPDATE_ENV_CLEAR_VARS + ("pythonhome",):
            self.assertNotIn(key, env)
        self.assertEqual(env.get("LAST_ORIGIN_KEEP_ME"), "1")
        self.assertIn("PATH", env)
        # os.environ 자체는 그대로라 현재 프로세스에는 영향이 없다
        with mock.patch.dict(os.environ, dict(self.DIRTY_ENV)):
            updater.launch_update_script("x.bat", popen=fake_popen)
            self.assertIn("_PYI_ARCHIVE_FILE", os.environ)


class CleanupTest(unittest.TestCase):
    def test_removes_only_old_update_dirs(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            old = os.path.join(tmp.name, "lastorigin-update-old")
            fresh = os.path.join(tmp.name, "lastorigin-update-fresh")
            other = os.path.join(tmp.name, "keep-me")
            for path in (old, fresh, other):
                os.makedirs(path)
            now = 10_000_000.0
            os.utime(old, (now - 48 * 3600, now - 48 * 3600))
            os.utime(fresh, (now - 3600, now - 3600))
            os.utime(other, (now - 96 * 3600, now - 96 * 3600))
            removed = updater.cleanup_stale_update_dirs(max_age_hours=24,
                                                        base_dir=tmp.name, now=now)
            self.assertEqual(removed, [old])
            self.assertFalse(os.path.exists(old))
            self.assertTrue(os.path.isdir(fresh))
            self.assertTrue(os.path.isdir(other))
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
