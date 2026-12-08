#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fill the raw D&D 5e character-sheet template with a draft."""

import argparse
import json
import re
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
    """Resolve merged cells. Updated 2026-12-01. Inputs: worksheet, cell address; output: address string."""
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
    """Write a nonempty value without replacing formulas. Updated 2026-12-01. Inputs: worksheet, address, value; output: None."""
    target = ws[_real_cell(ws, cell)]
    if value is not None and value != "" and target.data_type != "f":
        target.value = value


def fill_sheet(template_path: str, draft: dict, output_path: str):
    """Fill a workbook from a draft. Updated 2026-12-03. Inputs: template path, draft dict, output path; output: None."""
    wb, _ = load_workbook_repaired(template_path, data_only=False)
    ws = wb["主要"]
    # Show the character sheet first instead of the template's background worksheet.
    wb.active = wb.sheetnames.index("主要")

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
    _set(ws, DERIVED_CELLS["hp"], derived.get("hp"))
    _set(ws, DERIVED_CELLS["hp_max"], derived.get("hp_max"))
    _set(ws, DERIVED_CELLS["hd_current"], derived.get("hd"))
    _set(ws, DERIVED_CELLS["hd_total"], derived.get("hd"))
    _set(ws, DERIVED_CELLS["speed"], derived.get("speed"))
    _set(ws, DERIVED_CELLS["passive_perception"], derived.get("passive_perception"))

    # Skills
    for skill_name, (chk_cell, total_cell) in SKILL_CELLS.items():
        if skill_name in skills:
            ws[chk_cell] = "★"
        # Optionally write total if provided in draft.proficiencies.skill_totals
        totals = proficiencies.get("skill_totals", {})
        if skill_name in totals:
            _set(ws, total_cell, totals[skill_name])

    # Equipment (armor / shield / weapons)
    _set(ws, "L39", equipment.get("armor", ""))
    if equipment.get("shield"):
        ws["O28"] = "★"
    # Preserve the template's unarmed attack and put recognized weapons in its selectable slots.
    weapon_names = {cell.value for cell in wb["装备数据"]["B"] if isinstance(cell.value, str) and not cell.value.startswith("=")}
    selected_weapons = []
    for item in equipment.get("weapons") or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str):
            name = re.sub(r"\s*[×xX]\s*\d+\s*$", "", name).strip()
            if name in weapon_names:
                selected_weapons.append(name)
    for row, name in zip(range(42, 46), selected_weapons):
        _set(ws, f"L{row}", name)
    # Populate template input cells while keeping its lookup formulas intact.
    background_sheet = wb["背景"]
    _set(background_sheet, "E5", identity.get("background"))
    # Repair the stock template's links to the top-left cells of merged identity fields.
    for row, anchor in ((3, _real_cell(ws, IDENTITY_CELLS["name"])), (4, _real_cell(ws, IDENTITY_CELLS["player"]))):
        cell = background_sheet[f"E{row}"]
        if cell.value == f'=IF(主要!D{row}="","",主要!D{row})':
            cell.value = f'=IF(主要!{anchor}="","",主要!{anchor})'
    background_data = draft.get("background") if isinstance(draft.get("background"), dict) else {}
    description = identity.get("appearance") or background_data.get("appearance") or draft.get("notes")
    _set(background_sheet, "E14", description)
    story = background_data.get("backstory") or draft.get("notes")
    _set(background_sheet, "V25", story)
    spell_data = draft.get("spells", {})
    spell_names = spell_data.get("cantrips", []) + spell_data.get("prepared", [])
    positions = [f"{column}{row}" for column in ("V", "AB", "AH") for row in range(8, 45)]
    if len(spell_names) > len(positions):
        raise ValueError("Too many spells for the character-sheet template")
    # Prefer an exact template name; only remove the validator's optional suffix when needed.
    template_spells = {cell.value for cell in wb["法术数据"]["B"] if isinstance(cell.value, str)}
    for cell, spell in zip(positions, spell_names):
        name = spell.get("name") if isinstance(spell, dict) else spell
        if isinstance(name, str) and name not in template_spells:
            base = name.split("（", 1)[0].strip()
            if base in template_spells:
                name = base
        _set(wb["法术书"], cell, name)

    # Accept both the current draft schema and the tool/item fields in recorded sessions.
    items = (equipment.get("weapons") or []) + (equipment.get("gear") or []) + (equipment.get("tools") or []) + (equipment.get("items") or [])
    positions = [f"B{row}" for row in list(range(5, 15)) + list(range(16, 26))]
    for cell, item in zip(positions, items):
        _set(wb["背包"], cell, item.get("name") if isinstance(item, dict) else item)

    # Preserve structured fields and overflow in an explicit supplement, rather than silently dropping them.
    supplement = wb.create_sheet("角色补充信息")
    supplement.append(["字段", "内容"])
    # Preserve the template's hit-die calculation when no explicit maximum exists.
    supplement.append(["最大生命值（草稿）", derived.get("hp_max")])
    hp_formula = ws["Q23"].value
    if isinstance(hp_formula, str) and hp_formula.startswith("="):
        ws["Q23"] = "=IF(ISNUMBER('角色补充信息'!B2),'角色补充信息'!B2," + hp_formula[1:] + ")"
    # Explicit perception takes precedence while the original calculation remains the fallback.
    supplement.append(["被动察觉（草稿）", derived.get("passive_perception")])
    perception_formula = ws["F34"].value
    if isinstance(perception_formula, str) and perception_formula.startswith("="):
        ws["F34"] = "=IF(ISNUMBER('角色补充信息'!B3),'角色补充信息'!B3," + perception_formula[1:] + ")"
    # U9 is the actual proficiency bonus; S9 is its text label.
    supplement.append(["熟练加值（草稿）", derived.get("proficiency")])
    proficiency_formula = ws["U9"].value
    if isinstance(proficiency_formula, str) and proficiency_formula.startswith("="):
        ws["U9"] = "=IF(ISNUMBER('角色补充信息'!B4),'角色补充信息'!B4," + proficiency_formula[1:] + ")"
    # Final totals belong in the display formulas, not their additive modifier cells.
    for row, label, field, cell in ((5, "先攻（草稿）", "initiative", "D23"),
                                     (6, "护甲等级（草稿）", "ac", "D26"),
                                     (7, "法术豁免 DC（草稿）", "spell_save_dc", "D29")):
        supplement.append([label, derived.get(field)])
        formula = ws[cell].value
        if isinstance(formula, str) and formula.startswith("="):
            ref = f"'角色补充信息'!B{row}"
            ws[cell] = f"=IF(ISNUMBER({ref}),{ref},{formula[1:]})"
    # Draft attributes are final scores, so avoid adding template ancestry bonuses twice.
    for index, attr in enumerate(ATTR_CELLS, start=8):
        supplement.append([f"{attr}最终值（草稿）", attributes.get(attr)])
        cell = f"F{index + 6}"
        formula = ws[cell].value
        if isinstance(formula, str) and formula.startswith("="):
            ref = f"'角色补充信息'!B{index}"
            ws[cell] = f"=IF(ISNUMBER({ref}),{ref},{formula[1:]})"
    for label, value in (("子职业", identity.get("subclass")), ("专长", identity.get("feat")),
                         ("特性", draft.get("features")), ("装备详情", equipment),
                         ("衍生属性", derived),
                         ("法术位", spell_data.get("slots", draft.get("slots"))),
                         ("备注", draft.get("notes"))):
        if value:
            supplement.append([label, json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)])

    wb.save(output_path)


def main():
    """Run the CLI. Updated 2026-12-01. Inputs: command-line arguments; output: None."""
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
