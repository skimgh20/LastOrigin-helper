"""라스트 오리진 데이터 수집 스크립트 (재현 가능).

    python scripts/fetch_data.py --stage all

1차 소스: 멸망 전의 전술 교본 (https://lo.swaytwig.com/, VALOFE 허가 공개 DB)
  - 정적 YAML: https://lo-swaytwig.b-cdn.net/yaml/...
  - 전투원 요약(filterable.unit.yml), 장비 요약(filterable.equip.yml),
    전투원별 상세(korea/unit/<uid>.yml — 획득처·스킬 설명), 한국어 로케일
  - 출격 비용은 같은 사이트 소스 저장소(src/libs/Const.1.ts)의 SortieCost 표로 계산한다.
2차 소스: 아카라이브 라스트오리진 채널
  - 자율 전투 가이드 2025 (https://arca.live/b/lastorigin/150530563)
  - 실전압축 뉴비공략 (https://arca.live/b/lastorigin/120070036)
  - 기종별 제조 최대식 (https://arca.live/b/lastorigin/153401924)
3차 소스(제조식): 나무위키/나무위키 미러 라스트오리진/제작, 아카라이브 A급 제조식 가성비 고찰,
  네이버 블로그 제조식 모음 (문서에 URL 기록).

요청은 순차적으로, 파일마다 0.25초 간격을 둔다. 실패한 요청은 재시도하지 않고 오류를 모아 보고한다.
수집 결과는 lastorigin_helper/data/lastorigin_data.json 과 data_bundle.py로 저장한다.
"""

import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

CACHE_DIR = os.path.join(ROOT, ".scrape", "cache")
CDN = "https://lo-swaytwig.b-cdn.net/yaml"
SITE = "https://lo.swaytwig.com"
COLLECTED_AT = "2026-12-29"
DATA_DATE = "2026-12-21"
SOURCE_REPO_RAW = "https://raw.githubusercontent.com/WolfgangKurz/LastOriginWiki/master"
USER_AGENT = "LastOriginHelper-DataFetcher/0.1 (non-commercial fan helper; sequential, 0.25s delay)"
DELAY = 0.25
OUT_JSON = os.path.join(ROOT, "lastorigin_helper", "data", "lastorigin_data.json")
OUT_BUNDLE = os.path.join(ROOT, "lastorigin_helper", "data_bundle.py")

# 사이트 열거형(src/types/Enums.ts) 그대로
RARITY = {2: "B", 3: "A", 4: "S", 5: "SS", 6: "SSS"}
UNIT_TYPE = {0: "경장형", 1: "중장형", 2: "기동형"}
UNIT_ROLE = {0: "보호기", 1: "공격기", 2: "지원기"}
UNIT_BODY = {0: "바이오로이드", 1: "AGS"}
EQUIP_TYPE = {0: "칩", 1: "OS", 2: "보조장비"}
CURRENCY = ["metal", "nutrient", "power"]
GRADE_KEYS = {"B": "B", "A": "A", "S": "S", "SS": "SS", "SSS": "SSS"}
CLASS_KEYS = {"LIGHT": 0, "HEAVY": 1, "AIR": 2}
ROLE_KEYS = {"DEFENDER": 0, "ATTACKER": 1, "SUPPORTER": 2}
BODY_KEYS = {"BIOROID": 0, "AGS": 1}
CURRENCY_KEYS = {"METAL": 0, "NUTRIENT": 1, "POWER": 2}

# 전투원 상세 스킬 설명 마크업을 읽기 좋게 바꿀 때 쓰는 최소한의 용어표.
BUFF_LABELS = {
    "ATK_UP": "공격력 증가", "DEF_UP": "방어력 증가", "HP_UP": "체력 증가",
    "AP_UP": "행동력 증가", "SPD_UP": "행동력 증가", "CRITICAL_UP": "치명타 증가",
    "CRI_UP": "치명타 증가", "ACCURACY_UP": "적중 증가", "ACC_UP": "적중 증가",
    "EVADE_UP": "회피 증가", "EVA_UP": "회피 증가",
    "DAMAGE_REDUCE": "받는 피해 감소", "DMG_REDUCE": "받는 피해 감소",
    "DEF_PIERCE_UP": "방어 관통 증가", "REMOVE_BUFF": "강화 효과 해제",
    "REMOVE_DEBUFF": "해로운 효과 해제", "COUNTER": "반격",
    "ATK_DOWN": "공격력 감소", "DEF_DOWN": "방어력 감소", "SPD_DOWN": "행동력 감소",
    "CRITICAL_DOWN": "치명타 감소", "ACCURACY_DOWN": "적중 감소", "EVADE_DOWN": "회피 감소",
    "STUN": "기절", "SILENCE": "침묵", "PROVOKE": "도발", "MARK": "표식",
    "IMMOVABLE": "이동 불가", "BLEED": "출혈", "BURN": "화상", "POISON": "중독",
    "PHYATK_UP": "물리 공격력 증가", "FireATK_UP": "화염 공격력 증가",
}
ELEM_LABELS = {"physics": "물리", "fire": "화염", "ice": "냉기",
               "lightning": "전기", "electric": "전기", "true": "고정"}
SKILL_LABELS = {"1": "일반 공격", "2": "스킬", "3": "패시브 1",
                "4": "패시브 2", "5": "패시브 3"}

