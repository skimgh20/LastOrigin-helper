"""화면 캡처 — PC 게임 창·휴대폰과 연결(Phone Link)·scrcpy 미러링 창·전체 화면·ADB 직접 캡처.

읽기 전용만 한다.
- 창 찾아 픽셀을 읽어올 뿐, 게임 조작·입력(키보드/마우스/ADB input)을 하지 않는다.
- scrcpy는 ``--no-control``으로만 실행한다.
- ADB는 ``exec-out screencap -p``(화면 읽기) 명령만 허용한다. 그 외 인자는 거부한다.
- Windows가 아닌 환경에서는 CaptureError로 솔직히 안내한다.
- '자동 탐지'는 게임 창 → 휴대폰과 연결 창 → scrcpy 미러링 → 전체 화면 순으로 시도한다.
"""

import os
import re
import shutil
import struct
import subprocess
import sys

from . import imaging

# 헬퍼가 scrcpy를 실행할 때 붙이는 창 제목.
MIRROR_WINDOW_TITLE = "scrcpy - 라스트오리진 미러링"
# scrcpy 미러링 창 제목에 나타나는 힌트(대소문자 무시).
TITLE_HINTS = ("scrcpy", "라스트오리진 미러링")
# PC 게임 창 제목 힌트(소문자 비교). 스팀/원스토어 PC 클라이언트·에뮬레이터 창 제목을 넓게 잡는다.
GAME_TITLE_HINTS = ("last origin", "lastorigin", "라스트오리진", "라스트 오리진", "lastorigin.exe")
# scrcpy 기본 창 제목은 기기의 제품 모델명(예: SM-S942N)이다.
MODEL_RE = re.compile(r"[A-Z]{2}-[A-Z0-9]{4,}")
# '휴대폰과 연결'(Phone Link / Link to Windows) 창 제목 힌트(소문자 비교).
# 라스트 오리진이 USB 디버깅 보안 차단에 걸려 scrcpy 대신 Phone Link 로 미러링할 때 쓴다.
# UWP Phone Link는 "휴대폰과 연결" 말고 실제 폰 화면 창 제목이 "휴대폰 화면"·"Phone screen"·
# "Galaxy S26"·"SM-S931N" 같은 이름으로도 뜬다.
PHONE_LINK_TITLE_HINTS = ("휴대폰과 연결", "phone link", "link to windows", "폰 링크",
                          "휴대폰 화면", "phone screen", "galaxy")
# Phone Link 미러링 화면(폰 화면) 제목 힌트 — 여러 후보 중 실제 폰 화면 창을 우선 고를 때 쓴다.
PHONE_LINK_MIRROR_HINTS = ("휴대폰 화면", "phone screen", "galaxy")
# 휴대폰과 연결 관련 프로세스(소문자 부분 일치). 프로세스 이름을 못 읽으면 빈 문자열로 무시한다.
PHONE_LINK_PROCESS_HINTS = ("phoneexperiencehost", "crossdevice", "yourphone")
# 제품 모델명(SM-S931N 등)이 제목에 들어있는지. scrcpy 기본 창 제목과 겹치므로 단독 모델명은
# 제목만으로는 Phone Link로 보지 않고, SDL_app이 아닌 창 클래스·프로세스로 판별한다.
_PHONE_MODEL_RE = re.compile(r"\b[A-Z]{2}-[A-Z0-9]{4,}\b")

TARGET_AUTO = "auto"
TARGET_PHONE_LINK = "phone_link"
TARGET_WINDOW = "window"
TARGET_GAME = "game"
TARGET_SCRCPY = "scrcpy"
TARGET_FULL = "full"
TARGET_LABELS = {
    TARGET_AUTO: "자동 탐지 (게임 → 휴대폰과 연결 → scrcpy → 전체)",
    TARGET_PHONE_LINK: "휴대폰과 연결 창 (Phone Link)",
    TARGET_WINDOW: "현재 열린 창 직접 고르기 (목록 선택)",
    TARGET_GAME: "PC 게임 창 (Last Origin)",
    TARGET_SCRCPY: "scrcpy 미러링 창 (폰)",
    TARGET_FULL: "전체 화면 (주 모니터)",
}
# 예전 이름 호환
TARGET_STEAM = TARGET_GAME


