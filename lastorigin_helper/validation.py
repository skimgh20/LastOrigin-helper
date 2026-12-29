"""lastorigin_data.json 스키마·중복·참조 무결성 검증.

반환은 오류 메시지 목록(빈 목록이면 통과). data.load_payload와
scripts/validate_data.py, tests/test_data.py가 함께 쓴다.
"""

import re

REQUIRED_KEYS = ("schema_version", "data_date", "collected_at", "sources",
                 "unverified", "units", "equips", "manufacturing", "autonomous", "stats")
VALID_RARITY = {"B", "A", "S", "SS", "SSS"}
VALID_UNIT_TYPE = {"경장형", "중장형", "기동형"}
VALID_UNIT_ROLE = {"공격기", "보호기", "지원기"}
VALID_UNIT_BODY = {"바이오로이드", "AGS"}
VALID_EQUIP_TYPE = {"칩", "OS", "보조장비"}
TIME_RE = re.compile(r"^\d{2}:\d{2}$")
AUTO_INDEX_KEYS = {"resources", "circuit", "red_chip", "blue_chip", "normal_parts",
                   "normal_module", "advanced_parts", "advanced_module",
                   "special_module", "alloy", "gene_seed"}


def _is_text(value, min_len=1):
    return isinstance(value, str) and len(value.strip()) >= min_len


def _check_time(value):
    if value is None:
        return True
    if not isinstance(value, str) or not TIME_RE.match(value):
        return False
    hh, mm = int(value[:2]), int(value[3:])
    return 0 <= hh <= 99 and 0 <= mm <= 59


