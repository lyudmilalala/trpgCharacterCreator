"""Validate a complete Delta Green state and its exported fields."""

import copy
import json
import runpy
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]


def test_dg_state_and_negative_cases(tmp_path):
    """Check the complete state, rejection paths and export; updated 2026-12-02.

    Input: pytest tmp_path (Path); output: None.
    """
    draft = json.loads((ROOT / "test/fixtures/delta-green.json").read_text(encoding="utf-8"))
    validator = runpy.run_path(str(ROOT / "rules/delta-green/validate_sheet.py"))["validate"]
    result = validator(draft)
    assert result["can_export"], result
    assert len(draft["profession"]["extra_points"]) == 8
    assert len(draft["bonds"]) == 3

    missing_bond = copy.deepcopy(draft)
    missing_bond["bonds"].pop()
    assert not validator(missing_bond)["can_export"]
    invalid_choice = copy.deepcopy(draft)
    invalid_choice["profession"]["optional_skills"][0] = "射击"
    assert not validator(invalid_choice)["can_export"]
    unselected_skill = copy.deepcopy(draft)
    unselected_skill["skills"]["精神治疗"] = 75
    assert not validator(unselected_skill)["can_export"]
    invalid_extra = copy.deepcopy(draft)
    invalid_extra["profession"]["extra_points"].pop()
    assert not validator(invalid_extra)["can_export"]
    invalid_total = copy.deepcopy(draft)
    invalid_total["skills"]["搜寻"] = 40
    assert not validator(invalid_total)["can_export"]

    filler = runpy.run_path(str(ROOT / "tools/fill/delta-green/fill_delta_green.py"))["fill_sheet"]
    output = tmp_path / "dg.xlsx"
    filler(str(ROOT / "raw/delta-green/绿色三角洲-半自动人物卡 v0.4.6.xlsx"), draft, str(output))
    workbook = load_workbook(output)
    try:
        sheet = workbook["人物卡"]
        assert sheet["H46"].value == "医生"
        assert sheet["H47"].value is None
        assert sheet["CZ3"].value == draft["equipment"]["gear_other"]
        assert sheet["EK8"].value == draft["equipment"]["armor"]
        assert sheet["CZ14"].value == "匕首"
        assert sheet["DM14"].value == 30
        assert sheet["DQ14"].value == "1D4"
        assert sheet["DW14"].value == 3
        assert [sheet[f"CZ{row}"].value for row in (23, 26, 29)] == [bond["desc"] for bond in draft["bonds"]]
        assert sheet["ED24"].value == 11
        assert workbook["背景故事"]["B14"].value == draft["equipment"]["gear_other"]
    finally:
        workbook.close()