def is_mirror_title(title):
    """제목이 scrcpy 미러링 창 제목 후보인지."""
    text = (title or "").strip()
    if not text:
        return False
    if MODEL_RE.fullmatch(text):
        return True
    lowered = text.lower()
    return any(hint.lower() in lowered for hint in TITLE_HINTS)


def is_game_title(title):
    """제목이 'Last Origin' PC 게임 창인지."""
    text = (title or "").strip().lower()
    if not text:
        return False
    # scrcpy 미러링 창 제목에도 게임 이름이 들어가므로 미러링 창은 게임 창으로 보지 않는다.
    if "scrcpy" in text or "미러링" in text:
        return False
    # 휴대폰과 연결 창은 게임 창이 아니다.
    if is_phone_link_title(text):
        return False
    return any(hint in text for hint in GAME_TITLE_HINTS)


def is_phone_link_title(title):
    """제목이 '휴대폰과 연결'(Phone Link / Link to Windows) 창인지."""
    text = (title or "").strip().lower()
    if not text:
        return False
    return any(hint in text for hint in PHONE_LINK_TITLE_HINTS)


class CaptureError(Exception):
    """캡처 실패. 메시지는 화면에 그대로 보여준다."""


def is_windows():
    return sys.platform.startswith("win")


def is_scrcpy_path(path):
    """지정한 파일이 scrcpy 실행 파일인지 이름으로 검증한다.

    아무 exe나 --no-control 인자로 실행하지 않게, 파일명이
    scrcpy.exe(또는 확장자 없는 scrcpy)인 실제 파일만 허용한다.
    """
    if not path or not isinstance(path, str):
        return False
    if os.path.basename(path.strip()).lower() not in ("scrcpy.exe", "scrcpy"):
        return False
    return os.path.isfile(path.strip())


def scrcpy_args():
    """미러링만 한다. --no-control로 PC에서 폰 조작을 끈다."""
    return ["--no-control", "--window-title", MIRROR_WINDOW_TITLE]


# ---------- 창 목록 / 선택 (순수 함수) ----------

def _window_info(entry):
    """(hwnd, 제목[, 클래스, 너비, 높이[, 최소화[, 프로세스]]])를 dict로 정규화한다."""
    hwnd, title = entry[0], entry[1]
    cls = entry[2] if len(entry) > 2 else ""
    width = entry[3] if len(entry) > 3 else 0
    height = entry[4] if len(entry) > 4 else 0
    iconic = bool(entry[5]) if len(entry) > 5 else False
    proc = entry[6] if len(entry) > 6 else ""
    return {"hwnd": hwnd, "title": title or "", "cls": cls or "",
            "width": max(width, 0), "height": max(height, 0),
            "area": max(width, 0) * max(height, 0), "iconic": iconic,
            "proc": str(proc or "")}


def _best_window_info(entries):
    """최소화 안 된 창 먼저, 그다음 넓은 창."""
    return min(entries, key=lambda i: (1 if i["iconic"] else 0, -i["area"]))


_BROWSER_WORDS = ("chrome", "edge", "firefox", "파일 탐색기", "github", "위키", "wiki")


def _not_system_window(info):
    if info["cls"] == "ConsoleWindowClass":
        return False
    return not any(word in info["title"].lower() for word in _BROWSER_WORDS)


def pick_mirror_window_info(windows):
    """scrcpy 미러링 창 정보 dict. 없으면 None."""
    infos = [_window_info(w) for w in windows]
    infos = [i for i in infos if _not_system_window(i)]
    exact = [i for i in infos if i["title"] == MIRROR_WINDOW_TITLE]
    if exact:
        return _best_window_info(exact)
    sdl = [i for i in infos if i["cls"] == "SDL_app" and is_mirror_title(i["title"])]
    if sdl:
        return _best_window_info(sdl)
    model = [i for i in infos if MODEL_RE.fullmatch(i["title"].strip())]
    if model:
        return _best_window_info(model)
    hinted = [i for i in infos if "라스트오리진 미러링" in i["title"]]
    if hinted:
        return _best_window_info(hinted)
    return None


