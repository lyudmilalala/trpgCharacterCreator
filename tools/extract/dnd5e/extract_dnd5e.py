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


# Exact-name matches to 2024 entries in the 5E index; aliases need manual review.
_PHB2024_SUBCLASSES = {
    "野蛮人": {"狂战士道途", "狂热者道途"},
    "吟游诗人": {"逸闻学院", "勇气学院"},
    "牧师": {"生命领域", "光明领域", "诡术领域", "战争领域"},
    "德鲁伊": {"大地结社", "月亮结社", "星辰结社"},
    "战士": {"勇士", "战斗大师", "奥法骑士", "灵能武士"},
    "圣武士": {"奉献之誓", "古贤之誓", "复仇之誓", "荣耀之誓"},
    "游侠": {"猎人", "妖精漫游者"},
    "游荡者": {"盗贼", "刺客", "诡术师", "魂刃"},
    "邪术师": {"天界宗主"},
}
_SOURCE_OVERRIDES = {("德鲁伊", "星辰结社"): "TCE", ("德鲁伊", "野火结社"): "TCE"}


def _extract_classes(ws):
    """Extract template classes and source-gated subclasses. Updated 2026-12-02.

    Input: worksheet from the source workbook. Output: list of class dictionaries.
    """
    # 2024 玩家手册（PHB 2024）官方 12 个职业；模板其它扩展职业（如奇械师）不进入默认清单。
    PHB_CLASSES = [
        "野蛮人", "吟游诗人", "牧师", "德鲁伊", "战士", "武僧",
        "圣武士", "游侠", "游荡者", "术士", "邪术师", "法师",
    ]
    hit_die_map = {
        "野蛮人": "d12", "战士": "d10", "圣武士": "d10", "游侠": "d10",
        "武僧": "d8", "游荡者": "d8", "吟游诗人": "d8", "牧师": "d8",
        "德鲁伊": "d8", "术士": "d6", "邪术师": "d8", "法师": "d6",
    }
    classes = []
    for r in range(2, ws.max_row + 1):
        class_name = _resolve_cell(ws.cell(r, 1).value)
        if class_name not in PHB_CLASSES:
            # 仅接受干净的官方职业名；公式 / 垃圾行一律忽略
            continue
        subclasses = []
        subclass_sources = {}
        # The original workbook gates expansion values with references to its source switches.
        for c in range(2, 22):
            raw = ws.cell(r, c).value
            v = _resolve_cell(raw)
            if (v and v != class_name and _is_valid_name(v)
                    and not v.startswith("=") and v not in subclasses):
                subclasses.append(v)
                match = re.search(r"综合数据!\$?B\$?(\d+)", str(raw))
                source = ws.parent["综合数据"].cell(int(match.group(1)), 1).value if match else _SOURCE_OVERRIDES.get((class_name, v), "PHB（模板未注明版本）")
                subclass_sources[v] = [str(source)] if source else []
                if v in _PHB2024_SUBCLASSES.get(class_name, ()):
                    subclass_sources[v].append("PHB 2024")
        classes.append({
            "name": class_name,
            "subclasses": subclasses,
            "subclass_sources": subclass_sources,
            "hit_die": hit_die_map.get(class_name, "d8"),
            "source": "PHB 2024",
        })
    return classes


def _extract_races(ws):
    # 2024 玩家手册（PHB 2024）官方 10 个物种（半精灵 / 半兽人不再是独立物种）。
    PHB_RACES = [
        "阿斯莫", "龙裔", "矮人", "精灵", "侏儒",
        "哥利亚", "半身人", "人类", "兽人", "提夫林",
    ]
    ALIASES = {"阿斯莫": "阿斯莫", "龙裔": "龙裔", "矮人": "矮人", "精灵": "精灵",
               "侏儒": "侏儒", "哥利亚": "哥利亚", "半身人": "半身人", "人类": "人类",
               "兽人": "兽人", "提夫林": "提夫林"}
    races_by_name = {}
    for r in range(2, ws.max_row + 1):
        race_name = _resolve_cell(ws.cell(r, 1).value)
        canonical = ALIASES.get(race_name)
        if canonical is None:
            continue
        existing = races_by_name.setdefault(canonical, {"name": canonical, "subraces": [], "source": "PHB 2024"})
        for c in (2, 3):  # 亚种列 + PHB 亚种列，跳过公式垃圾
            v = _resolve_cell(ws.cell(r, c).value)
            if (v and v != canonical and _is_valid_name(v)
                    and not v.startswith("=") and v not in existing["subraces"]):
                existing["subraces"].append(v)
        # 移除误入子类的种族特性词（如黑暗视觉、矮人体魄等），仅保留真正亚种。
        existing["subraces"] = _filter_subraces(existing["subraces"], canonical)
    # 模板中「哥利亚」因公式未出现在第 1 列，这里按 PHB 2024 官方顺序补齐。
    _CANON_ORDER = ["阿斯莫", "龙裔", "矮人", "精灵", "哥利亚",
                    "侏儒", "半身人", "人类", "兽人", "提夫林"]
    result = list(races_by_name.values())
    by_name = {r["name"]: r for r in result}
    if "哥利亚" not in by_name:
        by_name["哥利亚"] = {"name": "哥利亚", "subraces": [x for x in ["云巨人", "火巨人", "丘巨人", "石巨人", "风暴巨人"] if x in _filter_subraces(["云巨人", "火巨人", "丘巨人", "石巨人", "风暴巨人"], "哥利亚")], "source": "PHB 2024"}
    return [by_name[n] for n in _CANON_ORDER if n in by_name]


