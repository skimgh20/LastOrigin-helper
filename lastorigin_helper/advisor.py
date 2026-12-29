"""라스트 오리진 인식 보조 — OCR 텍스트에서 전투원·장비·제조 시간을 찾아 정보를 보여준다.

판단·추천 프로그램이 아니라 정보 조회 도구다.
- 전투원 이름을 잡으면: 등급·유형/역할·출격 비용·제조 시간·획득처·핵심 스킬 설명.
- 장비 이름을 잡으면: 등급·분류·효과·제조 시간·획득처.
- 제조 시간(HH:MM)을 잡으면: 그 시간에 나올 수 있는 전투원·장비 후보 전부.

모든 내용은 lastorigin_data.json에 실제로 있는 값만 쓴다. 없는 이름은 미확인으로 돌려준다.
"""

from . import data, matching


def _cost_text(cost):
    if not cost:
        return "출격 비용 정보 없음"
    parts = cost.get("link0") or {}
    return f"부품 {parts.get('metal', 0)} · 영양 {parts.get('nutrient', 0)} · 전력 {parts.get('power', 0)}"


def _cost_max_text(cost):
    if not cost:
        return ""
    parts = cost.get("link5") or {}
    text = f"부품 {parts.get('metal', 0)} · 영양 {parts.get('nutrient', 0)} · 전력 {parts.get('power', 0)}"
    if cost.get("full_link_discount"):
        text += f" (풀링크 비용 -{cost['full_link_discount']}%)"
    return text


def _short(text, limit=110):
    flat = " ".join(str(text or "").split())
    if len(flat) <= limit:
        return flat
    return flat[:limit].rstrip() + "…"


def _drop_lines(unit_or_equip, max_items=16):
    drops = unit_or_equip.get("drops") or []
    if not drops:
        return ["획득처 정보 없음 (미확인 — 사이트에 등록된 획득처가 없음)"]
    by_cat = {}
    order = []
    for d in drops:
        cat = d.get("category", "기타")
        if cat not in by_cat:
            by_cat[cat] = []
            order.append(cat)
        by_cat[cat].append(d.get("label", ""))
    lines = []
    shown = 0
    for cat in order:
        labels = by_cat[cat]
        for label in labels:
            if shown >= max_items:
                break
            lines.append(f"    - {cat}: {label}")
            shown += 1
        if shown >= max_items:
            remaining = sum(len(v) for v in by_cat.values()) - shown
            if remaining > 0:
                lines.append(f"    … 그 밖 {remaining}곳 (도감 탭에서 전체 획득처를 볼 수 있어)")
            break
    return lines


# ---------- 항목 ----------

def unit_lines(unit):
    lines = [
        f"[전투원] {unit['name']} ({unit.get('uid', '')}) — {data.unit_sub(unit)}",
    ]
    if unit.get("short_name") and unit["short_name"] != unit["name"]:
        lines.append(f"  짧은 이름: {unit['short_name']}")
    if unit.get("craftable") and unit.get("craft_time"):
        lines.append(f"  제조 시간: {unit['craft_time']} (제조 가능)")
    else:
        lines.append("  제조 시간: 없음 (제조 불가 — 한정/일회성 획득)")
    cost = unit.get("sortie_cost")
    lines.append(f"  출격 비용(링크 0): {_cost_text(cost)}")
    if cost:
        lines.append(f"  출격 비용(풀링크 5): {_cost_max_text(cost)}")
    if unit.get("release_date"):
        lines.append(f"  출시일: {unit['release_date']}")
    lines.append(f"  획득처: {unit.get('drop_summary') or '정보 없음'}")
    lines.extend(_drop_lines(unit))
    skills = unit.get("skills") or []
    lines.append("")
    lines.append("[스킬]")
    if not skills:
        lines.append("  스킬 설명 정보 없음 (미확인)")
    for s in skills:
        lines.append(f"  · {s.get('label', '스킬')}: {s.get('desc') or '(설명 없음)'}")
    return lines