def pick_game_window_info(windows):
    """PC 게임 창('Last Origin') 정보 dict. 없으면 None."""
    infos = [_window_info(w) for w in windows]
    infos = [i for i in infos if _not_system_window(i) and is_game_title(i["title"])]
    if not infos:
        return None
    # Unity 게임 창 클래스(UnityWndClass)를 우선한다.
    unity = [i for i in infos if i["cls"] == "UnityWndClass"]
    if unity:
        return _best_window_info(unity)
    return _best_window_info(infos)


def pick_phone_link_window_info(windows):
    """'휴대폰과 연결'(Phone Link) 창 정보 dict. 없으면 None.

    UWP Phone Link는 최소화된/숨겨진 '휴대폰과 연결' 백그라운드 창과 실제로 보이는 미러링 창
    ('휴대폰 화면'·'Galaxy S26'·'SM-S931N' 등)이 함께 존재한다(전부 IsWindowVisible).
    그래서 최소화 안 된 창 → 미러링 화면 제목 → 면적 가장 큰 창 순으로 고른다.
    모든 후보가 최소화 상태일 때만 iconic=True가 돌아가 최소화 안내로 이어진다.
    """
    infos = [_window_info(w) for w in windows]
    infos = [i for i in infos if _is_phone_link_candidate(i)]
    if not infos:
        return None
    return min(infos, key=_phone_link_sort_key)


def _is_phone_link_candidate(info):
    if not _not_system_window(info):
        return False
    if is_phone_link_title(info["title"]):
        return True
    proc = (info.get("proc") or "").lower()
    if proc and any(hint in proc for hint in PHONE_LINK_PROCESS_HINTS):
        return True
    # 모델명 제목(SM-S931N 등)은 scrcpy 기본 창 제목(SDL_app)과 겹치므로 SDL_app은 제외한다.
    if info.get("cls") != "SDL_app" and _PHONE_MODEL_RE.search(info["title"].upper()):
        return True
    return False


def _is_phone_mirror_info(info):
    """실제 폰 화면(미러링) 창으로 보이는 제목인지."""
    title = (info.get("title") or "").strip()
    low = title.lower()
    if any(hint in low for hint in PHONE_LINK_MIRROR_HINTS):
        return True
    return bool(_PHONE_MODEL_RE.search(title.upper()))


def _phone_link_sort_key(info):
    # ① 최소화되지 않은 창 ② 미러링 화면 제목 ③ 면적 가장 큰 창
    return (1 if info["iconic"] else 0,
            0 if _is_phone_mirror_info(info) else 1,
            -info["area"],
            str(info["hwnd"]))


def pick_target_window_info(windows, target):
    """대상(auto/phone_link/window/game/scrcpy/full)에 맞는 창 정보. full·window면 None."""
    if target == TARGET_PHONE_LINK:
        return pick_phone_link_window_info(windows)
    if target == TARGET_GAME:
        return pick_game_window_info(windows)
    if target == TARGET_SCRCPY:
        return pick_mirror_window_info(windows)
    return None


def window_picker_entries(windows):
    """사용자가 직접 골라 캡처할 창 목록. 최소화 안 된 창 → 넓은 창 순.

    반환: [{'hwnd', 'title', 'label', 'iconic', 'area'}, ...]
    """
    infos = [_window_info(w) for w in windows or []]
    infos = [i for i in infos if (i["title"] or "").strip()]
    infos.sort(key=lambda i: (1 if i["iconic"] else 0, -i["area"], i["title"],
                              str(i["hwnd"])))
    out = []
    for info in infos:
        label = info["title"].strip()
        if info["width"] and info["height"]:
            label += f"  ({info['width']}×{info['height']})"
        if info["iconic"]:
            label += " · 최소화"
        out.append({"hwnd": info["hwnd"], "title": info["title"].strip(),
                    "label": label, "iconic": info["iconic"], "area": info["area"]})
    return out


def pick_window_by_hwnd(windows, hwnd):
    """hwnd가 같은 창 정보 dict. 없으면 None."""
    try:
        target = int(hwnd)
    except (TypeError, ValueError):
        return None
    if target <= 0:
        return None
    for entry in windows or []:
        info = _window_info(entry)
        if info["hwnd"] == target:
            return info
    return None


