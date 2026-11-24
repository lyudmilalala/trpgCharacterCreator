#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract structured options from the raw D&D 5e character sheet / data file."""

import argparse
import difflib
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

# Add project root to PYTHONPATH.
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from shared.xlsx_fix import load_workbook_repaired

RAW_PATH = ROOT / "raw" / "dnd5e" / "Dnd5E半自动人物卡1.0.2 -by 雲木蘇.xlsx"


def _cell_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    # openpyxl ArrayFormula / Formula objects expose the formula text.
    text = getattr(value, "text", None)
    if isinstance(text, str):
        return text.strip()
    return str(value).strip()


def _extract_formula_name(text: str) -> str:
    """Extract a display name from an IF/VLOOKUP formula like =IF(...,"Name","")."""
    if not text.startswith("="):
        return text
    # Find all quoted strings in the formula.
    matches = re.findall(r'"([^"]+)"', text)
    # Filter out sheet/cell references and empty strings.
    names = [m for m in matches if m and not re.match(r'^[A-Z]+\d+', m) and "!" not in m]
    if not names:
        return ""
    return names[0]


def _resolve_cell(value):
    txt = _cell_text(value)
    if txt.startswith("="):
        return _extract_formula_name(txt)
    return txt


def _is_valid_name(text: str) -> bool:
    if not text:
        return False
    if len(text) < 2:
        return False
    if text.replace(".", "", 1).isdigit():
        return False
    if text in {"专长", "武器", "护甲", "超自然赠礼", "出生预兆", "龙类纽带", "备选赠礼", "赠礼", "职业", "种族"}:
        return False
    return True


def _extract_classes(ws):
    classes = []
    for r in range(2, ws.max_row + 1):
        class_name = _resolve_cell(ws.cell(r, 1).value)
        if not _is_valid_name(class_name):
            continue
        subclasses = []
        for c in range(2, ws.max_column + 1):
            v = _resolve_cell(ws.cell(r, c).value)
            if v and v != class_name and _is_valid_name(v) and v not in subclasses:
                subclasses.append(v)
        # Derive hit die from class name heuristics if possible.
        hit_die_map = {
            "野蛮人": "d12",
            "战士": "d10",
            "圣武士": "d10",
            "游侠": "d10",
            "武僧": "d8",
            "游荡者": "d8",
            "吟游诗人": "d8",
            "牧师": "d8",
            "德鲁伊": "d8",
            "术士": "d6",
            "邪术师": "d8",
            "法师": "d6",
            "炼金师": "d8",
        }
        hit_die = hit_die_map.get(class_name, "d8")
        classes.append({
            "name": class_name,
            "subclasses": subclasses,
            "hit_die": hit_die,
        })
    return classes


def _extract_races(ws):
    races_by_name = {}
    for r in range(2, ws.max_row + 1):
        race_name = _resolve_cell(ws.cell(r, 1).value)
        if not _is_valid_name(race_name):
            continue
        existing = races_by_name.setdefault(race_name, {"name": race_name, "subraces": []})
        for c in range(2, ws.max_column + 1):
            v = _resolve_cell(ws.cell(r, c).value)
            if v and v != race_name and _is_valid_name(v) and v not in existing["subraces"]:
                existing["subraces"].append(v)
    return list(races_by_name.values())


def _extract_backgrounds(ws):
    # Background names are in column K starting at row 2.
    items = []
    for r in range(2, ws.max_row + 1):
        v = _resolve_cell(ws.cell(r, 11).value)
        if _is_valid_name(v) and v not in items:
            items.append(v)
    return [{"name": n} for n in items]


def _extract_feats(ws):
    items = []
    for r in range(2, ws.max_row + 1):
        v = _resolve_cell(ws.cell(r, 1).value)
        if _is_valid_name(v) and v not in items and v != "专长":
            items.append(v)
    return [{"name": n} for n in items]


def _extract_equipment(ws):
    weapons = []
    armors = []
    gear = []
    # Weapons in column A, armors in column I.
    for r in range(2, ws.max_row + 1):
        w = _resolve_cell(ws.cell(r, 1).value)
        if w and w != "武器" and _is_valid_name(w) and w not in weapons:
            weapons.append(w)
        a = _resolve_cell(ws.cell(r, 9).value)
        if a and a != "护甲" and _is_valid_name(a) and a not in armors:
            armors.append(a)
    return {
        "weapons": [{"name": n} for n in weapons],
        "armors": [{"name": n} for n in armors],
        "gear": gear,
    }