# 자율 전투 가이드(2025, 아카라이브 150530563) 이미지 표에서 옮긴 지수.
# 열 순서: [부영전 평균, 회로, 빨칩, 파칩, 일반 부품, 일반 모듈, 고급 부품, 고급 모듈, 특수 모듈, 합금, 유전자 씨앗]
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
# (스테이지, 배속, 초, [11개 지수(없으면 None)])
AUTO_STAGE_ROWS = [
    ("낙원 3-4", "PC", 30, [106, 68, 93, 108, 201, 144, None, None, None, None, None]),
    ("낙원 3-4", "PC", 31, [103, 73, 90, 105, 194, 140, None, None, None, None, None]),
    ("낙원 3-4", "PC", 32, [100, 71, 88, 101, 188, 135, None, None, None, None, None]),
    ("요정 3-1", "x5", 30, [102, 60, 82, 59, 187, 187, None, None, None, None, None]),
    ("성역 3-1", "x5", 30, [102, 34, 348, 175, None, None, None, None, None, None, None]),
    ("682", "공통", 30, [101, 94, 94, 125, None, None, 187, 87, None, None, None]),
    ("782", "공통", 30, [99, 100, 95, 98, None, None, 187, 87, None, None, None]),
    ("582", "공통", 30, [85, 76, 104, 143, None, None, 190, 89, None, None, None]),
    ("932", "x5", 30, [93, 151, 181, 121, None, None, 120, 120, 120, 74, None]),
    ("78", "PC", 30, [76, 79, 87, 65, 82, 45, 137, 138, 175, 101, None]),
    ("322", "PC", 30, [85, 29, 100, 13, 225, 180, 100, 100, 100, None, None]),
    ("장미 1-6", "공통", 30, [72, 91, 114, 82, 75, None, 249, 250, None, None, None]),
    ("장미 2-6", "공통", 30, [72, 100, 115, 80, 75, 150, 250, None, None, None, None]),
    ("방주 2-4-2", "x5", 30, [77, 121, 149, 174, 227, 167, None, None, None, 173, 13]),
    ("미니 1-7", "공통", 30, [67, 76, 145, 100, None, None, 88, 87, 87, 118, 8]),
    ("별밤 3-1", "x5", 30, [65, 34, 56, 44, None, None, None, None, None, 409, None]),
    ("지고 1-3B", "공통", 30, [63, 28, 77, 62, None, None, None, None, None, 172, None]),
    ("낙원 3-4 (포티아)", "예전", None, [51, 37, 45, 53, 97, 70, None, None, None, None, None]),
]

AUTO_GUIDE = {
    "title": "자율 전투 가이드 2025-26",
    "source_url": "https://arca.live/b/lastorigin/150530563",
    "published": "2025-10-13",
    "updated_note": "아카라이브 게시글 (작성 2025-10-13). 2026-12-14 수정 표기 확인.",
    "base_by_speed": {
        "x3": ["682", "낙원 3-4s", "78"],
        "x5": ["932", "낙원 3-4s"],
    },
    "base_note": "x3배속 유저: 682 + 낙원 + 78 을 베이스로 골고루 돌되 더 필요한 곳에 무게를 싣고 덜 필요한 곳을 덜어낸다. "
                 "x5배속 유저: 932 + 낙원 을 베이스로 골고루. 재료 밸런스가 크게 무너졌으면 성역, 장미, 별밤 등을 활용. "
                 "최속 30초에 집착하지 말고 1~2초 차이는 넘어가도 된다.",
    "veronica_note": "한국 서버에서는 베로니카가 2026년 4분기 애니 패치로 막혀, 낙원 3-4s 등 베로니카 기반 스테이지는 "
                     "다른 덱으로 5배속을 돌려야 같은 시간이 나온다는 점 주의(가이드 2026-12-14 수정 표기).",
    "craft_caveat": "가이드 원문: 무지성 78 하나만 돌려도 월 600 가성비 제조를 돌리고 부영전이 각각 173만 남는다. "
                    "다만 제조는 비율을 잘못 넣으면 자원이 쉽게 폭사하므로 통계 기반 확률을 이해하고 쓰라고 함.",
    "stage_index_rows": [
        {"stage": s, "speed": sp, "seconds": sec,
         "index": {AUTO_COLUMNS[i][0]: row[i] for i in range(len(AUTO_COLUMNS))
                   if row[i] is not None}}
        for s, sp, sec, row in AUTO_STAGE_ROWS
    ],
    "beggar_combos": [
        {"combo": "장미(30) + 지고", "ratio": "3:3:4",
         "index": {"resources": 66, "circuit": 91, "red_chip": 89, "blue_chip": 68,
                   "normal_parts": 22, "normal_module": 22, "advanced_parts": 37,
                   "advanced_module": 37, "special_module": 37, "alloy": 120}},
        {"combo": "78 + 장미", "ratio": "7:3",
         "index": {"resources": 75, "circuit": 100, "red_chip": 96, "blue_chip": 70,
                   "normal_parts": 80, "normal_module": 54, "advanced_parts": 133,
                   "advanced_module": 134, "special_module": 160, "alloy": 70}},
        {"combo": "78 + 782", "ratio": "5:5",
         "index": {"resources": 88, "circuit": 100, "red_chip": 91, "blue_chip": 81,
                   "normal_parts": 41, "normal_module": 22, "advanced_parts": 162,
                   "advanced_module": 112, "special_module": 87, "alloy": 50}},
        {"combo": "78 + 682 + 낙원", "ratio": "3:4:4",
         "index": {"resources": 95, "circuit": 100, "red_chip": 92, "blue_chip": 101,
                   "normal_parts": 95, "normal_module": 64, "advanced_parts": 106,
                   "advanced_module": 72, "special_module": 52, "alloy": 30}},
        {"combo": "932 + 낙원", "ratio": "7:3",
         "index": {"resources": 97, "circuit": 151, "red_chip": 155, "blue_chip": 117,
                   "normal_parts": 60, "normal_module": 43, "advanced_parts": 84,
                   "advanced_module": 84, "special_module": 84, "alloy": 52}},
        {"combo": "932 + 낙원", "ratio": "5:5",
         "index": {"resources": 100, "circuit": 151, "red_chip": 137, "blue_chip": 115,
                   "normal_parts": 100, "normal_module": 72, "advanced_parts": 60,
                   "advanced_module": 60, "special_module": 60, "alloy": 37}},
        {"combo": "932 + 낙원", "ratio": "3:7",
         "index": {"resources": 102, "circuit": 151, "red_chip": 120, "blue_chip": 112,
                   "normal_parts": 140, "normal_module": 101, "advanced_parts": 36,
                   "advanced_module": 36, "special_module": 36, "alloy": 22}},
        {"combo": "932 + 낙원", "ratio": "1:9",
         "index": {"resources": 105, "circuit": 151, "red_chip": 102, "blue_chip": 109,
                   "normal_parts": 181, "normal_module": 130, "advanced_parts": 12,
                   "advanced_module": 12, "special_module": 12, "alloy": 7}},
        {"combo": "옛날 322 + 582(L)", "ratio": "8:2",
         "index": {"resources": 32, "circuit": 60, "red_chip": 38, "blue_chip": 15,
                   "normal_parts": 68, "normal_module": 55, "advanced_parts": 45,
                   "advanced_module": 37, "special_module": 30}},
    ],
    "jeoljak": {
        "summary": [
            "1쫄작: x3배속 782 등 3종 / x5배속 932 > 기존 3종",
            "3쫄작: x3배속 리오C = 932 / x5배속 932 > 리오C",
            "5쫄작: x3배속 리오C > 932 / x5배속 932 >= 리오C",
        ],
        "stages": ["낙원 3-4 (30s/47s)", "582", "78", "장미 1-6", "장미 2-6",
                   "682", "782", "932 (30s/46s)", "리오보로스 챌린지 2-2C (30s/35s)"],
        "newbie_route": "쫄작은 782 → 리오 2-2c 순으로 종결 (실전압축 뉴비공략). "
                        "거지런은 582 → 782 → 682 + 낙원 3-4s 순으로 종결.",
        "note": "이미지 표의 쫄작 소요 시간(Skill 10/Lv90/Lv100/Lv120 × SS리더·SS·S리더·S·A리더·A·B리더·B)은 "
                "932 30초 기준. x5배속이 필수는 아니고 쾌적함 차이가 크며, 순수 효율 차이는 크지 않다고 가이드에 적혀 있음.",
    },
    "newbie_url": "https://arca.live/b/lastorigin/120070036",
    "unverified": "스테이지 지수는 2025-10-13 가이드 이미지 표를 사람이 옮긴 값이다. "
                  "이후 패치·신규 스테이지로 수치가 달라졌을 수 있다. 원문 이미지와 직접 대조하지 않은 값은 쓰지 않았다.",
}