# 구 이름 호환
def pick_window_info(windows):
    return pick_mirror_window_info(windows)


# ---------- Win32 캡처 ----------

def _user32():
    if not is_windows():
        raise CaptureError(
            "화면 캡처는 윈도우에서만 돼. 지금 환경에서는 이미지 파일을 열어 인식할 수 있어."
        )
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.PrintWindow.restype = wintypes.BOOL
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.BitBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
    ]
    return user32


_DPI_SET = False


def set_dpi_awareness():
    """Tk 창을 만들기 전에 불러야 배율(125%/150%)에서 좌표가 안 어긋난다."""
    global _DPI_SET
    if _DPI_SET or not is_windows():
        return
    _DPI_SET = True
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _process_name_for_hwnd(user32, hwnd):
    """창의 프로세스 파일 이름(예: PhoneExperienceHost.exe). 실패하면 빈 문자열.

    권한 문제·오류는 전부 삼키고 캡처에는 영향을 주지 않는다.
    """
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                    ctypes.POINTER(wintypes.DWORD)]
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not handle:
            return ""
        try:
            kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
            kernel32.QueryFullProcessImageNameW.argtypes = [
                wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD)]
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(len(buf))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            kernel32.CloseHandle.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle(handle)
    except Exception:
        return ""
    return ""


def _is_cloaked_window(hwnd):
    """DWM이 숨김(클로킹) 처리한 UWP 백그라운드 창인지. 실패하면 False."""
    try:
        import ctypes
        from ctypes import wintypes

        dwmapi = ctypes.windll.dwmapi
        DWMWA_CLOAKED = 14
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                                 ctypes.c_void_p, wintypes.DWORD]
        cloaked = wintypes.DWORD(0)
        hr = dwmapi.DwmGetWindowAttribute(
            hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return hr == 0 and cloaked.value != 0
    except Exception:
        return False


def list_windows():
    """보이는 창 목록 [(hwnd, 제목, 클래스, 너비, 높이, 최소화여부, 프로세스)]. Windows 전용."""
    user32 = _user32()
    import ctypes
    from ctypes import wintypes

    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        cls_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls_buf, 256)
        rect = wintypes.RECT()
        width = height = 0
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            width = rect.right - rect.left
            height = rect.bottom - rect.top
        iconic = bool(user32.IsIconic(hwnd))
        if _is_cloaked_window(hwnd):
            # 숨겨진 UWP 백그라운드 창은 '최소화'처럼 취급해 실제 보이는 창 뒤로 밀린다.
            iconic = True
        proc = _process_name_for_hwnd(user32, hwnd)
        found.append((int(hwnd), title, cls_buf.value, width, height, iconic, proc))
        return True

    user32.EnumWindows(callback, 0)
    return found


def find_target_window(target):
    """대상 창 (hwnd, 제목) 또는 None. Windows가 아니면 CaptureError."""
    info = pick_target_window_info(list_windows(), target)
    return (info["hwnd"], info["title"]) if info else None


def _window_rect(user32, hwnd):
    import ctypes
    from ctypes import wintypes

    if user32.IsIconic(hwnd):
        raise CaptureError(
            "창이 최소화돼 있어. 작업 표시줄에서 창을 복원한 뒤 다시 캡처해줘."
        )
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise CaptureError("창 위치를 못 읽었어. 창이 닫혔는지 확인해줘.")
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise CaptureError("창 크기가 0이야. 창이 최소화돼 있으면 펼쳐줘.")
    return rect.left, rect.top, width, height


