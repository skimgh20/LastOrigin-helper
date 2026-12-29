"""화면 표시용 순수 로직 (tkinter 없이 테스트할 수 있게 분리).

app.py 는 이 모듈이 만든 행·요약·정렬 결과를 위젯에 그리기만 한다.
여기에는 위젯도, tkinter import 도 없다.
"""

import datetime

from . import data

# ---------------------------------------------------------------------------
# 자율전투 표
# ---------------------------------------------------------------------------
# (컬럼 키, 헤더, 너비(px), 정렬(anchor), 늘어남 여부)
AUTO_COLUMNS_UI = [
    ("stage", "스테이지", 116, "w", True),
    ("speed", "배속", 48, "center", False),
    ("seconds", "초", 42, "center", False),
    ("resources", "부영전", 60, "center", False),
    ("circuit", "회로", 48, "center", False),
    ("red_chip", "빨칩", 48, "center", False),
    ("blue_chip", "파칩", 48, "center", False),
    ("normal_parts", "일반부품", 68, "center", False),
    ("normal_module", "일반모듈", 68, "center", False),
    ("advanced_parts", "고급부품", 68, "center", False),
    ("advanced_module", "고급모듈", 68, "center", False),
    ("special_module", "특수모듈", 68, "center", False),
    ("alloy", "합금", 48, "center", False),
    ("gene_seed", "씨앗", 46, "center", False),
]
AUTO_COLUMN_KEYS = [c[0] for c in AUTO_COLUMNS_UI]
AUTO_METRIC_KEYS = [c[0] for c in AUTO_COLUMNS_UI[3:]]
AUTO_SHORT_LABELS = {c[0]: c[1] for c in AUTO_COLUMNS_UI[3:]}

# 원클릭 재료 칩: (필터 키, 버튼 글자)
AUTO_QUICK_MATERIALS = [
    ("", "전체"),
    ("resources", "부영전"),
    ("red_chip", "빨칩"),
    ("blue_chip", "파칩"),
    ("advanced_parts", "고급부품"),
    ("alloy", "합금"),
    ("jeoljak", "쫄작"),
]
AUTO_SPEEDS = ("x3", "x5")
AUTO_DETAIL_HINT = "표의 행을 누르면 그 스테이지의 베이스 추천·거지런 메모가 여기에 보여."
AUTO_TOP_N = 3


def auto_cell(row, key):
    """표 한 칸의 글자. 값이 없으면 가운데 점(·)."""
    if key == "stage":
        return str(row.get("stage") or "·")
    if key == "speed":
        return str(row.get("speed") or "·")
    if key == "seconds":
        sec = row.get("seconds")
        return str(sec) if sec else "·"
    value = (row.get("index") or {}).get(key)
    return str(value) if value is not None else "·"


def auto_row_values(row):
    return [auto_cell(row, key) for key in AUTO_COLUMN_KEYS]


def _auto_number(row, col):
    if col == "seconds":
        value = row.get("seconds")
    elif col in AUTO_METRIC_KEYS:
        value = (row.get("index") or {}).get(col)
    else:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def sort_auto_rows(rows, col=None, desc=True):
    """열 기준 정렬. 수치가 없는 행(·)은 오름차순이든 내림차순이든 항상 맨 뒤."""
    rows = list(rows or [])
    if not col:
        return rows
    if col in ("stage", "speed"):
        return sorted(rows, key=lambda r: str(r.get(col) or ""), reverse=bool(desc))
    indexed = list(enumerate(rows))

    def key(pair):
        index, row = pair
        value = _auto_number(row, col)
        if value is None:
            return (1, 0, index)
        return (0, -value if desc else value, index)

    return [row for _i, row in sorted(indexed, key=key)]


def top_positions(rows, col, n=AUTO_TOP_N):
    """rows(정렬된 목록)에서 col 수치가 가장 큰 상위 n개 행의 '위치' 집합."""
    if col not in AUTO_METRIC_KEYS:
        return set()
    valued = []
    for pos, row in enumerate(rows or []):
        value = _auto_number(row, col)
        if value is not None:
            valued.append((value, pos))
    valued.sort(key=lambda pair: (-pair[0], pair[1]))
    return {pos for _v, pos in valued[:n]}


