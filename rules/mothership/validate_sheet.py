#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mothership 角色卡草稿权威校验器。

校验项：
1. 规则系统匹配
2. 身份必填：姓名、玩家、职类
3. 属性必填：力量/速度/智力/战斗
4. 职类必须在 options.classes 内
5. 技能：专家技能必须是已受训技能；大师技能必须是已专家技能
6. 装备：武器/护甲/装备名必须在 options 列表内（若填写）
"""

import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OPTIONS_PATH = os.path.join(ROOT, "rules", "mothership", "options.json")


def _load_options():
    with open(OPTIONS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def validate(draft: dict, options: dict | None = None) -> dict:
    if options is None:
        options = _load_options()

    missing = []
    invalid = []

    meta = draft.get("meta") or {}
    if meta.get("ruleset") != "mothership":
        invalid.append(f"本校验器只处理 mothership，收到「{meta.get('ruleset')}」；请改用对应规则的校验器")
        return {"can_export": False, "missing": missing, "invalid": invalid}

    idn = draft.get("identity") or {}
    if not idn.get("name"):
        missing.append("identity.name（角色姓名）")
    if not idn.get("player"):
        missing.append("identity.player（玩家）")
    if not idn.get("class"):
        missing.append("identity.class（职类）")

    attrs = draft.get("attributes") or {}
    for key in ["力量", "速度", "智力", "战斗"]:
        if attrs.get(key) is None:
            missing.append(f"attributes.{key}")

    class_name = idn.get("class")
    class_names = {c["name"] for c in options.get("classes", [])}
    if class_name and class_name not in class_names:
        invalid.append(f"职类「{class_name}」不在规则职类表内；可选：{sorted(class_names)}")

    skills = draft.get("skills") or {}
    trained = set(skills.get("trained") or [])
    expert = set(skills.get("expert") or [])
    master = set(skills.get("master") or [])
    all_skills = set(options.get("skills", {}).get("受训", []))

    for s in trained:
        if s not in all_skills:
            invalid.append(f"受训技能「{s}」不在本规则技能表内")
    for s in expert:
        if s not in all_skills:
            invalid.append(f"专家技能「{s}」不在本规则技能表内")
        if s not in trained:
            invalid.append(f"专家技能「{s}」缺少前置受训技能")
    for s in master:
        if s not in all_skills:
            invalid.append(f"大师技能「{s}」不在本规则技能表内")
        if s not in expert:
            invalid.append(f"大师技能「{s}」缺少前置专家技能")

    if skills.get("custom"):
        invalid.append("skills.custom 不允许写入自创技能；专攻方向请填 skills 等级列表")

    eq = draft.get("equipment") or {}
    weapon_names = {w["name"] for w in options.get("weapons", [])}
    armor_names = {a["name"] for a in options.get("armors", [])}
    item_names = {i["name"] for i in options.get("equipment", [])}
    for w in eq.get("weapons") or []:
        if w not in weapon_names:
            invalid.append(f"武器「{w}」不在武器表内")
    if eq.get("armor") and eq["armor"] not in armor_names:
        invalid.append(f"护甲「{eq['armor']}」不在护甲表内")
    for g in eq.get("gear") or []:
        if g not in item_names:
            invalid.append(f"装备「{g}」不在装备表内")

    can_export = len(missing) == 0 and len(invalid) == 0
    return {"can_export": can_export, "missing": missing, "invalid": invalid}


if __name__ == "__main__":
    import sys
    p = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "rules", "mothership", "draft-template.json")
    with open(p, "r", encoding="utf-8") as f:
        d = json.load(f)
    print(validate(d))