def _capture_rect_to_bmp(left, top, width, height, hwnd=None):
    """화면 영역을 BMP 바이트로 캡처한다. hwnd가 있으면 PrintWindow 우선."""
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    gdi32 = ctypes.windll.gdi32

    screen_dc = user32.GetDC(0)
    if not screen_dc:
        raise CaptureError("화면 DC를 못 얻었어.")
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    if not mem_dc or not bitmap:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(0, screen_dc)
        raise CaptureError("캡처용 비트맵을 만들지 못했어.")
    old = gdi32.SelectObject(mem_dc, bitmap)
    try:
        def _blit():
            return bool(
                gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, left, top, 0x00CC0020)
            )

        ok = False
        used_print_window = False
        if hwnd:
            # PW_RENDERFULLCONTENT(2): 가려진 창도 내용까지 그린다.
            ok = bool(user32.PrintWindow(hwnd, mem_dc, 2))
            used_print_window = bool(ok)
        if not ok:
            ok = _blit()
        if not ok:
            raise CaptureError("캡처에 실패했어. 창이 떠 있는지 확인해줘.")

        class BitmapInfoHeader(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        header = BitmapInfoHeader()
        header.biSize = ctypes.sizeof(BitmapInfoHeader)
        header.biWidth = width
        header.biHeight = -height  # 위에서 아래 순서
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = 0  # BI_RGB
        row_stride = width * 4
        pixels = ctypes.create_string_buffer(row_stride * height)

        def _read_pixels():
            lines = gdi32.GetDIBits(
                mem_dc, bitmap, 0, height, pixels, ctypes.byref(header), 0
            )
            if lines != height:
                raise CaptureError("캡처 픽셀을 전부 읽지 못했어.")
            return pixels.raw

        raw_pixels = _read_pixels()
        if used_print_window and not any(raw_pixels[::997]):
            # PrintWindow가 성공했다고 하면서 검게 나오는 경우(Unity·SDL 전체화면 등)
            # 화면에서 직접 복사하는 BitBlt로 다시 시도한다.
            if _blit():
                raw_pixels = _read_pixels()
            if not any(raw_pixels[::997]):
                raise CaptureError(
                    "창이 검게 캡처돼. 창이 최소화됐으면 펼치고, "
                    "게임을 창 모드(테두리 없는 창 모드 포함)로 두거나 전체 화면 캡처를 써줘."
                )
        file_header_size = 14
        info_size = ctypes.sizeof(BitmapInfoHeader)
        offset = file_header_size + info_size
        file_size = offset + len(raw_pixels)
        bmp = (
            b"BM"
            + struct.pack("<IHHI", file_size, 0, 0, offset)
            + bytes(header)
            + raw_pixels
        )
        return bmp
    finally:
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(0, screen_dc)


def _capture_window_by_info(info, kind_label, hint):
    if info is None:
        raise CaptureError(hint)
    user32 = _user32()
    if info.get("iconic"):
        raise CaptureError(
            f"{kind_label} 창이 최소화돼 있어. 작업 표시줄에서 창을 복원한 뒤 다시 캡처해줘."
        )
    hwnd = info["hwnd"]
    left, top, width, height = _window_rect(user32, hwnd)
    bmp = _capture_rect_to_bmp(left, top, width, height, hwnd=hwnd)
    return imaging.decode_bmp(bmp)


def capture_game_window():
    """PC 게임 창(Last Origin) 캡처."""
    info = pick_game_window_info(list_windows())
    return _capture_window_by_info(
        info, "PC 게임(Last Origin)",
        "PC 게임 창(Last Origin)을 못 찾았어. 게임을 실행하거나, 전체 화면 캡처·"
        "scrcpy 미러링 창을 대상으로 골라줘.")


def capture_phone_link_window():
    """'휴대폰과 연결'(Phone Link) 창 캡처."""
    info = pick_phone_link_window_info(list_windows())
    return _capture_window_by_info(
        info, "휴대폰과 연결",
        "'휴대폰과 연결'(Phone Link) 창을 못 찾았어. PC에서 휴대폰과 연결 앱의 폰 화면을 "
        "띄워 두거나, 캡처 대상을 '현재 열린 창 직접 고르기'로 바꿔 목록에서 골라줘.")


def capture_selected_window(hwnd, windows=None):
    """사용자가 목록에서 직접 고른 창(hwnd)을 캡처한다."""
    if not hwnd:
        raise CaptureError(
            "캡처할 창을 아직 안 골랐어. 캡처 대상을 '현재 열린 창 직접 고르기'로 두고 "
            "옆 목록에서 창을 골라줘.")
    entries = windows if windows is not None else list_windows()
    info = pick_window_by_hwnd(entries, hwnd)
    return _capture_window_by_info(
        info, "선택한 창",
        "고른 창을 못 찾았어. 창이 닫혔으면 '목록 새로고침'을 누르고 다시 골라줘.")


def capture_mirror_window():
    """scrcpy 미러링 창 캡처."""
    info = pick_mirror_window_info(list_windows())
    return _capture_window_by_info(
        info, "미러링(scrcpy)",
        "scrcpy 미러링 창을 못 찾았어. scrcpy 미러링 창(기기 모델명 제목 또는 헬퍼가 실행한 창)이 "
        "떠 있는지 확인하거나, 전체 화면 캡처·스팀 게임 창을 대상으로 골라줘.")


def capture_full_screen():
    """전체 화면(주 모니터) 캡처. Windows 전용."""
    user32 = _user32()
    width = user32.GetSystemMetrics(0)   # SM_CXSCREEN
    height = user32.GetSystemMetrics(1)  # SM_CYSCREEN
    if width <= 0 or height <= 0:
        raise CaptureError("화면 크기를 못 읽었어.")
    bmp = _capture_rect_to_bmp(0, 0, width, height)
    return imaging.decode_bmp(bmp)


def default_capture_dir():
    """캡처 저장 기본 폴더 (사용자 그림 폴더 아래, 없으면 홈)."""
    pictures = os.path.join(os.path.expanduser("~"), "Pictures")
    base = pictures if os.path.isdir(pictures) else os.path.expanduser("~")
    return os.path.join(base, "lastorigin-helper-captures")


# ---------- ADB 직접 캡처 (읽기 전용, 최소화 시 폴백) ----------

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# 화면을 읽기만 하는 유일한 명령. 입력·조작 명령(input·tap 등)은 쓰지 않는다.
ADB_SCREENCAP_ARGS = ("exec-out", "screencap", "-p")
ADB_TIMEOUT = 6.0
ADB_MISSING_MESSAGE = (
    "ADB를 못 찾았어. scrcpy.exe와 같은 폴더에 adb.exe가 있는지 확인하거나, "
    "scrcpy 폴더를 PATH에 추가해줘."
)


def validate_adb_args(args):
    """ADB에 넘기는 인자가 읽기 전용 화면 캡처뿐인지 확인한다.

    허용: 정확히 ("exec-out", "screencap", "-p") 하나뿐.
    input·shell·tap·swipe 같은 조작 명령이 섞이면 ValueError.
    """
    values = tuple(str(a) for a in (args or ()))
    if values != ADB_SCREENCAP_ARGS:
        raise ValueError(
            "ADB는 화면 읽기 전용(exec-out screencap -p)만 허용해. "
            f"거부된 인자: {values!r}"
        )
    return values


def build_adb_command(adb_path, args=ADB_SCREENCAP_ARGS):
    """검증을 통과한 ADB 캡처 명령 목록."""
    if not adb_path or not isinstance(adb_path, str):
        raise ValueError("ADB 경로가 비어 있어.")
    return [adb_path] + list(validate_adb_args(args))


def find_adb_exe(scrcpy_path=""):
    """adb 실행 파일을 찾는다: scrcpy와 같은 폴더 → PATH 순서. 없으면 \"\"."""
    if isinstance(scrcpy_path, str) and scrcpy_path.strip():
        folder = os.path.dirname(os.path.abspath(scrcpy_path.strip()))
        for name in ("adb.exe", "adb"):
            candidate = os.path.join(folder, name)
            if os.path.isfile(candidate):
                return candidate
    for name in ("adb", "adb.exe"):
        found = shutil.which(name)
        if found and os.path.isfile(found):
            return found
    return ""


def _adb_error_message(detail, returncode=1):
    """adb 오류 출력을 화면에 보여줄 한국어 안내로 바꾼다."""
    text = (detail or "").strip()
    lowered = text.lower()
    if "more than one device" in lowered or "multiple devices" in lowered:
        return (
            "ADB에 기기가 여러 대 연결돼 있어. 폰 한 대만 USB로 연결하고 다시 시도해줘. "
            f"(adb: {text[:160]})")
    if "unauthorized" in lowered:
        return (
            "폰에서 USB 디버깅 허용을 아직 안 눌렀어. 폰 화면의 'USB 디버깅을 허용할까요?' "
            "창에서 '이 컴퓨터를 항상 허용'을 누른 뒤 다시 시도해줘.")
    if "offline" in lowered:
        return (
            "폰이 ADB offline 상태야. USB 케이블을 다시 꽂고 폰 잠금을 풀어준 뒤 다시 시도해줘.")
    if ("no devices" in lowered or "device not found" in lowered
            or "no emulators" in lowered
            or ("not found" in lowered and "device" in lowered)):
        return (
            "ADB에 연결된 기기가 없어. USB 케이블을 꽂고 폰의 USB 디버깅을 켜줘 "
            "(폰 USB 설정: 파일 전송).")
    if "daemon" in lowered or "cannot connect" in lowered:
        return (
            "ADB 서버에 연결하지 못했어. USB 케이블과 드라이버를 확인하고 다시 시도해줘. "
            f"({text[:160]})")
    if text:
        return f"ADB 캡처 실패 (코드 {returncode}): {text[:200]}"
    return f"ADB 캡처 실패 (코드 {returncode}). 폰 연결과 USB 디버깅 허용 상태를 확인해줘."


def capture_via_adb(adb_path, timeout=ADB_TIMEOUT, args=ADB_SCREENCAP_ARGS):
    """``adb exec-out screencap -p``로 폰 원본 PNG를 받아 PixelImage로 돌려준다.

    scrcpy 창이 최소화돼 있거나 창 캡처가 실패할 때의 폴백(읽기 전용).
    콘솔 창이 깜빡이지 않게 CREATE_NO_WINDOW를 주고, 실패는 CaptureError로 안내한다.
    """
    if not adb_path or not isinstance(adb_path, str) or not os.path.isfile(adb_path):
        raise CaptureError(ADB_MISSING_MESSAGE)
    try:
        cmd = build_adb_command(adb_path, args)
    except ValueError as exc:
        raise CaptureError(str(exc))
    kwargs = {"capture_output": True, "timeout": timeout}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, **kwargs)
    except subprocess.TimeoutExpired:
        raise CaptureError(
            f"ADB 캡처가 {timeout:g}초 안에 끝나지 않았어. "
            "폰 연결과 USB 디버깅 허용 상태를 확인해줘.")
    except OSError as exc:
        raise CaptureError(f"ADB를 실행하지 못했어: {exc}")
    stdout = proc.stdout if isinstance(proc.stdout, (bytes, bytearray)) else b""
    stderr = proc.stderr if isinstance(proc.stderr, (bytes, bytearray)) else b""
    if proc.returncode != 0 or bytes(stdout[:8]) != PNG_SIGNATURE:
        detail = (stderr or stdout).decode("utf-8", "replace")
        raise CaptureError(_adb_error_message(detail, proc.returncode))
    try:
        return imaging.decode_png_bytes(stdout)
    except imaging.ImageError as exc:
        raise CaptureError(f"ADB로 받은 화면을 읽지 못했어: {exc}")


