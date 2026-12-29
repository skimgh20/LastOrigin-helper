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


GUIDE_REQUIRED_KEYS = ("schema_version", "title", "updated", "sources", "daily_reset",
                       "sections", "daily_checklist")
GUIDE_URL_RE = re.compile(r"^https?://\S+$")


def validate_guide(payload):
    """beginner_guide.json(가이드 탭 데이터) 무결성 검사."""
    errors = []
    if not isinstance(payload, dict):
        return ["가이드 최상위 값이 객체가 아니야."]
    for key in GUIDE_REQUIRED_KEYS:
        if key not in payload:
            errors.append(f"가이드 필수 키 누락: {key}")
    if errors:
        return errors
    if not isinstance(payload.get("schema_version"), int):
        errors.append("가이드 schema_version은 정수여야 해.")
    for key in ("title", "updated"):
        if not _is_text(payload.get(key)):
            errors.append(f"가이드 {key}가 비어 있어.")

    source_keys = set()
    sources = payload.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("가이드 sources가 비어 있어.")
    else:
        for i, src in enumerate(sources):
            tag = f"가이드 sources[{i}]"
            if not isinstance(src, dict):
                errors.append(f"{tag}: 객체가 아니야.")
                continue
            key = src.get("key", "")
            if not _is_text(key):
                errors.append(f"{tag}: key가 비어 있어.")
            elif key in source_keys:
                errors.append(f"{tag}: key 중복 '{key}'")
            source_keys.add(key)
            if not _is_text(src.get("name", "")):
                errors.append(f"{tag}: name이 비어 있어.")
            url = src.get("url", "")
            if not isinstance(url, str) or not GUIDE_URL_RE.match(url):
                errors.append(f"{tag}: url이 http(s) 주소가 아니야 ({url!r})")

    reset = payload.get("daily_reset")
    if not isinstance(reset, dict):
        errors.append("가이드 daily_reset이 객체가 아니야.")
    else:
        hour = reset.get("hour")
        if not isinstance(hour, int) or isinstance(hour, bool) or not 0 <= hour <= 23:
            errors.append("가이드 daily_reset.hour가 0~23 정수가 아니야.")
        if not _is_text(reset.get("timezone", "")):
            errors.append("가이드 daily_reset.timezone이 비어 있어.")

    sections = payload.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append("가이드 sections가 비어 있어.")
    else:
        seen_section_keys = set()
        chips = []
        for i, sec in enumerate(sections):
            tag = f"가이드 sections[{i}]"
            if not isinstance(sec, dict):
                errors.append(f"{tag}: 객체가 아니야.")
                continue
            key = sec.get("key", "")
            if not _is_text(key):
                errors.append(f"{tag}: key가 비어 있어.")
            elif key in seen_section_keys:
                errors.append(f"{tag}: key 중복 '{key}'")
            seen_section_keys.add(key)
            for field in ("chip", "title"):
                if not _is_text(sec.get(field, "")):
                    errors.append(f"{tag} '{key}': {field}가 비어 있어.")
            if _is_text(sec.get("chip", "")):
                if sec["chip"] in chips:
                    errors.append(f"{tag}: chip 중복 '{sec['chip']}'")
                chips.append(sec["chip"])
            items = sec.get("items")
            if not isinstance(items, list) or not items:
                errors.append(f"{tag} '{key}': items가 비어 있어.")
            else:
                for j, item in enumerate(items):
                    if not isinstance(item, dict):
                        errors.append(f"{tag} '{key}' items[{j}]: 객체가 아니야.")
                        continue
                    if not _is_text(item.get("head", "")):
                        errors.append(f"{tag} '{key}' items[{j}]: head가 비어 있어.")
                    if not _is_text(item.get("text", "")):
                        errors.append(f"{tag} '{key}' items[{j}]: text가 비어 있어.")
            refs = sec.get("source_keys")
            if not isinstance(refs, list) or not refs:
                errors.append(f"{tag} '{key}': source_keys가 비어 있어.")
            else:
                for ref in refs:
                    if ref not in source_keys:
                        errors.append(f"{tag} '{key}': 모르는 source_key {ref!r}")

    checklist = payload.get("daily_checklist")
    if not isinstance(checklist, list) or not checklist:
        errors.append("가이드 daily_checklist가 비어 있어.")
    else:
        seen_ids = set()
        for i, item in enumerate(checklist):
            tag = f"가이드 daily_checklist[{i}]"
            if not isinstance(item, dict):
                errors.append(f"{tag}: 객체가 아니야.")
                continue
            cid = item.get("id", "")
            if not _is_text(cid):
                errors.append(f"{tag}: id가 비어 있어.")
            elif cid in seen_ids:
                errors.append(f"{tag}: id 중복 '{cid}'")
            seen_ids.add(cid)
            for field in ("name", "goal"):
                if not _is_text(item.get(field, "")):
                    errors.append(f"{tag}: {field}가 비어 있어.")
    return errors
