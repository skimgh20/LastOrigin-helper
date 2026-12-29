"""라스트 오리진 데이터 — lastorigin_helper/data/lastorigin_data.json에서 불러온다.

출처(조회일 2026-12-29, 사이트 빌드 13255 / 2026-12-21 기준)
- https://lo.swaytwig.com/ (멸망 전의 전술 교본) — 전투원 254, 장비 487, 획득처·스킬 설명
- https://arca.live/b/lastorigin/150530563 (자율 전투 가이드 2025)
- https://arca.live/b/lastorigin/120070036 (실전압축 뉴비공략)
- 제조식: 나무위키/미러, 아카라이브 기출 제조식 글 (JSON manufacturing.sources)

데이터는 JSON 한 파일에 모여 있고, JSON이 없거나 못 읽으면 data_bundle.py에
심어 둔 같은 내용으로 폴백해 시작이 죽지 않게 한다.
"""

import json
import os
import sys

from . import data_bundle, guide_bundle, validation

DATA_FILENAME = "lastorigin_data.json"
GUIDE_FILENAME = "beginner_guide.json"
DATA_SUBDIR = "data"

RARITY_ORDER = {"SSS": 6, "SS": 5, "S": 4, "A": 3, "B": 2}
RARITY_FILTERS = ["전체", "SSS", "SS", "S", "A", "B"]
UNIT_TYPES = ["경장형", "중장형", "기동형"]
UNIT_ROLES = ["공격기", "보호기", "지원기"]
EQUIP_TYPES = ["칩", "OS", "보조장비"]


def resolve_data_path():
    """번들(또는 PyInstaller _MEIPASS) 안의 lastorigin_data.json 경로."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_path = os.path.join(
            sys._MEIPASS, "lastorigin_helper", DATA_SUBDIR, DATA_FILENAME
        )
        if os.path.isfile(frozen_path):
            return frozen_path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        DATA_SUBDIR, DATA_FILENAME)


BUNDLED_DATA_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), DATA_SUBDIR, DATA_FILENAME
)


def _embedded_payload():
    payload = json.loads(data_bundle.DATA_JSON)
    if not isinstance(payload, dict):
        raise ValueError("data_bundle.py 최상위 값이 객체가 아니야.")
    return payload


def load_payload(path=None):
    """JSON 파일을 읽어 dict로 돌려준다.

    기본 경로의 JSON이 없거나 못 읽거나 스키마 검사를 통과하지 못하면
    data_bundle.py의 같은 내용으로 폴백한다. 경로를 직접 준 경우 오류를 그대로 던진다.
    """
    target = path or resolve_data_path()
    try:
        with open(target, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        if path is not None:
            raise
        return _embedded_payload()
    if not isinstance(payload, dict):
        if path is not None:
            raise ValueError("lastorigin_data.json 최상위 값이 객체가 아니야.")
        return _embedded_payload()
    if path is None and validation.validate_payload(payload):
        return _embedded_payload()
    return payload


GAME_DATA = load_payload()

# ---------- 뉴비·복귀 가이드 (가이드 탭 정적 데이터) ----------
def resolve_guide_path():
    """번들(또는 PyInstaller _MEIPASS) 안의 beginner_guide.json 경로."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        frozen_path = os.path.join(
            sys._MEIPASS, "lastorigin_helper", DATA_SUBDIR, GUIDE_FILENAME
        )
        if os.path.isfile(frozen_path):
            return frozen_path
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        DATA_SUBDIR, GUIDE_FILENAME)


def _embedded_guide():
    payload = json.loads(guide_bundle.GUIDE_JSON)
    if not isinstance(payload, dict):
        raise ValueError("guide_bundle.py 최상위 값이 객체가 아니야.")
    return payload


