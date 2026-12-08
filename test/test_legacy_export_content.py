"""Verify CoC and Delta Green exports retain background and skill details."""

import importlib.util
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_filler(path):
    """Load a filler; updated 2026-12-01; input: Path; output: module."""
    spec = importlib.util.spec_from_file_location("legacy_filler", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LegacyExportContentTests(unittest.TestCase):
    """Check real template exports for historically missing character data."""

    def test_background_and_skill_breakdown(self):
        """Check both rulesets; updated 2026-12-01; input: self; output: None."""
        registry = json.loads((ROOT / "shared/rules-registry.json").read_text(encoding="utf-8"))
        for rule in registry["rulesets"]:
            if rule["id"] not in ("coc7", "delta-green"):
                continue
            with self.subTest(ruleset=rule["id"]), tempfile.TemporaryDirectory() as temp:
                coc = rule["id"] == "coc7"
                skill = "心理学" if coc else "医学"
                draft = json.loads((ROOT / "test" / "fixtures" / f"{rule['id']}.json").read_text(encoding="utf-8"))
                output = Path(temp) / "result.xlsx"
                load_filler(ROOT / rule["filler"]).fill_sheet(str(ROOT / rule["template_file"]), draft, str(output))
                wb = load_workbook(output, data_only=False)
                try:
                    appearance = draft["background"].get("appearance") or draft["background"].get("personal_description")
                    self.assertIn(appearance, [cell.value for row in wb["背景故事"] for cell in row])
                    ws = wb["人物卡"]
                    if coc:
                        self.assertEqual(ws["B3"].value, draft["identity"]["name"])
                    else:
                        self.assertEqual(ws["E3"].value, draft["identity"]["player"])
                        self.assertIn(draft["identity"]["name"], ws["B2"].value)
                    self.assertEqual(ws["B5" if coc else "E4"].value, draft["identity"]["profession"])
                    weapon = draft["equipment"]["weapons"][0]
                    weapon_name = weapon.get("name") if isinstance(weapon, dict) else weapon
                    self.assertIn(weapon_name, str([cell.value for row in wb["背景故事"] for cell in row]))
                    if not coc:
                        self.assertEqual(wb["背景故事"]["B13"].value, weapon_name)
                    areas = [("F", "N", "P", range(16, 50)), ("AB", "AJ", "AL", range(16, 50))] if coc else [("D", "V", "Y", range(14, 44)), ("AG", "AY", "BB", range(14, 41))]
                    matches = [(ws[f"{occ}{row}"].value, ws[f"{extra}{row}"].value)
                               for name, occ, extra, rows in areas for row in rows
                               if ws[f"{name}{row}"].value == skill]
                    allocation = draft["skill_points"]["allocations"][skill]
                    self.assertIn((allocation.get("occupational") or None, allocation.get("interest" if coc else "extra") or None), matches)
                finally:
                    wb.close()

    def test_dg_conflicting_skill_total_is_rejected(self):
        """Reject inconsistent DG skill data; updated 2026-12-02. Input: self; output: None."""
        draft = json.loads((ROOT / "test/fixtures/delta-green.json").read_text(encoding="utf-8"))
        draft = copy.deepcopy(draft)
        draft["skills"]["医学"] = 99
        with tempfile.TemporaryDirectory() as temp:
            filler = load_filler(ROOT / "tools/fill/delta-green/fill_delta_green.py")
            with self.assertRaisesRegex(ValueError, "医学.*总值"):
                filler.fill_sheet(str(ROOT / "raw/delta-green/绿色三角洲-半自动人物卡 v0.4.6.xlsx"), draft, str(Path(temp) / "result.xlsx"))

    def test_multiple_weapons_keep_individual_details(self):
        """Check two weapons per rule. Updated 2026-12-03. Input: self; output: None."""
        registry = json.loads((ROOT / "shared/rules-registry.json").read_text(encoding="utf-8"))
        for rule in registry["rulesets"]:
            if rule["id"] not in ("coc7", "delta-green"):
                continue
            with self.subTest(ruleset=rule["id"]), tempfile.TemporaryDirectory() as temp:
                draft = json.loads((ROOT / "test/fixtures" / f"{rule['id']}.json").read_text(encoding="utf-8"))
                coc = rule["id"] == "coc7"
                draft["equipment"]["weapons"].append("黄铜指虎" if coc else "短柄斧")
                output = Path(temp) / "weapons.xlsx"
                load_filler(ROOT / rule["filler"]).fill_sheet(str(ROOT / rule["template_file"]), draft, str(output))
                wb = load_workbook(output)
                try:
                    sheet = wb["人物卡"]
                    self.assertEqual(sheet["B54" if coc else "CZ15"].value, "黄铜指虎" if coc else "短柄斧")
                    self.assertTrue(sheet["W54" if coc else "DQ15"].value)
                finally:
                    wb.close()