def base_stage_names(auto, speed):
    return list((auto.get("base_by_speed") or {}).get(speed) or [])


def _norm_base(name):
    text = str(name or "").strip()
    if text.endswith("s") and len(text) > 1:
        text = text[:-1]
    return text


def stage_in_base(stage, base_names):
    """스테이지 이름이 배속 베이스 목록에 해당하는지 ('낙원 3-4' ↔ '낙원 3-4s')."""
    stage_text = str(stage or "").strip()
    if not stage_text:
        return False
    for base in base_names or []:
        base_text = _norm_base(base)
        if stage_text == base_text or stage_text == base or stage_text.startswith(base_text):
            return True
    return False


def stage_token(stage):
    """'낙원 3-4 (포티아)' → '낙원' 처럼 조합 글에서 찾을 첫 토막."""
    text = str(stage or "").strip()
    return text.split()[0] if text else ""


def _stage_hits(stage, text):
    token = stage_token(stage)
    if not token or not text:
        return False
    return token in str(text)


def auto_summary(auto, speed, mat_key=""):
    """상단 2줄 요약: {'line1': ..., 'line2': ...}."""
    base = base_stage_names(auto, speed)
    line1 = f"내 배속 {speed} 추천: {' + '.join(base) if base else '(없음)'}"
    rows = auto.get("stage_index_rows") or []
    if mat_key == "jeoljak":
        jj = auto.get("jeoljak") or {}
        summary = jj.get("summary") or []
        first = summary[0] if summary else "쫄작 경험치 메모"
        line2 = f"쫄작 경험치: {first}  (아래 '쫄작 경로' 탭에 전체)"
    elif mat_key in AUTO_METRIC_KEYS:
        label = AUTO_SHORT_LABELS.get(mat_key, mat_key)
        ranked = []
        for row in rows:
            value = _auto_number(row, mat_key)
            if value is not None:
                ranked.append((value, row))
        ranked.sort(key=lambda pair: (-pair[0], str(pair[1].get("stage", ""))))
        bits = []
        for rank, (value, row) in enumerate(ranked[:AUTO_TOP_N], start=1):
            sec = row.get("seconds")
            sec_text = f"{sec}초" if sec else "-"
            bits.append(f"{rank}위 {row.get('stage', '')} ({row.get('speed', '')}·"
                        f"{sec_text}·{value})")
        line2 = f"{label} " + " · ".join(bits) if bits else f"{label} 지수가 있는 스테이지가 없어 (미확인)"
    else:
        line2 = (f"스테이지 {len(rows)}개 · 열 제목을 누르면 정렬 · "
                 "행을 누르면 거지런 메모가 보여")
    return {"line1": line1, "line2": line2}


def stage_detail(row, auto, speed):
    """행 클릭 시 하단 상세 바에 보여줄 문장."""
    stage = str(row.get("stage") or "")
    sec = row.get("seconds")
    sec_text = f"{sec}초" if sec else "-"
    idx = row.get("index") or {}
    metrics = [f"{AUTO_SHORT_LABELS.get(k, k)} {v}" for k, v in idx.items() if v is not None]
    line1 = f"[{stage}] {row.get('speed', '')} · {sec_text}"
    if metrics:
        line1 += " — " + " / ".join(metrics)
    notes = []
    if stage_in_base(stage, base_stage_names(auto, speed)):
        notes.append(f"{speed} 베이스 추천에 포함")
    for other in AUTO_SPEEDS:
        if other != speed and stage_in_base(stage, base_stage_names(auto, other)):
            notes.append(f"{other} 베이스에도 포함")
    combo_hits = []
    for combo in auto.get("beggar_combos") or []:
        text = combo.get("combo", "")
        if _stage_hits(stage, text):
            ratio = combo.get("ratio", "")
            combo_hits.append(f"{text} ({ratio})" if ratio else text)
    if combo_hits:
        notes.append("거지런 조합: " + " / ".join(combo_hits))
    jj = auto.get("jeoljak") or {}
    if any(_stage_hits(stage, s) for s in jj.get("stages") or []):
        notes.append("쫄작 경로에도 있음")
    if notes:
        return line1 + "\n· " + " · ".join(notes)
    return line1


