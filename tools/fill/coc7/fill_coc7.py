#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 CoC 7e 草稿填充进 raw/coc7/COC7空白卡CY23.2Plus.xlsx。

操作内容：
- 「人物卡」sheet：身份信息、属性、衍生、技能（总成功率 + 本职/兴趣加点 + 本职标记）、武器/资产/随身物品。
- 新增「背景故事」sheet：个人描述、重要之人、意义非凡之地、宝贵之物、特质、思想与信念。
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


def _find_skill_value(draft: dict, name: str, sub: str | None) -> int | dict | None:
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


def _prof_block(draft: dict) -> dict:
    """归一化 profession：兼容字符串与对象两种草稿形态（str → {"name": str}）。"""
    raw = draft.get("profession") or {}
    if isinstance(raw, str):
        return {"name": raw}
    return raw


def _is_occupational(name: str, sub: str | None, draft: dict) -> bool:
    """判断技能是否为本职：依据 profession.occupational_skills 文本匹配。"""
    prof = _prof_block(draft)
    text = prof.get("occupational_skills") or ""
    if not text:
        return False
    base = name.rstrip("：").rstrip(":")
    if base in text:
        return True
    if sub and f"{base}（" in text:
        return True
    for parent in ["技艺", "格斗", "射击", "外语", "驾驶", "科学", "生存", "学识"]:
        if base == parent or base.startswith(parent):
            if parent in text:
                return True
    return False