def capture_mirror_smart(scrcpy_path="", allow_adb=True, windows=None,
                         window_capture=None, adb_capture=None, find_adb=None):
    """scrcpy 미러링 창 캡처 + 최소화/실패 시 ADB 직접 캡처 폴백.

    반환: (PixelImage, source_label)
    """
    window_capture = window_capture or capture_mirror_window
    adb_capture = adb_capture or capture_via_adb
    find_adb = find_adb or find_adb_exe

    window_error = None
    iconic = False
    if windows is not None:
        info = pick_mirror_window_info(windows)
        iconic = bool(info and info["iconic"])
    else:
        try:
            info = pick_mirror_window_info(list_windows())
            iconic = bool(info and info["iconic"])
        except CaptureError as exc:
            window_error = exc

    def adb_label(image):
        return f"폰 원본 직접 캡처 (ADB · {image.width}×{image.height})"

    if iconic and allow_adb:
        adb_path = find_adb(scrcpy_path)
        if adb_path:
            try:
                image = adb_capture(adb_path)
            except CaptureError as adb_exc:
                raise CaptureError(
                    f"미러링 창이 최소화돼 있고 ADB 직접 캡처도 실패했어. {adb_exc}")
            return image, adb_label(image)
        raise CaptureError(
            "미러링 창이 최소화돼 있어. 작업 표시줄에서 창을 복원하거나, "
            "scrcpy.exe와 같은 폴더(또는 PATH)에 adb.exe가 있는지 확인해줘 "
            "(캡처 탭의 '최소화 시 ADB 직접 캡처').")

    if window_error is None:
        try:
            image = window_capture()
            return image, "미러링 창"
        except CaptureError as exc:
            window_error = exc

    if allow_adb:
        adb_path = find_adb(scrcpy_path)
        if adb_path:
            try:
                image = adb_capture(adb_path)
                return image, adb_label(image)
            except CaptureError as adb_exc:
                window_error = CaptureError(
                    f"{window_error} / ADB 직접 캡처도 실패: {adb_exc}")
    raise window_error


