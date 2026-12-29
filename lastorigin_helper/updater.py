"""자동 업데이트 — GitHub Releases 에서 새 EXE 를 받아 안전한 .bat 으로 교체한다.

동작
----
1. 앱 시작 직후(백그라운드) 또는 헤더의 [업데이트 확인] 버튼을 누르면
   ``https://api.github.com/repos/skimgh20/LastOrigin-helper/releases/latest``
   를 조회한다.
2. 최신 릴리스 태그(예: ``v0.1.2``)가 지금 버전보다 높으면 새 버전이 있다고 알린다.
3. [지금 업데이트] 를 누르면 (PyInstaller EXE 로 실행 중일 때만)
   - ``LastOrigin-Helper.exe`` 자산을 임시 폴더로 내려받고,
   - 크기 상한·EXE 형식(MZ)·SHA-256 digest(릴리스에 제공된 경우)를 검증한 뒤,
   - 임시 폴더에 교체용 ``.bat`` 을 만들어 실행하고 앱을 닫는다.
   ``.bat`` 은 지금 EXE 가 완전히 종료될 때까지 기다렸다가 새 파일로 바꾸고 새 버전을 띄운다.
   소스에서 실행 중이거나 교체용 스크립트를 띄우지 못하면 브라우저로 Release 페이지를 연다.

네트워크 실패·저장소 없음(404)·응답 이상 같은 예외는 전부 잡아서 결과 객체로
돌려준다. 업데이트 확인 때문에 프로그램 실행이 막히는 일은 없다.
표준 라이브러리만 사용한다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from . import __version__

REPO = "skimgh20/LastOrigin-helper"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases"
ASSET_NAME = "LastOrigin-Helper.exe"
# 정식 이름 + 브라우저 중복 다운로드 복사본 "LastOrigin-Helper (2).exe" 까지 정식 자리로 옮긴다.
_APP_EXE_RE = re.compile(r"^LastOrigin-Helper(?: \(\d+\))?\.exe$", re.IGNORECASE)
MAX_DOWNLOAD_BYTES = 128 * 1024 * 1024
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": f"LastOrigin-helper/{__version__} (github.com/{REPO})",
}
# 릴리스 첨부 파일은 github.com 에서 아래 두 호스트 중 하나로 리다이렉트된다.
_ALLOWED_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)
UPDATE_DIR_PREFIX = "lastorigin-update-"
UPDATE_LOG_NAME = "lastorigin-update.log"
MAX_API_BYTES = 1024 * 1024

# PyInstaller onefile EXE 가 자식 프로세스(.bat → 새 EXE)로 물려주면 안 되는 환경변수.
# 부모 EXE 가 물려준 _MEI* 임시 폴더는 이미 지워졌거나 곧 지워지므로, 새 EXE 가 그 값을
# 물려받으면 삭제된 _MEI...\python312.dll 을 찾다가 "Failed to load Python DLL" 로 죽는다.
UPDATE_ENV_CLEAR_VARS = (
    "_MEIPASS2",
    "_PYI_APPLICATION_HOME_DIR",
    "_PYI_ARCHIVE_FILE",
    "_PYI_PARENT_PROCESS_LEVEL",
    "_PYI_SPLASH_IPC",
    "PYTHONHOME",
    "PYTHONPATH",
)


def should_clear_update_env(name) -> bool:
    """PyInstaller/Python 상속 환경변수인지 (_MEI* · _PYI_* · PYTHON*). 대소문자 무시."""
    upper = str(name).upper()
    return (upper.startswith("_MEI") or upper.startswith("_PYI_")
            or upper.startswith("PYTHON"))


def sanitized_update_env(env=None) -> dict:
    """상속 환경변수에서 _MEI* / _PYI_* / PYTHON* 키를 뺀 사본을 돌려준다(원본은 그대로)."""
    source = os.environ if env is None else env
    return {key: value for key, value in source.items()
            if not should_clear_update_env(key)}


class UpdateError(Exception):
    """사용자에게 그대로 보여줄 수 있는 한국어 오류 메시지."""


@dataclass
class ReleaseInfo:
    tag: str                 # 예: "v0.1.2"
    version: str             # 예: "0.1.2"
    asset_url: str           # LastOrigin-Helper.exe 다운로드 주소
    asset_size: int = 0      # 바이트 (모르면 0)
    asset_digest: str = ""   # "sha256:<hex>" (없거나 형식이 다르면 빈 값 → 해시 검증 생략)
    html_url: str = ""       # 릴리스 페이지


@dataclass
class UpdateCheck:
    # status: "update" | "latest" | "no_release" | "error"
    status: str
    release: Optional[ReleaseInfo] = None
    message: str = ""


# ---------------------------------------------------------------------------
# 버전 비교
# ---------------------------------------------------------------------------

def parse_version(text) -> Optional[Tuple[int, ...]]:
    """``v0.1.2`` → ``(0, 1, 2)``. 숫자가 아니면 None."""
    if not text:
        return None
    cleaned = str(text).strip().lstrip("vV")
    cleaned = re.split(r"[-+]", cleaned, maxsplit=1)[0]
    parts = cleaned.split(".")
    numbers = []
    for part in parts:
        if not part.isdigit():
            return None
        numbers.append(int(part))
    return tuple(numbers) if numbers else None


def is_newer(latest, current) -> bool:
    """latest 가 current 보다 높은 버전인지. 해석 불가면 False(조용히 넘어감)."""
    new = parse_version(latest)
    old = parse_version(current)
    if new is None or old is None:
        return False
    length = max(len(new), len(old))
    new += (0,) * (length - len(new))
    old += (0,) * (length - len(old))
    return new > old


# ---------------------------------------------------------------------------
# 릴리스 조회
# ---------------------------------------------------------------------------

def _is_allowed_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_HOSTS:
        return False
    if host == "github.com":
        prefix = f"/{REPO}/releases/download/"
        return parsed.path.startswith(prefix) and parsed.path.endswith("/" + ASSET_NAME)
    return True


def _is_release_page_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and (parsed.hostname or "").lower() == "github.com"


def _valid_digest(digest) -> bool:
    return bool(_DIGEST_RE.match(str(digest or "").lower()))


def _normalize_digest(digest) -> str:
    """sha256:<64hex> 형식일 때만 소문자로 돌려준다. 없거나 형식이 다르면 빈 값."""
    text = str(digest or "").strip().lower()
    return text if _valid_digest(text) else ""


def _release_from_payload(payload) -> Optional[ReleaseInfo]:
    """GitHub API 응답에서 EXE 첨부가 있는 릴리스 정보만 뽑는다."""
    if not isinstance(payload, dict):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    if parse_version(tag) is None:
        return None
    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict) or asset.get("name") != ASSET_NAME:
            continue
        url = str(asset.get("browser_download_url") or "")
        if not _is_allowed_url(url):
            return None
        try:
            size = int(asset.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        html_url = str(payload.get("html_url") or "")
        if not _is_release_page_url(html_url):
            html_url = RELEASES_URL
        return ReleaseInfo(
            tag=tag,
            version=tag.lstrip("vV"),
            asset_url=url,
            asset_size=size,
            asset_digest=_normalize_digest(asset.get("digest")),
            html_url=html_url,
        )
    return None


def check_for_update(current_version: str = __version__, opener=None,
                     timeout: float = 10.0) -> UpdateCheck:
    """최신 릴리스를 확인한다. 어떤 실패도 예외로 던지지 않는다."""
    open_url = opener or urllib.request.urlopen
    request = urllib.request.Request(API_URL, headers=HEADERS)
    try:
        with open_url(request, timeout=timeout) as response:
            raw = response.read(MAX_API_BYTES + 1)
            if len(raw) > MAX_API_BYTES:
                raise ValueError("릴리스 응답이 너무 큼")
            payload = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return UpdateCheck("no_release", message="아직 등록된 릴리스가 없어.")
        return UpdateCheck("error",
                           message=f"업데이트 확인 실패(HTTP {exc.code}) — 나중에 다시 눌러줘.")
    except Exception:
        return UpdateCheck("error",
                           message="업데이트 확인 실패 — 인터넷 연결을 확인해줘.")
    release = _release_from_payload(payload)
    if release is None:
        return UpdateCheck(
            "no_release",
            message=f"릴리스에 {ASSET_NAME} 파일이 없어서 업데이트할 수 없어. "
                    f"릴리스 페이지: {RELEASES_URL}")
    if is_newer(release.version, current_version):
        return UpdateCheck(
            "update", release=release,
            message=f"새 버전 {release.tag} 가 나왔어. (지금 v{current_version})")
    return UpdateCheck("latest", release=release,
                       message=f"최신 버전이야. (v{current_version})")


# ---------------------------------------------------------------------------
# 다운로드 + 검증
# ---------------------------------------------------------------------------

def is_frozen() -> bool:
    """PyInstaller EXE 로 실행 중인지."""
    return bool(getattr(sys, "frozen", False))


def current_exe_path() -> str:
    return os.path.abspath(sys.executable)


def _remove_quietly(path: str) -> None:
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


def update_log_path() -> str:
    return os.path.join(tempfile.gettempdir(), UPDATE_LOG_NAME)


def _log(message: str) -> None:
    try:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(update_log_path(), "a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


def _error_detail(exc: BaseException) -> str:
    parts = [type(exc).__name__]
    code = getattr(exc, "code", None)
    if code is not None:
        parts.append(f"HTTP {code}")
    message = str(exc).strip()
    if message:
        parts.append(message)
    return " · ".join(parts)


def download_update(release: ReleaseInfo, dest_dir: str, opener=None,
                    progress: Optional[Callable[[int, int], None]] = None,
                    timeout: float = 60.0) -> str:
    """새 EXE 를 dest_dir 에 임시 파일로 받고 검증한 뒤 경로를 돌려준다.

    - 크기 상한(MAX_DOWNLOAD_BYTES, asset_size) 초과 → 거부
    - 받은 크기가 asset_size 와 다르면 거부
    - release.asset_digest 가 제공된 경우 SHA-256 이 같아야 함 (없으면 생략)
    - EXE 형식(MZ)이 아니면 거부
    실패하면 받은 임시 파일을 지우고 UpdateError 를 던진다.
    """
    if not _is_allowed_url(release.asset_url):
        raise UpdateError("다운로드 주소가 릴리스 저장소가 아니라서 중단했어.")
    if release.asset_size and (release.asset_size < 0 or release.asset_size > MAX_DOWNLOAD_BYTES):
        raise UpdateError(
            f"릴리스 파일 크기가 상한을 넘어서 중단했어. ({release.asset_size}바이트)")
    if _valid_digest(release.asset_digest):
        expected = str(release.asset_digest).lower().split(":", 1)[1]
    else:
        expected = ""

    dest = ""
    fd = None
    try:
        os.makedirs(dest_dir, exist_ok=True)
        fd, dest = tempfile.mkstemp(
            prefix=ASSET_NAME + ".part-", suffix=".tmp", dir=dest_dir)
    except OSError as exc:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        _remove_quietly(dest)
        raise UpdateError(f"임시 폴더에 파일을 만들지 못했어: {_error_detail(exc)}") from exc

    limit = MAX_DOWNLOAD_BYTES
    if release.asset_size and release.asset_size > 0:
        limit = min(limit, release.asset_size)
    request = urllib.request.Request(release.asset_url, headers=HEADERS)
    open_url = opener or urllib.request.urlopen
    received = 0
    hasher = hashlib.sha256()
    _log(f"download start tag={release.tag} dest={dest} expected_size={release.asset_size}")
    try:
        try:
            response = open_url(request, timeout=timeout)
        except Exception as exc:
            raise UpdateError(
                f"다운로드 연결에 실패했어. 인터넷 연결을 확인해줘. ({_error_detail(exc)})") from exc
        final_url = ""
        try:
            final_url = response.geturl() or ""
        except Exception:
            final_url = ""
        if final_url and not _is_allowed_url(final_url):
            try:
                response.close()
            except Exception:
                pass
            raise UpdateError("다운로드 주소가 다른 곳으로 연결돼서 중단했어.")
        try:
            out = os.fdopen(fd, "wb")
            fd = None
        except OSError as exc:
            try:
                response.close()
            except Exception:
                pass
            raise UpdateError(f"임시 파일을 열지 못했어: {_error_detail(exc)}") from exc
        with response, out:
            while True:
                try:
                    chunk = response.read(1024 * 256)
                except Exception as exc:
                    raise UpdateError(
                        f"다운로드가 중간에 끊겼어. 다시 눌러줘. ({_error_detail(exc)})") from exc
                if not chunk:
                    break
                if received + len(chunk) > limit:
                    raise UpdateError(
                        "받은 파일이 예상 크기 상한을 넘어서 중단했어. "
                        f"({received + len(chunk)}>{limit}바이트)")
                hasher.update(chunk)
                try:
                    out.write(chunk)
                except OSError as exc:
                    raise UpdateError(f"파일을 쓰지 못했어: {_error_detail(exc)}") from exc
                received += len(chunk)
                if progress is not None:
                    try:
                        progress(received, release.asset_size)
                    except Exception:
                        pass
    except BaseException:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        _remove_quietly(dest)
        raise

    try:
        if release.asset_size and received != release.asset_size:
            raise UpdateError(
                f"다운로드가 중간에 끊겼어. ({received}/{release.asset_size}바이트) 다시 눌러줘.")
        if expected and hasher.hexdigest() != expected:
            raise UpdateError("받은 파일이 릴리스 해시(SHA-256)와 달라서 중단했어. 다시 눌러줘.")
        with open(dest, "rb") as fh:
            magic = fh.read(2)
        if magic != b"MZ":
            raise UpdateError("받은 파일이 EXE 형식이 아니라서 중단했어.")
    except BaseException:
        _remove_quietly(dest)
        raise
    _log(f"download ok dest={dest} received={received} sha256={'yes' if expected else 'skipped'}")
    return dest


# ---------------------------------------------------------------------------
# 교체용 .bat
# ---------------------------------------------------------------------------

def target_exe_path(current_exe: str) -> str:
    """새 버전이 들어갈 자리. 복사본으로 실행 중이면 정식 이름 자리."""
    current = os.path.abspath(current_exe)
    if _APP_EXE_RE.match(os.path.basename(current)):
        return os.path.join(os.path.dirname(current), ASSET_NAME)
    return current


def _script_path(path: str) -> str:
    text = str(path)
    return os.path.abspath(text) if os.name == "nt" else text


def build_update_script(new_exe: str, target_exe: str) -> str:
    """지금 EXE 가 닫힐 때까지 기다렸다가 새 파일로 바꾸고 다시 띄우는 .bat 내용.

    cmd.exe 기본 코드페이지에서도 깨지지 않게 ASCII 영어만 쓴다.
    새 EXE 를 start 하기 직전에 부모 EXE 로부터 물려받은 PyInstaller/Python 환경변수를
    비운다. 이 값들이 남아 있으면 새 EXE 가 이미 지워진 옛 _MEI... 폴더에서
    python312.dll 을 찾다가 "Failed to load Python DLL" 로 죽는다.
    """
    new_path = _script_path(new_exe)
    target_path = _script_path(target_exe)
    clear_env_lines = [f'set "{name}="' for name in UPDATE_ENV_CLEAR_VARS]
    lines = [
        "@echo off",
        "setlocal",
        f'set "TARGET={target_path}"',
        f'set "NEW={new_path}"',
        "set /a TRIES=0",
        ":wait",
        "set /a TRIES+=1",
        'move /y "%NEW%" "%TARGET%" >nul 2>&1',
        "if not errorlevel 1 goto launch",
        "if %TRIES% GEQ 60 goto failed",
        ">nul ping -n 2 127.0.0.1",
        "goto wait",
        ":failed",
        "echo LastOrigin-Helper update failed. Please download it from the release page.",
        ">nul ping -n 6 127.0.0.1",
        'del "%~f0" >nul 2>&1',
        "exit /b 1",
        ":launch",
        "rem Clear inherited PyInstaller/Python env so the new EXE extracts to a fresh _MEI folder.",
        *clear_env_lines,
        'start "" "%TARGET%"',
        'del "%~f0" >nul 2>&1',
        "exit /b 0",
        "",
    ]
    return "\r\n".join(lines)


def write_update_script(new_exe: str, target_exe: str, script_dir: str = "") -> str:
    folder = script_dir or os.path.dirname(os.path.abspath(new_exe)) or tempfile.gettempdir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"lastorigin-update-{uuid.uuid4().hex[:12]}.bat")
    with open(path, "w", encoding="ascii", newline="") as fh:
        fh.write(build_update_script(new_exe, target_exe))
    return path


def launch_update_script(script_path: str, popen=None):
    """교체용 .bat 을 별도 콘솔 창에서 실행한다.

    .bat 이 새 EXE 를 띄울 때 부모 EXE 의 PyInstaller/Python 환경변수(_MEI* · _PYI_* ·
    PYTHON*)를 물려주지 않도록 env 사본에서 그 키들을 빼고 넘긴다(스크립트 안의
    `set "...="` 초기화와 함께 이중 안전장치).
    """
    run = popen or subprocess.Popen
    kwargs = {
        "cwd": os.path.dirname(os.path.abspath(script_path)) or ".",
        "close_fds": True,
        "env": sanitized_update_env(),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    return run(["cmd", "/c", script_path], **kwargs)


def apply_update(release: ReleaseInfo, current_exe: Optional[str] = None,
                 opener=None, progress: Optional[Callable[[int, int], None]] = None,
                 popen=None) -> str:
    """새 EXE 를 임시 폴더에 받고 교체용 .bat 을 띄운다. 호출한 쪽은 바로 앱을 닫는다.

    소스에서 실행 중이면 UpdateError. 다운로드·스크립트 실행이 실패해도 UpdateError 를
    던지므로 호출한 쪽이 브라우저로 Release 페이지를 열면 된다.
    """
    release_url = release.html_url or RELEASES_URL
    if current_exe is None:
        if not is_frozen():
            raise UpdateError(
                "자동 업데이트는 EXE로 실행할 때만 돼. 릴리스 페이지에서 받아줘: " + release_url)
        current_exe = current_exe_path()
    current = os.path.abspath(current_exe)
    target = target_exe_path(current)
    folder = tempfile.mkdtemp(prefix=UPDATE_DIR_PREFIX)
    _log(f"apply {release.tag} current={current} target={target}")
    new_exe = download_update(release, folder, opener=opener, progress=progress)
    script = write_update_script(new_exe, target, script_dir=folder)
    try:
        launch_update_script(script, popen=popen)
    except Exception as exc:
        _remove_quietly(new_exe)
        _remove_quietly(script)
        raise UpdateError(
            "업데이트 스크립트를 실행하지 못했어. "
            f"({_error_detail(exc)}) 릴리스 페이지에서 직접 받아줘: {release_url}") from exc
    return script


def open_release_page(url: str = "") -> bool:
    """브라우저로 Release 페이지를 연다. 실패해도 예외를 던지지 않는다."""
    target = url if _is_release_page_url(url or "") else RELEASES_URL
    try:
        return bool(webbrowser.open(target))
    except Exception:
        return False


def cleanup_stale_update_dirs(max_age_hours: float = 24.0, base_dir: Optional[str] = None,
                              now: Optional[float] = None) -> list:
    """하루 넘은 'lastorigin-update-*' 임시 폴더만 조용히 정리한다."""
    base = base_dir or tempfile.gettempdir()
    current_time = time.time() if now is None else now
    removed = []
    try:
        names = os.listdir(base)
    except OSError:
        return removed
    for name in names:
        if not name.startswith(UPDATE_DIR_PREFIX):
            continue
        path = os.path.join(base, name)
        try:
            age_hours = (current_time - os.path.getmtime(path)) / 3600.0
        except OSError:
            continue
        if age_hours < max_age_hours:
            continue
        try:
            shutil.rmtree(path, ignore_errors=False)
            removed.append(path)
        except OSError:
            pass
    return removed
