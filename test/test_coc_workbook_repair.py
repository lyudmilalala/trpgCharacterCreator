"""Regression checks for CoC template validation and local profession selection."""

import importlib.util
import json
import shutil
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


def test_coc_local_profession_selector(tmp_path):
    """Verify local validation and link repair. Updated 2026-12-02.

    Input: tmp_path (Path), a temporary output directory. Output: None.
    """
    path = ROOT / "tools/fill/coc7/fill_coc7.py"
    spec = importlib.util.spec_from_file_location("coc_filler_repair_test", path)
    filler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(filler)
    output = tmp_path / "result.xlsx"
    draft = json.loads((ROOT / "test/fixtures/coc7.json").read_text(encoding="utf-8"))
    filler.fill_sheet(str(ROOT / "raw/coc7/COC7空白卡CY23.2Plus.xlsx"), draft, str(output))
    wb = load_workbook(output)
    try:
        sheet = wb["建卡"]
        assert sheet["E38"].protection.locked is False
        assert any("E38" in item.sqref and item.type == "whole" for item in sheet.data_validations.dataValidation)
        assert "职业列表!A2:A232" in sheet["B42"].value
        assert not wb._external_links
        names = wb["成长表（测试）"].defined_names
        assert names["STR"].attr_text == "'人物卡'!$U$3"
        assert all("[1]" not in str(name.attr_text) for s in wb for name in s.defined_names.values())
        assert sum(len(s.data_validations.dataValidation) for s in wb) >= 439
    finally:
        wb.close()


def test_custom_template_keeps_external_links(tmp_path):
    """Preserve custom template links. Updated 2026-12-02. Input: temporary Path; output: None."""
    path = ROOT / "tools/fill/coc7/fill_coc7.py"
    spec = importlib.util.spec_from_file_location("coc_custom_template_test", path)
    filler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(filler)
    custom = tmp_path / "COC7空白卡CY23.2Plus.xlsx"
    shutil.copy2(ROOT / "raw/coc7/COC7空白卡CY23.2Plus.xlsx", custom)
    output = tmp_path / "custom-output.xlsx"
    filler.fill_sheet(str(custom), {}, str(output))
    wb = load_workbook(output)
    try:
        assert len(wb._external_links) == 1
        assert "[1]" in wb["成长表（测试）"].defined_names["STR"].attr_text
    finally:
        wb.close()