def beggar_combo_rows(auto, mat_key=""):
    """거지런 조합 표 행: combo, ratio, main(주요 지수), value(선택 재료 지수)."""
    out = []
    for combo in auto.get("beggar_combos") or []:
        idx = combo.get("index") or {}
        ranked = sorted(((v, k) for k, v in idx.items() if v is not None), reverse=True)
        top = " · ".join(f"{AUTO_SHORT_LABELS.get(k, k)} {v}" for v, k in ranked[:3])
        value = None
        if mat_key in AUTO_METRIC_KEYS:
            value = idx.get(mat_key)
            label = AUTO_SHORT_LABELS.get(mat_key, mat_key)
            value_text = str(value) if value is not None else "·"
            main = f"{label} {value_text}" + (f"  |  상위: {top}" if top else "")
        else:
            main = top
        out.append({
            "combo": combo.get("combo", ""),
            "ratio": combo.get("ratio", ""),
            "main": main,
            "value": value,
        })
    if mat_key in AUTO_METRIC_KEYS:
        out.sort(key=lambda r: (1 if r["value"] is None else 0, -(r["value"] or 0)))
    return out


def combo_top_positions(rows, n=AUTO_TOP_N):
    """선택 재료 지수 기준 상위 n개 조합 행 위치."""
    valued = [(pos, row) for pos, row in enumerate(rows or []) if row.get("value") is not None]
    valued.sort(key=lambda pair: -pair[1]["value"])
    return {pos for pos, _row in valued[:n]}


def jeoljak_rows(auto):
    """쫄작 경로 표 행: 조합 | 스테이지 | 비고."""
    jj = auto.get("jeoljak") or {}
    rows = []
    for summary in jj.get("summary") or []:
        text = str(summary)
        if ":" in text:
            combo, rest = text.split(":", 1)
            parts = [p.strip() for p in rest.split("/") if p.strip()]
            rows.append({"combo": combo.strip(), "stage": parts[0] if parts else "",
                         "note": " / ".join(parts[1:])})
        else:
            rows.append({"combo": "요약", "stage": text, "note": ""})
    for stage in jj.get("stages") or []:
        rows.append({"combo": "쫄작 스테이지", "stage": stage, "note": ""})
    if jj.get("newbie_route"):
        rows.append({"combo": "뉴비 경로", "stage": "거지런·쫄작 종결 순서",
                     "note": jj["newbie_route"]})
    if jj.get("note"):
        rows.append({"combo": "메모", "stage": "쫄작 소요 시간 기준", "note": jj["note"]})
    return rows


def auto_notes_display(auto):
    """가이드 메모 탭에 넣을 서식 문단 목록."""
    raw = [
        "[배속별 베이스 메모]",
        auto.get("base_note") or "",
        "",
        "[베로니카 주의]",
        auto.get("veronica_note") or "",
        "",
        "[제조 주의]",
        auto.get("craft_caveat") or "",
        "",
        "[미확인 안내]",
        auto.get("unverified") or "",
        "",
        "[출처]",
        f"자율 전투 가이드: {auto.get('source_url', '')}",
        f"실전압축 뉴비공략: {auto.get('newbie_url', '')}",
    ]
    return styled_lines(raw)


# ---------------------------------------------------------------------------
# 제조식 표
# ---------------------------------------------------------------------------
MFG_SECTION_FILTERS = [
    ("all", "전체"),
    ("normal", "일반 (경장·기동)"),
    ("special", "특수 (중장)"),
    ("equipment", "장비 (칩·OS·보조)"),
]
MFG_SECTION_KEYS = ["normal", "special", "equipment"]
MFG_SECTION_LABELS = {"normal": "일반", "special": "특수", "equipment": "장비"}
MFG_BANNER = "⚠ 100% 확정 저격식 아님 — 커뮤니티 확률 기반 공식 (특정 전투원 확정 저격식은 없어)"
MFG_COLUMNS_UI = [
    ("kind", "구분", 104, "w", False),
    ("name", "이름/목적", 208, "w", True),
    ("amounts", "부품/영양/전력/모듈", 186, "w", False),
    ("condition", "핵심 확률/조건", 218, "w", True),
    ("note", "비고", 214, "w", True),
]
MFG_COLUMN_KEYS = [c[0] for c in MFG_COLUMNS_UI]
MFG_DETAIL_HINT = "행을 누르면 전체 설명이 보여. 제조식 행은 [자원 비율 복사]로 그대로 복사할 수 있어."