# 제조식 — 커뮤니티 공식(확률). 값은 모두 [부품, 영양, 전력] 순.
# 영양이 3칸(머리/상부/하부)으로 나뉘는 식은 nutrient_split 으로 표기한다.
MANUFACTURING = {
    "disclaimer": "제조식은 커뮤니티에서 정리한 확률 기반 공식이다. 특정 전투원을 100% 확정으로 뽑는 '저격식'은 없다. "
                  "아래 수치는 공개된 공략 글을 그대로 옮긴 것이고, 실제 확률은 게임 내부 수치에 따라 달라질 수 있다.",
    "normal": {
        "title": "일반 제조 (경장·기동, 중장형 불가)",
        "min_per_slot": 90, "max_per_slot": 990,
        "notes": [
            "총 자원 3~300: B 95% / A 5%",
            "301~600: B 70% / A 28% / S 2%",
            "601~999: B 60% / A 35% / S 5%",
            "1000~1999: B 50% / A 40% / S 8% / SS 2%",
            "2000 이상: B 40% / A 45% / S 12% / SS 3%",
            "부품 400 이상이면 보호기 등장. 부품+전력 1400 이상이면 지원기 배제. "
            "부품이 많을수록 보호기, 영양이 많을수록 경장형, 전력이 많을수록 기동형·공격기 확률이 오른다.",
        ],
        "recipes": [
            {"name": "최소식 (일일 제조용)", "parts": 90, "nutrition": 90, "power": 90,
             "note": "총 270. 일퀘용 최소식."},
            {"name": "SS 2% 범용식", "parts": 400, "nutrition": 300, "power": 300,
             "note": "모든 경장·기동 타입이 나오는 식. 총 1000."},
            {"name": "SS 3% 범용식", "parts": 670, "nutrition": 660, "power": 670,
             "note": "총 2000. 모든 경장·기동 타입."},
            {"name": "SS 3% 지원기 배제식", "parts": 700, "nutrition": 600, "power": 700,
             "note": "부품+전력 1400 이상이라 보호기·공격기만 나온다. 총 2000."},
            {"name": "구 범용식 (2019 기준)", "parts": 690, "nutrition": 230,
             "power": 690, "nutrient_split": [230, 230, 230],
             "note": "머리/상부/하부에 230씩. 오래된 공략의 기본 범용식."},
            {"name": "발키리 저격식 (카더라)", "parts": 700, "nutrition": 430,
             "power": 700, "nutrient_split": [430, 130, 230],
             "note": "확률 보정이 검증되지 않은 카더라 식. 100% 확정 아님."},
        ],
    },
    "special": {
        "title": "특수 제조 (중장형 가능, B등급 없음)",
        "min_per_slot": 900, "max_per_slot": 9900,
        "notes": [
            "고급 모듈 10개: A 65% / S 30% / SS 5%",
            "20개: A 55% / S 35% / SS 10%",
            "50개: A 35% / S 50% / SS 15%",
            "100개: S 80% / SS 20% (S 이상 확정)",
            "부품 4000 이상이면 보호기 등장. 부품+전력 14000 이상이면 지원기 배제. "
            "일반 제조와 달리 총 자원량이 아니라 고급 모듈 수가 등급 확률을 정하고, 자원 배분이 중장형 확률을 올린다.",
        ],
        "recipes": [
            {"name": "최소식 (보호기 배제)", "parts": 900, "nutrition": 900, "power": 900,
             "module": 10, "note": "지원기·공격기 위주. 부품 4000 미만이라 보호기 제외."},
            {"name": "범용식", "parts": 4000, "nutrition": 900, "power": 900,
             "module": 20, "note": "부품 4000 이상이라 보호기 포함 모든 타입."},
            {"name": "중제조 구 범용식 (2019 기준)", "parts": 4000, "nutrition": 1300,
             "power": 4000, "nutrient_split": [1300, 1300, 1300], "module": 20,
             "note": "오래된 공략의 범용식."},
        ],
        "max_recipes": {
            "note": "2025-11-11 아카라이브 '기종별 제조 최대식' 표 (확률 최대화용, 가성비 아님).",
            "rows": [
                {"type": "경장형", "role": "공격기", "parts": 900, "nutrition": 9900, "power": 9900},
                {"type": "경장형", "role": "보호기", "parts": 9900, "nutrition": 9900, "power": 900},
                {"type": "경장형", "role": "지원기", "parts": 900, "nutrition": 9900, "power": 900},
                {"type": "기동형", "role": "공격기", "parts": 900, "nutrition": 900, "power": 9900},
                {"type": "기동형", "role": "보호기", "parts": 9900, "nutrition": 900, "power": 4900},
                {"type": "기동형", "role": "지원기", "parts": 900, "nutrition": 900, "power": 1900},
                {"type": "중장형", "role": "공격기", "parts": 4100, "nutrition": 900, "power": 9900},
                {"type": "중장형", "role": "보호기", "parts": 9900, "nutrition": 900, "power": 900},
                {"type": "중장형", "role": "지원기", "parts": 1900, "nutrition": 900, "power": 900},
            ],
            "source_url": "https://arca.live/b/lastorigin/153401924",
        },
    },
    "equipment": {
        "title": "장비 제조 (칩·OS·보조장비)",
        "notes": [
            "장비 제조는 부품/영양/전력 배분으로 나오는 장비 종류를 노리는 '확률 저격식'이다. 100% 확정이 아니다.",
            "오래된 공략 기준 수치라 현재 패치의 확률표와 다를 수 있다.",
        ],
        "recipes": [
            {"name": "장비 범용식 1 (최소)", "parts": 150, "nutrition": 150, "power": 150},
            {"name": "장비 범용식 2 (표준)", "parts": 210, "nutrition": 210, "power": 210},
            {"name": "장비 범용식 3 (절충)", "parts": 310, "nutrition": 310, "power": 310},
            {"name": "장비 범용식 4 (최대)", "parts": 410, "nutrition": 410, "power": 410},
            {"name": "회로(칩) 저격식 1", "parts": 250, "nutrition": 150, "power": 150,
             "target": "칩"},
            {"name": "회로(칩) 저격식 2", "parts": 150, "nutrition": 150, "power": 250,
             "target": "칩"},
            {"name": "OS(시스템) 저격식", "parts": 150, "nutrition": 250, "power": 150,
             "target": "OS"},
            {"name": "보조장비 저격식", "parts": 250, "nutrition": 150, "power": 250,
             "target": "보조장비"},
        ],
    },
    "sources": [
        {"name": "나무위키 라스트오리진/제작 (미러)", "url": "https://seore.org/w/라스트오리진/제작",
         "note": "SS 등장조건·등급 확률표·추천 SS 제조식"},
        {"name": "나무위키 라스트오리진/제작", "url": "https://namu.wiki/w/라스트오리진/제작",
         "note": "2026-08-16 판"},
        {"name": "아카라이브 기종별 제조 최대식", "url": "https://arca.live/b/lastorigin/153401924",
         "note": "2025-11-11, 확률 최대식 표"},
        {"name": "아카라이브 A급 제조식의 가성비 고찰", "url": "https://arca.live/b/lastorigin/119477808",
         "note": "2024-10-23, 등급 확률표·보호기/지원기 배제 조건"},
        {"name": "네이버 블로그 라스트 오리진 제조식 모음", "url": "https://m.blog.naver.com/jjang986/221496421003",
         "note": "2019-03-24, 장비 제조 저격식·최소/표준식"},
    ],
}

