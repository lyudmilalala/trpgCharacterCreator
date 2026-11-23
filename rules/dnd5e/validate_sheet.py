#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight validator for D&D 5e draft."""

import json
from pathlib import Path


def _load_options():
    here = Path(__file__).resolve().parent
    with open(here / "options.json", "r", encoding="utf-8") as f:
        return json.load(f)


def validate(draft: dict) -> dict:
    missing = []
    invalid = []
    options = _load_options()

    meta = draft.get("meta") or {}
    if meta.get("ruleset") != "dnd5e":
        invalid.append(f"本校验器只处理 dnd5e，收到「{meta.get('ruleset')}」；请改用对应规则的校验器")
        return {"can_export": False, "missing": missing, "invalid": invalid}

    identity = draft.get("identity", {})
    attributes = draft.get("attributes", {})
    derived = draft.get("derived", {})

    required_identity = ["name", "race", "class"]
    for key in required_identity:
        if not identity.get(key):
            missing.append(f"identity.{key}")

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

    attr_names = ["力量", "敏捷", "体质", "智力", "感知", "魅力"]
    for attr in attr_names:
        val = attributes.get(attr)
        if val is None:
            missing.append(f"attributes.{attr}")
        elif not isinstance(val, (int, float)):
            invalid.append(f"属性 {attr} 必须是数字")
        elif val < 1 or val > 30:
            invalid.append(f"属性 {attr} 超出常规范围 1-30")

    if derived.get("hp", 0) <= 0:
        missing.append("derived.hp")
    if derived.get("ac", 10) < 0:
        invalid.append("AC 不能为负数")

    can_export = len(missing) == 0 and len(invalid) == 0
    return {"can_export": can_export, "missing": missing, "invalid": invalid}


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