def format_amounts(recipe):
    nutrition = recipe.get("nutrition", 0)
    if recipe.get("nutrient_split"):
        nut_text = "/".join(str(x) for x in recipe["nutrient_split"]) + f" (합 {nutrition})"
    else:
        nut_text = str(nutrition)
    text = f"부품 {recipe.get('parts', 0)} / 영양 {nut_text} / 전력 {recipe.get('power', 0)}"
    if recipe.get("module"):
        text += f" / 고급 모듈 {recipe['module']}개"
    return text


def _split_note(note):
    text = str(note or "").strip()
    if ":" in text:
        left, right = text.split(":", 1)
        return left.strip(), right.strip()
    return "조건·확률", text


def mfg_rows(mfg, section="all"):
    """제조식 표 행 목록. section: all | normal | special | equipment."""
    keys = MFG_SECTION_KEYS if section == "all" else [section]
    rows = []
    for key in keys:
        sec = mfg.get(key) or {}
        if not sec:
            continue
        label = MFG_SECTION_LABELS.get(key, key)
        title = sec.get("title", "")
        rng = ""
        if sec.get("min_per_slot") is not None:
            rng = f"자원 한 칸 {sec['min_per_slot']} ~ {sec['max_per_slot']}"
        rows.append({
            "kind": f"▌{label} 제조", "name": title, "amounts": rng,
            "condition": "", "note": "", "copy": "", "group": True,
            "detail": " · ".join(x for x in (title, rng) if x), "section": key,
        })
        for recipe in sec.get("recipes") or []:
            amounts = format_amounts(recipe)
            condition = f"목표: {recipe['target']}" if recipe.get("target") else ""
            note = recipe.get("note") or ""
            detail = f"[{label}] {recipe.get('name', '')} — {amounts}"
            if condition:
                detail += f" · {condition}"
            if note:
                detail += f" · {note}"
            rows.append({
                "kind": f"{label} · 제조식", "name": recipe.get("name", ""),
                "amounts": amounts, "condition": condition, "note": note,
                "copy": amounts, "group": False, "detail": detail, "section": key,
            })
        for note_text in sec.get("notes") or []:
            name, condition = _split_note(note_text)
            rows.append({
                "kind": f"{label} · 확률/조건", "name": name, "amounts": "",
                "condition": condition, "note": "", "copy": "", "group": False,
                "detail": note_text, "section": key,
            })
        max_recipes = sec.get("max_recipes")
        if max_recipes:
            rows.append({
                "kind": f"{label} · 최대식", "name": "확률 최대식 (가성비 아님)",
                "amounts": "", "condition": max_recipes.get("note", ""),
                "note": max_recipes.get("source_url", ""), "copy": "", "group": False,
                "detail": max_recipes.get("note", ""), "section": key,
            })
            for item in max_recipes.get("rows") or []:
                amounts = (f"부품 {item['parts']} / 영양 {item['nutrition']} / "
                           f"전력 {item['power']}")
                rows.append({
                    "kind": f"{label} · 최대식",
                    "name": f"{item['type']} {item['role']}", "amounts": amounts,
                    "condition": "", "note": "", "copy": amounts, "group": False,
                    "detail": f"[{label} 최대식] {item['type']} {item['role']} — {amounts}",
                    "section": key,
                })
    for source in mfg.get("sources") or []:
        note = source.get("note") or ""
        rows.append({
            "kind": "출처", "name": source.get("name", ""), "amounts": "",
            "condition": note, "note": source.get("url", ""), "copy": "",
            "group": False,
            "detail": f"{source.get('name', '')} — {source.get('url', '')}"
                      + (f" ({note})" if note else ""),
            "section": "sources",
        })
    return rows


