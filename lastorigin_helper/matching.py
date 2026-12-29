"""OCR 텍스트에서 전투원·장비 이름과 제조 시간(HH:MM)을 찾는 매칭.

원칙: 근거가 없으면 미확인이라고 표시한다. 지어내지 않는다.

- 공백·구두점을 지운 문자열에서 정확히 들어 있는 이름을 먼저 찾는다.
- 못 찾은 나머지는 문자 bigram(2글자 묶음) 유사도 + 레벤슈타인 거리로
  OCR 오타(1~2글자)를 보정해 찾는다. 짧은 이름(3글자 미만)은 오탐이 커서
  정확 일치만 인정한다.
"""

import re
import unicodedata

_PUNCT = re.compile(
    r"[\s·・:：/\\|()\[\]{}<>\"'`~!@#$%^&*+=,.;?_\-‐-―…“”‘’]+"
)
_SUFFIX_AFTER_SHORT = re.compile(r"(의|을|를|이|가|은|는|에|와|과|도|만|로|으로)(?![가-힣])")

# HH:MM(또는 HH:MM:SS) · H시간 M분
_TIME_COLON_RE = re.compile(r"(?<!\d)(\d{1,2})\s*[:：]\s*(\d{2})(?:\s*[:：]\s*\d{2})?(?!\d)")
_TIME_KOREAN_RE = re.compile(r"(?<!\d)(\d{1,2})\s*시간\s*(\d{1,2})\s*분")


def normalize(text):
    """공백·구두점을 지우고 NFKC 정규화한 비교용 문자열."""
    s = unicodedata.normalize("NFKC", str(text or ""))
    return _PUNCT.sub("", s).lower()


def bigrams(s):
    """문자 2-gram 집합. 1글자면 자기 자신 하나."""
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def bigram_similarity(a, b):
    """Dice 계수(0~1). bigram 또는 이미 정규화된 문자열을 받는다."""
    if not a or not b:
        return 0.0
    return 2.0 * len(a & b) / float(len(a) + len(b))


def similarity(a, b):
    """정규화 문자열 두 개의 종합 유사도(0~1)."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    dice = bigram_similarity(bigrams(a), bigrams(b))
    dist = edit_distance(a, b, limit=max(len(a), len(b)))
    edit_sim = 1.0 - dist / float(max(len(a), len(b)))
    return max(dice, edit_sim)


def edit_distance(a, b, limit=2):
    """레벤슈타인 거리. limit를 넘으면 limit+1을 돌려준다(조기 종료)."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = cur[0]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            best = min(best, cur[-1])
        if best > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def allowed_edits(needle_len):
    """이름 길이에 따라 허용할 OCR 오타 수."""
    if needle_len < 3:
        return 0
    if needle_len <= 4:
        return 1
    if needle_len <= 7:
        return 1
    return 2


def _bigram_index(names):
    """bigram -> [정규화 이름 인덱스] 인덱스(캐시)."""
    cache = _bigram_index.__dict__.setdefault("cache", {})
    key = tuple(names)
    cached = cache.get(key)
    if cached is not None:
        return cached
    by_bigram = {}
    normalized = []
    for idx, name in enumerate(names):
        needle = normalize(name)
        normalized.append(needle)
        for bg in bigrams(needle):
            by_bigram.setdefault(bg, set()).add(idx)
    result = (normalized, by_bigram)
    if len(cache) > 8:
        cache.clear()
    cache[key] = result
    return result


