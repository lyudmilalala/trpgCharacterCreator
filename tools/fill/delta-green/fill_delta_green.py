#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Delta Green 草稿填充进 raw/delta-green/绿色三角洲-半自动人物卡 v0.4.6.xlsx。

只操作「人物卡」sheet 的可见输入/显示单元格，保留其他 sheets（职业列表、附表等）
不动。填充后公式可能部分被最终数值覆盖，但打开即可见完整人物卡。
"""

import os
import shutil
import sys
import tempfile

# 让脚本既能在项目根目录直接运行，也能被 tools/ 导入时找到 shared
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from openpyxl import load_workbook
from shared.xlsx_fix import load_workbook_repaired


def _norm_skill_key(name: str, sub: str | None) -> str:
    name = (name or "").strip().rstrip("：").rstrip(":")
    sub = (sub or "").strip()
    if sub:
        return f"{name}：{sub}"
    return name


def _find_skill_value(draft: dict, name: str, sub: str | None) -> int | None:
    key = _norm_skill_key(name, sub)
    skills = draft.get("skills") or {}
    # 1) 精确匹配 specializations
    specs = skills.get("specializations") or {}
    if key in specs:
        return specs[key]
    # 2) 精确匹配 skills 顶层
    if key in skills:
        return skills[key]
    # 3) 仅大类名 fallback
    if name in skills:
        return skills[name]
    return None


def _write_identity(ws, draft: dict) -> None:
    idn = draft.get("identity") or {}
    mapping = {
        "B3": idn.get("name"),           # 玩家
        "B4": idn.get("agent_name") or idn.get("name"),  # 特工
        "B5": idn.get("alias"),          # 代号
        "B6": idn.get("gender"),         # 性别
        "J6": idn.get("age"),            # 年龄
        "R6": idn.get("nationality"),    # 国籍
        "B7": idn.get("employer"),       # 雇主
        "B8": idn.get("rank") or idn.get("position"),  # 职位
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


def _write_skills(ws, draft: dict) -> None:
    # 左区
    for r in range(14, 44):
        name_cell = f"D{r}"
        sub_cell = f"J{r}"
        total_cell = f"P{r}"
        name = ws[name_cell].value
        if not isinstance(name, str) or not name.strip():
            continue
        sub = ws[sub_cell].value
        value = _find_skill_value(draft, name, sub)
        if value is not None:
            ws[total_cell] = value
    # 右区
    for r in range(14, 40):
        name_cell = f"AG{r}"
        sub_cell = f"AM{r}"
        total_cell = f"AS{r}"
        name = ws[name_cell].value
        if not isinstance(name, str) or not name.strip():
            continue
        sub = ws[sub_cell].value
        value = _find_skill_value(draft, name, sub)
        if value is not None:
            ws[total_cell] = value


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
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        wb.save(output_path)
    finally:
        try:
            os.remove(repaired)
            os.rmdir(os.path.dirname(repaired))
        except Exception:
            pass


def main():
    import json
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
    import argparse
    main()