def capture_auto(game_capture=None, phone_link_capture=None, scrcpy_path="",
                 allow_adb=True, windows=None, mirror_capture=None,
                 adb_capture=None, find_adb=None, full_capture=None):
    """자동 탐지: 게임 창 → 휴대폰과 연결 창 → scrcpy 미러링 → 전체 화면 순."""
    errors = []
    game_capture = game_capture or capture_game_window
    phone_link_capture = phone_link_capture or capture_phone_link_window
    try:
        return game_capture(), "PC 게임 창"
    except CaptureError as exc:
        errors.append(f"PC 게임 창: {exc}")
    try:
        return phone_link_capture(), "휴대폰과 연결 창"
    except CaptureError as exc:
        errors.append(f"휴대폰과 연결 창: {exc}")
    try:
        image, label = capture_mirror_smart(
            scrcpy_path, allow_adb=allow_adb, windows=windows,
            window_capture=mirror_capture, adb_capture=adb_capture,
            find_adb=find_adb)
        return image, label
    except CaptureError as exc:
        errors.append(f"미러링 창: {exc}")
    try:
        full_capture = full_capture or capture_full_screen
        return full_capture(), "전체 화면"
    except CaptureError as exc:
        errors.append(f"전체 화면: {exc}")
    raise CaptureError(
        "캡처할 창을 못 찾았어. 게임 창이나 휴대폰과 연결 창을 띄우거나, "
        "캡처 대상을 직접 골라줘. (" + " / ".join(errors) + ")")