def find_names(text, names, fuzzy=True, max_matches=30):
    """텍스트에서 이름들을 찾는다.

    반환: [{"name", "matched", "exact", "pos", "similarity"}] 위치순.
    - 정확 일치를 먼저(긴 이름부터) 찾고, 겹치는 구간은 한 번만 쓴다.
    - 3글자 이상 이름은 OCR 오타를 bigram 유사도 + 편집 거리로 보정한다.
    """
    haystack = normalize(text)
    if not haystack or not names:
        return []
    raw = str(text or "")
    normalized, by_bigram = _bigram_index(names)
    order = sorted(range(len(names)), key=lambda i: len(normalized[i]), reverse=True)
    occupied = []
    seen = set()
    results = []

    def overlaps(start, end):
        return any(start < o_end and o_start < end for o_start, o_end in occupied)

    # 1) 정확 일치
    for idx in order:
        needle = normalized[idx]
        if not needle or names[idx] in seen:
            continue
        if len(needle) <= 2:
            # 짧은 이름은 단어 경계에서만 ('귀로' 같은 일반 단어와 섞이지 않게)
            match = None
            for m in re.finditer(r"(?<![가-힣])" + re.escape(needle) + r"(?![가-힣])", raw):
                rest = raw[m.end():].lstrip()
                if _SUFFIX_AFTER_SHORT.match(rest):
                    continue
                start = len(normalize(raw[:m.start()]))
                if not overlaps(start, start + len(needle)):
                    match = start
                    break
            pos = match if match is not None else -1
        else:
            pos = haystack.find(needle)
            while pos >= 0 and overlaps(pos, pos + len(needle)):
                pos = haystack.find(needle, pos + 1)
        if pos >= 0:
            results.append({"name": names[idx], "matched": needle, "exact": True,
                            "pos": pos, "similarity": 1.0})
            occupied.append((pos, pos + len(needle)))
            seen.add(names[idx])

    # 2) OCR 오타 보정 (bigram 인덱스로 후보를 좁힌다)
    if fuzzy:
        for start in range(len(haystack)):
            if len(results) >= max_matches:
                break
            bg = haystack[start:start + 2]
            candidates = by_bigram.get(bg)
            if not candidates:
                continue
            for idx in candidates:
                needle = normalized[idx]
                name = names[idx]
                if name in seen or len(needle) < 3:
                    continue
                end = start + len(needle)
                if end > len(haystack) or overlaps(start, end):
                    continue
                window = haystack[start:end]
                limit = allowed_edits(len(needle))
                if edit_distance(window, needle, limit=limit) <= limit:
                    sim = bigram_similarity(bigrams(window), bigrams(needle))
                    if sim < 0.55:
                        continue
                    results.append({"name": name, "matched": window, "exact": False,
                                    "pos": start, "similarity": round(sim, 3)})
                    occupied.append((start, end))
                    seen.add(name)
    results.sort(key=lambda r: (r["pos"], -len(r["name"])))
    return results


def canonical_time(hour, minute):
    """(시, 분)을 'HH:MM'으로. 범위 밖이면 None."""
    try:
        hour, minute = int(hour), int(minute)
    except (TypeError, ValueError):
        return None
    if not (0 <= hour <= 99 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def extract_craft_times(text):
    """OCR 텍스트에서 제조 시간 후보(HH:MM)를 순서대로 중복 없이 찾는다."""
    raw = str(text or "")
    found = []
    matches = []
    for m in _TIME_COLON_RE.finditer(raw):
        matches.append((m.start(), m.group(1), m.group(2)))
    for m in _TIME_KOREAN_RE.finditer(raw):
        matches.append((m.start(), m.group(1), m.group(2)))
    matches.sort()
    for _pos, hour, minute in matches:
        hm = canonical_time(hour, minute)
        if hm and hm not in found:
            found.append(hm)
    return found


def nearest_times(hhmm, times, max_diff_minutes=0):
    """가장 가까운 제조 시간 목록. max_diff_minutes=0이면 정확히 같은 것만."""
    target = canonical_time(hhmm[:2], hhmm[3:]) if isinstance(hhmm, str) and len(hhmm) >= 5 else None
    if not target:
        return []
    t_min = int(target[:2]) * 60 + int(target[3:])
    out = []
    for t in times:
        diff = abs((int(t[:2]) * 60 + int(t[3:])) - t_min)
        if diff <= max_diff_minutes:
            out.append((diff, t))
    out.sort()
    return out
