#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Mothership 草稿填充进 raw/mothership/母舰自动角色档案v1.2.xlsx。"""

import os
import sys
import json

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from openpyxl import load_workbook
from shared.xlsx_fix import load_workbook_repaired


def _build_skill_map(ws):
    """扫描「角色档案」sheet 建立技能名 → checkbox 单元格映射。"""
    skill_map = {"trained": {}, "expert": {}, "master": {}}
    for r in range(11, 28):
        cells = {
            "F": ws.cell(r, 6).value,
            "H": ws.cell(r, 8).value,
            "J": ws.cell(r, 10).value,
            "L": ws.cell(r, 12).value,
            "N": ws.cell(r, 14).value,
            "P": ws.cell(r, 16).value,
        }
        for lvl, (name_col, chk_col) in [
            ("trained", ("F", "H")),
            ("expert", ("J", "L")),
            ("master", ("N", "P")),
        ]:
            name = cells[name_col]
            if isinstance(name, str) and name.strip() and name.strip() != "□":
                skill_map[lvl][name.strip()] = f"{chk_col}{r}"
    return skill_map


def _write_identity(ws, draft):
    idn = draft.get("identity") or {}
    mapping = {
        "C4": idn.get("name"),
        "C5": idn.get("player"),
        "C6": idn.get("pronouns"),
        "C7": idn.get("age"),
        "C8": idn.get("class"),
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_attributes(ws, draft):
    attrs = draft.get("attributes") or {}
    mapping = {
        "G4": attrs.get("力量"),
        "I4": attrs.get("速度"),
        "K4": attrs.get("智力"),
        "M4": attrs.get("战斗"),
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_saves(ws, draft):
    saves = draft.get("saves") or {}
    mapping = {
        "G6": saves.get("理智"),
        "I6": saves.get("恐惧"),
        "K6": saves.get("身体"),
        "M6": saves.get("护甲"),
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_derived(ws, draft):
    der = draft.get("derived") or {}
    mapping = {
        "C10": der.get("hp"),
        "C12": der.get("wounds"),
        "C14": der.get("stress"),
        "C17": der.get("credits"),
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_skills(ws, draft, skill_map):
    """Write selected skills into template checkboxes. Updated 2026-12-09.

    Inputs: worksheet, draft dict, and skill-to-cell map; output: None.
    """
    skills = draft.get("skills") or {}
    # 先清空所有 checkbox（写入空字符串）
    for lvl_map in skill_map.values():
        for cell in lvl_map.values():
            ws[cell] = ""
    # 再勾选已训练技能：模板用 "☑" 或 "x" 都可以，这里用 "☑"
    for lvl in ["trained", "expert", "master"]:
        for sk in skills.get(lvl) or []:
            # The source workbook calls the canonical skill 骇入 by its older name.
            template_name = "骇客" if lvl == "expert" and sk == "骇入" else sk
            cell = skill_map[lvl].get(template_name)
            if cell:
                ws[cell] = "☑"


def fill_sheet(template_path: str, draft: dict, output_path: str) -> None:
    """Fill Mothership template. Updated 2026-12-03. Inputs: paths and draft dict; output: None."""
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"模板不存在：{template_path}")

    wb, repaired = load_workbook_repaired(template_path, data_only=False)
    try:
        ws = wb["角色档案"]
        skill_map = _build_skill_map(ws)
        _write_identity(ws, draft)
        _write_attributes(ws, draft)
        _write_saves(ws, draft)
        _write_derived(ws, draft)
        _write_skills(ws, draft, skill_map)
        equipment = draft.get("equipment") or {}
        for cell, weapon in zip(("B31", "B33", "B35", "B37"), equipment.get("weapons") or []):
            ws[cell] = weapon.get("name") if isinstance(weapon, dict) else weapon
        if equipment.get("armor"):
            ws["B41"] = equipment["armor"]
        for cell, item in zip(("K47", "K49", "K51", "K53", "K55"), equipment.get("gear") or []):
            ws[cell] = item.get("name") if isinstance(item, dict) else item
        background = draft.get("background") or {}
        appearance = background.get("appearance") or (draft.get("identity") or {}).get("appearance")
        description = [str(value) for value in (appearance, background.get("personal_notes")) if value]
        if description:
            ws["B46"] = "\n".join(description)
        # Retain details and overflow that do not have dedicated template cells.
        supplement = wb.create_sheet("角色补充信息")
        supplement.append(["字段", "内容"])
        for label, value in (("身份详情", draft.get("identity")), ("装备详情", equipment),
                             ("背景", draft.get("background")), ("状态", draft.get("dynamic"))):
            if value:
                supplement.append([label, json.dumps(value, ensure_ascii=False)])
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        wb.save(output_path)
    finally:
        try:
            os.remove(repaired)
            os.rmdir(os.path.dirname(repaired))
        except Exception:
            pass


def main():
    import argparse, json
    parser = argparse.ArgumentParser(description="填充 Mothership 人物卡模板")
    parser.add_argument("--template", default=os.path.join(ROOT, "raw", "mothership", "母舰自动角色档案v1.2.xlsx"))
    parser.add_argument("--draft", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    with open(args.draft, "r", encoding="utf-8") as f:
        draft = json.load(f)
    fill_sheet(args.template, draft, args.out)
    print(f"已生成：{args.out}")

    if args.check:
        wb = load_workbook(args.out, data_only=True)
        ws = wb["角色档案"]
        print(f"验证通过：角色档案 sheet {ws.max_row} x {ws.max_column}")


if __name__ == "__main__":
    main()