def mfg_heading(mfg, section="all"):
    if section == "all":
        return "전체 제조식 · 자원 표기는 부품 / 영양 / 전력 순서"
    sec = mfg.get(section) or {}
    bits = [sec.get("title", ""), "자원 표기: 부품 / 영양 / 전력"]
    if sec.get("min_per_slot") is not None:
        bits.append(f"한 칸 {sec['min_per_slot']} ~ {sec['max_per_slot']}")
    return " · ".join(b for b in bits if b)


def mfg_row_values(row):
    return [str(row.get(key, "") or "") for key in MFG_COLUMN_KEYS]


def sort_mfg_rows(rows, col, desc=False):
    if col not in MFG_COLUMN_KEYS:
        return list(rows or [])
    return sorted(rows or [], key=lambda r: str(r.get(col, "") or "").lower(),
                  reverse=bool(desc))


# ---------------------------------------------------------------------------
# 도감 검색 결과 행
# ---------------------------------------------------------------------------
SEARCH_PLACEHOLDER = "이름·별칭·제조 시간(01:50)·획득처·효과 입력 — 치면 바로 찾아줘"
SEARCH_COLUMNS_UI = [
    ("kind", "구분", 60, "center", False),
    ("name", "이름", 230, "w", True),
    ("rarity", "등급", 52, "center", False),
    ("type", "유형/분류", 170, "w", True),
    ("time", "제조시간", 68, "center", False),
]
SEARCH_COLUMN_KEYS = [c[0] for c in SEARCH_COLUMNS_UI]
SEARCH_KIND_CHIPS = ["전체", "전투원", "장비"]


def search_row(result):
    obj = result.get("obj") or {}
    kind = result.get("kind", "")
    if kind == "전투원":
        type_text = " · ".join(x for x in (obj.get("type", ""), obj.get("role", "")) if x)
    else:
        type_text = obj.get("type", "") or ""
    return (
        kind,
        result.get("name", ""),
        obj.get("rarity", "") or "·",
        type_text or "·",
        obj.get("craft_time") or "·",
    )


# ---------------------------------------------------------------------------
# 결과 줄 서식 (인식 탭 · 도감 상세 · 가이드 메모 공통)
# ---------------------------------------------------------------------------

def styled_lines(lines):
    """줄 목록을 [(글자, 태그), ...] 문단 목록으로 바꾼다.

    태그: h2(굵은 제목) · body · key(항목 이름 굵게) · bullet(점 목록)
          · dim(작은 회색) · warn(주의) · sep(구분선)
    """
    out = []
    for raw in lines or []:
        line = "" if raw is None else str(raw)
        stripped = line.strip()
        if not stripped:
            out.append([("", "body")])
            continue
        if set(stripped) <= {"─", "-", "="} and len(stripped) >= 4:
            out.append([("─" * 24, "sep")])
            continue
        if stripped.startswith("■") or (stripped.startswith("[") and stripped.endswith("]")):
            out.append([(stripped, "h2")])
            continue
        if stripped.startswith("[") and "]" in stripped:
            end = stripped.index("]") + 1
            out.append([(stripped[:end], "h2"), (stripped[end:], "body")])
            continue
        if line.startswith("    - "):
            content = line[6:]
            if ": " in content:
                head, rest = content.split(": ", 1)
                out.append([("    • ", "bullet"), (head + ": ", "key"), (rest, "body")])
            else:
                out.append([("    • ", "bullet"), (content, "body")])
            continue
        if stripped.startswith("· "):
            content = stripped[2:]
            if ": " in content:
                head, rest = content.split(": ", 1)
                out.append([("  • ", "bullet"), (head + ": ", "key"), (rest, "body")])
            else:
                out.append([("  • ", "bullet"), (content, "body")])
            continue
        if stripped.startswith("※") or stripped.startswith("⚠"):
            out.append([(stripped, "warn")])
            continue
        if line.startswith("  ") and ": " in stripped:
            head, value = stripped.split(": ", 1)
            out.append([("  " + head + ": ", "key"), (value, "body")])
            continue
        out.append([(stripped, "body")])
    return out