def capture_target(target=TARGET_AUTO, scrcpy_path="", allow_adb=True,
                   windows=None, game_capture=None, mirror_capture=None,
                   adb_capture=None, find_adb=None, full_capture=None,
                   phone_link_capture=None, window_hwnd=0):
    """대상(자동 / 휴대폰과 연결 / 창 직접 고르기 / 게임 창 / scrcpy 미러링 / 전체 화면) 캡처.

    반환: (PixelImage, 라벨).
    """
    if target == TARGET_FULL:
        full_capture = full_capture or capture_full_screen
        return full_capture(), "전체 화면"
    if target == TARGET_PHONE_LINK:
        phone_link_capture = phone_link_capture or capture_phone_link_window
        return phone_link_capture(), "휴대폰과 연결 창"
    if target == TARGET_WINDOW:
        return capture_selected_window(window_hwnd, windows=windows), "선택한 창"
    if target == TARGET_SCRCPY:
        return capture_mirror_smart(
            scrcpy_path, allow_adb=allow_adb, windows=windows,
            window_capture=mirror_capture, adb_capture=adb_capture, find_adb=find_adb)
    if target == TARGET_AUTO:
        return capture_auto(
            game_capture=game_capture, phone_link_capture=phone_link_capture,
            scrcpy_path=scrcpy_path, allow_adb=allow_adb, windows=windows,
            mirror_capture=mirror_capture, adb_capture=adb_capture,
            find_adb=find_adb, full_capture=full_capture)
    game_capture = game_capture or capture_game_window
    image = game_capture()
    return image, "PC 게임 창"
