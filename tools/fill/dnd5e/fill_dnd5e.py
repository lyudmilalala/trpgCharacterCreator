#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fill the raw D&D 5e character-sheet template with a draft."""

import argparse
import json
import shutil
import sys
from pathlib import Path

# Add project root to PYTHONPATH.
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from shared.xlsx_fix import load_workbook_repaired

RAW_TEMPLATE = ROOT / "raw" / "dnd5e" / "Dnd5E半自动人物卡1.0.2 -by 雲木蘇.xlsx"

# Identity mapping on the "主要" sheet.
IDENTITY_CELLS = {
    "name": "C3",
    "player": "C4",
    "race": "C6",
    "subrace": "C7",
    "gender": "J6",
    "age": "J7",
    "height": "C9",
    "weight": "C10",
    "alignment": "J9",
    "gift": "J10",
    "xp": "P3",
    "class": "P4",
    "multiclass": "P6",
    "proficiency": "S9",
}

# Attribute totals go to the "初始值" column to preserve formulas in F/R.
ATTR_CELLS = {
    "力量": "I14",
    "敏捷": "I15",
    "体质": "I16",
    "智力": "I17",
    "感知": "I18",
    "魅力": "I19",
}

# Save-proficiency checkboxes are in column B/T; fill B for now.
SAVE_CELLS = {
    "力量": "B14",
    "敏捷": "B15",
    "体质": "B16",
    "智力": "B17",
    "感知": "B18",
    "魅力": "B19",
}

DERIVED_CELLS = {
    "initiative": "F23",
    "hp": "P23",
    "hp_max": "Q23",
    "ac": "F26",
    "hd_current": "N26",
    "hd_total": "S26",
    "spell_save_dc": "F29",
    "speed": "P32",
    "passive_perception": "F34",
}

# Skill name -> checkbox cell (column B) and total cell (column I).
SKILL_CELLS = {
    "运动": ("B39", "I39"),
    "体操": ("B41", "I41"),
    "巧手": ("B42", "I42"),
    "隐匿": ("B43", "I43"),
    "奥秘": ("B45", "I45"),
    "历史": ("B46", "I46"),
    "调查": ("B47", "I47"),
    "自然": ("B48", "I48"),
    "宗教": ("B49", "I49"),
    "驯兽": ("B51", "I51"),
    "洞悉": ("B52", "I52"),
    "医药": ("B53", "I53"),
    "察觉": ("B54", "I54"),
    "求生": ("B55", "I55"),
    "欺瞒": ("B57", "I57"),
    "威吓": ("B58", "I58"),
    "表演": ("B59", "I59"),
    "游说": ("B60", "I60"),
}


def _real_cell(ws, cell):
    """Return the writable top-left cell if ``cell`` belongs to a merged range."""
    from openpyxl.utils import get_column_letter
    target = ws[cell]
    if target.__class__.__name__ != "MergedCell":
        return cell
    for merged_range in ws.merged_cells.ranges:
        if cell in merged_range:
            min_col = merged_range.min_col
            min_row = merged_range.min_row
            return f"{get_column_letter(min_col)}{min_row}"
    return cell


def _set(ws, cell, value):
    if value is not None and value != "":
        ws[_real_cell(ws, cell)] = value


def fill_sheet(template_path: str, draft: dict, output_path: str):
    wb, _ = load_workbook_repaired(template_path, data_only=False)
    ws = wb["主要"]

    identity = draft.get("identity", {})
    attributes = draft.get("attributes", {})
    derived = draft.get("derived", {})
    proficiencies = draft.get("proficiencies", {})
    skills = proficiencies.get("skills", [])
    equipment = draft.get("equipment", {})

    # Identity
    for key, cell in IDENTITY_CELLS.items():
        _set(ws, cell, identity.get(key))

    # Attributes
    for attr, cell in ATTR_CELLS.items():
        _set(ws, cell, attributes.get(attr))

    # Save proficiencies
    for save, cell in SAVE_CELLS.items():
        if save in proficiencies.get("saves", []):
            ws[cell] = "★"

    # Derived
    _set(ws, DERIVED_CELLS["initiative"], derived.get("initiative"))
    _set(ws, DERIVED_CELLS["hp"], derived.get("hp"))
    _set(ws, DERIVED_CELLS["hp_max"], derived.get("hp_max"))
    _set(ws, DERIVED_CELLS["ac"], derived.get("ac"))
    _set(ws, DERIVED_CELLS["hd_current"], derived.get("hd"))
    _set(ws, DERIVED_CELLS["hd_total"], derived.get("hd"))
    _set(ws, DERIVED_CELLS["spell_save_dc"], derived.get("spell_save_dc"))
    _set(ws, DERIVED_CELLS["speed"], derived.get("speed"))
    _set(ws, DERIVED_CELLS["passive_perception"], derived.get("passive_perception"))

    # Skills
    for skill_name, (chk_cell, total_cell) in SKILL_CELLS.items():
        if skill_name in skills:
            ws[chk_cell] = "★"
        # Optionally write total if provided in draft.proficiencies.skill_totals
        totals = proficiencies.get("skill_totals", {})
        if skill_name in totals:
            ws[total_cell] = totals[skill_name]

    # Equipment (armor / shield / weapons)
    _set(ws, "L39", equipment.get("armor", ""))
    if equipment.get("shield"):
        ws["O28"] = "★"
    # Equipment detail table is on the 背包 sheet which contains many merged cells.
    # We avoid overwriting merged cells; detailed equipment is left for manual editing.

    wb.save(output_path)


def main():
    parser = argparse.ArgumentParser(description="Fill D&D 5e character sheet template.")
    parser.add_argument("--draft", required=True, help="Path to draft JSON")
    parser.add_argument("--out", required=True, help="Output xlsx path")
    parser.add_argument("--check", action="store_true", help="Verify output can be loaded")
    args = parser.parse_args()

    with open(args.draft, "r", encoding="utf-8") as f:
        draft = json.load(f)

    fill_sheet(str(RAW_TEMPLATE), draft, args.out)

    if args.check:
        wb, _ = load_workbook_repaired(args.out, data_only=True)
        ws = wb["主要"]
        name = ws["B3"].value or ws["C3"].value or "(no name)"
        print(f"OK: filled '{name}' into {args.out}")


if __name__ == "__main__":
    main()