def advisor_display(result, ocr_text=None):
    """advisor.advise 결과를 서식 문단으로."""
    paragraphs = styled_lines(result.get("lines") or [])
    if ocr_text is not None:
        text = str(ocr_text or "").strip()
        paragraphs.append([("", "body")])
        paragraphs.append([("[인식 원문]", "h2")])
        paragraphs.append([(text if text else "(아무 글자도 못 읽었어)", "body" if text else "warn")])
        paragraphs.append([("", "body")])
        paragraphs.append([("원문이 실제 화면과 다르면 영역을 좁혀 다시 인식하거나, "
                            "캡처를 저장해서 보내줘.", "dim")])
    return paragraphs


def paragraphs_text(paragraphs):
    """서식 문단을 평문으로 (테스트·복사용)."""
    return "\n".join("".join(text for text, _tag in para) for para in paragraphs)


# ---------------------------------------------------------------------------
# 가이드 탭 (뉴비·복귀 공략 카드 + 일일 숙제 체크리스트)
# ---------------------------------------------------------------------------
KST = datetime.timezone(datetime.timedelta(hours=9), "KST")
GUIDE_RESET_HOUR = 9
WEEKDAYS_KO = ("월", "화", "수", "목", "금", "토", "일")


def kst_now(now=None):
    """KST aware datetime. naive datetime은 KST로 본다."""
    if now is None:
        return datetime.datetime.now(KST)
    if now.tzinfo is None:
        return now.replace(tzinfo=KST)
    return now.astimezone(KST)


def guide_reset_date(now=None):
    """오전 9시(KST) 기준 일일 숙제 날짜 키(YYYY-MM-DD).

    오전 9시 전이면 전날 키를 돌려준다. 예: 12-30 08:59 → '2026-12-29', 09:00 → '2026-12-30'.
    """
    moment = kst_now(now)
    day = moment.date()
    if moment.hour < GUIDE_RESET_HOUR:
        day = day - datetime.timedelta(days=1)
    return day.isoformat()


def guide_next_reset(now=None):
    """다음 오전 9시(KST) 초기화 시각(aware datetime)."""
    moment = kst_now(now)
    today_reset = moment.replace(hour=GUIDE_RESET_HOUR, minute=0, second=0, microsecond=0)
    if moment < today_reset:
        return today_reset
    return today_reset + datetime.timedelta(days=1)


def guide_reset_remaining_text(now=None):
    """다음 초기화까지 남은 시간 문구. 예: '3시간 12분', '45분', '1분 미만'."""
    moment = kst_now(now)
    seconds = max(0, int((guide_next_reset(moment) - moment).total_seconds()))
    minutes = seconds // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}시간 {minutes}분"
    if hours:
        return f"{hours}시간"
    if minutes:
        return f"{minutes}분"
    return "1분 미만"


def guide_day_label(now=None):
    """숙제 기준 날짜 표시. 예: '2026-12-29 (화)'."""
    moment = kst_now(now)
    day = moment.date()
    if moment.hour < GUIDE_RESET_HOUR:
        day = day - datetime.timedelta(days=1)
    return f"{day.isoformat()} ({WEEKDAYS_KO[day.weekday()]})"


def guide_status_text(now=None):
    """일일 숙제 카드 상단 두 번째 줄: 기준 날짜 + 다음 초기화까지 남은 시간."""
    return (f"{guide_day_label(now)} 기준 · 다음 초기화까지 "
            f"{guide_reset_remaining_text(now)} (매일 오전 9시 KST)")


def _guide_or_default(guide=None):
    return guide if isinstance(guide, dict) else data.BEGINNER_GUIDE


def guide_filters(guide=None):
    """원클릭 섹션 필터 칩: [('all', '전체'), ('start', '시작'), ...]."""
    guide = _guide_or_default(guide)
    out = [("all", "전체")]
    for section in guide.get("sections") or []:
        out.append((section.get("key", ""), section.get("chip") or section.get("title", "")))
    return out


def guide_sections(guide=None, key="all"):
    """선택한 필터 칩의 섹션 카드 목록. key가 'all' 또는 없으면 전체."""
    guide = _guide_or_default(guide)
    sections = list(guide.get("sections") or [])
    if not key or key == "all":
        return sections
    return [s for s in sections if s.get("key") == key]


