"""가이드 탭 테스트: 오전 9시 KST 리셋 계산, 숙제 체크 저장/복원, JSON 무결성, 필터링."""

import datetime
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import data, storage, validation, viewmodel

GUIDE_PATH = os.path.join(ROOT, "lastorigin_helper", "data", "beginner_guide.json")
KST = datetime.timezone(datetime.timedelta(hours=9))


def kst(y, m, d, hh=12, mm=0, ss=0):
    return datetime.datetime(y, m, d, hh, mm, ss, tzinfo=KST)


class GuideResetDateTest(unittest.TestCase):
    def test_before_9am_is_previous_day(self):
        self.assertEqual(viewmodel.guide_reset_date(kst(2026, 12, 30, 8, 59)), "2026-12-29")
        self.assertEqual(viewmodel.guide_reset_date(kst(2026, 12, 30, 0, 0)), "2026-12-29")

    def test_at_9am_is_new_day(self):
        self.assertEqual(viewmodel.guide_reset_date(kst(2026, 12, 30, 9, 0)), "2026-12-30")
        self.assertEqual(viewmodel.guide_reset_date(kst(2026, 12, 30, 23, 59)), "2026-12-30")

    def test_other_timezone_converted_to_kst(self):
        # UTC 2026-12-29 23:30 = KST 2026-12-30 08:30 → 아직 전날 키
        utc = datetime.timezone.utc
        before = datetime.datetime(2026, 12, 29, 23, 30, tzinfo=utc)
        self.assertEqual(viewmodel.guide_reset_date(before), "2026-12-29")
        # UTC 2026-12-30 00:30 = KST 2026-12-30 09:30 → 새 날 키
        after = datetime.datetime(2026, 12, 30, 0, 30, tzinfo=utc)
        self.assertEqual(viewmodel.guide_reset_date(after), "2026-12-30")

    def test_naive_datetime_treated_as_kst(self):
        self.assertEqual(viewmodel.guide_reset_date(datetime.datetime(2026, 12, 30, 8, 59)),
                         "2026-12-29")

    def test_next_reset_and_remaining_text(self):
        now = kst(2026, 12, 29, 17, 11)
        self.assertEqual(viewmodel.guide_next_reset(now), kst(2026, 12, 30, 9, 0))
        self.assertEqual(viewmodel.guide_reset_remaining_text(now), "15시간 49분")
        self.assertEqual(viewmodel.guide_reset_remaining_text(kst(2026, 12, 30, 8, 45)), "15분")
        self.assertEqual(viewmodel.guide_reset_remaining_text(kst(2026, 12, 30, 6, 0)), "3시간")
        self.assertEqual(viewmodel.guide_reset_remaining_text(kst(2026, 12, 30, 8, 59, 30)),
                         "1분 미만")

    def test_day_label_crosses_9am(self):
        self.assertEqual(viewmodel.guide_day_label(kst(2026, 12, 30, 8, 0)), "2026-12-29 (화)")
        self.assertEqual(viewmodel.guide_day_label(kst(2026, 12, 30, 9, 0)), "2026-12-30 (수)")


class GuideChecklistStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, storage.GUIDE_STATE_FILENAME)
        self.ids = viewmodel.guide_checklist_ids()

    def tearDown(self):
        self.tmp.cleanup()

    def test_checklist_has_nine_items(self):
        self.assertEqual(len(self.ids), 9)
        self.assertEqual(len(set(self.ids)), 9)
        labels = [viewmodel.guide_checklist_label(i) for i in viewmodel.guide_checklist()]
        self.assertTrue(any("구역 순찰" in label and "10회" in label for label in labels))
        self.assertTrue(any("총력전 티켓" in label for label in labels))

    def test_save_and_restore_same_day(self):
        storage.save_guide_state(self.path, "2026-12-29", ["patrol", "boss"], self.ids)
        state = storage.load_guide_state(self.path, "2026-12-29", self.ids)
        self.assertEqual(state["date"], "2026-12-29")
        self.assertEqual(state["checked"], ["patrol", "boss"])

    def test_rollover_after_reset_time_clears_checks(self):
        storage.save_guide_state(self.path, "2026-12-29", ["patrol", "boss"], self.ids)
        # 오전 9시가 지나 날짜 키가 30일로 바뀌면 빈 목록
        state = storage.load_guide_state(self.path, "2026-12-30", self.ids)
        self.assertEqual(state["date"], "2026-12-30")
        self.assertEqual(state["checked"], [])

    def test_missing_or_corrupt_file_returns_empty(self):
        self.assertEqual(storage.load_guide_state(self.path, "2026-12-29", self.ids)["checked"], [])
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        self.assertEqual(storage.load_guide_state(self.path, "2026-12-29", self.ids)["checked"], [])

    def test_normalize_drops_unknown_and_duplicate_ids(self):
        state = storage.normalize_guide_state(
            {"date": "2026-12-29", "checked": ["patrol", "patrol", "nope", 3]}, self.ids)
        self.assertEqual(state["checked"], ["patrol"])
        self.assertEqual(storage.normalize_guide_state("junk", self.ids)["checked"], [])


