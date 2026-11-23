#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 CoC 7e 草稿填充进 raw/coc7/COC7空白卡CY23.2Plus.xlsx。

只操作「人物卡」sheet 的可见输入/显示单元格，保留其他 sheets 不动。
"""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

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
    specs = skills.get("specializations") or {}
    if key in specs:
        return specs[key]
    if key in skills:
        return skills[key]
    if name in skills:
        return skills[name]
    return None


def _write_identity(ws, draft: dict) -> None:
    idn = draft.get("identity") or {}
    mapping = {
        "B3": idn.get("name"),
        "B4": idn.get("player"),
        "B5": idn.get("profession"),
        "B6": idn.get("age"),
        "B7": idn.get("residence"),
        "J4": idn.get("era"),
        "J5": idn.get("profession_number"),
        "J6": idn.get("gender"),
        "J7": idn.get("birthplace"),
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_attributes(ws, draft: dict) -> None:
    attrs = draft.get("attributes") or {}
    attr_cells = {
        "STR": "U3", "DEX": "AA3", "POW": "AG3",
        "CON": "U5", "APP": "AA5", "EDU": "AG5",
        "SIZ": "U7", "INT": "AA7", "LUCK": "AG7",
    }
    for key, cell in attr_cells.items():
        v = attrs.get(key)
        if v is not None:
            ws[cell] = v


def _write_derived(ws, draft: dict) -> None:
    der = draft.get("derived") or {}
    mapping = {
        "I10": der.get("hp"),
        "K10": der.get("san"),
        "T10": der.get("mp"),
        "AC10": der.get("mov"),
        "AK10": der.get("armor"),
    }
    for cell, value in mapping.items():
        if value is not None:
            ws[cell] = value


def _write_skills(ws, draft: dict) -> None:
    # 左区
    for r in range(16, 50):
        name = ws[f"F{r}"].value
        if not isinstance(name, str) or not name.strip():
            continue
        sub = ws[f"H{r}"].value
        value = _find_skill_value(draft, name, sub)
        if value is not None:
            ws[f"R{r}"] = value
    # 右区
    for r in range(16, 50):
        name = ws[f"AB{r}"].value
        if not isinstance(name, str) or not name.strip():
            continue
        sub = ws[f"AD{r}"].value
        value = _find_skill_value(draft, name, sub)
        if value is not None:
            ws[f"AN{r}"] = value


def fill_sheet(template_path: str, draft: dict, output_path: str) -> None:
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"模板不存在：{template_path}")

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
    import argparse, json
    parser = argparse.ArgumentParser(description="填充 CoC 7e 人物卡模板")
    parser.add_argument("--template", default=os.path.join(ROOT, "raw", "coc7", "COC7空白卡CY23.2Plus.xlsx"))
    parser.add_argument("--draft", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--check", action="store_true")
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