def guide_items(section):
    """섹션 카드의 항목 목록을 [{'head': ..., 'text': ...}] 로 정리."""
    out = []
    for item in (section or {}).get("items") or []:
        if isinstance(item, dict):
            out.append({"head": str(item.get("head") or ""),
                        "text": str(item.get("text") or "")})
        elif isinstance(item, str):
            out.append({"head": "", "text": item})
    return out


def guide_section_sources(section, guide=None):
    """섹션 카드에 달 출처 목록(source_keys → sources 객체)."""
    guide = _guide_or_default(guide)
    by_key = {s.get("key"): s for s in guide.get("sources") or []}
    out = []
    for ref in (section or {}).get("source_keys") or []:
        if ref in by_key:
            out.append(by_key[ref])
    return out


def guide_checklist(guide=None):
    """일일 숙제 항목 목록(복사본)."""
    return [dict(item) for item in _guide_or_default(guide).get("daily_checklist") or []]


def guide_checklist_ids(guide=None):
    return [str(item.get("id")) for item in guide_checklist(guide)]


def guide_checklist_label(item):
    """체크박스 글자: '구역 순찰 — 메인 스테이지 10회 클리어'."""
    name = str((item or {}).get("name") or "")
    goal = str((item or {}).get("goal") or "")
    return f"{name} — {goal}" if goal else name


def guide_heading_text(guide=None, key="all", count=None, total=None):
    guide = _guide_or_default(guide)
    labels = dict(guide_filters(guide))
    label = labels.get(key or "all", key or "all")
    total = len(guide.get("sections") or []) if total is None else total
    count = len(guide_sections(guide, key)) if count is None else count
    return f"{label} · 섹션 {count}/{total}"


# ---------------------------------------------------------------------------
# 사용법 팝업
# ---------------------------------------------------------------------------
USAGE_TITLE = "라스트 오리진 PC 헬퍼 — 사용법"
USAGE_SECTIONS = [
    ("⏱ 30초 빠른 시작", [
        "① 휴대폰과 연결(Phone Link) 창 또는 PC 게임 창을 띄워 — 라오는 USB 디버깅이 켜져 있으면 막히니 꺼 둬.",
        "② [인식하기] 버튼 한 번 (화면 유지하고 싶으면 [미니 모드]) — 캡처+인식이 한 번에 돼.",
        "③ 궁금한 건 [도감] · [제조식] · [자율전투] · [가이드] 원클릭 버튼으로 바로 확인.",
    ]),    ("📑 5개 탭 한 줄 설명", [
        "• 인식 — 화면을 읽어 전투원·장비·제조 시간을 찾아줘.",
        "• 도감 — 전투원·장비 검색. 글자를 치면 바로 걸러져.",
        "• 제조식 — 일반·특수·장비 제조 공식과 확률. 행마다 자원 비율 복사 가능.",
        "• 자율전투 — x3/x5 추천 베이스와 재료별 스테이지 효율·거지런·쫄작.",
        "• 가이드 — 뉴비·복귀 공략 카드와 매일 오전 9시에 초기화되는 일일 숙제 체크리스트.",
    ]),
    ("❓ 자주 묻는 질문", [
        "• 라오가 USB 디버깅 때문에 막힐 때: 폰 개발자 옵션에서 USB 디버깅 OFF → 재부팅 → "
        "PC의 '휴대폰과 연결'로 미러링해서 사용해.",
        "• 휴대폰과 연결 창이 여러 개라 엉뚱한 창을 잡을 때: 캡처 대상을 '현재 열린 창 직접 고르기'로 "
        "바꾸고 옆 목록에서 실제 폰 화면을 골라.",
        "• 제조식 주의: 100% 확정 저격식은 없어. 커뮤니티 확률 기반 공식이야.",
    ]),
    ("🛡 안전 안내", [
        "• 매크로·자동 조작 0건. 화면 읽기 전용(캡처 + OCR)이고 게임에 입력을 보내지 않아.",
        "• 업데이트는 헤더의 [업데이트 확인]에서 — EXE로 실행 중이면 자동으로 새 버전을 받아 바꿔줘.",
    ]),
]