def equip_lines(equip):
    lines = [
        f"[장비] {equip['name']} ({equip.get('full_key', '')}) — {data.equip_sub(equip)}",
    ]
    if equip.get("craftable") and equip.get("craft_time"):
        lines.append(f"  제조 시간: {equip['craft_time']} (제조 가능)")
    else:
        lines.append("  제조 시간: 없음 (제조 불가)")
    lines.append(f"  효과: {equip.get('desc') or '(효과 설명 없음)'}")
    lines.append(f"  획득처: {equip.get('drop_summary') or '정보 없음'}")
    lines.extend(_drop_lines(equip, max_items=8))
    return lines


def time_lines(hhmm):
    units = data.units_for_time(hhmm)
    equips = data.equips_for_time(hhmm)
    lines = [f"[제조 시간 {hhmm}] 후보 전투원 {len(units)}종 · 후보 장비 {len(equips)}종 (전부 표시)"]
    if not units and not equips:
        lines.append("  이 시간에 나오는 전투원·장비가 데이터에 없어 (미확인).")
        lines.append("  시간 표기(예: 01:50)가 실제로 맞는지 확인해줘.")
        return lines
    if units:
        lines.append("")
        lines.append(f"■ 전투원 후보 ({len(units)})")
        for u in units:
            cost = _cost_text(u.get("sortie_cost"))
            lines.append(f"  · {u['name']} — {data.unit_sub(u)} · {u['craft_time']} · {cost}")
    if equips:
        lines.append("")
        lines.append(f"■ 장비 후보 ({len(equips)})")
        for e in equips:
            desc = _short(e.get("desc", ""), 70)
            alias = f" [{e['alias']}]" if e.get("alias") else ""
            lines.append(f"  · {e['name']}{alias} — {e.get('rarity', '')} {e.get('type', '')}"
                         f" · {e.get('craft_time', '')}" + (f" · {desc}" if desc else ""))
    lines.append("")
    lines.append("※ 제조 시간은 확률 후보야. 같은 시간에 여러 전투원·장비가 나올 수 있어.")
    return lines


def time_entry(hhmm):
    units = data.units_for_time(hhmm)
    equips = data.equips_for_time(hhmm)
    unit_names = ", ".join(u["name"] for u in units[:4])
    if len(units) > 4:
        unit_names += f" 외 {len(units) - 4}종"
    summary_bits = []
    if units:
        summary_bits.append(f"전투원: {unit_names}")
    if equips:
        eq_names = ", ".join(e["name"] for e in equips[:2])
        summary_bits.append(f"장비 {len(equips)}종 ({eq_names}{'…' if len(equips) > 2 else ''})")
    if not summary_bits:
        summary_bits.append("이 시간에 나오는 후보가 데이터에 없음 (미확인)")
    return {
        "kind": "time",
        "time": hhmm,
        "units": [u["uid"] for u in units],
        "unit_names": [u["name"] for u in units],
        "equips": [e["full_key"] for e in equips],
        "equip_names": [e["name"] for e in equips],
        "unit_count": len(units),
        "equip_count": len(equips),
        "headline": f"제조 시간 {hhmm} — 후보 {len(units) + len(equips)}개 (전투원 {len(units)} · 장비 {len(equips)})",
        "summary": " / ".join(summary_bits),
        "lines": time_lines(hhmm),
    }


def unit_entry(unit, match=None):
    cost = unit.get("sortie_cost")
    bits = []
    if unit.get("craftable") and unit.get("craft_time"):
        bits.append(f"제조 {unit['craft_time']}")
    else:
        bits.append("제조 불가")
    if cost:
        bits.append(f"출격 비용 {_cost_text(cost)}")
    bits.append(unit.get("drop_summary") or "획득처 정보 없음")
    lines = unit_lines(unit)
    if match and not match.get("exact"):
        lines.insert(1, f"  (오인식 추정 매칭: '{match.get('matched', '')}', 유사도 {match.get('similarity', 0):.2f})")
    return {
        "kind": "unit",
        "uid": unit["uid"],
        "name": unit["name"],
        "headline": f"전투원 · {unit['name']} ({unit.get('rarity', '')} {unit.get('type', '')} {unit.get('role', '')})",
        "summary": _short(" · ".join(bits), 140),
        "lines": lines,
    }


