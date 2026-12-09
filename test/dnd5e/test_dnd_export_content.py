"""Content-level regression checks for D&D workbook exports."""

import importlib.util
import json
from pathlib import Path

from shared.xlsx_fix import load_workbook_repaired

_path = Path(__file__).resolve().parents[2] / "tools" / "fill" / "dnd5e" / "fill_dnd5e.py"
_spec = importlib.util.spec_from_file_location("dnd_filler_test", _path)
_filler = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_filler)


def test_dnd_export_preserves_template_and_draft(tmp_path):
    """Check the export gate, inputs and formulas. Updated 2026-12-02. Input: temporary path; output: None."""
    draft = json.loads((_path.parents[3] / "test/fixtures/dnd5e.json").read_text(encoding="utf-8"))
    validator_spec = importlib.util.spec_from_file_location("dnd_validator_export_test", _path.parents[3] / "rules/dnd5e/validate_sheet.py")
    validator = importlib.util.module_from_spec(validator_spec)
    validator_spec.loader.exec_module(validator)
    outcome = validator.validate(draft)
    assert outcome["can_export"], outcome
    costs = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
    assert sum(costs[value] for value in draft["attribute_generation"]["base"].values()) == 27
    original, _ = load_workbook_repaired(str(_filler.RAW_TEMPLATE), data_only=False)
    output = tmp_path / "character.xlsx"
    _filler.fill_sheet(str(_filler.RAW_TEMPLATE), draft, str(output))
    result, _ = load_workbook_repaired(str(output), data_only=False)
    assert result.active.title == "主要"
    assert result["法术书"]["V8"].value == "光亮术"
    assert result["法术书"]["V9"].value == "法师之手"
    assert result["法术书"]["V13"].value == "护盾术"
    assert result["背景"]["E5"].value == "向导"
    assert result["主要"]["B3"].value == "梅拉"
    assert result["主要"]["P4"].value == "法师"
    assert result["主要"]["I17"].value == 16
    assert result["角色补充信息"]["B2"].value == 27
    assert "ISNUMBER('角色补充信息'!B2)" in result["主要"]["Q23"].value
    assert "BE10" in result["主要"]["Q23"].value
    assert result["角色补充信息"]["B3"].value == 11
    assert "ISNUMBER('角色补充信息'!B3)" in result["主要"]["F34"].value
    assert "SUM(10+I54)" in result["主要"]["F34"].value
    assert result["角色补充信息"]["B4"].value == 3
    assert "ISNUMBER('角色补充信息'!B4)" in result["主要"]["U9"].value
    assert result["主要"]["S9"].value == "熟练"
    for row, cell, expected in ((5, "D23", 3), (6, "D26", 13), (7, "D29", 14)):
        assert result["角色补充信息"][f"B{row}"].value == expected
        assert f"ISNUMBER('角色补充信息'!B{row})" in result["主要"][cell].value
    assert result["角色补充信息"]["B11"].value == 16
    assert "ISNUMBER('角色补充信息'!B11)" in result["主要"]["F17"].value
    assert result["主要"]["B45"].value == "★"
    assert result["背包"]["B5"].value == "长弓"
    assert result["主要"]["L41"].value == "徒手打击"
    assert result["主要"]["L42"].value == "长弓"
    assert result["主要"]["L43"].value == "匕首"
    assert result["背包"]["B8"].value == "导航工具"
    assert result["背包"]["B17"].value == "望远镜"
    assert result["法术书"]["U8"].value == original["法术书"]["U8"].value
    supplement = str([cell.value for row in result["角色补充信息"] for cell in row])
    assert "塑能学派" in supplement and "幸运" in supplement
    assert "商船护卫" in supplement and "十字绣" in supplement
    if original["主要"]["F26"].data_type == "f":
        assert result["主要"]["F26"].value == original["主要"]["F26"].value
