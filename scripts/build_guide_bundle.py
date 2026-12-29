"""beginner_guide.json 을 guide_bundle.py 로 심는다.

EXE 는 --add-data 로 lastorigin_data.json 만 넣으므로(워크플로 고정),
가이드 데이터는 이 번들(파이썬 문자열)이 EXE 안의 폴백이 된다.

    python scripts/build_guide_bundle.py
"""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "lastorigin_helper", "data", "beginner_guide.json")
DST = os.path.join(ROOT, "lastorigin_helper", "guide_bundle.py")

HEADER = '''"""beginner_guide.json을 그대로 심어 둔 번들 (자동 생성 — scripts/build_guide_bundle.py).

JSON 파일이 없거나 못 읽을 때의 폴백입니다. 직접 고치지 마세요.
"""

'''


def build(src=SRC, dst=DST):
    with open(src, encoding="utf-8") as f:
        payload = json.load(f)
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # JSON 문자열 안에 작은따옴표·역슬래시가 있어도 파이썬 문자열이 깨지지 않게 repr 사용.
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER)
        f.write("GUIDE_JSON = " + repr(compact) + "\n")
    return dst


if __name__ == "__main__":
    out = build()
    print(f"[완료] {out}")
