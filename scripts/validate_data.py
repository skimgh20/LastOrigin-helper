"""lastorigin_data.json 스키마·중복·참조 무결성 검증 스크립트.

    python scripts/validate_data.py [경로]

통과하면 0, 오류가 있으면 1로 끝난다.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import validation  # noqa: E402

DEFAULT_PATH = os.path.join(ROOT, "lastorigin_helper", "data", "lastorigin_data.json")
GUIDE_PATH = os.path.join(ROOT, "lastorigin_helper", "data", "beginner_guide.json")


def _force_utf8_stdio():
    """출력을 파이프/파일로 넘길 때(영문 윈도우의 cp1252 등) 한글 print 가 깨지지 않게 한다."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv=None):
    _force_utf8_stdio()
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else DEFAULT_PATH
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"[실패] 데이터 파일을 못 읽었어: {exc}")
        return 1
    errors = validation.validate_payload(payload)
    if errors:
        print(f"[실패] 무결성 오류 {len(errors)}건:")
        for e in errors[:50]:
            print("  -", e)
        return 1
    stats = payload.get("stats", {})
    print("[통과] lastorigin_data.json 무결성 OK")
    print(f"  데이터 기준일: {payload.get('data_date')} · 조회일: {payload.get('collected_at')}")
    print(f"  전투원: {len(payload['units'])}개 (제조 가능 {stats.get('units_craftable', '?')},"
          f" 스킬 {stats.get('units_with_skills', '?')}, 획득처 {stats.get('units_with_drops', '?')})")
    print(f"  장비: {len(payload['equips'])}개 (제조 가능 {stats.get('equips_craftable', '?')},"
          f" 획득처 {stats.get('equips_with_drops', '?')})")
    print(f"  제조 시간 종류: {stats.get('distinct_craft_times', '?')} ·"
          f" 자율전투 스테이지 {stats.get('auto_stage_rows', '?')} · 조합 {stats.get('auto_combos', '?')}")
    print(f"  출처: {len(payload.get('sources', []))}곳 · 미확인 항목: {len(payload.get('unverified', []))}개")
    # data_bundle.py와 같은 내용인지도 확인한다.
    try:
        from lastorigin_helper import data_bundle
        bundled = json.loads(data_bundle.DATA_JSON)
        if bundled != payload:
            print("[경고] data_bundle.py가 lastorigin_data.json과 달라. "
                  "scripts/fetch_data.py로 다시 만들어줘.")
            return 1
    except Exception as exc:  # 번들이 없으면 경고만
        print(f"[경고] data_bundle 확인 못 함: {exc}")

    # ---------- 뉴비·복귀 가이드 ----------
    try:
        with open(GUIDE_PATH, encoding="utf-8") as f:
            guide = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"[실패] beginner_guide.json을 못 읽었어: {exc}")
        return 1
    guide_errors = validation.validate_guide(guide)
    if guide_errors:
        print(f"[실패] beginner_guide.json 무결성 오류 {len(guide_errors)}건:")
        for e in guide_errors[:50]:
            print("  -", e)
        return 1
    try:
        from lastorigin_helper import guide_bundle
        if json.loads(guide_bundle.GUIDE_JSON) != guide:
            print("[경고] guide_bundle.py가 beginner_guide.json과 달라. "
                  "scripts/build_guide_bundle.py로 다시 만들어줘.")
            return 1
    except Exception as exc:
        print(f"[경고] guide_bundle 확인 못 함: {exc}")
    print("[통과] beginner_guide.json 무결성 OK")
    print(f"  섹션 {len(guide.get('sections', []))}개 · "
          f"일일 숙제 {len(guide.get('daily_checklist', []))}개 · "
          f"출처 {len(guide.get('sources', []))}곳 · "
          f"갱신일 {guide.get('updated')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