def _write_identity(ws, draft: dict) -> None:
    idn = draft.get("identity") or {}
    prof = _prof_block(draft)
    mapping = {
        "B3": idn.get("name"),
        "B4": idn.get("player"),
        "B5": idn.get("profession") or prof.get("name"),
        "B6": idn.get("age"),
        "B7": idn.get("residence"),
        "J4": idn.get("era"),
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


# CoC7 基础技能值（用于额外技能行兜底）
_EXTRA_BASE = {
    "图书馆使用": 20, "侦查": 25, "聆听": 20, "说服": 10, "心理学": 10,
    "法律": 5, "医学": 1, "科学": 1, "历史": 5, "母语": 80, "乔装": 5,
}


def _extra_base(name: str) -> int:
    for k, v in _EXTRA_BASE.items():
        if k in name:
            return v
    return 0


def _write_skills(ws, draft: dict) -> None:
    skills = draft.get("skills") or {}
    specs = skills.get("specializations") or {}
    allocations = draft.get("skill_points", {}).get("allocations") or {}
    credit = _prof_block(draft).get("credit_rating")
    if credit is None:
        credit = draft.get("credit_rating")  # 兼容顶层 credit_rating

    matched_keys = set()

    def fill_area(start_row: int, end_row: int, name_col: str, sub_col: str,
                  occ_col: str, int_col: str, total_col: str, mark_col: str):
        for r in range(start_row, end_row + 1):
            name = ws[f"{name_col}{r}"].value
            if not isinstance(name, str) or not name.strip():
                continue
            sub = ws[f"{sub_col}{r}"].value
            value = _find_skill_value(draft, name, sub)
            key = _norm_skill_key(name, sub)
            matched_keys.add(key)
            alloc = allocations.get(key) or allocations.get(name)
            # 技能本身可以是分解对象 {"occupational": .., "interest": ..}
            if isinstance(value, dict):
                alloc = value if (value.get("occupational") or value.get("interest")) else alloc
                value = value.get("total") or (value.get("occupational") or 0) + (value.get("interest") or 0) or None

            # 信用评级：单一总值，直接写入 total 列
            if "信用评级" in name:
                credit_val = credit
                if credit_val is None and isinstance(alloc, dict):
                    credit_val = alloc.get("total")
                if value is not None and credit is None:
                    credit_val = value
                if credit_val is not None:
                    ws[f"{total_col}{r}"] = credit_val
                continue

            # 本职标记
            is_occ = _is_occupational(name, sub, draft)
            if is_occ:
                ws[f"{mark_col}{r}"] = "★"

            # 如果有 occ/int 分解，只写入明细列，让 total 公式自动求和
            if alloc:
                if alloc.get("occupational"):
                    ws[f"{occ_col}{r}"] = alloc["occupational"]
                if alloc.get("interest"):
                    ws[f"{int_col}{r}"] = alloc["interest"]
                # 没有分解的 value 时，将总值回填到 total 列兜底
                if value is not None and not alloc.get("occupational") and not alloc.get("interest"):
                    ws[f"{total_col}{r}"] = value
            elif value is not None:
                # 没有加点分解的技能（如母语），直接写入 total
                ws[f"{total_col}{r}"] = value

    # 左区：F 名称，H 子技能，N 职业，P 兴趣，R 总计，D 本职标记
    fill_area(16, 49, "F", "H", "N", "P", "R", "D")
    # 右区：AB 名称，AD 子技能，AJ 职业，AL 兴趣，AN 总计，Z 本职标记
    fill_area(16, 49, "AB", "AD", "AJ", "AL", "AN", "Z")

    # 额外技能兜底：模板中不存在的技能写入右区预留空行（49 行起）
    # 用例：职业技能同时分配了职业点与兴趣点，用于验证相加
    from openpyxl.cell.cell import MergedCell
    extra_row = 49
    for name, alloc in allocations.items():
        if name in matched_keys:
            continue
        # 跳过带特殊化标记的 key（如 格斗（斗殴）），其父技能已在模板行
        if "（" in name and "）" in name and name.split("（")[0] in matched_keys:
            continue
        while extra_row <= 70 and (
            isinstance(ws[f"AB{extra_row}"], MergedCell)
            or isinstance(ws[f"AF{extra_row}"], MergedCell)
            or isinstance(ws[f"AN{extra_row}"], MergedCell)
        ):
            extra_row += 1
        if extra_row > 70:
            break
        occ = alloc.get("occupational") or 0
        int_ = alloc.get("interest") or 0
        base = _extra_base(name)
        ws[f"AB{extra_row}"] = name
        if base:
            ws[f"AF{extra_row}"] = base
        if occ:
            ws[f"AJ{extra_row}"] = occ
        if int_:
            ws[f"AL{extra_row}"] = int_
        if _is_occupational(name, None, draft):
            ws[f"Z{extra_row}"] = "★"
        ws[f"AN{extra_row}"] = f"=SUM(AF{extra_row}:AL{extra_row})"
        extra_row += 1


def _write_equipment(ws, draft: dict) -> None:
    equip = draft.get("equipment") or {}
    # 武器表 B53 起
    for idx, w in enumerate(equip.get("weapons") or []):
        r = 53 + idx
        name = w.get("name") if isinstance(w, dict) else str(w)
        if name:
            ws[f"B{r}"] = name
    # 资产 / 随身物品（支持列表与字符串两种形态）
    if equip.get("cash") is not None:
        ws["O62"] = equip["cash"]
    gear = equip.get("gear_other")
    if not gear:
        items = equip.get("personal_items") or equip.get("gear") or []
        if isinstance(items, list):
            gear = "；".join(str(i) for i in items if i)
        elif isinstance(items, str):
            gear = items
    if gear:
        ws["F78"] = gear


def _write_background(wb, draft: dict) -> None:
    bg = draft.get("background") or {}
    idn = draft.get("identity") or {}
    if "背景故事" in wb.sheetnames:
        ws = wb["背景故事"]
    else:
        ws = wb.create_sheet("背景故事")

    def pick(*keys):
        for k in keys:
            if k in bg and bg[k]:
                return bg[k]
            if k in idn and idn[k]:
                return idn[k]
        return ""

    rows = [
        ("外貌/个人描述", pick("personal_description", "appearance", "personal_story")),
        ("思想与信念", pick("ideology_beliefs", "ideology_belief")),
        ("重要之人", pick("significant_people", "significant_person")),
        ("意义非凡之地", pick("meaningful_locations")),
        ("宝贵之物", pick("treasured_possessions", "treasured_item")),
        ("特质", pick("traits")),
        ("伤口与疤痕", pick("wounds_scars")),
        ("恐惧症与躁狂症", pick("phobias_manias")),
        ("人物小传", pick("backstory", "reason")),
    ]
    # 装备信息（武器/护甲/个人物品）也写入背景页，便于直接查看
    equip = draft.get("equipment") or {}
    weapons = equip.get("weapons") or []
    weapons_text = "；".join((w.get("name") if isinstance(w, dict) else str(w)) for w in weapons if w)
    armor = equip.get("armor") or []
    armor_text = "；".join((a.get("name") if isinstance(a, dict) else str(a)) for a in armor if a)
    gear = equip.get("gear_other")
    if not gear:
        items = equip.get("personal_items") or equip.get("gear") or []
        gear = "；".join(str(i) for i in items if i) if isinstance(items, list) else (
            str(items) if items else "")
    eq_rows = [
        ("武器", weapons_text or None),
        ("护甲", armor_text or None),
        ("个人物品/装备", gear or None),
        ("现金与资产", equip.get("cash")),
    ]
    rows.extend(eq_rows)
    ws["A1"] = "背景项目"
    ws["B1"] = "内容"
    for i, (label, value) in enumerate(rows, start=2):
        ws[f"A{i}"] = label
        ws[f"B{i}"] = value or ""
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 80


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
        _write_equipment(ws, draft)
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
        if "背景故事" in wb.sheetnames:
            print("背景故事 sheet 已创建")


if __name__ == "__main__":
    main()
