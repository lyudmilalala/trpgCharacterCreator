#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight validator for D&D 5e draft."""

import importlib.util
import json
from pathlib import Path

_point_buy_spec = importlib.util.spec_from_file_location("dnd5e_point_buy", Path(__file__).with_name("point_buy.py"))
_point_buy = importlib.util.module_from_spec(_point_buy_spec)
_point_buy_spec.loader.exec_module(_point_buy)


def _load_options():
    here = Path(__file__).resolve().parent
    with open(here / "options.json", "r", encoding="utf-8") as f:
        return json.load(f)


# 施法职业 → 施法属性（用于计算法师等职业的法术书容量）
_SPELL_ABILITY = {
    "法师": "智力", "术士": "魅力", "邪术师": "魅力", "吟游诗人": "魅力",
    "牧师": "感知", "德鲁伊": "感知", "圣武士": "魅力", "游侠": "感知",
}


def _spell_capacity(level: int, ability_mod: int) -> int:
    """法术书容量：法师可准备法术数 = 职业等级 + 施法属性调整值（下限 1）。"""
    return max(1, level + ability_mod)


def validate(draft: dict) -> dict:
    """Validate a D&D draft against available data. Updated 2026-12-03.

    Args: draft (dict): character draft. Returns: dict with export status and findings.
    """
    missing = []
    invalid = []
    warnings = []
    options = _load_options()

    meta = draft.get("meta") or {}
    if meta.get("ruleset") != "dnd5e":
        invalid.append(f"本校验器只处理 dnd5e，收到「{meta.get('ruleset')}」；请改用对应规则的校验器")
        return {"can_export": False, "missing": missing, "invalid": invalid, "warnings": warnings}

    identity = draft.get("identity", {})
    attributes = draft.get("attributes", {})
    derived = draft.get("derived", {})
    spells = draft.get("spells") or {}

    required_identity = ["name", "race", "class"]
    for key in required_identity:
        if not identity.get(key):
            missing.append(f"identity.{key}")
    player = identity.get("player")
    if player is None or (isinstance(player, str) and not player.strip()):
        missing.append("玩家昵称（identity.player）")
    elif not isinstance(player, str):
        invalid.append("玩家昵称（identity.player）必须是字符串")

    valid_races = {r["name"] for r in options.get("races", [])}
    race = identity.get("race", "")
    if race and race not in valid_races:
        invalid.append(f"种族 '{race}' 不在可用种族列表中")

    valid_classes = {c["name"] for c in options.get("classes", [])}
    cls = identity.get("class", "")
    if cls and cls not in valid_classes:
        invalid.append(f"职业 '{cls}' 不在可用职业列表中")

    valid_backgrounds = {b["name"] for b in options.get("backgrounds", [])}
    bg = identity.get("background", "")
    if bg and bg not in valid_backgrounds:
        invalid.append(f"背景 '{bg}' 不在可用背景列表中")

    # Subclasses must be present in the template and in an enabled source.
    allowed_sources = meta.get("allowed_sources", ["PHB 2024"])
    if not isinstance(allowed_sources, list) or not all(isinstance(x, str) for x in allowed_sources):
        invalid.append("meta.allowed_sources 必须是规则书来源名称列表")
        allowed_sources = []
    for field, collection in (("subclass", "classes"), ("subrace", "races")):
        selected = identity.get(field)
        parent = cls if field == "subclass" else race
        key = "subclasses" if field == "subclass" else "subraces"
        parent_data = next((item for item in options.get(collection, []) if item.get("name") == parent), None)
        if selected and (not parent_data or selected not in parent_data.get(key, [])):
            if field == "subclass":
                invalid.append(f"子职业 '{selected}' 不在 {parent} 的模板可选列表中")
            else:
                warnings.append(f"{field} '{selected}' 未在 {parent} 的已收录选项中，请核实规则来源")
        elif selected and field == "subclass":
            sources = parent_data.get("subclass_sources", {}).get(selected, [])
            if not sources:
                invalid.append(f"子职业 '{selected}' 的来源尚未核实，无法判断是否开放")
            elif not set(sources).intersection(allowed_sources):
                invalid.append(f"子职业 '{selected}' 的来源 {', '.join(sources)} 未开放")
    for field, collection in (("feat", "feats"), ("gift", "gifts")):
        selected = identity.get(field)
        names = {item.get("name") for item in options.get(collection, [])}
        if selected and selected not in names:
            warnings.append(f"{field} '{selected}' 未在已收录选项中，请核实规则来源")

    attr_names = ["力量", "敏捷", "体质", "智力", "感知", "魅力"]
    for attr in attr_names:
        val = attributes.get(attr)
        if val is None:
            missing.append(f"attributes.{attr}")
        elif not isinstance(val, int) or isinstance(val, bool):
            invalid.append(f"属性 {attr} 必须是整数")
        elif val < 1 or val > 30:
            invalid.append(f"属性 {attr} 超出常规范围 1-30")

    hp = derived.get("hp", 0)
    ac = derived.get("ac", 10)
    if not isinstance(hp, (int, float)) or isinstance(hp, bool):
        invalid.append("生命值必须是数字")
    elif hp <= 0:
        missing.append("derived.hp")
    if not isinstance(ac, (int, float)) or isinstance(ac, bool):
        invalid.append("AC 必须是数字")
    elif ac < 0:
        invalid.append("AC 不能为负数")

    # ---- 法术：环阶合法性 + 法术位/法术书容量概念校验 ----
    valid_spells = {(s.get("name"), int(s.get("level") or -1)) for s in options.get("spells", [])}
    valid_spell_names = {s.get("name") for s in options.get("spells", [])}
    cantrips = spells.get("cantrips") or []
    prepared = spells.get("prepared") or []
    slots = spells.get("slots") or {}
    for name in list(cantrips) + list(prepared):
        if not isinstance(name, str):
            invalid.append(f"法术名称必须是字符串，收到 {name!r}")
            continue
        if name not in valid_spell_names:
            # 允许「名称（环阶）」写法，但仍需基础名称存在
            base = name.split("（")[0].strip()
            if base not in valid_spell_names:
                invalid.append(f"法术 '{name}' 不在可用法术列表中；请从 options.spells 中选择")

    if not isinstance(slots, dict):
        invalid.append("spells.slots 必须是对象（如 {\"1环\": 2}），用于记录每日法术位，仅作补充信息")
    else:
        # 法术位字段名允许 数字环 或 "1环" 形式，仅作参考，不做上限硬校验
        ring_keys = [k for k in slots.keys() if str(k).endswith("环") or str(k).isdigit()]
        if slots and not ring_keys:
            warnings.append("spells.slots 建议使用如 {\"1环\": 2} 的环数键")

    # 施法职业才检查法术书容量
    if cls and cls in _SPELL_ABILITY and (cantrips or prepared):
        try:
            lvl = int(derived.get("level", 1) or 1)
        except (TypeError, ValueError):
            invalid.append("角色等级必须是整数")
            lvl = 1
        abil = _SPELL_ABILITY[cls]
        score = attributes.get(abil, 10)
        mod = ((score - 10) // 2) if isinstance(score, int) and not isinstance(score, bool) else 0
        cap = _spell_capacity(lvl, mod)
        if len(prepared) > cap:
            invalid.append(
                f"职业 {cls} 在 {lvl} 级的法术书容量（可准备法术数）为 {cap} "
                f"（等级 {lvl} + 施法属性 {abil} 调整值 {mod}），当前准备了 {len(prepared)} 个法术，超出容量"
            )
        elif cantrips or prepared:
            warnings.append(
                f"法术与法术位是不同概念：法术位（如 {cls} 每日 2 个 1 环）只作补充信息；"
                f"当前法术书容量 {cap}，已准备 {len(prepared)} 个，还可准备 {cap - len(prepared)} 个"
            )

    # Point-buy data is optional for legacy or non-point-buy drafts.
    point_missing, point_invalid, point_warnings = _point_buy.validate_point_buy(draft)
    missing.extend(point_missing)
    invalid.extend(point_invalid)
    warnings.extend(point_warnings)
    can_export = len(missing) == 0 and len(invalid) == 0
    return {"can_export": can_export, "missing": missing, "invalid": invalid, "warnings": warnings}


def derive(attributes: dict, **kw) -> dict:
    """Compute derived values from attributes and optional class hit die."""
    def mod(score):
        return (int(score) - 10) // 2

    attr_names = ["力量", "敏捷", "体质", "智力", "感知", "魅力"]
    result = {}
    for attr in attr_names:
        score = attributes.get(attr, 10)
        result[f"{attr}_modifier"] = mod(score)

    con_mod = result.get("体质_modifier", 0)
    class_hit_die = kw.get("class_hit_die", "d8")
    # Default to max hit die + con mod at level 1.
    try:
        die_size = int(class_hit_die.replace("d", ""))
    except Exception:
        die_size = 8
    result["hp_max"] = die_size + con_mod
    result["hp"] = result["hp_max"]
    result["ac"] = 10 + result.get("敏捷_modifier", 0)
    result["initiative"] = result.get("敏捷_modifier", 0)
    result["proficiency"] = 2
    result["speed"] = kw.get("speed", 30)
    result["passive_perception"] = 10 + result.get("感知_modifier", 0)
    result["spell_save_dc"] = 8 + result["proficiency"] + max(result.get("智力_modifier", 0), result.get("感知_modifier", 0), result.get("魅力_modifier", 0))
    result["spell_attack"] = result["proficiency"] + max(result.get("智力_modifier", 0), result.get("感知_modifier", 0), result.get("魅力_modifier", 0))
    return result


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        with open(sys.argv[1], "r", encoding="utf-8") as f:
            d = json.load(f)
    else:
        d = {}
    print(json.dumps(validate(d), ensure_ascii=False, indent=2))
