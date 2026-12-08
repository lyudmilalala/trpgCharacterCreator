"""Check populated Mothership workbook against a complete fixture."""

import importlib.util
import json
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


def test_mothership_full_export(tmp_path):
    """Check character content and preserved formulas; updated 2026-12-02. Input: temporary path; output: None."""
    path = ROOT / "tools/fill/mothership/fill_mothership.py"
    spec = importlib.util.spec_from_file_location("mothership_filler_full", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    draft = json.loads((ROOT / "test/fixtures/mothership.json").read_text(encoding="utf-8"))
    validator_spec = importlib.util.spec_from_file_location("mothership_validator_full", ROOT / "rules/mothership/validate_sheet.py")
    validator = importlib.util.module_from_spec(validator_spec)
    validator_spec.loader.exec_module(validator)
    assert validator.validate(draft)["can_export"]
    output = tmp_path / "character.xlsx"
    module.fill_sheet(str(next((ROOT / "raw/mothership").glob("*.xlsx"))), draft, str(output))
    wb = load_workbook(output, data_only=False)
    ws = wb["角色档案"]
    assert ws["C4"].value == draft["identity"]["name"]
    assert ws["C8"].value == draft["identity"]["class"]
    assert ws["K4"].value == draft["attributes"]["智力"]
    assert ws["C10"].value == draft["derived"]["hp"]
    assert ws["H11"].value == "☑"
    assert ws["B31"].value == draft["equipment"]["weapons"][0]
    assert ws["B41"].value == draft["equipment"]["armor"]
    assert ws["K47"].value == draft["equipment"]["gear"][0]
    assert draft["background"]["appearance"] in ws["B46"].value
    assert ws["C31"].data_type == "f"
    assert "研究员" in str(wb["角色补充信息"]["B2"].value)
    wb.close()
