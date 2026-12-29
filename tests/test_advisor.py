"""인식 결과(전투원·장비·제조 시간) 테스트."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import advisor, data


class TimeCandidateTest(unittest.TestCase):
    def test_time_returns_all_unit_and_equip_candidates(self):
        entry = advisor.time_entry("04:30")
        self.assertEqual(entry["kind"], "time")
        self.assertEqual(entry["unit_count"], 2)
        self.assertEqual(set(entry["unit_names"]), {"AT72 라인리터", "A-6 이오"})
        text = "\n".join(entry["lines"])
        for name in ("AT72 라인리터", "A-6 이오"):
            self.assertIn(name, text)

    def test_time_with_more_candidates_lists_every_one(self):
        entry = advisor.time_entry("01:00")
        self.assertEqual(entry["unit_count"] + entry["equip_count"], 13)
        text = "\n".join(entry["lines"])
        for uid in entry["units"]:
            self.assertIn(data.UNIT_BY_UID[uid]["name"], text)
        for key in entry["equips"]:
            self.assertIn(data.EQUIP_BY_KEY[key]["name"], text)
    def test_unknown_time_says_unverified(self):
        entry = advisor.time_entry("77:77")
        self.assertEqual(entry["unit_count"], 0)
        self.assertEqual(entry["equip_count"], 0)
        text = "\n".join(entry["lines"])
        self.assertIn("없어", text)
        self.assertIn("미확인", text)

    def test_time_02_15_has_unit_and_equip(self):
        entry = advisor.time_entry("02:15")
        self.assertEqual(entry["unit_names"], ["켈베로스"])
        self.assertEqual(entry["equip_count"], 1)


class UnitAdviceTest(unittest.TestCase):
    def test_unit_name_gives_full_info(self):
        result = advisor.advise("콘스탄챠 S2")
        self.assertEqual(result["primary"], "unit")
        self.assertIn("콘스탄챠 S2", result["headline"])
        text = "\n".join(result["lines"])
        self.assertIn("01:50", text)
        self.assertIn("부품 10 · 영양 16 · 전력 3", text)
        self.assertIn("EP4-3B", text)
        self.assertIn("[스킬]", text)
        self.assertIn("일반 공격", text)

    def test_fuzzy_unit_name_flagged(self):
        result = advisor.advise("라비아타 프로토타잎")
        self.assertEqual(result["primary"], "unit")
        text = "\n".join(result["lines"])
        self.assertIn("오인식 추정 매칭", text)

    def test_non_craftable_unit_says_no_craft(self):
        result = advisor.advise("라비아타 프로토타입")
        text = "\n".join(result["lines"])
        self.assertIn("제조 불가", text)

    def test_unit_without_drops_says_unverified(self):
        result = advisor.advise("ZP95 주피터")
        text = "\n".join(result["lines"])
        self.assertIn("획득처 정보 없음", text)


class EquipAdviceTest(unittest.TestCase):
    def test_equip_name_gives_effect_and_time(self):
        result = advisor.advise("출력 강화 회로 RE")
        self.assertEqual(result["primary"], "equip")
        text = "\n".join(result["lines"])
        self.assertIn("00:10", text)
        self.assertIn("공격력", text)
        self.assertIn("칩", text)

    def test_equip_alias_matched(self):
        result = advisor.advise("공칩")
        self.assertEqual(result["primary"], "equip")
        self.assertIn("출력 강화 회로 RE", result["headline"])


class MixedAdviceTest(unittest.TestCase):
    def test_screen_with_time_and_name(self):
        result = advisor.advise("제조 시간 01:50\n콘스탄챠 S2")
        self.assertEqual(result["kind"], "mixed")
        self.assertEqual(result["primary"], "time")
        kinds = [e["kind"] for e in result["entries"]]
        self.assertEqual(kinds, ["time", "unit"])
        self.assertIn("+1건", result["headline"])

    def test_empty_text(self):
        result = advisor.advise("   ")
        self.assertEqual(result["kind"], "none")
        self.assertIsNone(result["pick"])

    def test_unknown_text_unverified(self):
        result = advisor.advise("전혀 모르는 문장 ㅋㅋㅋ")
        self.assertEqual(result["kind"], "unknown")
        self.assertIsNone(result["pick"])
        self.assertIn("미확인", result["headline"])

    def test_time_within_sentence(self):
        result = advisor.advise("제조 완료까지 04:30 남았습니다")
        self.assertEqual(result["primary"], "time")
        self.assertEqual(result["entries"][0]["time"], "04:30")


if __name__ == "__main__":
    unittest.main()
