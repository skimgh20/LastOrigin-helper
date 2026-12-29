"""설정 저장. 임시 파일에 쓴 뒤 교체하고 백업을 남긴다.

저장 중 프로그램이 죽어도 기존 파일이 깨지지 않고,
본 파일이 깨져 있으면 백업에서 복구한다.
"""

import json
import os
import re

MAX_SETTINGS_BYTES = 4 * 1024 * 1024


def save_json(path, obj):
    """원자적 저장 + .bak 백업. 성공하면 True."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    if os.path.exists(path):
        bak_tmp = path + ".bak.tmp"
        try:
            with open(path, "rb") as src:
                old = src.read(MAX_SETTINGS_BYTES + 1)
            # 깨진 본 파일로 멀쩡한 .bak를 덮지 않는다.
            try:
                parsed_old = json.loads(old.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                parsed_old = None
            if not isinstance(parsed_old, dict) or len(old) > MAX_SETTINGS_BYTES:
                raise ValueError("기존 파일이 깨져 있어 백업을 유지한다")
            with open(bak_tmp, "wb") as dst:
                dst.write(old)
                dst.flush()
                os.fsync(dst.fileno())
            os.replace(bak_tmp, path + ".bak")
        except (OSError, ValueError):
            try:
                os.unlink(bak_tmp)
            except OSError:
                pass
    try:
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def load_json(path, default):
    """본 파일 -> 백업 -> 기본값 순으로 읽는다."""
    for candidate in (path, path + ".bak"):
        try:
            with open(candidate, "rb") as f:
                raw = f.read(MAX_SETTINGS_BYTES + 1)
            if len(raw) > MAX_SETTINGS_BYTES:
                continue
            value = json.loads(raw.decode("utf-8"))
            if isinstance(value, dict):
                return value
        except (OSError, ValueError):
            continue
    return dict(default)


AUTO_SPEEDS = ("x3", "x5")
SETTINGS_VERSION = 2
TARGETS = ("auto", "phone_link", "window", "game", "scrcpy", "full")
AUTO_MATERIALS = ("", "resources", "circuit", "red_chip", "blue_chip",
                  "normal_parts", "normal_module", "advanced_parts",
                  "advanced_module", "special_module", "alloy", "gene_seed",
                  "jeoljak")


def normalize_settings(raw):
    """설정 dict를 앱이 기대하는 모양으로 정리한다."""
    raw = raw if isinstance(raw, dict) else {}
    version = raw.get("settings_version") if isinstance(raw.get("settings_version"), int) else 1
    target = raw.get("target")
    if target not in TARGETS:
        target = "auto"
    elif version < SETTINGS_VERSION and target == "game":
        # v0.1.0의 기본값 'game'은 새 기본값 '자동 탐지'로 옮긴다(저장된 값이 옛 기본값뿐이라서).
        target = "auto"
    speed = raw.get("auto_speed") if raw.get("auto_speed") in AUTO_SPEEDS else "x3"
    material = raw.get("auto_material") if raw.get("auto_material") in AUTO_MATERIALS else ""
    tab = raw.get("tab") if isinstance(raw.get("tab"), int) and 0 <= raw.get("tab") <= 9 else 0
    window_hwnd = raw.get("window_hwnd")
    if isinstance(window_hwnd, bool) or not isinstance(window_hwnd, int) or window_hwnd < 0:
        window_hwnd = 0
    window_title = raw.get("window_title") if isinstance(raw.get("window_title"), str) else ""
    return {
        "target": target,
        "adb_capture": raw.get("adb_capture") is not False,
        "topmost": raw.get("topmost") is not False,
        "scrcpy_path": raw.get("scrcpy_path", "") if isinstance(raw.get("scrcpy_path"), str) else "",
        "geometry": sanitize_geometry(raw.get("geometry")),
        "tab": tab,
        "auto_speed": speed,
        "auto_material": material,
        "window_hwnd": window_hwnd,
        "window_title": window_title,
        "settings_version": SETTINGS_VERSION,
    }


_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+[+-]\d+)?$")
DEFAULT_GEOMETRY = "1000x840"
MIN_WINDOW_WIDTH = 560
MIN_WINDOW_HEIGHT = 560


def sanitize_geometry(value, default=DEFAULT_GEOMETRY):
    """저장된 창 크기 검사. 미니 모드 크기처럼 너무 작으면 기본값으로."""
    if not isinstance(value, str):
        return default
    match = _GEOMETRY_RE.match(value.strip())
    if not match:
        return default
    width, height = int(match.group(1)), int(match.group(2))
    if width < MIN_WINDOW_WIDTH or height < MIN_WINDOW_HEIGHT:
        return default
    return value.strip()


def geometry_for_save(current, mini_mode=False, normal_geometry=None,
                      previous=None):
    """설정에 저장할 창 크기. 미니 모드 크기는 저장하지 않는다."""
    if mini_mode:
        return sanitize_geometry(normal_geometry or previous)
    return sanitize_geometry(current)


# ---------------------------------------------------------------------------
# 가이드 탭 — 오늘의 일일 숙제 체크 상태 (별도 파일에 저장)
# ---------------------------------------------------------------------------
GUIDE_STATE_VERSION = 1
GUIDE_STATE_FILENAME = "lastorigin-helper-guide.json"


def normalize_guide_state(raw, valid_ids=None):
    """가이드 체크 상태 dict를 앱이 기대하는 모양으로 정리한다.

    {"version": 1, "date": "YYYY-MM-DD"(= 오전 9시 KST 기준 날짜 키), "checked": [id, ...]}
    """
    raw = raw if isinstance(raw, dict) else {}
    date = raw.get("date") if isinstance(raw.get("date"), str) else ""
    checked = raw.get("checked")
    out = []
    allowed = set(valid_ids) if valid_ids is not None else None
    if isinstance(checked, list):
        for item in checked:
            if not isinstance(item, str) or not item or item in out:
                continue
            if allowed is not None and item not in allowed:
                continue
            out.append(item)
    return {"version": GUIDE_STATE_VERSION, "date": date, "checked": out}


def load_guide_state(path, today, valid_ids=None):
    """저장된 체크 상태를 읽는다.

    저장돼 있는 날짜 키가 today(오전 9시 KST 기준)와 다르면 그 사이 초기화 시각을 지난
    것이므로 빈 목록을 돌려준다.
    """
    state = normalize_guide_state(load_json(path, {}), valid_ids)
    if state["date"] != today:
        return {"version": GUIDE_STATE_VERSION, "date": today, "checked": []}
    return state


def save_guide_state(path, today, checked, valid_ids=None):
    """가이드 체크 상태를 저장한다. 성공하면 정리된 state를 돌려준다."""
    state = normalize_guide_state({"date": today, "checked": list(checked or [])}, valid_ids)
    state["date"] = today if isinstance(today, str) else ""
    save_json(path, state)
    return state
