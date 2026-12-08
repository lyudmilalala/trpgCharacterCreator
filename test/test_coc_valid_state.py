"""Check a complete CoC state and reject manipulated skill allocations."""

import copy
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("coc_complete_validator", ROOT / "rules/coc7/validate_sheet.py")
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def test_complete_coc_state():
    """Validate the complete state and its budgets; updated 2026-12-02. Input: none; output: None."""
    draft = json.loads((ROOT / "test/fixtures/coc7.json").read_text(encoding="utf-8"))
    result = VALIDATOR.validate(draft)
    assert result["can_export"], result
    assert sum(x.get("occupational", 0) for x in draft["skill_points"]["allocations"].values()) == 260
    assert sum(x.get("interest", 0) for x in draft["skill_points"]["allocations"].values()) == 160


def test_tampered_coc_allocations_fail():
    """Reject budget manipulation and unrelated occupational skills; updated 2026-12-02. Input: none; output: None."""
    original = json.loads((ROOT / "test/fixtures/coc7.json").read_text(encoding="utf-8"))
    changed = copy.deepcopy(original)
    changed["skill_points"]["allocations"]["心理学"]["occupational"] += 10
    assert not VALIDATOR.validate(changed)["can_export"]
    changed = copy.deepcopy(original)
    changed["skill_points"]["allocations"]["心理学"]["occupational"] -= 10
    changed["skill_points"]["allocations"]["侦查"]["occupational"] = 10
    changed["skills"]["心理学"] -= 10
    changed["skills"]["侦查"] += 10
    assert any("不是职业" in item for item in VALIDATOR.validate(changed)["invalid"])
    changed = copy.deepcopy(original)
    changed["skills"]["specializations"]["科学"] = "核物理"
    assert any("不是职业" in item for item in VALIDATOR.validate(changed)["invalid"])
    changed = copy.deepcopy(original)
    changed["profession"]["skill_points_formula"] = "智力×4"
    assert any("公式" in item and "不一致" in item for item in VALIDATOR.validate(changed)["invalid"])
    changed = copy.deepcopy(original)
    changed["skill_points"]["allocations"] = {}
    assert any("分配明细" in item for item in VALIDATOR.validate(changed)["missing"])


def test_specialization_is_written_to_template(tmp_path):
    """Write the selected specialty and its allocation; updated 2026-12-02. Input: temporary path; output: None."""
    from openpyxl import load_workbook
    path = ROOT / "tools/fill/coc7/fill_coc7.py"
    spec = importlib.util.spec_from_file_location("coc_complete_filler", path)
    filler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(filler)
    draft = json.loads((ROOT / "test/fixtures/coc7.json").read_text(encoding="utf-8"))
    output = tmp_path / "coc.xlsx"
    filler.fill_sheet(str(ROOT / "raw/coc7/COC7空白卡CY23.2Plus.xlsx"), draft, str(output))
    sheet = load_workbook(output)["人物卡"]
    assert sheet["AD31"].value == "制药"
    assert sheet["AJ31"].value == 70
    workbook = sheet.parent
    assert workbook["建卡"]["E38"].value == 84
    assert sheet["AA65"].value == draft["background"]["significant_people"]
    assert sheet["AA61"].value == draft["background"]["personal_description"]
    assert draft["background"]["significant_people"] in sheet["W77"].value
    assert sheet["B53"].value == draft["equipment"]["weapons"][0]["name"]
    assert sheet["W53"].value == "1D4+DB"
    assert sheet["Q53"].value == "=R34"
