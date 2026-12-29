"""퍼지 매칭·제조 시간 추출 테스트."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import data, matching


class NormalizeTest(unittest.TestCase):
    def test_normalize_strips_space_and_punct(self):
        self.assertEqual(matching.normalize("라비아타 프로토타입!"), "라비아타프로토타입")
        self.assertEqual(matching.normalize("  T-75 워울프 "), "t75워울프")

    def test_similarity(self):
        self.assertEqual(matching.similarity("라비아타", "라비아타"), 1.0)
        self.assertGreater(matching.similarity("라비아타프로토타입", "라비아타프로토타잎"), 0.85)


class FindNamesTest(unittest.TestCase):
    def test_exact_unit_name(self):
        hits = matching.find_names("전투원 콘스탄챠 S2 획득", data.UNIT_NAMES)
        self.assertEqual(hits[0]["name"], "콘스탄챠 S2")
        self.assertTrue(hits[0]["exact"])

    def test_ocr_typo_fuzzy(self):
        # 한 글자 오인식
        hits = matching.find_names("라비아타 프로토타잎", data.UNIT_NAMES)
        names = [h["name"] for h in hits]
        self.assertIn("라비아타 프로토타입", names)
        fuzzy = [h for h in hits if h["name"] == "라비아타 프로토타입"][0]
        self.assertFalse(fuzzy["exact"])

    def test_equip_name_found(self):
        hits = matching.find_names("제조 완료: 출력 강화 회로 RE", data.EQUIP_NAMES)
        self.assertEqual(hits[0]["name"], "출력 강화 회로 RE")

    def test_no_false_positive_for_random_text(self):
        hits = matching.find_names("아무 관련 없는 문장입니다 123", data.UNIT_NAMES)
        self.assertEqual(hits, [])

    def test_short_name_requires_word_boundary(self):
        # 2글자 이름 '토모'는 단어 경계에서만
        hits = matching.find_names("토목공사", data.UNIT_NAMES)
        self.assertNotIn("토모", [h["name"] for h in hits])
        hits2 = matching.find_names("T-75 워울프", data.UNIT_NAMES)
        self.assertIn("T-75 워울프", [h["name"] for h in hits2])


class CraftTimeTest(unittest.TestCase):
    def test_extract_hh_mm(self):
        self.assertEqual(matching.extract_craft_times("제조 시간 04:30"), ["04:30"])
        self.assertEqual(matching.extract_craft_times("02:15"), ["02:15"])

    def test_extract_full_width_colon_and_single_digit_hour(self):
        self.assertEqual(matching.extract_craft_times("4：30"), ["04:30"])
        self.assertEqual(matching.extract_craft_times("01:50:00"), ["01:50"])

    def test_extract_korean_time(self):
        self.assertEqual(matching.extract_craft_times("4시간 30분"), ["04:30"])

    def test_extract_dedup_and_order(self):
        self.assertEqual(matching.extract_craft_times("04:30 ... 02:15 ... 04:30"),
                         ["04:30", "02:15"])

    def test_invalid_minutes_ignored(self):
        self.assertEqual(matching.extract_craft_times("04:99"), [])
        self.assertEqual(matching.canonical_time(4, 99), None)
        self.assertEqual(matching.canonical_time("4", "30"), "04:30")

    def test_nearest_times(self):
        times = ["04:30", "04:32", "05:00"]
        self.assertEqual(matching.nearest_times("04:31", times, max_diff_minutes=1),
                         [(1, "04:30"), (1, "04:32")])
        self.assertEqual(matching.nearest_times("04:31", times, max_diff_minutes=0), [])


if __name__ == "__main__":
    unittest.main()
