"""도감 검색 테스트 (속도 < 1초 포함)."""

import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import data, search


class SearchTest(unittest.TestCase):
    def test_search_by_name(self):
        results = search.search_all("라비아타")
        self.assertGreater(len(results), 0)
        self.assertEqual(results[0]["kind"], search.KIND_UNIT)
        self.assertIn("라비아타", results[0]["name"])

    def test_search_by_craft_time(self):
        results = search.search_all("", craft_time="04:30")
        names = {r["name"] for r in results}
        self.assertIn("AT72 라인리터", names)
        self.assertIn("A-6 이오", names)
        self.assertTrue(all(r["obj"].get("craft_time") == "04:30" for r in results))

    def test_search_equipment_effect_text(self):
        results = search.search_all("공격력을 높입니다", kind=search.KIND_EQUIP)
        self.assertGreater(len(results), 0)
        self.assertTrue(all(r["kind"] == search.KIND_EQUIP for r in results))

    def test_filter_kind_rarity_type_role(self):
        results = search.search_all("", kind=search.KIND_UNIT, rarity="SS",
                                    unit_type="중장형", role="보호기")
        self.assertGreater(len(results), 0)
        for r in results:
            obj = r["obj"]
            self.assertEqual(obj["rarity"], "SS")
            self.assertEqual(obj["type"], "중장형")
            self.assertEqual(obj["role"], "보호기")

    def test_filter_drop_stage(self):
        results = search.search_all("", drop="EP4-3B")
        self.assertGreater(len(results), 0)
        for r in results:
            labels = " ".join(d["label"] for d in r["obj"]["drops"])
            self.assertIn("EP4-3B", labels)

    def test_filter_equip_by_time_and_rarity(self):
        results = search.search_all("", kind=search.KIND_EQUIP, craft_time="00:10")
        self.assertGreater(len(results), 0)
        for r in results:
            self.assertEqual(r["obj"]["craft_time"], "00:10")

    def test_detail_text_unit_and_equip(self):
        r = search.search_all("콘스탄챠 S2")[0]
        lines = search.detail_text(r)
        self.assertTrue(any("제조 시간: 01:50" in ln for ln in lines))
        r2 = search.search_all("출력 강화 회로 RE", kind=search.KIND_EQUIP)[0]
        lines2 = search.detail_text(r2)
        self.assertTrue(any("효과:" in ln for ln in lines2))

    def test_search_is_fast_under_one_second(self):
        start = time.perf_counter()
        results = search.search_all("회로")
        elapsed = time.perf_counter() - start
        self.assertGreater(len(results), 0)
        self.assertLess(elapsed, 1.0)


if __name__ == "__main__":
    unittest.main()
