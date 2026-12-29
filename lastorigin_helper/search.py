"""빠른 검색 — 전투원·장비를 이름/등급/유형/역할/제조 시간/효과/획득처로 찾는다."""

from . import advisor, data, matching

KIND_ALL = "전체"
KIND_UNIT = "전투원"
KIND_EQUIP = "장비"
KINDS = (KIND_ALL, KIND_UNIT, KIND_EQUIP)


def _unit_haystack(unit):
    parts = [unit.get("name", ""), unit.get("short_name", ""), unit.get("alias", ""),
             unit.get("rarity", ""), unit.get("type", ""), unit.get("role", ""),
             unit.get("drop_summary", ""), unit.get("skill_summary", "")]
    for d in unit.get("drops") or []:
        parts.append(d.get("label", ""))
        parts.append(d.get("category", ""))
    for s in unit.get("skills") or []:
        parts.append(s.get("desc", ""))
        parts.append(s.get("label", ""))
    return matching.normalize(" ".join(parts))


def _equip_haystack(equip):
    parts = [equip.get("name", ""), equip.get("alias", ""), equip.get("full_key", ""),
             equip.get("rarity", ""), equip.get("type", ""), equip.get("desc", ""),
             equip.get("drop_summary", "")]
    for d in equip.get("drops") or []:
        parts.append(d.get("label", ""))
        parts.append(d.get("category", ""))
    return matching.normalize(" ".join(parts))


def _unit_sub(unit):
    bits = [unit.get("rarity", ""), unit.get("type", ""), unit.get("role", "")]
    if unit.get("craft_time"):
        bits.append(f"제조 {unit['craft_time']}")
    elif not unit.get("craftable"):
        bits.append("제조 불가")
    return " · ".join(b for b in bits if b)


def _equip_sub(equip):
    bits = [equip.get("rarity", ""), equip.get("type", "")]
    if equip.get("craft_time"):
        bits.append(f"제조 {equip['craft_time']}")
    elif not equip.get("craftable"):
        bits.append("제조 불가")
    if equip.get("alias"):
        bits.append(equip["alias"])
    return " · ".join(b for b in bits if b)


def _score(query_norm, name, haystack):
    """이름 정확 -> 이름 시작 -> 이름 포함 -> 본문 포함 순 점수."""
    name_norm = matching.normalize(name)
    if not query_norm:
        return 1
    if name_norm == query_norm:
        return 100
    if name_norm.startswith(query_norm):
        return 80
    if query_norm in name_norm:
        return 60
    if query_norm in haystack:
        return 30
    return 0


def _drop_matches(item, drop_filter):
    if not drop_filter:
        return True
    needle = matching.normalize(drop_filter)
    for d in item.get("drops") or []:
        hay = matching.normalize(f"{d.get('category', '')} {d.get('label', '')}")
        if needle in hay:
            return True
    return False


def search_all(query="", kind=KIND_ALL, rarity="", unit_type="", role="",
               craft_time="", drop="", limit=300):
    """검색 결과 목록. 각 항목: {"kind", "name", "sub", "score", "obj"}"""
    query_norm = matching.normalize(query)
    time_filter = (craft_time or "").strip()
    results = []

    if kind in (KIND_ALL, KIND_UNIT):
        for unit in data.UNITS:
            if rarity and unit.get("rarity") != rarity:
                continue
            if unit_type and unit.get("type") != unit_type:
                continue
            if role and unit.get("role") != role:
                continue
            if time_filter and unit.get("craft_time") != time_filter:
                continue
            if not _drop_matches(unit, drop):
                continue
            hay = _unit_haystack(unit)
            score = _score(query_norm, unit.get("name", ""), hay)
            if score:
                results.append({"kind": KIND_UNIT, "name": unit["name"],
                                "sub": _unit_sub(unit), "score": score, "obj": unit})

    if kind in (KIND_ALL, KIND_EQUIP):
        for equip in data.EQUIPS:
            if rarity and equip.get("rarity") != rarity:
                continue
            if unit_type or role:
                continue  # 유형·역할 필터는 전투원 전용
            if time_filter and equip.get("craft_time") != time_filter:
                continue
            if not _drop_matches(equip, drop):
                continue
            hay = _equip_haystack(equip)
            score = _score(query_norm, equip.get("name", ""), hay)
            alias_norm = matching.normalize(equip.get("alias", ""))
            if query_norm and alias_norm and query_norm in alias_norm:
                score = max(score, 70)
            if score:
                results.append({"kind": KIND_EQUIP, "name": equip["name"],
                                "sub": _equip_sub(equip), "score": score, "obj": equip})

    order = {KIND_UNIT: 0, KIND_EQUIP: 1}
    results.sort(key=lambda r: (-r["score"], order.get(r["kind"], 9),
                                -data.rarity_rank(r["obj"].get("rarity")), r["name"]))
    return results[:limit]


def detail_text(result):
    """검색 결과 하나의 상세 설명 줄 목록."""
    if result["kind"] == KIND_UNIT:
        return advisor.unit_lines(result["obj"])
    return advisor.equip_lines(result["obj"])