def equip_entry(equip, match=None):
    bits = []
    if equip.get("craftable") and equip.get("craft_time"):
        bits.append(f"제조 {equip['craft_time']}")
    else:
        bits.append("제조 불가")
    if equip.get("desc"):
        bits.append(_short(equip["desc"], 60))
    bits.append(equip.get("drop_summary") or "획득처 정보 없음")
    lines = equip_lines(equip)
    if match and not match.get("exact"):
        lines.insert(1, f"  (오인식 추정 매칭: '{match.get('matched', '')}', 유사도 {match.get('similarity', 0):.2f})")
    return {
        "kind": "equip",
        "full_key": equip["full_key"],
        "name": equip["name"],
        "headline": f"장비 · {equip['name']} ({equip.get('rarity', '')} {equip.get('type', '')})",
        "summary": _short(" · ".join(bits), 140),
        "lines": lines,
    }


# ---------- 통합 ----------

def _find_equips(text):
    hits = []
    seen = set()
    for m in matching.find_names(text, data.EQUIP_NAMES):
        if m["name"] in seen:
            continue
        seen.add(m["name"])
        hits.append(dict(m, matched_name=m["name"]))
    if data.EQUIP_ALIAS_NAMES:
        for m in matching.find_names(text, data.EQUIP_ALIAS_NAMES):
            canonical = data.EQUIP_ALIAS_TO_NAME.get(m["name"])
            if not canonical or canonical in seen:
                continue
            seen.add(canonical)
            hits.append({"name": canonical, "matched": m["matched"], "exact": m["exact"],
                         "pos": m["pos"], "similarity": m["similarity"]})
    hits.sort(key=lambda h: (h["pos"], -len(h["name"])))
    return hits


def _find_units(text):
    hits, seen = [], set()
    for m in matching.find_names(text, data.UNIT_NAMES):
        if m["name"] in seen:
            continue
        seen.add(m["name"])
        hits.append(m)
    return hits


def advise(text):
    """OCR 텍스트(또는 수동 입력) 하나로 전투원·장비·제조 시간 정보를 찾는다."""
    raw = str(text or "").strip()
    if not raw:
        return {"kind": "none", "primary": "none", "headline": "인식한 내용이 없어",
                "summary": "캡처하거나 문구를 입력해줘.", "lines": [], "entries": [], "pick": None}

    times = matching.extract_craft_times(raw)
    unit_hits = _find_units(raw)
    equip_hits = _find_equips(raw)

    entries = []
    for t in times:
        entries.append(time_entry(t))
    for m in unit_hits:
        unit = data.UNIT_BY_NAME.get(m["name"])
        if unit:
            entries.append(unit_entry(unit, m))
    for m in equip_hits:
        equip = data.EQUIP_BY_NAME.get(m["name"])
        if equip:
            entries.append(equip_entry(equip, m))

    if not entries:
        return {
            "kind": "unknown", "primary": "none",
            "headline": "아는 전투원·장비·제조 시간을 못 찾았어 (미확인)",
            "summary": "이름 철자나 제조 시간 표기(HH:MM)를 확인해줘.",
            "lines": [
                "인식한 글자에서 데이터에 있는 전투원·장비 이름이나 제조 시간(HH:MM)을 찾지 못했어.",
                "수동 입력 칸에 화면의 이름이나 '01:50' 같은 제조 시간을 그대로 적으면 바로 찾아줄게.",
            ],
            "entries": [], "pick": None, "times": times,
            "unit_matches": [], "equip_matches": [],
        }

    kinds = []
    for e in entries:
        if e["kind"] not in kinds:
            kinds.append(e["kind"])
    primary_entry = entries[0]
    kind = kinds[0] if len(kinds) == 1 else "mixed"
    lines = []
    for i, e in enumerate(entries):
        if i > 0:
            lines.append("")
            lines.append("─" * 28)
        lines.extend(e["lines"])
    return {
        "kind": kind,
        "primary": primary_entry["kind"],
        "headline": primary_entry["headline"] if len(entries) == 1 else
        f"{primary_entry['headline']}  (+{len(entries) - 1}건)",
        "summary": primary_entry["summary"],
        "lines": lines,
        "entries": entries,
        "pick": primary_entry,
        "times": times,
        "unit_matches": [m["name"] for m in unit_hits],
        "equip_matches": [m["name"] for m in equip_hits],
    }