SOURCES = [
    {"name": "멸망 전의 전술 교본 (lo.swaytwig.com)", "url": "https://lo.swaytwig.com/",
     "pages": ["/units", "/units/<uid> (전투원 상세)", "/equips"],
     "endpoints": ["https://lo-swaytwig.b-cdn.net/yaml/korea/filterable.unit.yml",
                   "https://lo-swaytwig.b-cdn.net/yaml/korea/filterable.equip.yml",
                   "https://lo-swaytwig.b-cdn.net/yaml/korea/unit/<uid>.yml",
                   "https://lo-swaytwig.b-cdn.net/yaml/locale/KR.UNIT.yml",
                   "https://lo-swaytwig.b-cdn.net/yaml/locale/KR.EQUIP.yml",
                   "https://lo-swaytwig.b-cdn.net/yaml/locale/KR.WORLD.yml",
                   "https://lo-swaytwig.b-cdn.net/yaml/locale/KR.CORE.yml"],
     "data_date": "사이트 빌드 13255 (2026-12-21 저장소 푸시 기준). 최신 전투원 출시일 2026-11-19.",
     "license_note": "VALOFE 허가 공개 DB. 원본 소스 https://github.com/WolfgangKurz/LastOriginWiki (MIT). 게임 이미지·텍스트 권리는 VALOFE에 있다."},
    {"name": "라스트오리진 채널 — 자율 전투 가이드 2025", "url": "https://arca.live/b/lastorigin/150530563",
     "pages": ["본문 + 이미지 지수 표", "댓글(322·78 관련 메모)"],
     "note": "작성 2025-10-13, 2026-12-14 수정 표기."},
    {"name": "라스트오리진 채널 — 실전압축 뉴비공략", "url": "https://arca.live/b/lastorigin/120070036",
     "pages": ["본문 자율 전투 절"],
     "note": "2026-12-17 수정 표기."},
    {"name": "라스트오리진 채널 — 기종별 제조 최대식", "url": "https://arca.live/b/lastorigin/153401924",
     "pages": ["본문 표"], "note": "2025-11-11."},
]
SOURCES_EXTRA = MANUFACTURING["sources"]

