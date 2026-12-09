"""Verify player names, character names and appearance on real templates."""

import importlib.util
import json
from pathlib import Path

from openpyxl import Workbook, load_workbook
import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("rule", ["coc7", "delta-green", "mothership", "dnd5e"])
def test_identity_values_on_character_card(rule, tmp_path):
    """Fill distinct names and visible appearance. Updated 2026-12-03.

    Inputs: rule (str), pytest temporary path; output: None.
    """
    registry = json.loads((ROOT / "shared/rules-registry.json").read_text(encoding="utf-8"))
    entry = next(item for item in registry["rulesets"] if item["id"] == rule)
    draft = json.loads((ROOT / "test/fixtures" / f"{rule}.json").read_text(encoding="utf-8"))
    draft["identity"]["player"] = "玩家昵称示例"
    draft["identity"]["name"] = "角色姓名示例"
    draft["identity"]["appearance"] = "用于核对的外貌描述"
    if rule == "coc7":
        draft.setdefault("background", {}).pop("personal_description", None)
        draft["background"].pop("appearance", None)
    elif rule == "mothership":
        draft.setdefault("background", {}).pop("appearance", None)
    source = ROOT / entry["filler"]
    spec = importlib.util.spec_from_file_location(f"identity_filler_{rule.replace('-', '_')}", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = tmp_path / f"{rule}.xlsx"
    module.fill_sheet(str(ROOT / entry["template_file"]), draft, str(output))
    wb = load_workbook(output)
    try:
        if rule == "delta-green":
            ws = wb["人物卡"]
            assert ws["E3"].value == "玩家昵称示例"
            assert "角色姓名示例" in ws["B2"].value
            assert ws["BN14"].value == "用于核对的外貌描述"
        elif rule == "dnd5e":
            assert wb["主要"]["B3"].value == "角色姓名示例"
            assert wb["主要"]["B4"].value == "玩家昵称示例"
            assert wb["背景"]["E3"].value == '=IF(主要!B3="","",主要!B3)'
            assert wb["背景"]["E4"].value == '=IF(主要!B4="","",主要!B4)'
            assert wb["背景"]["E14"].value == "用于核对的外貌描述"
        elif rule == "coc7":
            assert wb["人物卡"]["B3"].value == "角色姓名示例"
            assert wb["人物卡"]["B4"].value == "玩家昵称示例"
            assert wb["人物卡"]["AA61"].value == "用于核对的外貌描述"
        else:
            assert wb["角色档案"]["C4"].value == "角色姓名示例"
            assert wb["角色档案"]["C5"].value == "玩家昵称示例"
            assert "用于核对的外貌描述" in wb["角色档案"]["B46"].value
    finally:
        wb.close()


def test_delta_green_custom_template_identity_fields():
    """Preserve custom labels and their existing fields. Updated 2026-12-03.

    Inputs: None; output: None.
    """
    source = ROOT / "tools/fill/delta-green/fill_delta_green.py"
    spec = importlib.util.spec_from_file_location("identity_filler_custom_dg", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ws = Workbook().active
    ws["B2"] = "Custom title"
    ws["B3"] = "Character name"
    ws["BI14"] = "Custom label"
    ws["BN14"] = "Existing custom value"
    module._write_identity(ws, {"identity": {"name": "Character", "player": "Player", "appearance": "Appearance"}})
    assert ws["B2"].value == "Custom title"
    assert ws["E3"].value == "Character"
    assert ws["BN14"].value == "Existing custom value"