# 2024 玩家手册（PHB 2024）官方 16 个背景；其中包含向导 Guide、农民 Farmer，
# 不含 2014 规则的化外之民 Outlander。项目默认只开放玩家手册 PHB。
PHB2024_BACKGROUNDS = [
    "侍僧", "工匠", "骗子", "罪犯", "艺人", "农民", "守卫", "向导",
    "隐士", "商人", "贵族", "智者", "水手", "文书", "士兵", "旅人",
]


# 从模板提取时，亚种列会混入种族特性词（黑暗视觉/矮人体魄/吐息武器等）。
# 这里使用 PHB 2024 官方亚种（Heritage）白名单，保证只输出最新版规则书内容。
_HERITAGE_BY_RACE = {
    "阿斯莫": [],
    "龙裔": [],
    "矮人": ["丘陵矮人", "山地矮人"],
    "精灵": ["高等精灵", "木精灵", "黑暗精灵"],
    "侏儒": ["森林侏儒", "岩侏儒"],
    "哥利亚": ["云巨人", "火巨人", "丘巨人", "石巨人", "风暴巨人"],
    "半身人": ["轻足半身人", "敦实半身人"],
    "人类": [],
    "兽人": [],
    "提夫林": [],
}


def _filter_subraces(subraces, race_name):
    allowed = _HERITAGE_BY_RACE.get(race_name, [])
    # 优先输出白名单中确实见于模板的子类；若白名单为空则返回空列表，
    # 避免把特性词当亚种输出。
    return [s for s in subraces if s in allowed]


def _extract_backgrounds(ws):
    # 背景以最新版规则书（2024 玩家手册）官方清单为准，不再使用旧模板 K 列的过时背景。
    return [{"name": n, "source": "PHB 2024"} for n in PHB2024_BACKGROUNDS]


# Exact matches to the 2024 feat index; spelling variants remain unverified.
_PHB2024_FEATS = {"属性值提升", "演员", "冲锋手", "强弩专家", "双持客", "耐性", "巨武器大师", "医疗师", "敏锐心灵", "轻甲运用", "幸运", "巫师杀手", "魔法学徒", "观察力", "长柄武器大师", "凶蛮打手", "哨兵", "神射手", "盾牌大师", "熟习", "健壮", "武器大师", "防御式决斗", "擒抱者", "领袖之证", "仪式施法者"}
_GIFT_SOURCES = {"空洞者": "EGtW", "锻砧生物": "MOT", "英雄天命": "MOT", "反逆者": "MOT", "毕生伙伴": "MOT", "莫测者": "MOT"}


def _extract_feats(ws):
    """Extract feat names with unverified provenance. Updated 2026-12-01.

    Args: ws (Worksheet): source worksheet. Returns: list[dict] of options.
    """
    items = []
    for r in range(2, ws.max_row + 1):
        v = _resolve_cell(ws.cell(r, 1).value)
        if _is_valid_name(v) and v not in items and v != "专长":
            items.append(v)
    return [{"name": n, "source": "PHB 2024" if n in _PHB2024_FEATS else "未知"} for n in items]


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
        # 环阶位于第 16 列（0=戏法, 1-9=对应环阶）；注意不要用第 1 列序号。
        ring = _resolve_cell(ws.cell(r, 16).value)
        try:
            level_num = int(float(ring)) if ring not in ("", None) else None
        except Exception:  # noqa: BLE001
            level_num = None
        # 出处位于第 17 列（PHB / 扩展书），用于「默认只开放 PHB」的规则书过滤。
        src = _resolve_cell(ws.cell(r, 17).value)
        source = ""
        if src and src in ("PHB", "SAS"):
            source = "PHB 2024" if src == "PHB" else src
        else:
            source = "扩展"
        spells.append({"name": name, "school": school, "level": level_num, "source": source})
    return spells


def _extract_gifts(ws):
    """Extract gift names with unverified provenance. Updated 2026-12-01.

    Args: ws (Worksheet): source worksheet. Returns: list[dict] of options.
    """
    # Supernatural gift names are in column H, starting row 2.
    items = []
    for r in range(2, ws.max_row + 1):
        v = _resolve_cell(ws.cell(r, 8).value)
        if _is_valid_name(v) and v not in items and v != "超自然赠礼":
            items.append(v)
    return [{"name": n, "source": _GIFT_SOURCES.get(n, "未知")} for n in items]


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
    return split_options(options)


def split_options(combined):
    """Separate D&D selectable names and class/race rules. Updated 2026-12-09.

    Input: extracted combined dict; output: option catalog dict.
    """
    options = dict(combined)
    options["classes"] = [{key: value for key, value in item.items() if key not in ("subclasses", "subclass_sources", "hit_die")} for item in combined["classes"]]
    options["races"] = [{key: value for key, value in item.items() if key != "subraces"} for item in combined["races"]]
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
    """Run the D&D extraction CLI. Updated 2026-12-09. Input: CLI arguments; output: None."""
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
        f.write("\n")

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