UNVERIFIED = [
    "사이트(lo.swaytwig.com) 데이터는 2026-12-21 빌드(빌드 번호 13255) 기준으로, 최신 전투원은 2026-11-19 출시 ZP95 주피터다. "
    "2026-12-21 이후~2026-12-29 조회일 사이의 신규 전투원·장비·패치는 사이트에 있었더라도 이 저장소 수집 시점에 확인하지 못했을 수 있다.",
    "전투원별 '획득처/드랍 스테이지'는 사이트 상세 YAML의 source 코드를 사이트 소스(EntitySource.ts) 규칙대로 풀어 저장했다. "
    "이벤트/교환소/훈련실 같은 특수 획득처 코드는 카테고리만 표기하고 세부 조건은 생략했다.",
    "스킬 설명은 상세 YAML의 한국어 desc 마크업에서 태그를 걷어내고 <buff>/<val> 플레이스홀더를 가능한 범위에서 풀어 쓴 요약이다. "
    "게임 내 표기와 글자 하나까지 같지는 않을 수 있고, 일부 수치 자리표시자는 '수치'로 남는다.",
    "출격 비용은 사이트 소스(src/libs/Const.1.ts)의 SortieCost 표를 등급/유형/역할/신체 유형으로 계산한 값(링크 0 기준, 링크 5는 풀링크 비용 할인 반영)이다.",
    "자율 전투 스테이지 지수는 2025-10-13 가이드 이미지 표를 옮긴 값이고, 이후 패치로 달라졌을 수 있다. 쫄작 소요 시간 그래프 수치는 옮기지 않고 요약만 담았다.",
    "제조식 수치는 커뮤니티 공략 글을 옮긴 확률 기반 공식으로, 100% 확정 저격식이 아니다. 오래된(2019) 식과 2025~2026년 식을 구분해 표기했다.",
    "실제 PC 게임 화면 OCR 정확도, 스팀/에뮬레이터 창 캡처, scrcpy/ADB 캡처, Windows EXE 실행은 Windows 실기기에서 아직 검증하지 않였다(단위 테스트만 통과).",
]


