#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Delta Green 草稿填充进 raw/delta-green/绿色三角洲-半自动人物卡 v0.4.6.xlsx。

只操作「人物卡」sheet 的可见输入/显示单元格，保留其他 sheets（职业列表、附表等）
不动。填充后公式可能部分被最终数值覆盖，但打开即可见完整人物卡。

本次更新：
- 技能同时写入「职业」列与「额外」列，若草稿提供加点明细。
- 新增「背景故事」sheet，写入背景、重要之人、装备与个人物品等。
"""

import argparse
import json
import os
import sys

# 让脚本既能在项目根目录直接运行，也能被 tools/ 导入时找到 shared
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from openpyxl.styles import Alignment
from shared.xlsx_fix import load_workbook_repaired


LEFT_COLS = {
    "name": "D", "sub": "J", "total": "P",
    "base": "S", "occupational": "V", "extra": "Y", "growth": "AB",
}
RIGHT_COLS = {
    "name": "AG", "sub": "AM", "total": "AS",
    "base": "AV", "occupational": "AY", "extra": "BB", "growth": "BE",
}


def _norm_skill_key(name: str, sub: str | None) -> str:
    name = (name or "").strip().rstrip("：").rstrip(":")
    sub = (sub or "").strip()
    if sub:
        return f"{name}：{sub}"
    return name


# 模板技能行用词 -> 草稿/规则用词 的同义词映射（用于把模板行映射回草稿键名）
_SKILL_SYNONYMS = {
    "徒手搏斗": "格斗（斗殴）",
    "搜寻": "侦察",
    "机动车驾驶": "驾车",
}


def _sync_skill_key(name: str, sub: str | None, draft_skills: dict) -> str:
    """将模板技能行名映射回草稿里的键名（考虑同义词）。"""
    raw_key = _norm_skill_key(name, sub)
    lookup = {_norm_skill_key(k, None): k for k in draft_skills if isinstance(k, str)}
    if raw_key in lookup:
        return lookup[raw_key]
    for template_name, draft_name in _SKILL_SYNONYMS.items():
        if name and _norm_skill_key(name, None) == _norm_skill_key(template_name, None):
            return draft_name
    return raw_key


def _find_skill_value(draft: dict, name: str, sub: str | None) -> int | None:
    key = _sync_skill_key(name, sub, draft.get("skills") or {})
    skills = draft.get("skills") or {}
    # 1) 精确匹配 specializations
    specs = skills.get("specializations") or {}
    if key in specs:
        return specs[key]
    # 2) 精确匹配 skills 顶层
    if key in skills:
        return skills[key]
    # 3) 仅大类名 fallback
    base = key.split("：")[0] if "：" in key else key
    if base in skills:
        return skills[base]
    return None


def _find_skill_breakdown(draft: dict, name: str, sub: str | None) -> dict:
    """返回 {occupational, extra, growth} 等加点明细；优先 skill_points.allocations，再查顶层 skill_breakdown。"""
    allocations = draft.get("skill_points", {}).get("allocations") or {}
    breakdown_top = draft.get("skill_breakdown") or {}
    breakdown_in_skills = (draft.get("skills") or {}).get("breakdown") or {}
    key = _sync_skill_key(name, sub, {**allocations, **breakdown_top, **breakdown_in_skills})
    if key in allocations:
        return allocations[key]
    base = key.split("：")[0] if "：" in key else key
    if base in allocations:
        return allocations[base]
    for src in [breakdown_top, breakdown_in_skills]:
        if key in src:
            return src[key]
        if base in src:
            return src[base]
    return {}


def _write_identity(ws, draft: dict) -> None:
    idn = draft.get("identity") or {}
    # 兼容顶层 profession 字符串写法，回填到 identity.profession 展示用
    top_prof = draft.get("profession")
    prof_value = idn.get("profession")
    if prof_value is None and isinstance(top_prof, str):
        prof_value = top_prof
    mapping = {
        "E3": idn.get("name"),                    # 玩家/特工姓名（标签 B3）
        "E4": prof_value,                         # 特工/职业类型（标签 B4，含职业下拉框）
        "E5": idn.get("alias") or idn.get("codename"),  # 代号（标签 B5）
        "E6": idn.get("gender"),                  # 性别（标签 B6）
        "M6": idn.get("age"),                     # 年龄（标签 J6）
        "U6": idn.get("nationality"),             # 国籍（标签 R6）
        "U5": (draft.get("era") or {}).get("era"),  # 年代（标签 R5）
        "E7": idn.get("employer"),                # 雇主（标签 B7）
        "E8": idn.get("rank") or idn.get("position"),  # 职位（标签 B8）
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_attributes(ws, draft: dict) -> None:
    attrs = draft.get("attributes") or {}
    attr_cells = {
        "STR": "AH3", "CON": "AH4", "DEX": "AH5",
        "INT": "AH6", "POW": "AH7", "CHA": "AH8",
    }
    for key, cell in attr_cells.items():
        v = attrs.get(key)
        if v is not None:
            ws[cell] = v


def _write_derived(ws, draft: dict) -> None:
    der = draft.get("derived") or {}
    mapping = {
        "K10": der.get("hp"),   # 体力 / HP
        "Y10": der.get("wp"),   # 毅力 / WP
        "AH10": der.get("san"), # 理智 / SAN
        "AU10": der.get("bp"),  # 崩溃点 / BP
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_skill_area(ws, draft: dict, cols: dict, start: int, end: int) -> None:
    for r in range(start, end + 1):
        name = ws[f"{cols['name']}{r}"].value
        if not isinstance(name, str) or not name.strip():
            continue
        sub = ws[f"{cols['sub']}{r}"].value
        # 加点明细：只写职业/额外/成长列，让模板 total 公式自动求和
        # （total 公式 = IF(ISBLANK(职业),初始,职业)+额外+成长）
        breakdown = _find_skill_breakdown(draft, name, sub)
        if breakdown.get("occupational"):
            ws[f"{cols['occupational']}{r}"] = breakdown["occupational"]
        if breakdown.get("extra"):
            ws[f"{cols['extra']}{r}"] = breakdown["extra"]
        if breakdown.get("growth"):
            ws[f"{cols['growth']}{r}"] = breakdown["growth"]
        # 兼容：有些 draft 只给总技能值，无 breakdown；此时直接回填 total，便于查看
        if not breakdown:
            value = _find_skill_value(draft, name, sub)
            if value is not None:
                ws[f"{cols['total']}{r}"] = value


def _write_skills(ws, draft: dict) -> None:
    _write_skill_area(ws, draft, LEFT_COLS, 14, 43)
    _write_skill_area(ws, draft, RIGHT_COLS, 14, 40)


def _write_background(wb, draft: dict) -> None:
    bg = draft.get("background") or {}
    idn = draft.get("identity") or {}
    equip = draft.get("equipment") or {}
    era = draft.get("era") or {}
    if "背景故事" in wb.sheetnames:
        ws = wb["背景故事"]
    else:
        ws = wb.create_sheet("背景故事")
    rows = [
        ("时代", era.get("era")),
        ("国籍", idn.get("nationality")),
        ("种族", idn.get("race")),
        ("外貌", bg.get("appearance") or idn.get("appearance")),
        ("个人笔记", bg.get("personal_notes")),
        ("家庭影响", bg.get("family_impact")),
        ("重要之人", bg.get("significant_person")),
        ("珍贵之物", bg.get("treasured_item")),
        ("特殊训练", bg.get("special_training")),
        ("招募经历", bg.get("recruitment")),
        ("护甲", equip.get("armor")),
        ("武器", ", ".join(str(w) for w in equip.get("weapons") or []) if equip.get("weapons") else None),
        ("随身物品/装备", equip.get("gear_other")),
    ]
    ws["A1"] = "背景项目"
    ws["B1"] = "内容"
    for i, (label, value) in enumerate(rows, start=2):
        ws[f"A{i}"] = label
        ws[f"B{i}"] = value or ""
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 80


def fill_sheet(template_path: str, draft: dict, output_path: str) -> None:
    """把 draft 填充进模板并保存到 output_path。"""
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"模板不存在：{template_path}")

    # 使用修复后的副本（DG 模板本身可正常读取，但统一走修复路径更稳健）
    wb, repaired = load_workbook_repaired(template_path, data_only=False)
    try:
        ws = wb["人物卡"]
        _write_identity(ws, draft)
        _write_attributes(ws, draft)
        _write_derived(ws, draft)
        _write_skills(ws, draft)
        _write_background(wb, draft)
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        wb.save(output_path)
    finally:
        try:
            os.remove(repaired)
            os.rmdir(os.path.dirname(repaired))
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description="填充 Delta Green 人物卡模板")
    parser.add_argument("--template", default=os.path.join(ROOT, "raw", "delta-green", "绿色三角洲-半自动人物卡 v0.4.6.xlsx"))
    parser.add_argument("--draft", required=True, help="草稿 JSON 文件路径")
    parser.add_argument("--out", required=True, help="输出 xlsx 路径")
    parser.add_argument("--check", action="store_true", help="仅验证能否生成并读取")
    args = parser.parse_args()

    with open(args.draft, "r", encoding="utf-8") as f:
        draft = json.load(f)

    fill_sheet(args.template, draft, args.out)
    print(f"已生成：{args.out}")

    if args.check:
        from openpyxl import load_workbook
        wb = load_workbook(args.out, data_only=True)
        ws = wb["人物卡"]
        print(f"验证通过：人物卡 sheet {ws.max_row} x {ws.max_column}")


if __name__ == "__main__":
    main()