def _extract_spells(ws):
    spells = []
    for r in range(3, ws.max_row + 1):
        name = _resolve_cell(ws.cell(r, 2).value)
        if not _is_valid_name(name):
            continue
        school = _resolve_cell(ws.cell(r, 5).value)
        level = _resolve_cell(ws.cell(r, 1).value)
        # level is like "1.0", "0.0".
        try:
            level_num = int(float(level))
        except Exception:
            level_num = None
        spells.append({"name": name, "school": school, "level": level_num})
    return spells


def _extract_gifts(ws):
    # Supernatural gift names are in column H, starting row 2.
    items = []
    for r in range(2, ws.max_row + 1):
        v = _resolve_cell(ws.cell(r, 8).value)
        if _is_valid_name(v) and v not in items and v != "超自然赠礼":
            items.append(v)
    return [{"name": n} for n in items]


def extract():
    wb, _ = load_workbook_repaired(str(RAW_PATH), data_only=False)

    options = {
        "ruleset_name": "龙与地下城 5e",
        "ruleset_id": "dnd5e",
        "attributes": {
            "generation_methods": [
                {"key": "roll", "name": "4D6 去最低×6", "engine": "4d6dl", "count": 6},
                {"key": "point_buy", "name": "购点 27", "engine": "point_buy_27"},
                {"key": "standard_array", "name": "标准阵列", "engine": "standard_array"},
            ],
            "ATTRS": ["力量", "敏捷", "体质", "智力", "感知", "魅力"],
            "ATTR_EN": {"力量": "STR", "敏捷": "DEX", "体质": "CON", "智力": "INT", "感知": "WIS", "魅力": "CHA"},
        },
        "classes": _extract_classes(wb["职业数据"]),
        "races": _extract_races(wb["种族数据"]),
        "backgrounds": _extract_backgrounds(wb["背景数据"]),
        "feats": _extract_feats(wb["专长数据"]),
        "equipment": _extract_equipment(wb["装备数据"]),
        "spells": _extract_spells(wb["法术数据"]),
        "gifts": _extract_gifts(wb["赠礼数据"]),
        "recommended_skills": ["察觉", "洞悉", "游说", "隐匿", "杂技", "运动", "调查"],
        "derived": {
            "hp": {"formula": "class_hit_die + CON_modifier", "hint": "职业生命骰 + 体质调整值"},
            "ac": {"formula": "armor + DEX_modifier + shield", "hint": "护甲 + 敏捷调整值（中甲上限2） + 盾牌"},
            "initiative": {"formula": "DEX_modifier", "hint": "等于敏捷调整值"},
            "proficiency": {"formula": "floor((level - 1) / 4) + 2", "hint": "基于等级的熟练加值"},
            "spell_save_dc": {"formula": "8 + proficiency + spellcasting_modifier", "hint": "8 + 熟练加值 + 施法关键属性调整值"},
        },
    }
    return options


def compare(options, previous):
    if previous is None:
        return False
    # Normalize by dropping keys that are volatile / formula-dependent.
    keys_to_ignore = {"derived"}
    a = {k: v for k, v in options.items() if k not in keys_to_ignore}
    b = {k: v for k, v in previous.items() if k not in keys_to_ignore}
    return a == b


def main():
    global RAW_PATH
    parser = argparse.ArgumentParser(description="Extract D&D 5e options from raw data file.")
    parser.add_argument("--xlsx", default=str(RAW_PATH), help="Path to the raw D&D 5e xlsx")
    parser.add_argument("--out", required=True, help="Path to write options.json")
    parser.add_argument("--compare", nargs="?", const=True, default=False,
                        help="Compare with existing options.json (optional path) and exit 0 only if same")
    args = parser.parse_args()

    RAW_PATH = Path(args.xlsx)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    options = extract()

    ref_path = None
    if isinstance(args.compare, str):
        ref_path = Path(args.compare)
    elif args.compare is True:
        ref_path = out_path

    previous = None
    if ref_path and ref_path.exists():
        with open(ref_path, "r", encoding="utf-8") as f:
            previous = json.load(f)
    elif out_path.exists():
        with open(out_path, "r", encoding="utf-8") as f:
            previous = json.load(f)

    # Always write the output so callers can inspect it.
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(options, f, ensure_ascii=False, indent=2)

    if args.compare is not False:
        same = compare(options, previous)
        if same:
            print("OK: extracted options are identical to existing options.json (volatile keys ignored).")
            sys.exit(0)
        else:
            print("DIFF: extracted options differ from existing options.json.")
            sys.exit(1)
    else:
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
