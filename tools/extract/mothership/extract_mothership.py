#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 raw/mothership/母舰自动角色档案v1.2.xlsx 提取 Mothership 规则数据。

数据源（唯一）：母舰自动角色档案v1.2.xlsx
输出：rules/mothership/options.json
"""

import argparse
import json
import os
import re
import sys
from decimal import Decimal

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from openpyxl import load_workbook


def _cell_text(ws, row, col):
    v = ws.cell(row=row, column=col).value
    if v is None:
        return ""
    return str(v).strip()


def _parse_saves_row(ws, row, col_label) -> dict:
    """豁免调整值数字分散在标签右侧各列；根据左/右栏起始列读取。"""
    saves = {}
    keys = ["理智", "恐惧", "身体", "护甲"]
    # 标签列：col_label; 数值从 col_label+3 开始，每 4 列为一个数字
    offset = 3
    for key in keys:
        v = ws.cell(row=row, column=col_label + offset).value
        try:
            saves[key] = int(float(v)) if v is not None else 0
        except (ValueError, TypeError):
            saves[key] = 0
        offset += 4
    return saves


def _parse_gear_table(ws, start_row, col_label, col_item):
    """解析 D10 行装表：从 start_row 开始读取 10 行（0-9）。"""
    table = []
    for i in range(10):
        r = start_row + i
        label = _cell_text(ws, r, col_label)
        item = _cell_text(ws, r, col_item)
        table.append({"roll": i, "items": item})
    return table


def _extract_classes(ws):
    """职类表是左右双栏结构；每个职类占 12 行。"""
    classes = []
    # 双栏：左栏 (col1, col2)，右栏 (col19, col20)
    panels = [(1, 2), (19, 20)]
    for start_row in [1, 18]:
        for col_label, col_value in panels:
            name = _cell_text(ws, start_row, col_label)
            if not name:
                continue
            attr_adj = _cell_text(ws, start_row + 1, col_value)
            saves = _parse_saves_row(ws, start_row + 2, col_label)
            trauma = _cell_text(ws, start_row + 3, col_value)
            skill_text = _cell_text(ws, start_row + 4, col_value)
            gear_table = _parse_gear_table(ws, start_row + 6, col_label, col_value)
            classes.append({
                "name": name,
                "attribute_adjustment": attr_adj,
                "saves": saves,
                "trauma_response": trauma,
                "skills_text": skill_text,
                "starting_gear": {"roll": "d10", "table": gear_table},
            })
    return classes


def _extract_skills(ws):
    """Extract ordered skills from their own columns. Updated 2026-12-09.

    Input: openpyxl worksheet; output: dict[str, list[str]] grouped by level.
    """
    levels = {"受训": 6, "专家": 10, "大师": 14}
    # Preserve the existing canonical term used by the checked-in rules.
    aliases = {"骇客": "骇入"}
    result = {}
    for level, column in levels.items():
        names = []
        for row in range(11, 29):
            name = _cell_text(ws, row, column)
            name = aliases.get(name, name)
            if name and name != "□" and name not in names:
                names.append(name)
        result[level] = names
    return result


def _extract_table(ws, start_row, columns, header_row=None, end_row=None):
    """通用表格提取：columns 是 {字段名: 列号}。"""
    items = []
    if end_row is None:
        end_row = ws.max_row
    for r in range(start_row, end_row + 1):
        first = _cell_text(ws, r, list(columns.values())[0])
        if not first or first in ("合计", "总计"):
            continue
        item = {}
        for key, col in columns.items():
            item[key] = _cell_text(ws, r, col)
        items.append(item)
    return items


def _extract_trinkets_patches(ws):
    trinkets, patches = [], []
    for r in range(3, ws.max_row + 1):
        roll_t = _cell_text(ws, r, 1)
        desc_t = _cell_text(ws, r, 2)
        roll_p = _cell_text(ws, r, 4)
        desc_p = _cell_text(ws, r, 5)
        if desc_t:
            trinkets.append({"roll": roll_t, "description": desc_t})
        if desc_p:
            patches.append({"roll": roll_p, "description": desc_p})
    return trinkets, patches


def _extract_panic_table(ws):
    table = []
    for r in range(4, ws.max_row + 1):
        roll = _cell_text(ws, r, 1)
        effect = _cell_text(ws, r, 2)
        if effect:
            table.append({"roll": roll, "effect": effect})
    return table


def _extract_injury_table(ws):
    table = []
    for r in range(4, ws.max_row + 1):
        roll = _cell_text(ws, r, 1)
        severity = _cell_text(ws, r, 2)
        first = _cell_text(ws, r, 3)
        if not severity and not first:
            continue
        entry = {
            "roll": roll,
            "severity": severity,
            "blunt_force": first,
            "bleeding": _cell_text(ws, r, 4),
            "gunshot": _cell_text(ws, r, 5),
            "fire_explosive": _cell_text(ws, r, 6),
            "gore_massive": _cell_text(ws, r, 7),
        }
        table.append(entry)
    return table


def _extract_pets(ws):
    # 宠物表当前无实际数据，仅保留结构
    return []


def _normalize_cost(item: dict) -> None:
    """Normalize a price to credits without guessing. Updated 2026-12-09.

    Input: extracted item dict; output: None; adds cost_cr and optional cost_per.
    """
    raw = item.pop("cost").strip()
    if raw == "免费":
        item["cost_cr"] = 0
        return
    match = re.fullmatch(r"(?:(每枚|每份)\s*)?(\d+(?:\.\d+)?)\s*(k?)cr(?:\s*\(\s*(\d+(?:\.\d+)?)\s*cr\s*\))?", raw, re.IGNORECASE)
    if not match:
        raise ValueError(f"Unrecognized price for {item.get('name')}: {raw}")
    amount = Decimal(match.group(2)) * (1000 if match.group(3) else 1)
    if match.group(4) and amount != Decimal(match.group(4)):
        raise ValueError(f"Conflicting price for {item.get('name')}: {raw}")
    if amount != amount.to_integral_value():
        raise ValueError(f"Fractional credit price for {item.get('name')}: {raw}")
    item["cost_cr"] = int(amount)
    if match.group(1):
        item["cost_per"] = {"每枚": "piece", "每份": "portion"}[match.group(1)]


def _normalize_oxygen(item: dict) -> None:
    """Normalize armor oxygen duration to hours. Updated 2026-12-09.

    Input: extracted armor dict; output: None; adds oxygen_hours or None.
    """
    raw = item.pop("oxygen").strip()
    if raw == "无":
        item["oxygen_hours"] = None
        return
    match = re.fullmatch(r"(\d+)\s*小时", raw)
    if not match:
        raise ValueError(f"Unrecognized oxygen duration for {item.get('name')}: {raw}")
    item["oxygen_hours"] = int(match.group(1))




def extract(xlsx_path: str) -> dict:
    """Extract options from a workbook. Updated 2026-12-09.

    Input: workbook path (str); output: options data (dict).
    """
    wb = load_workbook(xlsx_path, data_only=False)
    ws_classes = wb["职类表"]
    ws_sheet = wb["角色档案"]
    ws_weapons = wb["武器表"]
    ws_armors = wb["护甲表"]
    ws_equipment = wb["装备表"]
    ws_trinkets = wb["饰品&贴章"]
    ws_panic = wb["惊恐表"]
    ws_injury = wb["损伤表"]
    ws_pets = wb["宠物表"]

    classes = _extract_classes(ws_classes)
    skills = _extract_skills(ws_sheet)
    trinkets, patches = _extract_trinkets_patches(ws_trinkets)
    panic_table = _extract_panic_table(ws_panic)
    injury_table = _extract_injury_table(ws_injury)
    pets = _extract_pets(ws_pets)

    weapons = _extract_table(ws_weapons, 2, {
        "name": 1, "cost": 2, "range": 3, "damage": 4,
        "ammo": 5, "wound": 6, "special": 7,
    })
    # Keep the source wording alongside a stable machine-readable range band.
    range_bands = {"邻接": "adjacent", "临近": "close", "远距": "long", "极限": "extreme"}
    for weapon in weapons:
        weapon["range_band"] = range_bands.get(weapon["range"])
    armors = _extract_table(ws_armors, 2, {
        "name": 1, "cost": 2, "ap": 3, "oxygen": 4,
        "speed": 5, "special": 6,
    })
    equipment = _extract_table(ws_equipment, 2, {
        "name": 1, "cost": 2, "description": 3,
    })
    # Normalize only fields with explicit units; retain narrative effects as text.
    for item in weapons + armors + equipment:
        _normalize_cost(item)
    for armor in armors:
        _normalize_oxygen(armor)

    return {
        "ruleset_name": "Mothership",
        "ruleset_id": "mothership",
        "source_file": os.path.basename(xlsx_path),
        "attributes": {
            "ATTRS": ["力量", "速度", "智力", "战斗"],
            "ATTR_EN": {"力量": "STR", "速度": "SPD", "智力": "INT", "战斗": "COM"},
            "generation_methods": [
                {"key": "roll", "name": "掷骰：2d10+20 ×4（力量/速度/智力/战斗）", "engine": "2d10+20x4"},
                {"key": "custom", "name": "自定义（与守秘人商议）"},
            ],
        },
        "saves": {
            "names": ["理智", "恐惧", "身体", "护甲"],
            "base": {"理智": 0, "恐惧": 0, "身体": 0, "护甲": 0},
        },
        "classes": classes,
        "skills": skills,
        "recommended_skills": ["心理学", "运动", "军事训练", "工程学", "外星生物学"],
        "weapons": weapons,
        "armors": armors,
        "equipment": equipment,
        "trinkets": trinkets,
        "patches": patches,
        "panic_table": panic_table,
        "injury_table": injury_table,
        "pets": pets,
    }


def _options_path() -> str:
    return os.path.join(ROOT, "rules", "mothership", "options.json")


def main():
    """Run the extraction CLI. Updated 2026-12-09. Input: CLI arguments; output: None."""
    parser = argparse.ArgumentParser(description="提取 Mothership 规则数据")
    parser.add_argument("--xlsx", default=os.path.join(ROOT, "raw", "mothership", "母舰自动角色档案v1.2.xlsx"))
    parser.add_argument("--out", default=_options_path())
    parser.add_argument("--compare", help="与现有 options.json 对比差异")
    args = parser.parse_args()

    data = extract(args.xlsx)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    if args.compare:
        with open(args.compare, "r", encoding="utf-8") as f:
            old = json.load(f)
        if old == data:
            print("与现有 options.json 对比：差异 0 处")
        else:
            # 简单 diff
            import difflib
            old_s = json.dumps(old, ensure_ascii=False, indent=2, sort_keys=True).splitlines()
            new_s = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True).splitlines()
            diff = list(difflib.unified_diff(old_s, new_s, lineterm=""))
            print(f"与现有 options.json 对比：差异 {len(diff)} 行")
            for line in diff[:40]:
                print(line)
        return

    print(f"已写入 {args.out}")


if __name__ == "__main__":
    main()
