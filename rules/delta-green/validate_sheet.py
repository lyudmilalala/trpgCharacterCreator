#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Delta Green · 角色卡草稿校验器

用法:
    python3 rules/delta-green/validate_sheet.py <草稿.json>

输出:
  - missing   硬门禁缺失项（存在即不可导出）
  - invalid   硬门禁不合规项（存在即不可导出）
  - warnings  软门禁警告（不阻断，供引导用）
  - can_export 布尔（missing 与 invalid 均为空时为 true）
"""

import json
import os
import re
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_DIR))
_OPTIONS_PATH = os.path.join(_DIR, "options.json")
_RULES_PATH = os.path.join(_DIR, "character-rules.json")


def norm_name(s):
    s = re.sub(r"[（(].*?[）)]", "", s or "")
    return re.sub(r"[\s　]+", "", s)


def ceil_div(a, b):
    return (a + b - 1) // b


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_options():
    """Load options and restrictions together. Updated 2026-12-09.

    Input: none; output: tuple of merged dict or None and error string or None.
    """
    try:
        return merge_options(load(_OPTIONS_PATH), load(_RULES_PATH)), None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"本规则配置无法加载：{exc}"


def merge_options(options, rules):
    """Join profession options with their restrictions. Updated 2026-12-09.

    Inputs: options and character-rules dicts; output: merged runtime dict.
    """
    professions = rules["professions"]
    names = [profession["name"] for profession in options["professions"]]
    if len(names) != len(set(names)) or set(names) != set(professions):
        raise ValueError("职业列表与职业规则不一致")
    result = dict(options)
    result["attributes"] = {**options["attributes"], **rules["attribute_limits"]}
    result["professions"] = [{**profession, **professions[profession["name"]]} for profession in options["professions"]]
    packages = rules["extra_skill_packages"]
    package_names = [package["name"] for package in options["extra_skill_packages"]]
    if len(package_names) != len(set(package_names)) or set(package_names) != set(packages):
        raise ValueError("技能包列表与技能包规则不一致")
    result["extra_skill_packages"] = [{**package, **packages[package["name"]]} for package in options["extra_skill_packages"]]
    result["weapons"] = []
    for weapon in options["weapons"]:
        item = dict(weapon)
        for field in ("range", "radius"):
            value = weapon.get(field + "_m")
            description = weapon.get(field + "_description") or ""
            if value is not None:
                label = f"{value // 1000}km" if value >= 1000 and value % 1000 == 0 else f"{value}m"
                item[field] = label + description
            else:
                item[field] = description or None
        result["weapons"].append(item)
    for key in ("extra_skill_points", "era", "limits"):
        result[key] = rules[key]
    return result


def derive(options):
    d = {
        "ATTRS": [a["key"] for a in options["attributes"]["list"]],
        "ATTR_CN": {a["key"]: a["name"] for a in options["attributes"]["list"]},
        "ATTR_MIN": options["attributes"]["min"],
        "ATTR_MAX": options["attributes"]["max"],
        "POINT_BUY_TOTAL": next(
            (m["total"] for m in options["attributes"]["generation_methods"] if m["key"] == "point_buy"),
            None,
        ),
        "SKILLS": {s["name"]: s for s in options["skills"]},
        "SPECIALIZED": [s["name"] for s in options["skills"] if s.get("specialized")],
        "PROFESSIONS": {p["name"]: p for p in options["professions"]},
        "WEAPONS": {norm_name(w["name"]) for w in options["weapons"]},
        "ARMORS": {norm_name(a["name"]) for a in options["armors"]},
        "TRAUMAS": {t["name"] for t in options["traumas"]},
        "EXTRA_COUNT": options["extra_skill_points"]["count"],
        "EXTRA_PER": options["extra_skill_points"]["value_per"],
        "LIMITS": options.get("limits", {}),
        "ERA": options.get("era", {}),
        "RECOMMENDED": options.get("recommended_skills", []),
    }
    return d


def _profession_skill_names(prof):
    """Collect profession skill names; updated 2026-12-02. Input: profession dict; output: two sets."""
    names = set()
    norm_names = set()
    for s in prof.get("occupational_fixed", []):
        name = s.get("skill") if isinstance(s, dict) else s
        if isinstance(name, str):
            names.add(name)
            norm_names.add(norm_name(name))
    for choice in prof.get("occupational_choices", []):
        for s in choice.get("options", []):
            name = s.get("skill") if isinstance(s, dict) else s
            if isinstance(name, str):
                names.add(name)
                norm_names.add(norm_name(name))
    for s in prof.get("optional_skills", []):
        name = s.get("skill") if isinstance(s, dict) else s
        if isinstance(name, str):
            names.add(name)
            norm_names.add(norm_name(name))
    return names, norm_names


def detect_conflicts(d):
    """检测背景信息中的逻辑冲突。返回冲突说明列表。"""
    conflicts = []
    bg = d.get("background") or {}
    ident = d.get("identity") or {}
    era = (ident.get("era") or "").strip()
    text = " ".join([
        str(bg.get("personal_notes") or ""),
        str(bg.get("appearance") or ""),
        str(bg.get("family_impact") or ""),
        str(bg.get("significant_person") or ""),
        str(bg.get("treasured_item") or ""),
        str(bg.get("special_training") or ""),
        str(bg.get("recruitment") or ""),
    ])
    if "孤儿" in text and ("父亲" in text or "母亲" in text or "兄弟姐妹" in text):
        conflicts.append("背景描述为孤儿，但又出现父母/兄弟姐妹信息，存在冲突")
    if era in ["1920s", "冷战", "1990s"] or (era and era != "当代"):
        if "电脑" in text or "手机" in text or "互联网" in text or "笔记本电脑" in text:
            conflicts.append(f"年代设定为「{era}」，但背景中出现现代电子产品，存在冲突")
        if ident.get("nationality") in ["中国", "亚洲"] and ("汽车" in text or "轿车" in text):
            conflicts.append(f"非当代亚洲地区汽车普及率极低，背景中提及汽车需谨慎")
    return conflicts


def validate(d):
    """Validate a Delta Green state; updated 2026-12-03. Input: draft dict; output: result dict."""
    missing, invalid, warn = [], [], []

    ruleset_id = ((d.get("meta") or {}).get("ruleset") or "").strip()
    if not ruleset_id:
        missing.append("规则系统未指定（meta.ruleset）；生成前必须先确认要用的规则与版本")
        return {"ruleset": None, "missing": missing, "invalid": invalid,
                "warnings": warn, "can_export": False}
    if ruleset_id != "delta-green":
        invalid.append(
            f"规则系统不匹配：本校验器属于「delta-green」，草稿标注为「{ruleset_id}」。"
            f"请改用 rules/{ruleset_id}/validate_sheet.py 校验，不得跨规则混用。"
        )
        return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid,
                "warnings": warn, "can_export": False}

    options, err = load_options()
    if err:
        invalid.append(err)
        return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid,
                "warnings": warn, "can_export": False}
    O = derive(options)

    ident = d.get("identity") or {}
    attr = d.get("attributes") or {}
    der = d.get("derived") or {}
    skills = d.get("skills") or {}
    prof_raw = d.get("profession") or {}
    prof_block = {"name": prof_raw} if isinstance(prof_raw, str) else prof_raw
    equip = d.get("equipment") or {}
    flags = d.get("flags") or {}
    era_block = d.get("era") or {}

    # ---------- 年代确认 ----------
    era = (era_block.get("era") or ident.get("era") or "").strip()
    era_real = era_block.get("real_world", True)
    if not era:
        missing.append("年代（era.era / identity.era），如 当代 / 1920s / 自定义世界")
    elif era_real and not era_block.get("confirmed"):
        warn.append(f"已设定年代为「{era}」，但尚未向用户确认该年代；若非现实/自定义世界请设 era.real_world=false")

    # ---------- 身份信息 ----------
    if not (ident.get("name") or "").strip():
        missing.append("姓名（identity.name）")
    player = ident.get("player")
    if player is None or (isinstance(player, str) and not player.strip()):
        missing.append("玩家昵称（identity.player）")
    elif not isinstance(player, str):
        invalid.append("玩家昵称（identity.player）必须是字符串")
    if not (ident.get("profession") or "").strip():
        missing.append("职业（identity.profession）")
    if ident.get("age") is None:
        missing.append("年龄（identity.age）")
    elif not isinstance(ident.get("age"), int):
        invalid.append("年龄必须是整数")
    if not (ident.get("gender") or "").strip():
        missing.append("性别（identity.gender）")
    if not (ident.get("nationality") or "").strip():
        missing.append("国籍（identity.nationality）")
    if not (ident.get("race") or "").strip():
        missing.append("种族/族裔（identity.race），如白人、黄种人、东亚人、拉美裔等")
    if ident.get("avatar") is None and not (ident.get("appearance") or "").strip():
        missing.append("人物头像/外貌描述（identity.avatar 或 identity.appearance）—— 必须生成或上传头像")

    # ---------- 基础属性 ----------
    ATTRS = O["ATTRS"]
    ATTR_CN = O["ATTR_CN"]
    vals = {}
    method = (attr.get("method") or "").strip()
    if not method:
        missing.append("属性生成方式（attributes.method）未选择")
    elif method not in ("roll", "point_buy", "掷骰", "购点", "array", "标准数组"):
        invalid.append(f"属性生成方式「{method}」非法，应为 roll / point_buy / array 之一")
    for k in ATTRS:
        v = attr.get(k)
        if v is None or v == "":
            missing.append(f"属性 {ATTR_CN[k]}({k}) 未填写")
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            invalid.append(f"属性 {ATTR_CN[k]}({k}) 非整数")
            continue
        vals[k] = n
        if n < O["ATTR_MIN"] or n > O["ATTR_MAX"]:
            invalid.append(f"属性 {ATTR_CN[k]}({k})={n} 超出 {O['ATTR_MIN']}–{O['ATTR_MAX']}")
    if method in ("point_buy", "购点") and len(vals) == 6 and O["POINT_BUY_TOTAL"]:
        total = sum(vals.values())
        if total != O["POINT_BUY_TOTAL"]:
            invalid.append(f"购点六项总和须为 {O['POINT_BUY_TOTAL']}，当前 {total}")

    # ---------- 衍生属性 ----------
    if len(vals) == 6:
        expected = {
            "hp": ceil_div(vals["STR"] + vals["CON"], 2),
            "wp": vals["POW"],
            "san": vals["POW"] * 5,
            "bp": vals["POW"] * 4,
            "bond_value": vals["CHA"],
        }
        for key in ("hp", "wp", "san", "bp", "bond_value"):
            dv = der.get(key)
            if dv is not None and dv != "":
                try:
                    if int(dv) != expected[key]:
                        warn.append(f"衍生属性 {key} 与属性推导不符（应为 {expected[key]}）")
                except (TypeError, ValueError):
                    invalid.append(f"衍生属性 {key} 非整数")
        unn = skills.get("非自然知识")
        if unn is not None and unn != "":
            try:
                sm = 99 - int(unn)
                dv = der.get("san_max")
                if dv is not None and dv != "" and int(dv) != sm:
                    warn.append(f"理智上限应为 {sm}（99−非自然知识）")
            except (TypeError, ValueError):
                pass

    # ---------- 职业与本职技能判定 ----------
    pname = (ident.get("profession") or "").strip()
    prof = O["PROFESSIONS"].get(pname)
    if pname and prof is None:
        invalid.append(f"职业「{pname}」不在规定 {len(O['PROFESSIONS'])} 职业表，无法核对本职技能与重要关系")
    prof_names, prof_norms = _profession_skill_names(prof) if prof else (set(), set())
    # A choice is occupational only after it has actually been selected.
    if prof:
        fixed_names = {item.get("skill") for item in prof.get("occupational_fixed", []) if isinstance(item, dict)}
        selected_names = set()
        for field in ("default_choices", "optional_skills"):
            values = prof_block.get(field, [])
            if isinstance(values, list):
                selected_names.update(value for value in values if isinstance(value, str))
        allowed_names = fixed_names | selected_names
        prof_names = {name for name in prof_names if name in allowed_names}
        prof_norms = {norm_name(name) for name in prof_names}

    # ---------- 技能 ----------
    SKILL_LIMIT = O["LIMITS"].get("occupational_skill_max", 80)
    PERSONAL_LIMIT = O["LIMITS"].get("personal_interest_skill_max", 60)

    for sk in O["SKILLS"]:
        v = skills.get(sk)
        if v is None or v == "":
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            invalid.append(f"技能「{sk}」非整数")
            continue
        if n < 0 or n > 99:
            invalid.append(f"技能「{sk}」={n} 超出 0–99")
            continue
        is_occ = sk in prof_names or norm_name(sk) in prof_norms
        if is_occ and n > SKILL_LIMIT:
            invalid.append(f"本职技能「{sk}」={n} 超过创建上限 {SKILL_LIMIT}（不含掌局者放宽）")
        elif not is_occ and n > PERSONAL_LIMIT:
            invalid.append(f"非本职/兴趣技能「{sk}」={n} 超过创建上限 {PERSONAL_LIMIT}（不含掌局者放宽）")

    # 反向检查
    for sk in skills:
        if sk in ("specializations", "custom"):
            continue
        if sk not in O["SKILLS"]:
            invalid.append(f"技能「{sk}」不在本规则技能表内（共 {len(O['SKILLS'])} 项）；不得自创技能")
    if skills.get("custom"):
        invalid.append("skills.custom 不允许写入自创技能；专攻方向请填 skills.specializations")

    # 专攻技能
    specs = skills.get("specializations") or {}
    for s in O["SPECIALIZED"]:
        if skills.get(s) is not None and not specs.get(s):
            warn.append(f"专攻技能「{s}」已填值但未写明专攻方向（skills.specializations.{s}）")

    # ---------- 额外技能点 ----------
    extra = prof_block.get("extra_points", [])
    if not isinstance(extra, list):
        invalid.append("额外技能点分配必须是技能名列表")
        extra = []
    if len(extra) != O["EXTRA_COUNT"]:
        missing.append(f"额外技能点需分配 {O['EXTRA_COUNT']} 个（各 +{O['EXTRA_PER']}），当前 {len(extra)} 个")
    if any(not isinstance(item, str) or item not in O["SKILLS"] for item in extra):
        invalid.append("额外技能点必须分配给规则表中存在的技能")
    if prof:
        default_choices = prof_block.get("default_choices", [])
        if not isinstance(default_choices, list):
            invalid.append("职业本职技能选择必须是技能名列表")
            default_choices = []
        choice_groups = prof.get("occupational_choices", [])
        valid_defaults = {item.get("skill") for group in choice_groups for item in group.get("options", [])}
        selected_defaults = [item for item in default_choices if isinstance(item, str)]
        if len(selected_defaults) != len(default_choices) or len(selected_defaults) != len(set(selected_defaults)) or any(name not in valid_defaults for name in selected_defaults):
            invalid.append("职业本职技能选择包含重复或不属于该职业的选项")
        selected_fixed_choices = []
        for group in choice_groups:
            chosen_options = [item for item in group.get("options", []) if item.get("skill") in selected_defaults]
            if len(chosen_options) != group.get("pick", 1):
                invalid.append("职业本职技能选择数量不符合职业规则")
            selected_fixed_choices.extend(chosen_options)
        options_by_name = {item.get("skill"): item for item in prof.get("optional_skills", []) if isinstance(item, dict)}
        selected = prof_block.get("optional_skills", [])
        if not isinstance(selected, list):
            invalid.append("职业可选技能必须是技能名列表")
            selected = []
        required_count = prof.get("optional_pick", 0) or 0
        if len(selected) != required_count or not all(isinstance(item, str) for item in selected) or len(set(item for item in selected if isinstance(item, str))) != len(selected):
            invalid.append(f"职业可选技能须选择 {required_count} 个不同选项")
        if any(not isinstance(item, str) or item not in options_by_name for item in selected):
            invalid.append("职业可选技能包含不属于该职业的选项")
        fixed = [item for item in prof.get("occupational_fixed", []) if isinstance(item, dict)]
        chosen = fixed + selected_fixed_choices + [options_by_name[name] for name in selected if isinstance(name, str) and name in options_by_name]
        for item in chosen:
            name, minimum = item.get("skill"), item.get("value")
            value = skills.get(name)
            if isinstance(minimum, int) and (not isinstance(value, int) or isinstance(value, bool) or value < minimum):
                invalid.append(f"职业技能「{name}」至少应为 {minimum}")
        # An extra choice contributes +20 to its base or selected profession value.
        if all(isinstance(item, str) and item in O["SKILLS"] for item in extra):
            profession_values = {item.get("skill"): item.get("value") for item in chosen}
            for name in set(extra):
                initial = profession_values.get(name, O["SKILLS"][name].get("base"))
                value = skills.get(name)
                if isinstance(initial, int) and (not isinstance(value, int) or isinstance(value, bool) or value != initial + extra.count(name) * O["EXTRA_PER"]):
                    invalid.append(f"技能「{name}」与额外技能点分配不一致")

    # ---------- 重要关系 ----------
    bonds = d.get("bonds", [])
    if prof:
        need = prof.get("bonds")
        if need is not None and len(bonds) != need:
            invalid.append(f"重要关系数量应为 {need}，当前 {len(bonds)}")
    cha = vals.get("CHA")
    for i, b in enumerate(bonds):
        if not (b.get("desc") or "").strip():
            invalid.append(f"第 {i + 1} 个重要关系缺少描述")
        bv = b.get("value")
        if bv is None or bv == "":
            missing.append(f"第 {i + 1} 个重要关系缺少数值")
        else:
            try:
                bv = int(bv)
                if cha is not None and bv > cha:
                    invalid.append(f"第 {i + 1} 个重要关系数值 {bv} 超过魅力 {cha}")
            except (TypeError, ValueError):
                invalid.append(f"第 {i + 1} 个重要关系数值非整数")

    # ---------- 装备与武器 ----------
    armor = (equip.get("armor") or "").strip()
    if armor and armor not in O["ARMORS"]:
        invalid.append(f"护甲「{armor}」不在规定 {len(O['ARMORS'])} 种")
    for w in equip.get("weapons", []):
        name = w.get("name", "") if isinstance(w, dict) else w
        if not isinstance(name, str):
            invalid.append("武器必须是名称字符串或包含名称的对象")
            continue
        if not name.strip():
            continue
        if norm_name(name) not in O["WEAPONS"]:
            invalid.append(f"武器「{name}」不在规定武器表")

    # ---------- 人生动力与创伤 ----------
    mt = d.get("motivation_trauma") or {}
    if len(mt.get("motivations", [])) > 5:
        warn.append("人生动力超过 5 条")
    trauma = (mt.get("trauma") or "").strip()
    if trauma and trauma not in O["TRAUMAS"]:
        invalid.append(f"创伤经历「{trauma}」需 {len(O['TRAUMAS'])} 选一")

    # ---------- 物品/武器/护甲询问 ----------
    if not flags.get("equipment_asked") and not equip.get("asked"):
        warn.append("尚未询问用户希望携带什么武器/护甲/装备（flags.equipment_asked / equipment.asked=false）")
    if not flags.get("items_asked"):
        warn.append("尚未询问用户希望携带什么个人物品（flags.items_asked=false）")

    # ---------- 冲突检测 ----------
    conflicts = detect_conflicts(d)
    for c in conflicts:
        invalid.append(f"背景冲突：{c}")

    # ---------- 最终汇总 ----------
    if not flags.get("final_summary_shown"):
        warn.append("尚未进行最终汇总校验（flags.final_summary_shown=false）；完成前请再次逐项确认")

    can_export = (len(missing) == 0 and len(invalid) == 0)
    return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid,
            "warnings": warn, "can_export": can_export,
            "conflicts": conflicts, "recommended_skills": O["RECOMMENDED"]}


def main():
    if len(sys.argv) < 2:
        print("用法: python3 validate_sheet.py <草稿.json>", file=sys.stderr)
        sys.exit(2)
    draft = load(sys.argv[1])
    print(json.dumps(validate(draft), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