def validate_payload(payload):
    """검증 오류 목록을 돌려준다. 비어 있으면 통과."""
    errors = []
    if not isinstance(payload, dict):
        return ["최상위 값이 객체가 아니야."]

    for key in REQUIRED_KEYS:
        if key not in payload:
            errors.append(f"필수 키 누락: {key}")
    if errors:
        return errors

    if not isinstance(payload.get("schema_version"), int):
        errors.append("schema_version은 정수여야 해.")
    for key in ("data_date", "collected_at"):
        if not _is_text(payload.get(key)):
            errors.append(f"{key}가 비어 있어.")
    if not isinstance(payload.get("sources"), list) or not payload["sources"]:
        errors.append("sources가 비어 있어.")
    else:
        for i, src in enumerate(payload["sources"]):
            if not isinstance(src, dict) or not _is_text(src.get("url", "")):
                errors.append(f"sources[{i}]: url이 없어.")
    if not isinstance(payload.get("unverified"), list) or not payload["unverified"]:
        errors.append("unverified가 비어 있어. 미확인 범위를 적어야 해.")

    # ---------- 전투원 ----------
    units = payload.get("units")
    if not isinstance(units, list) or not units:
        return errors + ["units가 비어 있어."]
    seen_uid, seen_names = set(), set()
    for i, u in enumerate(units):
        tag = f"units[{i}]"
        if not isinstance(u, dict):
            errors.append(f"{tag}: 객체가 아니야.")
            continue
        uid = u.get("uid", "")
        name = u.get("name", "")
        if not _is_text(uid):
            errors.append(f"{tag}: uid가 비어 있어.")
        elif uid in seen_uid:
            errors.append(f"{tag}: uid 중복 '{uid}'")
        seen_uid.add(uid)
        if not _is_text(name):
            errors.append(f"{tag}: 이름이 비어 있어.")
        elif name in seen_names:
            errors.append(f"{tag}: 이름 중복 '{name}'")
        seen_names.add(name)
        if u.get("rarity") not in VALID_RARITY:
            errors.append(f"{tag} '{name}': 등급이 이상해 ({u.get('rarity')!r})")
        if u.get("type") not in VALID_UNIT_TYPE:
            errors.append(f"{tag} '{name}': 유형이 이상해 ({u.get('type')!r})")
        if u.get("role") not in VALID_UNIT_ROLE:
            errors.append(f"{tag} '{name}': 역할이 이상해 ({u.get('role')!r})")
        if u.get("body") not in VALID_UNIT_BODY:
            errors.append(f"{tag} '{name}': 신체 유형이 이상해 ({u.get('body')!r})")
        if not _check_time(u.get("craft_time")):
            errors.append(f"{tag} '{name}': 제조 시간 형식 오류 ({u.get('craft_time')!r})")
        craft = u.get("craft_seconds")
        if craft is not None and (not isinstance(craft, int) or craft <= 0):
            errors.append(f"{tag} '{name}': craft_seconds 오류")
        if craft and not u.get("craft_time"):
            errors.append(f"{tag} '{name}': craft_seconds가 있는데 craft_time이 없어.")
        skills = u.get("skills")
        if not isinstance(skills, list):
            errors.append(f"{tag} '{name}': skills가 목록이 아니야.")
        drops = u.get("drops")
        if not isinstance(drops, list):
            errors.append(f"{tag} '{name}': drops가 목록이 아니야.")
        else:
            for j, d in enumerate(drops):
                if not isinstance(d, dict) or not _is_text(d.get("category", "")) \
                        or not _is_text(d.get("label", "")):
                    errors.append(f"{tag} '{name}' drops[{j}]: category/label 누락")
        cost = u.get("sortie_cost")
        if cost is not None:
            if not isinstance(cost, dict) or "link0" not in cost or "link5" not in cost:
                errors.append(f"{tag} '{name}': sortie_cost 구조 오류")
            else:
                for part in ("link0", "link5"):
                    vals = cost.get(part) or {}
                    if not all(isinstance(vals.get(k), int) and vals.get(k) >= 0
                               for k in ("metal", "nutrient", "power")):
                        errors.append(f"{tag} '{name}': sortie_cost.{part} 값 오류")

    # ---------- 장비 ----------
    equips = payload.get("equips")
    if not isinstance(equips, list) or not equips:
        return errors + ["equips가 비어 있어."]
    seen_keys, seen_eq_names = set(), set()
    for i, e in enumerate(equips):
        tag = f"equips[{i}]"
        if not isinstance(e, dict):
            errors.append(f"{tag}: 객체가 아니야.")
            continue
        fk = e.get("full_key", "")
        name = e.get("name", "")
        if not _is_text(fk):
            errors.append(f"{tag}: full_key가 비어 있어.")
        elif fk in seen_keys:
            errors.append(f"{tag}: full_key 중복 '{fk}'")
        seen_keys.add(fk)
        if not _is_text(name):
            errors.append(f"{tag}: 이름이 비어 있어.")
        elif name in seen_eq_names:
            errors.append(f"{tag}: 이름 중복 '{name}'")
        seen_eq_names.add(name)
        if e.get("rarity") not in VALID_RARITY:
            errors.append(f"{tag} '{name}': 등급이 이상해 ({e.get('rarity')!r})")
        if e.get("type") not in VALID_EQUIP_TYPE:
            errors.append(f"{tag} '{name}': 분류가 이상해 ({e.get('type')!r})")
        if not _check_time(e.get("craft_time")):
            errors.append(f"{tag} '{name}': 제조 시간 형식 오류 ({e.get('craft_time')!r})")
        craft = e.get("craft_seconds")
        if craft is not None and (not isinstance(craft, int) or craft <= 0):
            errors.append(f"{tag} '{name}': craft_seconds 오류")
        if not isinstance(e.get("drops"), list):
            errors.append(f"{tag} '{name}': drops가 목록이 아니야.")

    # ---------- 제조식 ----------
    mfg = payload.get("manufacturing")
    if not isinstance(mfg, dict):
        errors.append("manufacturing이 객체가 아니야.")
    else:
        if not _is_text(mfg.get("disclaimer", "")):
            errors.append("manufacturing.disclaimer가 비어 있어.")
        for section in ("normal", "special", "equipment"):
            sec = mfg.get(section)
            if not isinstance(sec, dict) or not isinstance(sec.get("recipes"), list) \
                    or not sec.get("recipes"):
                errors.append(f"manufacturing.{section}.recipes가 비어 있어.")
                continue
            for j, r in enumerate(sec["recipes"]):
                if not isinstance(r, dict) or not _is_text(r.get("name", "")):
                    errors.append(f"manufacturing.{section}.recipes[{j}]: 이름 누락")
                    continue
                for key in ("parts", "nutrition", "power"):
                    val = r.get(key)
                    if not isinstance(val, int) or val <= 0:
                        errors.append(f"manufacturing.{section}.recipes[{j}] '{r.get('name')}': {key} 값 오류")

    # ---------- 자율 전투 ----------
    auto = payload.get("autonomous")
    if not isinstance(auto, dict):
        errors.append("autonomous가 객체가 아니야.")
    else:
        base = auto.get("base_by_speed")
        if not isinstance(base, dict) or "x3" not in base or "x5" not in base:
            errors.append("autonomous.base_by_speed에 x3/x5가 있어야 해.")
        rows = auto.get("stage_index_rows")
        if not isinstance(rows, list) or not rows:
            errors.append("autonomous.stage_index_rows가 비어 있어.")
        else:
            for i, row in enumerate(rows):
                if not isinstance(row, dict) or not _is_text(row.get("stage", "")):
                    errors.append(f"autonomous.stage_index_rows[{i}]: stage 누락")
                    continue
                idx = row.get("index")
                if not isinstance(idx, dict) or not idx:
                    errors.append(f"autonomous.stage_index_rows[{i}] '{row['stage']}': index가 비어 있어.")
                    continue
                for k, v in idx.items():
                    if k not in AUTO_INDEX_KEYS:
                        errors.append(f"autonomous.stage_index_rows[{i}]: 모르는 재료 키 {k!r}")
                    if not isinstance(v, int) or v < 0:
                        errors.append(f"autonomous.stage_index_rows[{i}]: {k} 값 오류")
        combos = auto.get("beggar_combos")
        if not isinstance(combos, list) or not combos:
            errors.append("autonomous.beggar_combos가 비어 있어.")

    # ---------- 통계 일치 ----------
    stats = payload.get("stats")
    if isinstance(stats, dict):
        checks = (("units_total", len(units)), ("equips_total", len(equips)),
                  ("auto_stage_rows", len(auto.get("stage_index_rows") or []))
                  if isinstance(auto, dict) else None)
        for key, actual in checks:
            if actual is not None and stats.get(key) not in (None, actual):
                errors.append(f"stats.{key}가 실제 개수와 달라.")
    return errors
