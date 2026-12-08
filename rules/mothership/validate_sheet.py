#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mothership 角色卡草稿权威校验器。

校验项：
1. 规则系统匹配
2. 身份必填：姓名、玩家、职类
3. 属性必填：力量/速度/智力/战斗
4. 职类必须在 options.classes 内
5. 技能：依据独立技能树与职类配置检查等级、前置及技能数量
6. 装备：武器/护甲/装备名必须在 options 列表内（若填写）
"""

import json
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OPTIONS_PATH = os.path.join(ROOT, "rules", "mothership", "options.json")
RULES_DIR = os.path.dirname(OPTIONS_PATH)


def _load_options():
    """Load available options. Updated 2026-12-09. Input: none; output: dict."""
    with open(OPTIONS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_skill_rules():
    """Load character rules and their skill tree. Updated 2026-12-09.

    Input: none; output: tuple[dict, dict] containing rules and tree.
    """
    with open(os.path.join(RULES_DIR, "character-rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    tree_name = rules["skill_tree_file"]
    if os.path.basename(tree_name) != tree_name:
        raise ValueError("skill_tree_file must be a local filename")
    with open(os.path.join(RULES_DIR, tree_name), encoding="utf-8") as f:
        return rules, json.load(f, object_pairs_hook=_unique_object)


def _unique_object(pairs):
    """Reject duplicate JSON keys in the skill tree. Updated 2026-12-09.

    Input: list of key/value pairs; output: dict without duplicate keys.
    """
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate skill-tree key: {key}")
        result[key] = value
    return result


def _validate_skill_config(options, rules, tree):
    """Check skill configuration integrity. Updated 2026-12-09.

    Inputs: options, rules and tree dicts; output: list[str] of errors.
    """
    levels = ("受训", "专家", "大师")
    available = [options.get("skills", {}).get(level, []) for level in levels]
    errors = []
    if any(len(group) != len(set(group)) for group in available):
        errors.append("技能列表存在重复名称")
    if any(set(available[i]) & set(available[j]) for i in range(3) for j in range(i + 1, 3)):
        errors.append("同一技能出现在多个等级")
    for index, key in enumerate(("trained", "expert", "master")):
        entries = tree.get(key, {})
        if not isinstance(entries, dict) or set(entries) != set(available[index]):
            errors.append(f"技能树 {key} 与对应技能列表不一致")
            continue
        for name, node in entries.items():
            if not isinstance(node, dict) or set(node) != {"prerequisites", "postrequisites"}:
                errors.append(f"技能树「{name}」结构无效")
                continue
            for field, target_index in (("prerequisites", index - 1), ("postrequisites", index + 1)):
                refs = node[field]
                if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
                    errors.append(f"技能树「{name}」{field} 必须是名称列表")
                    continue
                valid = set(available[target_index]) if 0 <= target_index < len(available) else set()
                if (len(refs) != len(set(refs)) or not set(refs).issubset(valid)
                        or (field == "prerequisites" and index > 0 and not refs)):
                    errors.append(f"技能树「{name}」{field} 引用无效")
                    continue
                target_key = ("trained", "expert", "master")[target_index] if valid else None
                reverse_field = "postrequisites" if field == "prerequisites" else "prerequisites"
                for ref in refs:
                    target = tree.get(target_key, {}).get(ref, {})
                    if not isinstance(target, dict) or name not in target.get(reverse_field, []):
                        errors.append(f"技能树「{name}」与「{ref}」双向关系不一致")
    for class_name in (c.get("name") for c in options.get("classes", [])):
        if class_name not in rules.get("classes", {}):
            errors.append(f"职类「{class_name}」缺少技能配置")
    return errors


def _validate_class_skills(class_name, selected, rules, missing, invalid):
    """Check class grants against selected skills. Updated 2026-12-09.

    Inputs: class name, level sets, rules dict, missing and invalid lists; output: None.
    """
    config = rules.get("classes", {}).get(class_name)
    if not config:
        return
    fixed = {level: set(config.get("fixed_skills", {}).get(level, [])) for level in selected}
    for level, names in fixed.items():
        absent = names - selected[level]
        if absent:
            missing.append(f"职类「{class_name}」缺少固定技能：{', '.join(sorted(absent))}")
    counts = {level: len(selected[level] - fixed[level]) for level in selected}
    choices = config.get("skill_choices", [])
    budgets = [{level: 0 for level in selected}]
    for choice in choices:
        alternatives = choice.get("alternatives", [choice])
        next_budgets = []
        for base in budgets:
            for alternative in alternatives:
                extra = {level: 0 for level in selected}
                if "path" in alternative:
                    for level in alternative["path"]:
                        extra[level] += alternative.get("count", 1)
                else:
                    for level in selected:
                        extra[level] = alternative.get(level, 0)
                next_budgets.append({level: base[level] + extra[level] for level in selected})
        budgets = next_budgets
    if counts not in budgets:
        if any(all(counts[level] <= budget[level] for level in selected) for budget in budgets):
            missing.append(f"职类「{class_name}」技能选择尚未完成")
        else:
            invalid.append(f"职类「{class_name}」技能数量不符合职业配置")


def validate(draft: dict, options: dict | None = None) -> dict:
    """Validate a Mothership draft. Updated 2026-12-03. Inputs: draft and optional options dicts; output: result dict."""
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
    player = idn.get("player")
    if player is None or (isinstance(player, str) and not player.strip()):
        missing.append("玩家昵称（identity.player）")
    elif not isinstance(player, str):
        invalid.append("玩家昵称（identity.player）必须是字符串")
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
    try:
        rules, tree = _load_skill_rules()
        config_errors = _validate_skill_config(options, rules, tree)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        config_errors = [str(exc)]
        rules, tree = {}, {}
    if config_errors:
        invalid.extend(f"技能规则配置错误：{error}" for error in config_errors)
    else:
        selected = {"trained": trained, "expert": expert, "master": master}
        for key, level in (("trained", "受训"), ("expert", "专家"), ("master", "大师")):
            entries = skills.get(key) or []
            if len(entries) != len(selected[key]):
                invalid.append(f"{level}技能存在重复")
            for name in selected[key] - set(options["skills"][level]):
                invalid.append(f"{level}技能「{name}」不在本规则技能表内")
        for key, predecessors in (("expert", trained), ("master", expert)):
            for name in selected[key] & set(tree[key]):
                required = tree[key][name]["prerequisites"]
                if not predecessors.intersection(required):
                    invalid.append(f"技能「{name}」缺少前置技能（任选其一：{', '.join(required)}）")
        _validate_class_skills(class_name, selected, rules, missing, invalid)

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