def load_guide_payload(path=None):
    """beginner_guide.json 을 읽어 dict로 돌려준다.

    기본 경로의 JSON이 없거나 못 읽거나 검사를 통과하지 못하면
    guide_bundle.py의 같은 내용으로 폴백한다(EXE에는 JSON 파일이 안 들어가므로 이 폴백을 탄다).
    경로를 직접 준 경우 오류를 그대로 던진다.
    """
    target = path or resolve_guide_path()
    try:
        with open(target, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        if path is not None:
            raise
        return _embedded_guide()
    if not isinstance(payload, dict):
        if path is not None:
            raise ValueError("beginner_guide.json 최상위 값이 객체가 아니야.")
        return _embedded_guide()
    if path is None and validation.validate_guide(payload):
        return _embedded_guide()
    return payload


BEGINNER_GUIDE = load_guide_payload()

# ---------- 메타 ----------
SCHEMA_VERSION = GAME_DATA.get("schema_version", 1)
DATA_DATE = GAME_DATA.get("data_date", "")
DATA_DATE_LABEL = GAME_DATA.get("data_date_label", "")
COLLECTED_AT = GAME_DATA.get("collected_at", "")
SOURCES = list(GAME_DATA.get("sources", []))
UNVERIFIED = list(GAME_DATA.get("unverified", []))
STATS = dict(GAME_DATA.get("stats", {}))

# ---------- 전투원 ----------
UNITS = [dict(u) for u in GAME_DATA.get("units", [])]
UNIT_BY_UID = {u["uid"]: u for u in UNITS}
UNIT_BY_NAME = {u["name"]: u for u in UNITS}
UNIT_NAMES = [u["name"] for u in UNITS]

# ---------- 장비 ----------
EQUIPS = [dict(e) for e in GAME_DATA.get("equips", [])]
EQUIP_BY_KEY = {e["full_key"]: e for e in EQUIPS}
EQUIP_BY_NAME = {e["name"]: e for e in EQUIPS}
EQUIP_NAMES = [e["name"] for e in EQUIPS]
EQUIP_ALIAS_TO_NAME = {}
for _e in EQUIPS:
    for _alias in (_e.get("alias") or "").split(","):
        _alias = _alias.strip()
        if _alias and _alias not in EQUIP_BY_NAME:
            EQUIP_ALIAS_TO_NAME.setdefault(_alias, _e["name"])
EQUIP_ALIAS_NAMES = list(EQUIP_ALIAS_TO_NAME)

# ---------- 제조 시간 인덱스 ----------
CRAFT_UNITS = {}
CRAFT_EQUIPS = {}
for _u in UNITS:
    if _u.get("craft_time"):
        CRAFT_UNITS.setdefault(_u["craft_time"], []).append(_u)
for _eq in EQUIPS:
    if _eq.get("craft_time"):
        CRAFT_EQUIPS.setdefault(_eq["craft_time"], []).append(_eq)
CRAFT_TIMES = sorted(set(CRAFT_UNITS) | set(CRAFT_EQUIPS))

# ---------- 제조식·자율전투 ----------
MANUFACTURING = dict(GAME_DATA.get("manufacturing", {}))
AUTONOMOUS = dict(GAME_DATA.get("autonomous", {}))
AUTO_COLUMNS = [
    ("resources", "부영전(부품·영양·전력 평균)"),
    ("circuit", "회로"),
    ("red_chip", "빨칩"),
    ("blue_chip", "파칩"),
    ("normal_parts", "일반 부품"),
    ("normal_module", "일반 모듈"),
    ("advanced_parts", "고급 부품"),
    ("advanced_module", "고급 모듈"),
    ("special_module", "특수 모듈"),
    ("alloy", "합금"),
    ("gene_seed", "유전자 씨앗"),
]
AUTO_IDX100 = {
    "resources": 5000, "circuit": 143, "red_chip": 100, "blue_chip": 12,
    "normal_parts": 140, "normal_module": 140, "advanced_parts": 42,
    "advanced_module": 42, "special_module": 42, "alloy": 70, "gene_seed": 125,
}
AUTO_SPEEDS = ["전체", "x3", "x5"]
AUTO_MATERIAL_KEYS = ["전체"] + [k for k, _label in AUTO_COLUMNS] + ["jeoljak"]
AUTO_MATERIAL_LABELS = dict(AUTO_COLUMNS)
AUTO_MATERIAL_LABELS["jeoljak"] = "쫄작 경험치"


def rarity_rank(rarity):
    return RARITY_ORDER.get(str(rarity), 0)


def sort_units(items):
    """등급 높은 순 -> 이름. 후보 목록 정렬용."""
    return sorted(items, key=lambda u: (-rarity_rank(u.get("rarity")), u.get("name", "")))


def sort_equips(items):
    return sorted(items, key=lambda e: (-rarity_rank(e.get("rarity")),
                                        e.get("type", ""), e.get("name", "")))


def units_for_time(hhmm):
    return sort_units(CRAFT_UNITS.get(hhmm, []))


def equips_for_time(hhmm):
    return sort_equips(CRAFT_EQUIPS.get(hhmm, []))


def unit_sub(unit):
    bits = [unit.get("rarity", ""), unit.get("type", ""), unit.get("role", "")]
    body = unit.get("body")
    if body == "AGS":
        bits.append("AGS")
    return " · ".join(b for b in bits if b)


def equip_sub(equip):
    bits = [equip.get("rarity", ""), equip.get("type", "")]
    if equip.get("alias"):
        bits.append(f"별칭 {equip['alias']}")
    return " · ".join(b for b in bits if b)