def _request(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def fetch_cached(url, cache_name, force=False):
    """캐시 파일을 돌려준다. 없거나 force면 내려받아 저장한다."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, cache_name)
    if os.path.isfile(path) and os.path.getsize(path) > 0 and not force:
        return path, False
    data = _request(url)
    with open(path, "wb") as f:
        f.write(data)
    time.sleep(DELAY)
    return path, True


class _YamlLoader(yaml.SafeLoader if yaml else object):
    """게임 데이터 YAML에는 `operator: =`처럼 '=' 단독 스칼라가 들어 있다.
    PyYAML의 기본 리졸버는 이를 tag:yaml.org,2002:value로 해석하므로 문자열로 받는다."""


def _construct_value_tag(loader, node):
    return loader.construct_scalar(node)


if yaml:
    _YamlLoader.add_constructor("tag:yaml.org,2002:value", _construct_value_tag)


def load_yaml(path):
    if yaml is None:
        raise RuntimeError("PyYAML이 필요해 (pip install pyyaml). 수집 스크립트 전용 의존성이고 앱은 쓰지 않아.")
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=_YamlLoader)


def format_hm(seconds):
    """초 -> 'HH:MM'."""
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return None
    total_min = int(round(seconds / 60.0))
    return f"{total_min // 60:02d}:{total_min % 60:02d}"


def _ms_to_date(ms):
    try:
        ms = int(ms)
    except (TypeError, ValueError):
        return None
    if ms <= 0:
        return None
    return datetime.datetime.fromtimestamp(
        ms / 1000.0, tz=datetime.timezone.utc).strftime("%Y-%m-%d")


# ---------- 출격 비용 표 파싱 ----------

_SORTIE_CACHE = {}


def parse_sortie_cost_table(ts_text):
    """Const.1.ts의 SortieCost 표를 {rarity: {class: {role: {body: {currency: [6]}}}}} 로."""
    start = ts_text.find("export const SortieCost")
    if start < 0:
        raise ValueError("SortieCost 표를 못 찾았어.")
    end = ts_text.find("};", start)
    block = ts_text[start:end]
    table = {}
    grade = cls = role = body = currency = None
    for line in block.splitlines():
        m = re.search(r"\[ACTOR_GRADE\.(\w+)\]:\s*\{", line)
        if m:
            grade = m.group(1)
            table.setdefault(grade, {})
            cls = role = body = currency = None
        m = re.search(r"\[ACTOR_CLASS\.(\w+)\]:\s*\{", line)
        if m:
            cls = m.group(1)
            table[grade].setdefault(cls, {})
            role = body = currency = None
        m = re.search(r"\[ROLE_TYPE\.(\w+)\]:\s*\{", line)
        if m:
            role = m.group(1)
            table[grade][cls].setdefault(role, {})
            body = currency = None
        m = re.search(r"\[ACTOR_BODY_TYPE\.(\w+)\]:\s*\{", line)
        if m:
            body = m.group(1)
            table[grade][cls][role].setdefault(body, {})
            currency = None
        m = re.search(r"\[CURRENCY_TYPE\.(\w+)\]:\s*\[([^\]]+)\]", line)
        if m and grade and cls and role and body:
            currency = m.group(1)
            nums = [int(x.strip()) for x in m.group(2).split(",") if x.strip()]
            table[grade][cls][role][body][currency] = nums
    return table


def sortie_cost_for(unit, cost_table):
    """전투원의 출격 비용. 링크 0과 링크 5(풀링크 할인 반영)를 돌려준다."""
    rarity = RARITY.get(unit.get("rarity"), "B")
    cls = {v: k for k, v in CLASS_KEYS.items()}.get(unit.get("type"), "LIGHT")
    role = {v: k for k, v in ROLE_KEYS.items()}.get(unit.get("role"), "ATTACKER")
    body = {v: k for k, v in BODY_KEYS.items()}.get(unit.get("body", 0), "BIOROID")
    try:
        res = cost_table[rarity][cls][role][body]
    except KeyError:
        return None
    def pick(idx):
        out = {}
        for cur_name, cur_key in (("metal", "METAL"), ("nutrient", "NUTRIENT"), ("power", "POWER")):
            arr = res.get(cur_key) or [0] * 6
            out[cur_name] = arr[idx] if idx < len(arr) else 0
        return out
    link0 = pick(0)
    link5 = pick(5)
    discount = None
    for bonus in unit.get("fullLinkBonus") or []:
        if isinstance(bonus, str) and bonus.startswith("Cost_"):
            try:
                discount = int(bonus.split("_")[1])
            except ValueError:
                discount = None
    if discount:
        # 사이트 규칙: 할인율을 곱하고 올림 (Decimal.mul(x, (100-d)/100).ceil())
        for key in ("metal", "nutrient", "power"):
            raw = link5[key]
            link5[key] = -(-raw * (100 - discount) // 100)
    return {"link0": link0, "link5": link5, "full_link_discount": discount}


# ---------- 스킬 설명 정리 ----------

_TAG_RE = re.compile(r"<[^>]+>")
_VAL_RE = re.compile(r"<val\s+([^>]*?)/?>")
_BUFF_RE = re.compile(r'<buff\s+typ="([^"]+)"\s*/?>')
_DMG_RE = re.compile(r'<dmg\s+elem="([^"]+)"\s*/?>')
_IMPORT_RE = re.compile(r'<import\s+[^>]*/?>')


def _resolve_val(attrs, values):
    m = re.search(r'idx="(\d+)"', attrs)
    if not m or not isinstance(values, dict):
        return "수치"
    idx = int(m.group(1))
    data = values.get("data") or []
    if idx >= len(data):
        return "수치"
    entry = data[idx]
    if isinstance(entry, list) and entry:
        entry = entry[0]
    if not isinstance(entry, dict):
        return "수치"
    desc = entry.get("desc") if isinstance(entry.get("desc"), dict) else {}
    raw = desc.get("value")
    try:
        num = float(raw)
    except (TypeError, ValueError):
        return "수치"
    typ = desc.get("type")
    if typ == 1:
        text = f"{abs(num) * 100:g}%"
    else:
        text = f"{abs(num):g}"
    if "inv" in attrs:
        text = "-" + text
    return text


def clean_skill_desc(kr_desc, values):
    """상세 YAML의 한국어 스킬 설명 마크업을 읽기 좋은 평문으로 바꾼다."""
    text = str(kr_desc or "")
    if not text:
        return ""
    text = _DMG_RE.sub(lambda m: ELEM_LABELS.get(m.group(1), m.group(1)) + " 피해", text)

    def replace_buff(match):
        typ = match.group(1)
        tail = _TAG_RE.sub("", text[match.end():match.end() + 25]).lstrip()
        # 뒤에 바로 한국어 설명("공격력 증가" 등)이 이어지면 아이콘/이름을 또 넣지 않는다.
        if re.match(r"[가-힣]", tail):
            return ""
        return BUFF_LABELS.get(typ, "")

    text = _BUFF_RE.sub(replace_buff, text)
    text = _VAL_RE.sub(lambda m: _resolve_val(m.group(1), values), text)
    text = _IMPORT_RE.sub("", text)
    text = text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    text = _TAG_RE.sub("", text)
    text = text.replace("<", " ").replace(">", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def _give_summary(text, limit=160):
    flat = re.sub(r"\s+", " ", text or "").strip()
    if len(flat) <= limit:
        return flat
    cut = flat[:limit]
    for sep in (". ", "다. ", "요. "):
        pos = cut.rfind(sep)
        if pos >= limit * 0.5:
            return cut[:pos + len(sep)].strip()
    return cut.rstrip() + "…"


def build_skills(detail):
    skills = []
    for key in sorted((detail.get("skills") or {}).keys(), key=lambda k: str(k)):
        s = detail["skills"][key]
        desc_kr = (s.get("desc") or {}).get("KR", "")
        plain = clean_skill_desc(desc_kr, s.get("values"))
        plain = plain[:900]
        skills.append({
            "key": str(key),
            "label": SKILL_LABELS.get(str(key), f"스킬 {key}"),
            "desc": plain,
            "summary": _give_summary(plain),
            "target": s.get("target") or "",
            "icon": s.get("icon") or "",
        })
    return skills


# ---------- 획득처 코드 풀기 ----------

def decode_source(code, world_names):
    """사이트 source 코드 하나를 {code, category, label} 로."""
    raw = str(code or "").strip()
    if not raw:
        return None
    star = raw.startswith("*")
    body = raw[1:] if star else raw
    parts = body.split(":")
    head = parts[0]
    if head == "Ev":
        ev = parts[1] if len(parts) > 1 else ""
        stage = parts[2] if len(parts) > 2 else ""
        name = world_names.get("WORLD_" + ev, ev)
        label = f"{name} {stage}".strip()
        return {"code": raw, "category": "이벤트", "label": label}
    if head.isdigit():
        stage = parts[2] if len(parts) > 2 else body
        stage = stage.lstrip("*") if star else stage
        return {"code": raw, "category": "메인스토리", "label": stage}
    mapping = {
        "Exc": "교환소", "Altite": "총력전 교환소", "Alterium": "영전 교환소",
        "RefinedAlterium": "변화의 성소 교환소", "InfiniteWar": "총력전",
        "NewEternalWar": "변화의 성소", "Sub": "외전", "TR": "전술 훈련실",
        "Cha": "외부 통신 요청", "Limited": "한정", "Uninstalled": "미실장",
        "Roguelike": "로그라이크", "Daily": "일일 훈련", "Private": "전용장비",
    }
    if head in mapping:
        cat = mapping[head]
        label = cat
        if head == "Private" and len(parts) > 1:
            label = f"전용장비 ({parts[1]})"
        return {"code": raw, "category": cat, "label": label}
    if head.startswith("Cha"):
        return {"code": raw, "category": "외부 통신 요청", "label": "외부 통신 요청"}
    return {"code": raw, "category": "기타", "label": body}


def build_drops(source_groups, world_names):
    drops = []
    seen = set()
    for group in source_groups or []:
        entries = group if isinstance(group, list) else [group]
        for code in entries:
            item = decode_source(code, world_names)
            if not item:
                continue
            key = (item["category"], item["label"])
            if key in seen:
                continue
            seen.add(key)
            drops.append(item)
    return drops


def summarize_drops(drops, limit=8):
    """화면에 한 줄로 보여줄 획득처 요약."""
    if not drops:
        return "획득처 정보 없음"
    by_cat = {}
    order = []
    for d in drops:
        cat = d["category"]
        if cat not in by_cat:
            by_cat[cat] = []
            order.append(cat)
        by_cat[cat].append(d["label"])
    parts = []
    for cat in order[:6]:
        labels = by_cat[cat]
        shown = ", ".join(labels[:3])
        if len(labels) > 3:
            shown += f" 외 {len(labels) - 3}개"
        if cat == "메인스토리":
            parts.append(shown)
        elif cat == "이벤트":
            parts.append(f"이벤트: {shown}")
        else:
            parts.append(f"{cat}: {shown}" if labels[0] != cat else cat)
    if len(order) > 6:
        parts.append(f"외 카테고리 {len(order) - 6}개")
    return " · ".join(parts)


# ---------- 수집 ----------

def collect(force=False):
    log = {"fetched": 0, "cached": 0, "errors": []}

    def get(url, name):
        try:
            path, fetched = fetch_cached(url, name, force=force)
            if fetched:
                log["fetched"] += 1
            else:
                log["cached"] += 1
            return path
        except (urllib.error.URLError, OSError) as exc:
            log["errors"].append(f"{url}: {exc}")
            return None

    core_files = {
        "units": (f"{CDN}/korea/filterable.unit.yml", "filterable.unit.yml"),
        "equips": (f"{CDN}/korea/filterable.equip.yml", "filterable.equip.yml"),
        "unit_loc": (f"{CDN}/locale/KR.UNIT.yml", "KR.UNIT.yml"),
        "equip_loc": (f"{CDN}/locale/KR.EQUIP.yml", "KR.EQUIP.yml"),
        "world_loc": (f"{CDN}/locale/KR.WORLD.yml", "KR.WORLD.yml"),
        "core_loc": (f"{CDN}/locale/KR.CORE.yml", "KR.CORE.yml"),
        "buildtime": (f"{CDN}/buildtime.yml", "buildtime.yml"),
        "const": (f"{SOURCE_REPO_RAW}/src/libs/Const.1.ts", "Const.1.ts"),
    }
    paths = {}
    for key, (url, name) in core_files.items():
        p = get(url, name)
        if p is None:
            raise RuntimeError(f"필수 파일 수집 실패: {url} ({log['errors'][-1]})")
        paths[key] = p

    units_raw = load_yaml(paths["units"])
    equips_raw = load_yaml(paths["equips"])
    unit_loc = load_yaml(paths["unit_loc"]) or {}
    equip_loc = load_yaml(paths["equip_loc"]) or {}
    world_loc = load_yaml(paths["world_loc"]) or {}
    cost_table = parse_sortie_cost_table(open(paths["const"], encoding="utf-8").read())
    buildtime = open(paths["buildtime"], encoding="utf-8").read().strip()

    # 전투원 상세 (획득처·스킬 설명) — 순차 다운로드
    details = {}
    for i, u in enumerate(units_raw):
        uid = u["uid"]
        p = get(f"{CDN}/korea/unit/{uid}.yml", f"unit_{uid}.yml")
        if p is None:
            continue
        try:
            details[uid] = load_yaml(p) or {}
        except Exception as exc:  # 깨진 파일은 건너뛰고 기록
            log["errors"].append(f"unit {uid} parse: {exc}")

    units = []
    for u in units_raw:
        uid = u["uid"]
        d = details.get(uid) or {}
        raw_craft = u.get("craft")
        craft = raw_craft if isinstance(raw_craft, int) and not isinstance(raw_craft, bool) and raw_craft > 0 else None
        skills = build_skills(d) if d else []
        drops = build_drops(d.get("source"), world_loc)
        name = unit_loc.get(f"UNIT_{uid}") or uid
        entry = {
            "id": u.get("id"),
            "uid": uid,
            "name": name,
            "short_name": unit_loc.get(f"UNIT_SHORT_{uid}") or unit_loc.get(f"UNIT_ALIAS_{uid}") or "",
            "alias": unit_loc.get(f"UNIT_ALIAS_{uid}") or "",
            "rarity": RARITY.get(u.get("rarity"), "?"),
            "rarity_num": u.get("rarity"),
            "type": UNIT_TYPE.get(u.get("type"), "?"),
            "role": UNIT_ROLE.get(u.get("role"), "?"),
            "body": UNIT_BODY.get(u.get("body", 0), "?"),
            "craftable": bool(craft),
            "craft_seconds": craft,
            "craft_time": format_hm(craft),
            "release_date": _ms_to_date(u.get("releaseDate")),
            "sortie_cost": sortie_cost_for(u, cost_table),
            "skills": skills,
            "skill_summary": _give_summary(" / ".join(
                f"{s['label']}: {s['summary']}" for s in skills if s["summary"]), 220),
            "drops": drops,
            "drop_summary": summarize_drops(drops),
        }
        units.append(entry)

    equips = []
    for e in equips_raw:
        fk = e.get("fullKey") or ""
        raw_craft = e.get("craft")
        craft = raw_craft if isinstance(raw_craft, int) and not isinstance(raw_craft, bool) and raw_craft > 0 else None
        drops = build_drops(e.get("source"), world_loc)
        entry = {
            "key": e.get("key") or "",
            "full_key": fk,
            "name": equip_loc.get(f"EQUIP_{fk}") or fk,
            "alias": equip_loc.get(f"EQUIP_ALIAS_{fk}") or "",
            "desc": equip_loc.get(f"EQUIP_DESC_{fk}") or "",
            "rarity": RARITY.get(e.get("rarity"), "?"),
            "rarity_num": e.get("rarity"),
            "type": EQUIP_TYPE.get(e.get("type"), "?"),
            "type_code": e.get("type"),
            "craftable": bool(craft),
            "craft_seconds": craft,
            "craft_time": format_hm(craft),
            "effect_codes": [x.get("type") for x in (e.get("effects") or []) if isinstance(x, dict)],
            "drops": drops,
            "drop_summary": summarize_drops(drops),
        }
        equips.append(entry)

    # 같은 이름의 장비가 등급별로 여러 개 있으면 이름 뒤에 등급(과 필요하면 키)을 붙여 구분한다.
    from collections import Counter
    name_counts = Counter(e["name"] for e in equips)
    for e in equips:
        e["base_name"] = e["name"]
    for e in equips:
        if name_counts[e["base_name"]] > 1:
            e["name"] = f"{e['base_name']} ({e['rarity']})"
    still = Counter(e["name"] for e in equips)
    for e in equips:
        if still[e["name"]] > 1:
            e["name"] = f"{e['base_name']} ({e['rarity']}, {e['full_key']})"

    # 제조 시간 인덱스는 앱에서 계산하지만, 수치 점검용으로 통계에 개수를 남긴다.
    craft_times = {}
    for item in units + equips:
        t = item.get("craft_time")
        if t:
            craft_times.setdefault(t, {"units": 0, "equips": 0})
            craft_times[t]["units" if "uid" in item else "equips"] += 1

    stats = {
        "units_total": len(units),
        "units_craftable": sum(1 for u in units if u["craftable"]),
        "units_with_skills": sum(1 for u in units if u["skills"]),
        "units_with_drops": sum(1 for u in units if u["drops"]),
        "equips_total": len(equips),
        "equips_craftable": sum(1 for e in equips if e["craftable"]),
        "equips_with_drops": sum(1 for e in equips if e["drops"]),
        "distinct_craft_times": len(craft_times),
        "unit_details_fetched": len(details),
        "auto_stage_rows": len(AUTO_STAGE_ROWS),
        "auto_combos": len(AUTO_GUIDE["beggar_combos"]),
        "source_errors": len(log["errors"]),
    }

    payload = {
        "schema_version": 1,
        "game": "라스트 오리진 (Last Origin)",
        "data_date": DATA_DATE,
        "data_date_label": f"사이트 빌드 {buildtime} (2026-12-21 기준) · 조회일 {COLLECTED_AT}",
        "collected_at": COLLECTED_AT,
        "sources": SOURCES + SOURCES_EXTRA,
        "unverified": UNVERIFIED,
        "enums": {
            "rarity": {str(k): v for k, v in RARITY.items()},
            "unit_type": {str(k): v for k, v in UNIT_TYPE.items()},
            "unit_role": {str(k): v for k, v in UNIT_ROLE.items()},
            "unit_body": {str(k): v for k, v in UNIT_BODY.items()},
            "equip_type": {str(k): v for k, v in EQUIP_TYPE.items()},
        },
        "units": units,
        "equips": equips,
        "manufacturing": MANUFACTURING,
        "autonomous": AUTO_GUIDE,
        "stats": stats,
    }
    return payload, log


def write_outputs(payload):
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with open(OUT_BUNDLE, "w", encoding="utf-8", newline="\n") as f:
        f.write('"""lastorigin_data.json을 그대로 심어 둔 번들 (자동 생성 — scripts/fetch_data.py).\n\n')
        f.write('JSON 파일이 없거나 못 읽을 때의 폴백입니다. 직접 고치지 마세요.\n"""\n\n')
        f.write("DATA_JSON = " + repr(text) + "\n")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    force = "--force" in argv
    payload, log = collect(force=force)
    write_outputs(payload)
    print(f"수집 완료: 새로 받음 {log['fetched']}개, 캐시 {log['cached']}개, 오류 {len(log['errors'])}건")
    for err in log["errors"][:10]:
        print("  오류:", err)
    s = payload["stats"]
    print(f"전투원 {s['units_total']} (제조 가능 {s['units_craftable']}, 스킬 {s['units_with_skills']}, 획득처 {s['units_with_drops']})")
    print(f"장비 {s['equips_total']} (제조 가능 {s['equips_craftable']}, 획득처 {s['equips_with_drops']})")
    print(f"제조 시간 종류 {s['distinct_craft_times']} · JSON {os.path.getsize(OUT_JSON):,} bytes")
    return 0 if not log["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