class GuideDataTest(unittest.TestCase):
    def test_json_file_valid_and_matches_bundle(self):
        with open(GUIDE_PATH, encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(validation.validate_guide(payload), [])
        from lastorigin_helper import guide_bundle
        self.assertEqual(json.loads(guide_bundle.GUIDE_JSON), payload)
        self.assertEqual(data.BEGINNER_GUIDE, payload)

    def test_seven_sections_with_required_chips(self):
        guide = data.BEGINNER_GUIDE
        self.assertEqual(len(guide["sections"]), 7)
        chips = [s["chip"] for s in guide["sections"]]
        self.assertEqual(chips, ["시작", "올타임", "따라잡기", "복귀", "자율전투", "FAQ", "중반목표"])
        titles = [s["title"] for s in guide["sections"]]
        for needle in ("1. 시작 세팅", "올타임 최속 성장 가이드 (93650539)",
                       "복귀 뉴비 따라잡기 가이드 (120943307)",
                       "2. 복귀·이벤트 1일 남은 경우",
                       "3. 자율전투·거지런·쫄작 순서", "4. 뉴비 실수 방지 FAQ",
                       "5. 중반 목표 (레모네이드·총력전)"):
            self.assertIn(needle, titles)

    def test_every_section_cites_a_source_url(self):
        guide = data.BEGINNER_GUIDE
        urls = {s["key"]: s["url"] for s in guide["sources"]}
        for section in guide["sections"]:
            cites = viewmodel.guide_section_sources(section, guide)
            self.assertTrue(cites, section["title"])
            for src in cites:
                self.assertRegex(urls[src["key"]], r"^https://")
        all_urls = " ".join(urls.values())
        self.assertIn("arca.live/b/lastorigin/120070036", all_urls)
        self.assertIn("namu.moe", all_urls)
        for needle in ("93650539", "120943307", "121052058", "120651056",
                       "120648573", "154076229", "121554453", "124553746",
                       "167208881", "166900612"):
            self.assertIn(f"https://arca.live/b/lastorigin/{needle}", all_urls)

    def test_verified_facts_present(self):
        guide = data.BEGINNER_GUIDE
        text = json.dumps(guide, ensure_ascii=False)
        for needle in ("582 → 782 → 682 + 낙원 3-4s", "782 → 리오 2-2c",
                       "회수 시점이 확률업 기간", "물품(모듈·재료)",
                       "B~S급은 명함 제외 분해", "자원(부품·영양·전력)",
                       "풀링 1개", "12-16", "13-16", "13-42", "총력전",
                       "구글 로그인", "리세마라 불필요", "계정 구매 금지"):
            self.assertIn(needle, text, needle)

    def test_alltime_and_catchup_verified_facts_and_disclosure(self):
        guide = data.BEGINNER_GUIDE
        by_key = {s["key"]: s for s in guide["sections"]}
        alltime = by_key["alltime"]
        catchup = by_key["catchup"]
        self.assertEqual(alltime["title"], "올타임 최속 성장 가이드 (93650539)")
        self.assertEqual(catchup["title"], "복귀 뉴비 따라잡기 가이드 (120943307)")
        # 원문 451 접근 제한과 인용 글 기반 정리임을 카드 요약에 밝힌다.
        self.assertIn("451", alltime["summary"])
        self.assertIn("93650539", alltime["summary"])
        self.assertIn("451", catchup["summary"])
        self.assertIn("120943307", catchup["summary"])
        alltime_text = json.dumps(alltime, ensure_ascii=False)
        for needle in ("[불가사리][홍련][이터니티] / [빈칸][뽀끄루][마리]",
                       "5-8EX", "티아멧", "100렙", "부스터 쓰면 2시간", "스킬렙 10",
                       "스쿼드 출격 포드 확장", "총 5개", "70참치·100참치",
                       "스쿼드 프리셋 슬롯", "1,000칸", "자율전투 4시간",
                       "임시 대기실", "일반 전투원 대기실",
                       "5-8EX → 6-1 ~ 6-8 → 7-8 → 9-8 → 11-8 → 12-16 (레모네이드 베타)",
                       "13-16 (감마)", "13-42 (엡실론)",
                       "CLASSIC", "OLD", "전투 지도", "11-04", "롤백", "REBOOT"):
            self.assertIn(needle, alltime_text, needle)
        catchup_text = json.dumps(catchup, ensure_ascii=False)
        for needle in ("사이클롭스 프린세스", "찐조", "마리·이터니티", "12구역",
                       "치명 86", "스탯창의 최종 확률/수치", "4별", "클리어 시간 단축",
                       "B급 하나", "게임을 꺼도", "오프통발", "변화의 성소",
                       "50렙", "킵"):
            self.assertIn(needle, catchup_text, needle)
        # 두 카드 모두 원문·인용 글 출처 버튼이 6개씩 달린다.
        sources = {s["key"]: s for s in guide["sources"]}
        self.assertEqual(sources["alltime"]["url"], "https://arca.live/b/lastorigin/93650539")
        self.assertEqual(sources["catchup"]["url"], "https://arca.live/b/lastorigin/120943307")
        self.assertEqual(len(viewmodel.guide_section_sources(alltime, guide)), 6)
        self.assertEqual(len(viewmodel.guide_section_sources(catchup, guide)), 6)

    def test_validate_guide_catches_errors(self):
        guide = json.loads(json.dumps(data.BEGINNER_GUIDE))
        guide["sections"][0]["source_keys"] = ["missing"]
        guide["daily_checklist"][0]["id"] = ""
        errors = validation.validate_guide(guide)
        self.assertTrue(any("missing" in e for e in errors))
        self.assertTrue(any("daily_checklist" in e for e in errors))
        self.assertTrue(validation.validate_guide("nope"))

    def test_load_guide_payload_fallback(self):
        payload = data.load_guide_payload()
        self.assertEqual(len(payload["sections"]), 7)
        with self.assertRaises(OSError):
            data.load_guide_payload("/no/such/beginner_guide.json")


class GuideViewModelTest(unittest.TestCase):
    def test_filters_include_all_and_seven_sections(self):
        filters = viewmodel.guide_filters(data.BEGINNER_GUIDE)
        self.assertEqual([label for _key, label in filters],
                         ["전체", "시작", "올타임", "따라잡기", "복귀", "자율전투", "FAQ", "중반목표"])

    def test_filter_all_returns_seven_and_single_returns_one(self):
        guide = data.BEGINNER_GUIDE
        self.assertEqual(len(viewmodel.guide_sections(guide, "all")), 7)
        self.assertEqual(len(viewmodel.guide_sections(guide)), 7)
        faq = viewmodel.guide_sections(guide, "faq")
        self.assertEqual(len(faq), 1)
        self.assertEqual(faq[0]["key"], "faq")
        self.assertEqual(viewmodel.guide_sections(guide, "nope"), [])
        self.assertEqual(viewmodel.guide_sections(guide, "mid")[0]["chip"], "중반목표")
        self.assertEqual(viewmodel.guide_sections(guide, "alltime")[0]["title"],
                         "올타임 최속 성장 가이드 (93650539)")
        self.assertEqual(viewmodel.guide_sections(guide, "catchup")[0]["title"],
                         "복귀 뉴비 따라잡기 가이드 (120943307)")

    def test_heading_text(self):
        self.assertEqual(viewmodel.guide_heading_text(data.BEGINNER_GUIDE, "all"),
                         "전체 · 섹션 7/7")
        self.assertEqual(viewmodel.guide_heading_text(data.BEGINNER_GUIDE, "faq"),
                         "FAQ · 섹션 1/7")
        self.assertEqual(viewmodel.guide_heading_text(data.BEGINNER_GUIDE, "alltime"),
                         "올타임 · 섹션 1/7")

    def test_items_and_labels(self):
        guide = data.BEGINNER_GUIDE
        faq = viewmodel.guide_sections(guide, "faq")[0]
        items = viewmodel.guide_items(faq)
        self.assertTrue(items and all(i["head"] and i["text"] for i in items))
        self.assertTrue(all(i["head"].startswith("Q.") for i in items))
        label = viewmodel.guide_checklist_label(viewmodel.guide_checklist(guide)[0])
        self.assertIn(" — ", label)


if __name__ == "__main__":
    unittest.main()
