"""화면 표시용 순수 로직 테스트 (tkinter 필요 없음)."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lastorigin_helper import advisor, data, search, viewmodel


def _auto_rows():
    return list(data.AUTONOMOUS["stage_index_rows"])


class AutoTableTest(unittest.TestCase):
    def test_columns_match_requested_layout(self):
        titles = [c[1] for c in viewmodel.AUTO_COLUMNS_UI]
        self.assertEqual(titles, [
            "스테이지", "배속", "초", "부영전", "회로", "빨칩", "파칩",
            "일반부품", "일반모듈", "고급부품", "고급모듈", "특수모듈", "합금", "씨앗",
        ])
        self.assertEqual(len(viewmodel.AUTO_COLUMNS_UI), 14)

    def test_cell_shows_dot_when_missing(self):
        row = {"stage": "낙원 3-4", "speed": "PC", "seconds": 30,
               "index": {"resources": 106, "circuit": 68}}
        self.assertEqual(viewmodel.auto_cell(row, "resources"), "106")
        self.assertEqual(viewmodel.auto_cell(row, "red_chip"), "·")
        no_sec = {"stage": "낙원 3-4 (포티아)", "speed": "예전", "seconds": None, "index": {}}
        self.assertEqual(viewmodel.auto_cell(no_sec, "seconds"), "·")
        self.assertEqual(len(viewmodel.auto_row_values(row)), 14)

    def test_sort_desc_puts_highest_first(self):
        rows = viewmodel.sort_auto_rows(_auto_rows(), "red_chip", desc=True)
        self.assertEqual(rows[0]["stage"], "성역 3-1")
        self.assertEqual(rows[0]["index"]["red_chip"], 348)
        self.assertGreaterEqual(rows[1]["index"]["red_chip"], rows[2]["index"]["red_chip"])

    def test_sort_asc_and_missing_always_last(self):
        rows = viewmodel.sort_auto_rows(_auto_rows(), "alloy", desc=False)
        valued = [r for r in rows if (r.get("index") or {}).get("alloy") is not None]
        missing = [r for r in rows if (r.get("index") or {}).get("alloy") is None]
        self.assertTrue(valued and missing)
        positions = [rows.index(r) for r in missing]
        self.assertEqual(positions, list(range(len(rows) - len(missing), len(rows))))
        values = [r["index"]["alloy"] for r in valued]
        self.assertEqual(values, sorted(values))
        # seconds 가 없는 행도 항상 맨 뒤 (내림차순이어도)
        rows_desc = viewmodel.sort_auto_rows(_auto_rows(), "seconds", desc=True)
        self.assertEqual(rows_desc[-1]["stage"], "낙원 3-4 (포티아)")

    def test_sort_without_column_keeps_order(self):
        original = _auto_rows()
        self.assertEqual(viewmodel.sort_auto_rows(original, None, True), original)

    def test_sort_by_stage_text(self):
        rows = viewmodel.sort_auto_rows(_auto_rows(), "stage", desc=False)
        names = [r["stage"] for r in rows]
        self.assertEqual(names, sorted(names))

    def test_top3_positions(self):
        rows = viewmodel.sort_auto_rows(_auto_rows(), "red_chip", desc=True)
        top = viewmodel.top_positions(rows, "red_chip")
        self.assertEqual(len(top), 3)
        self.assertEqual(top, {0, 1, 2})
        # 정렬 순서와 상관없이 값 기준 상위 3개
        unsorted = _auto_rows()
        top_unsorted = viewmodel.top_positions(unsorted, "red_chip")
        self.assertEqual(len(top_unsorted), 3)
        top_stages = {unsorted[i]["stage"] for i in top_unsorted}
        self.assertEqual(top_stages, {"성역 3-1", "932", "방주 2-4-2"})
        # 수치 컬럼이 아니면 강조 없음
        self.assertEqual(viewmodel.top_positions(rows, "stage"), set())
        self.assertEqual(viewmodel.top_positions(rows, None), set())

    def test_summary_two_lines_by_speed(self):
        x3 = viewmodel.auto_summary(data.AUTONOMOUS, "x3", "")
        self.assertEqual(x3["line1"], "내 배속 x3 추천: 682 + 낙원 3-4s + 78")
        self.assertIn("18개", x3["line2"])
        x5 = viewmodel.auto_summary(data.AUTONOMOUS, "x5", "")
        self.assertEqual(x5["line1"], "내 배속 x5 추천: 932 + 낙원 3-4s")

    def test_summary_material_ranking(self):
        s = viewmodel.auto_summary(data.AUTONOMOUS, "x5", "red_chip")
        self.assertIn("빨칩 1위 성역 3-1", s["line2"])
        self.assertIn("348", s["line2"])
        self.assertIn("2위", s["line2"])
        self.assertIn("3위", s["line2"])

    def test_summary_jeoljak(self):
        s = viewmodel.auto_summary(data.AUTONOMOUS, "x3", "jeoljak")
        self.assertIn("쫄작", s["line2"])

    def test_base_stage_matching(self):
        x3 = viewmodel.base_stage_names(data.AUTONOMOUS, "x3")
        self.assertTrue(viewmodel.stage_in_base("낙원 3-4", x3))
        self.assertTrue(viewmodel.stage_in_base("682", x3))
        self.assertTrue(viewmodel.stage_in_base("78", x3))
        self.assertFalse(viewmodel.stage_in_base("932", x3))
        x5 = viewmodel.base_stage_names(data.AUTONOMOUS, "x5")
        self.assertTrue(viewmodel.stage_in_base("932", x5))
        self.assertFalse(viewmodel.stage_in_base("682", x5))

    def test_stage_detail_mentions_base_and_combos(self):
        rows = _auto_rows()
        row = next(r for r in rows if r["stage"] == "682")
        text = viewmodel.stage_detail(row, data.AUTONOMOUS, "x3")
        self.assertIn("[682]", text)
        self.assertIn("x3 베이스 추천에 포함", text)
        self.assertIn("거지런 조합", text)
        self.assertIn("부영전 101", text)

    def test_beggar_combos_sorted_for_material(self):
        combos = viewmodel.beggar_combo_rows(data.AUTONOMOUS, "red_chip")
        self.assertEqual(len(combos), 9)
        values = [c["value"] for c in combos]
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertIn("빨칩", combos[0]["main"])
        self.assertEqual(combos[0]["combo"], "932 + 낙원")
        self.assertEqual(combos[0]["ratio"], "7:3")
        top = viewmodel.combo_top_positions(combos)
        self.assertEqual(top, {0, 1, 2})
        all_combos = viewmodel.beggar_combo_rows(data.AUTONOMOUS, "")
        self.assertEqual(len(all_combos), 9)
        self.assertEqual(all_combos[0]["value"], None)
        self.assertTrue(all_combos[0]["main"])

    def test_jeoljak_rows_have_three_columns(self):
        rows = viewmodel.jeoljak_rows(data.AUTONOMOUS)
        self.assertGreaterEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(set(row.keys()), {"combo", "stage", "note"})
        combos = [r["combo"] for r in rows]
        self.assertIn("1쫄작", combos)
        self.assertIn("뉴비 경로", combos)
        first = next(r for r in rows if r["combo"] == "1쫄작")
        self.assertIn("782", first["stage"])
        self.assertIn("932", first["note"])

    def test_notes_display_has_all_sections(self):
        text = viewmodel.paragraphs_text(viewmodel.auto_notes_display(data.AUTONOMOUS))
        self.assertIn("[배속별 베이스 메모]", text)
        self.assertIn("베로니카", text)
        self.assertIn("제조 주의", text)
        self.assertIn(data.AUTONOMOUS["source_url"], text)

    def test_quick_material_chips(self):
        labels = [label for _key, label in viewmodel.AUTO_QUICK_MATERIALS]
        self.assertEqual(labels, ["전체", "부영전", "빨칩", "파칩", "고급부품", "합금", "쫄작"])
        for key, _label in viewmodel.AUTO_QUICK_MATERIALS:
            if key and key != "jeoljak":
                self.assertIn(key, viewmodel.AUTO_METRIC_KEYS)


class ManufacturingTableTest(unittest.TestCase):
    def test_filter_bar_labels(self):
        labels = [label for _key, label in viewmodel.MFG_SECTION_FILTERS]
        self.assertEqual(len(labels), 4)
        self.assertEqual(labels[0], "전체")
        self.assertIn("특수", labels[2])
        self.assertIn("장비", labels[3])

    def test_banner_says_not_guaranteed(self):
        self.assertIn("100% 확정 저격식 아님", viewmodel.MFG_BANNER)

    def test_all_sections_rows(self):
        rows = viewmodel.mfg_rows(data.MANUFACTURING, "all")
        names = [r["name"] for r in rows]
        kinds = {r["section"] for r in rows}
        self.assertEqual(kinds, {"normal", "special", "equipment", "sources"})
        self.assertIn("SS 2% 범용식", names)
        self.assertIn("범용식", names)
        # 최대식 9행 포함
        max_rows = [r for r in rows if r["section"] == "special" and r["kind"].endswith("최대식")]
        self.assertGreaterEqual(len(max_rows), 9)
        # 출처 포함
        self.assertTrue(any(r["kind"] == "출처" for r in rows))

    def test_single_section_filter(self):
        equip = viewmodel.mfg_rows(data.MANUFACTURING, "equipment")
        self.assertTrue(equip)
        self.assertTrue(all(r["section"] in ("equipment", "sources") for r in equip))
        self.assertTrue(all(r["kind"].lstrip("▌").startswith("장비") or r["kind"] == "출처"
                            for r in equip))
        normal = viewmodel.mfg_rows(data.MANUFACTURING, "normal")
        self.assertFalse(any(r["section"] == "special" for r in normal))
        special = viewmodel.mfg_rows(data.MANUFACTURING, "special")
        self.assertFalse(any(r["section"] == "normal" for r in special))

    def test_recipe_amounts_and_copy_text(self):
        rows = viewmodel.mfg_rows(data.MANUFACTURING, "normal")
        recipe = next(r for r in rows if r["name"] == "SS 2% 범용식")
        self.assertEqual(recipe["amounts"], "부품 400 / 영양 300 / 전력 300")
        self.assertEqual(recipe["copy"], recipe["amounts"])
        self.assertFalse(recipe["group"])
        special = viewmodel.mfg_rows(data.MANUFACTURING, "special")
        min_recipe = next(r for r in special if r["name"] == "최소식 (보호기 배제)")
        self.assertIn("고급 모듈 10개", min_recipe["amounts"])
        self.assertIn("부품 900", min_recipe["copy"])
        split_recipe = next(r for r in special if "구 범용식" in r["name"])
        self.assertIn("1300/1300/1300", split_recipe["amounts"])

    def test_note_rows_split_condition(self):
        rows = viewmodel.mfg_rows(data.MANUFACTURING, "normal")
        note = next(r for r in rows if r["kind"].endswith("확률/조건"))
        self.assertEqual(note["name"], "총 자원 3~300")
        self.assertEqual(note["condition"], "B 95% / A 5%")
        self.assertEqual(note["copy"], "")

    def test_group_row_marked(self):
        rows = viewmodel.mfg_rows(data.MANUFACTURING, "special")
        groups = [r for r in rows if r["group"]]
        self.assertEqual(len(groups), 1)
        self.assertIn("특수 제조", groups[0]["name"])
        self.assertIn("900 ~ 9900", groups[0]["amounts"])

    def test_sort_mfg_rows(self):
        rows = viewmodel.mfg_rows(data.MANUFACTURING, "normal")
        by_name = viewmodel.sort_mfg_rows(rows, "name", desc=False)
        names = [r["name"].lower() for r in by_name]
        self.assertEqual(names, sorted(names))
        same = viewmodel.sort_mfg_rows(rows, "nope", desc=False)
        self.assertEqual(same, rows)

    def test_heading_text(self):
        self.assertIn("부품 / 영양 / 전력", viewmodel.mfg_heading(data.MANUFACTURING, "all"))
        self.assertIn("특수 제조", viewmodel.mfg_heading(data.MANUFACTURING, "special"))

    def test_row_values_length(self):
        rows = viewmodel.mfg_rows(data.MANUFACTURING, "all")
        self.assertEqual(len(viewmodel.mfg_row_values(rows[0])), 5)


class SearchRowTest(unittest.TestCase):
    def test_search_row_for_unit_and_equip(self):
        units = search.search_all("라비아타", kind="전투원")
        self.assertTrue(units)
        row = viewmodel.search_row(units[0])
        self.assertEqual(len(row), 5)
        self.assertEqual(row[0], "전투원")
        self.assertIn("라비아타", row[1])
        self.assertTrue(row[2])
        equips = search.search_all("출력 강화 회로", kind="장비")
        self.assertTrue(equips)
        eq = viewmodel.search_row(equips[0])
        self.assertEqual(eq[0], "장비")
        self.assertEqual(len(eq), 5)

    def test_search_columns_match_requested(self):
        titles = [c[1] for c in viewmodel.SEARCH_COLUMNS_UI]
        self.assertEqual(titles, ["구분", "이름", "등급", "유형/분류", "제조시간"])
        self.assertEqual(viewmodel.SEARCH_KIND_CHIPS, ["전체", "전투원", "장비"])


class StyledLinesTest(unittest.TestCase):
    def test_segments(self):
        paras = viewmodel.styled_lines([
            "[전투원] 콘스탄챠 S2 (X) — SSS · 경장형 · 지원기",
            "  제조 시간: 01:50 (제조 가능)",
            "    - 이벤트: 지고의 저녁 식사",
            "  · 패시브: 설명",
            "※ 주의",
            "─" * 10,
            "",
        ])
        self.assertEqual(paras[0][0], ("[전투원]", "h2"))
        self.assertEqual(paras[1][0], ("  제조 시간: ", "key"))
        self.assertEqual(paras[1][1], ("01:50 (제조 가능)", "body"))
        self.assertEqual(paras[2][0][0], "    • ")
        self.assertEqual(paras[3][1], ("패시브: ", "key"))
        self.assertEqual(paras[4][0][1], "warn")
        self.assertEqual(paras[5][0][1], "sep")
        self.assertEqual(paras[6], [("", "body")])

    def test_advisor_display_keeps_real_text(self):
        result = advisor.advise("콘스탄챠 S2")
        text = viewmodel.paragraphs_text(viewmodel.advisor_display(result))
        self.assertIn("콘스탄챠 S2", text)
        self.assertIn("01:50", text)
        with_ocr = viewmodel.paragraphs_text(viewmodel.advisor_display(result, ocr_text="콘스탄챠 S2"))
        self.assertIn("[인식 원문]", with_ocr)
        self.assertIn("콘스탄챠 S2", with_ocr)

    def test_advisor_display_time_candidates(self):
        result = advisor.advise("04:30")
        text = viewmodel.paragraphs_text(viewmodel.advisor_display(result, ocr_text=None))
        self.assertIn("04:30", text)
        self.assertIn("A-6 이오", text)


class UsageTest(unittest.TestCase):
    def test_usage_has_required_sections(self):
        self.assertIn("사용법", viewmodel.USAGE_TITLE)
        text = "\n".join("\n".join([heading] + list(lines))
                          for heading, lines in viewmodel.USAGE_SECTIONS)
        for needle in ("30초", "인식하기", "휴대폰과 연결", "USB 디버깅", "도감", "제조식",
                       "자율전투", "가이드", "창 직접 고르기", "100% 확정 저격식", "매크로", "읽기 전용"):
            self.assertIn(needle, text, needle)
        self.assertEqual(len(viewmodel.USAGE_SECTIONS), 4)


if __name__ == "__main__":
    unittest.main()
