"""데이터 로드·스키마·출처·수집 규모 점검."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import data, validation


class DataSchemaTest(unittest.TestCase):
    def test_payload_passes_validation(self):
        errors = validation.validate_payload(data.GAME_DATA)
        self.assertEqual(errors, [])

    def test_collection_date_and_sources(self):
        self.assertEqual(data.COLLECTED_AT, "2026-12-29")
        self.assertEqual(data.DATA_DATE, "2026-12-21")
        urls = " ".join(s.get("url", "") for s in data.SOURCES)
        self.assertIn("lo.swaytwig.com", urls)
        self.assertIn("arca.live/b/lastorigin/150530563", urls)
        self.assertIn("arca.live/b/lastorigin/120070036", urls)
        self.assertTrue(data.UNVERIFIED)

    def test_units_collected(self):
        self.assertGreaterEqual(len(data.UNITS), 250)
        self.assertGreaterEqual(data.STATS.get("units_craftable", 0), 240)
        self.assertGreaterEqual(data.STATS.get("units_with_skills", 0), 250)
        self.assertGreaterEqual(data.STATS.get("units_with_drops", 0), 200)

    def test_equips_collected(self):
        self.assertGreaterEqual(len(data.EQUIPS), 480)
        self.assertGreaterEqual(data.STATS.get("equips_craftable", 0), 150)
        self.assertGreaterEqual(data.STATS.get("equips_with_drops", 0), 380)

    def test_unit_fields_real(self):
        unit = data.UNIT_BY_NAME["콘스탄챠 S2"]
        self.assertEqual(unit["rarity"], "A")
        self.assertEqual(unit["type"], "경장형")
        self.assertEqual(unit["role"], "지원기")
        self.assertEqual(unit["craft_time"], "01:50")
        self.assertEqual(unit["sortie_cost"]["link0"], {"metal": 10, "nutrient": 16, "power": 3})
        labels = [d["label"] for d in unit["drops"]]
        self.assertIn("EP4-3B", labels)
        self.assertIn("지고의 저녁 식사 Ev-1B", labels)
        self.assertTrue(any(s["label"] == "일반 공격" and s["desc"] for s in unit["skills"]))

    def test_latest_unit_present(self):
        unit = data.UNIT_BY_NAME["ZP95 주피터"]
        self.assertEqual(unit["release_date"], "2026-11-19")
        self.assertEqual(unit["rarity"], "SS")
        self.assertEqual(unit["type"], "중장형")
        self.assertEqual(unit["role"], "보호기")
        self.assertEqual(unit["craft_time"], "15:00")

    def test_equip_fields_real(self):
        equip = data.EQUIP_BY_NAME["출력 강화 회로 RE"]
        self.assertEqual(equip["rarity"], "B")
        self.assertEqual(equip["type"], "칩")
        self.assertEqual(equip["craft_time"], "00:10")
        self.assertIn("공격력", equip["desc"])
        self.assertTrue(equip["drops"])

    def test_duplicate_equip_names_disambiguated(self):
        names = [e["name"] for e in data.EQUIPS]
        self.assertEqual(len(names), len(set(names)))
        same_base = [e for e in data.EQUIPS if e["base_name"] == "경장 공격 최적화 시스템"]
        self.assertGreater(len(same_base), 1)
        self.assertTrue(all(e["name"] != e["base_name"] for e in same_base))

    def test_craft_time_index_covers_units_and_equips(self):
        self.assertGreater(len(data.CRAFT_TIMES), 200)
        self.assertEqual(len(data.units_for_time("04:30")), 2)
        self.assertEqual(len(data.units_for_time("01:50")), 1)
        self.assertGreaterEqual(len(data.equips_for_time("00:30")), 1)
        self.assertEqual(len(data.units_for_time("99:59")), 0)

    def test_manufacturing_and_auto_sections_present(self):
        mfg = data.MANUFACTURING
        self.assertIn("확률", mfg["disclaimer"])
        for sec in ("normal", "special", "equipment"):
            self.assertTrue(mfg[sec]["recipes"])
        auto = data.AUTONOMOUS
        self.assertIn("682", auto["base_by_speed"]["x3"])
        self.assertIn("932", auto["base_by_speed"]["x5"])
        stages = {r["stage"] for r in auto["stage_index_rows"]}
        for stage in ("682", "782", "932", "낙원 3-4", "78"):
            self.assertIn(stage, stages)
        combos = " ".join(c["combo"] for c in auto["beggar_combos"])
        self.assertIn("682", combos)

    def test_auto_index_keys_valid(self):
        valid = {k for k, _label in data.AUTO_COLUMNS}
        for row in data.AUTONOMOUS["stage_index_rows"]:
            self.assertTrue(set(row["index"]).issubset(valid), row["stage"])

    def test_load_payload_falls_back_to_bundle_when_missing(self):
        payload = data.load_payload(None)
        self.assertEqual(payload["stats"]["units_total"], len(data.UNITS))
        self.assertEqual(payload["collected_at"], "2026-12-29")

    def test_load_payload_explicit_missing_raises(self):
        with self.assertRaises(OSError):
            data.load_payload("/no/such/lastorigin_data.json")


if __name__ == "__main__":
    unittest.main()
