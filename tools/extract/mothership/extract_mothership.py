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
    """从角色档案 sheet 提取受训/专家/大师技能列表。"""
    trained, expert, master = set(), set(), set()
    for r in range(11, 29):
        # 受训技能可能在 col6, col10, col14
        for base in [6, 10, 14]:
            name = _cell_text(ws, r, base)
            if name and name not in ("□",):
                trained.add(name)
        # 专家技能在 col10, col14
        for base in [10, 14]:
            name = _cell_text(ws, r, base)
            if name and name not in ("□",):
                expert.add(name)
        # 大师技能在 col14
        name = _cell_text(ws, r, 14)
        if name and name not in ("□",):
            master.add(name)
    return {
        "受训": sorted(trained),
        "专家": sorted(expert),
        "大师": sorted(master),
    }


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


def _build_skill_tree(skills: dict) -> dict:
    """构建 Mothership 技能前置/后置映射（手动维护版本，供用户核验）。"""
    # 受训 -> 专家 的解锁关系
    trained_to_expert = {
        "临时拼凑": ["机械修理", "工业装备"],
        "人工智能": ["人工智能"],
        "军事训练": ["枪械", "近身搏斗", "爆炸物", "指挥"],
        "动物学": ["外星生物学", "生态学"],
        "化学": ["药理学", "爆炸物", "外星生物学"],
        "地质学": ["外星生物学", "工程学", "小行星采矿"],
        "外星生物学": ["外星生物学"],
        "外环门道": ["异种密教", "超空间"],
        "小行星采矿": ["小行星采矿"],
        "工业装备": ["工程学", "机械修理"],
        "工程学": ["工程学"],
        "异种密教": ["异种密教"],
        "心理学": ["知性学", "神秘主义"],
        "战地医疗": ["手术", "病理学", "药理学"],
        "手术": ["手术"],
        "指挥": ["指挥"],
        "数学": ["人工智能", "超空间", "计算机"],
        "机器人学": ["机器人学"],
        "机械修理": ["工程学", "机器人学", "枪械"],
        "枪械": ["枪械"],
        "植物学": ["外星生物学", "生态学"],
        "爆炸物": ["爆炸物"],
        "物理学": ["机器人学", "超空间", "知性学"],
        "知性学": ["知性学"],
        "神学": ["神秘主义", "异种密教"],
        "神秘主义": ["神秘主义"],
        "考古": ["神秘主义", "异种密教", "外星生物学"],
        "艺术": ["考古", "心理学"],
        "荒野生存": ["荒野生存"],
        "药理学": ["药理学"],
        "计算机": ["人工智能", "骇客", "机器人学"],
        "语言学": ["考古", "知性学"],
        "超空间": ["超空间"],
        "运动": ["近身搏斗", "荒野生存"],
        "近身搏斗": ["近身搏斗"],
        "零重力": ["驾机"],
        "驾机": ["驾机"],
        "骇客": ["骇客"],
    }
    # 专家 -> 大师 的解锁关系
    expert_to_master = {
        "人工智能": ["人工智能"],
        "外星生物学": ["外星生物学"],
        "工程学": ["工程学"],
        "异种密教": ["异种密教"],
        "手术": ["手术"],
        "指挥": ["指挥"],
        "机器人学": ["机器人学"],
        "知性学": ["知性学"],
        "神经机械学": ["神经机械学"],
        "行星学": ["行星学"],
        "超空间": ["超空间"],
        "生态学": ["外星生物学"],
        "病理学": ["手术"],
        "药理学": ["手术"],
    }

    trained_set = set(skills.get("受训", []))
    expert_set = set(skills.get("专家", []))
    master_set = set(skills.get("大师", []))

    # 反向计算前置
    expert_prereqs = {e: [] for e in expert_set}
    for t, experts in trained_to_expert.items():
        if t not in trained_set:
            continue
        for e in experts:
            if e in expert_prereqs:
                expert_prereqs[e].append(t)

    master_prereqs = {m: [] for m in master_set}
    for e, masters in expert_to_master.items():
        if e not in expert_set:
            continue
        for m in masters:
            if m in master_prereqs:
                master_prereqs[m].append(e)

    tree = {}
    for name in sorted(trained_set | expert_set | master_set):
        levels = {}
        if name in trained_set:
            post = [f"专家:{e}" for e in trained_to_expert.get(name, []) if e in expert_set]
            levels["受训"] = {"prerequisites": [], "postrequisites": post}
        if name in expert_set:
            pre = [f"受训:{t}" for t in expert_prereqs.get(name, []) if t in trained_set]
            post = [f"大师:{m}" for m in expert_to_master.get(name, []) if m in master_set]
            levels["专家"] = {"prerequisites": pre, "postrequisites": post}
        if name in master_set:
            pre = [f"专家:{e}" for e in master_prereqs.get(name, []) if e in expert_set]
            levels["大师"] = {"prerequisites": pre, "postrequisites": []}
        tree[name] = levels

    # 转换为用户期望的分层结构：{受训: {技能名: {...}}, 专家: {...}, 大师: {...}}
    layered_tree = {"受训": {}, "专家": {}, "大师": {}}
    for name, levels in tree.items():
        for level, data in levels.items():
            layered_tree[level][name] = data
    return layered_tree


def extract(xlsx_path: str) -> dict:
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
    armors = _extract_table(ws_armors, 2, {
        "name": 1, "cost": 2, "ap": 3, "oxygen": 4,
        "speed": 5, "special": 6,
    })
    equipment = _extract_table(ws_equipment, 2, {
        "name": 1, "cost": 2, "description": 3,
    })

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
        "skill_tree": _build_skill_tree(skills),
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
    parser = argparse.ArgumentParser(description="提取 Mothership 规则数据")
    parser.add_argument("--xlsx", default=os.path.join(ROOT, "raw", "mothership", "母舰自动角色档案v1.2.xlsx"))
    parser.add_argument("--out", default=_options_path())
    parser.add_argument("--compare", help="与现有 options.json 对比差异")
    args = parser.parse_args()

    data = extract(args.xlsx)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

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
