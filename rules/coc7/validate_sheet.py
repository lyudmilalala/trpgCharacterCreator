#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""克苏鲁的呼唤 第七版 · 角色卡草稿校验器

用法:
    python3 rules/coc7/validate_sheet.py <草稿.json>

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
import itertools

_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_DIR))
_OPTIONS_PATH = os.path.join(_DIR, "options.json")
_RULES_PATH = os.path.join(_DIR, "character-rules.json")

CN2KEY = {
    "力量": "STR", "体质": "CON", "体型": "SIZ", "敏捷": "DEX",
    "外貌": "APP", "智力": "INT", "意志": "POW", "教育": "EDU", "幸运": "LUCK",
}
DICE_RANGE = {"3D6×5": (15, 90), "(2D6+6)×5": (40, 90)}


def norm_name(s):
    s = re.sub(r"[（(].*?[）)]", "", s or "")
    return re.sub(r"[\s　]+", "", s)


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_options():
    """Load option and rule assets. Updated 2026-12-09.

    Input: none; output: tuple of merged dict or None and error string or None.
    """
    try:
        return merge_options(load(_OPTIONS_PATH), load(_RULES_PATH)), None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"本规则配置无法加载：{exc}"


def merge_options(options, rules):
    """Join CoC profession options and restrictions. Updated 2026-12-09.

    Inputs: option and rule dicts; output: merged runtime dict.
    """
    professions = rules["professions"]
    names = [p["name"] for p in options["professions"]]
    if len(names) != len(set(names)) or set(names) != set(professions):
        raise ValueError("职业列表与职业规则不一致")
    result = dict(options)
    result["professions"] = [{**p, **professions[p["name"]]} for p in options["professions"]]
    for category in ("weapons", "armors"):
        result[category] = [_display_item(item, category == "weapons") for item in options[category]]
    for key in ("skill_points", "limits", "era"):
        result[key] = rules[key]
    return result


def _display_item(item, weapon):
    """Expose legacy display text from normalized data. Updated 2026-12-09.

    Inputs: item dict and weapon bool; output: copy with display price and range.
    """
    result = dict(item)
    if "price_1920s" in item:
        prices = []
        for era in ("1920s", "modern"):
            value = item["price_" + era]
            if value is None:
                prices.append(item.get("price_" + era + "_description", "——"))
            else:
                prices.append(f"{value:g}" + ("+" if item.get("price_" + era + "_minimum") else ""))
        result["price"] = "/".join(prices)
    elif "price_unspecified_era" in item:
        result["price"] = f"{item['price_unspecified_era']:g}"
    else:
        result["price"] = item.get("price_description", "")
    if weapon:
        unit = {"yard": "码", "foot": "英尺"}.get(item.get("range_unit"), "")
        if "range_values" in item:
            result["range"] = "/".join(str(value) for value in item["range_values"]) + unit
        elif "range_formula" in item:
            result["range"] = item["range_formula"] + unit
        else:
            result["range"] = item.get("range_description", "")
    return result


def derive(options):
    d = {
        "ATTRS": [a["key"] for a in options["attributes"]["list"]],
        "ATTR_ROLL": {a["key"]: a["roll"] for a in options["attributes"]["list"]},
        "LUCK_ROLL": options["attributes"]["luck"]["roll"],
        "AGE_TABLE": options["attributes"]["age_adjustments"],
        "SKILLS": {s["name"]: s for s in options["skills"]},
        "SPECIALIZED": [s["name"] for s in options["skills"] if s.get("specialized")],
        "PROFESSIONS": {p["name"]: p for p in options["professions"]},
        "WEAPONS": {norm_name(w["name"]) for w in options["weapons"]},
        "ARMORS": {norm_name(a["name"]) for a in options["armors"]},
        "VEHICLES": {norm_name(v["name"]) for v in options["vehicles"]},
        "DB_TABLE": options["derived"]["DB_build"]["table"],
        "LIMITS": options.get("limits", {}),
        "ERA": options.get("era", {}),
        "RECOMMENDED": options.get("skill_points", {}).get("recommended", []),
    }
    return d


def parse_skill_formula(formula, attrs):
    """Calculate a fully specified formula. Updated 2026-12-09.

    Inputs: formula string and attribute dict; output: integer or None.
    """
    if not formula:
        return None
    total = 0
    for term in re.split(r"[+＋]", formula):
        match = re.fullmatch(r"\s*([\u4e00-\u9fa5]+)\s*[×xX*]\s*(\d+)\s*", term)
        if not match or match.group(1) not in CN2KEY or not isinstance(attrs.get(CN2KEY[match.group(1)]), int):
            return None
        total += attrs[CN2KEY[match.group(1)]] * int(match.group(2))
    return total


def _formula_totals(terms, attrs):
    """Calculate each legal formula total. Updated 2026-12-09.

    Inputs: structured term list and attribute dict; output: set[int].
    """
    values = []
    for term in terms:
        candidates = [attrs.get(key) for key in term["attributes"]]
        if not candidates or any(not isinstance(value, int) for value in candidates):
            return set()
        values.append([value * term["multiplier"] for value in candidates])
    return {sum(choice) for choice in itertools.product(*values)} if values else set()


def _formula_is_allowed(formula, terms):
    """Check selected formula terms against the profession. Updated 2026-12-09.

    Inputs: formula string and term list; output: bool.
    """
    selected = []
    for raw in re.split(r"[+＋]", formula):
        match = re.fullmatch(r"\s*([\u4e00-\u9fa5]+)\s*[×xX*]\s*(\d+)\s*", raw)
        if not match or match.group(1) not in CN2KEY:
            return False
        selected.append((CN2KEY[match.group(1)], int(match.group(2))))
    return len(selected) == len(terms) and all(key in term["attributes"] and multiplier == term["multiplier"] for (key, multiplier), term in zip(selected, terms))


def db_lookup(str_siz, table):
    for row in table:
        m = re.match(r"(\d+)\s*-\s*(\d+)", row["str_siz"])
        if m and int(m.group(1)) <= str_siz <= int(m.group(2)):
            return row["db"], row["build"]
    if str_siz > 444:
        extra = (str_siz - 365) // 80
        return f"+{4 + extra}D6", 5 + extra
    return None, None


def age_row(age, table):
    for row in table:
        m = re.match(r"(\d+)\s*-\s*(\d+)", row["range"])
        if m and int(m.group(1)) <= age <= int(m.group(2)):
            return row
    return None


def _is_skill_occupational(name, specs, prof_skills_text):
    """Check a skill against profession options. Updated 2026-12-02.

    Inputs: name (str), specializations (dict), profession text (str); output: bool.
    """
    if name == "信用评级":
        return True
    if not prof_skills_text:
        return False
    text = prof_skills_text
    norm = norm_name(name)
    if name == "图书馆使用" and "图书馆" in text:
        return True
    # Explicitly enumerated specializations constrain occupational points.
    specialty = (specs or {}).get(name) if isinstance(specs, dict) else None
    match = re.search(re.escape(name) + r"[（(]([^）)]+)[）)]", text)
    if isinstance(specialty, str) and specialty and match:
        choices = re.split(r"[，、,/或]", match.group(1))
        if choices and not any(token in match.group(1) for token in ("任意", "任选", "自选")):
            return specialty in [choice.strip() for choice in choices]
    # 专攻技能匹配父技能
    for parent in ["技艺", "格斗", "射击", "外语", "驾驶", "科学", "生存", "学识"]:
        if norm.startswith(parent):
            if parent in text:
                return True
    return name in text or norm in text


def detect_conflicts(d):
    """检测背景信息中的逻辑冲突。返回冲突说明列表。"""
    conflicts = []
    bg = d.get("background") or {}
    ident = d.get("identity") or {}
    text = " ".join([
        str(bg.get("personal_description") or ""),
        str(bg.get("significant_people") or ""),
        str(bg.get("meaningful_locations") or ""),
        str(bg.get("treasured_possessions") or ""),
        str(bg.get("traits") or ""),
        str(bg.get("ideology_beliefs") or ""),
    ])
    low = text.lower()
    if "孤儿" in text and ("父亲" in text or "母亲" in text or "兄弟姐妹" in text):
        conflicts.append("背景描述为孤儿，但又出现父母/兄弟姐妹信息，存在冲突")
    if ident.get("era") in ["1920s", "1890s", "1990s"]:
        if "电脑" in text or "手机" in text or "互联网" in text or "笔记本电脑" in text:
            conflicts.append(f"年代设定为 {ident['era']}，但背景中出现现代电子产品，存在冲突")
        if ident.get("nationality") in ["中国", "亚洲"] and ("汽车" in text or "轿车" in text):
            conflicts.append(f"1920s 亚洲地区汽车普及率极低，背景中提及汽车需谨慎")
    return conflicts


def validate(d):
    """Validate a CoC draft. Updated 2026-12-03. Input: draft dict; output: validation result dict."""
    missing, invalid, warn = [], [], []

    # ---------- 第 0 关：规则系统 ----------
    ruleset_id = ((d.get("meta") or {}).get("ruleset") or "").strip()
    if not ruleset_id:
        missing.append("规则系统未指定（meta.ruleset）；生成前必须先确认要用的规则与版本")
        return {"ruleset": None, "missing": missing, "invalid": invalid,
                "warnings": warn, "can_export": False}
    if ruleset_id != "coc7":
        invalid.append(f"本校验器只处理 coc7，收到「{ruleset_id}」；请改用对应规则的校验器")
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
    adj = d.get("age_adjustment") or {}
    der = d.get("derived") or {}
    # profession 归一化：兼容字符串与对象两种草稿形态（str → {"name": str}）
    prof_raw = d.get("profession") or {}
    prof = {"name": prof_raw} if isinstance(prof_raw, str) else prof_raw
    sp = d.get("skill_points") or {}
    skills = d.get("skills") or {}
    equip = d.get("equipment") or {}
    flags = d.get("flags") or {}

    # ---------- 身份 ----------
    if not (ident.get("name") or "").strip():
        missing.append("姓名（identity.name）")
    player = ident.get("player")
    if player is None or (isinstance(player, str) and not player.strip()):
        missing.append("玩家昵称（identity.player）")
    elif not isinstance(player, str):
        invalid.append("玩家昵称（identity.player）必须是字符串")
    if ident.get("age") is None:
        missing.append("年龄（identity.age）—— 年龄决定属性减值与 EDU 增强检定次数")
    if not (ident.get("gender") or "").strip():
        missing.append("性别（identity.gender）")
    if not (ident.get("nationality") or "").strip():
        missing.append("国籍（identity.nationality）")
    if not (ident.get("race") or "").strip():
        missing.append("种族/族裔（identity.race），如白人、黄种人、东亚人、拉美裔等")
    if not (ident.get("occupation") or prof.get("name") or "").strip():
        missing.append("职业（identity.occupation / profession.name）")
    if ident.get("avatar") is None and not (ident.get("appearance") or "").strip():
        missing.append("人物头像/外貌描述（identity.avatar 或 identity.appearance）—— 必须生成或上传头像")

    # ---------- 年代确认 ----------
    era = ident.get("era")
    era_real = ident.get("era_real_world", True)
    if not era:
        missing.append("年代（identity.era），如 1920s / 现代 / 自定义世界")
    elif era_real and not ident.get("era_confirmed"):
        warn.append(f"已设定年代为「{era}」，但尚未向用户确认该年代；若非现实/自定义世界请设 era_real_world=false")

    # ---------- 属性 ----------
    method = (attr.get("method") or "").strip()
    if not method:
        missing.append("属性生成方式（attributes.method），可选 roll / point_buy")
    elif method not in {"roll", "point_buy"}:
        invalid.append("属性生成方式只能是 roll 或 point_buy")

    for key in O["ATTRS"]:
        v = attr.get(key)
        if v is None:
            missing.append(f"属性 {key}")
            continue
        if not isinstance(v, int):
            invalid.append(f"属性 {key} 必须是整数，当前为 {v!r}")
            continue
        if method == "roll":
            roll = O["ATTR_ROLL"][key]
            lo, hi = DICE_RANGE[roll]
            if not (lo <= v <= hi):
                invalid.append(f"属性 {key}={v} 超出 {roll} 的可能范围 {lo}-{hi}")
            if v % 5 != 0:
                warn.append(f"属性 {key}={v} 不是 5 的倍数，{roll} 的结果应为 5 的倍数")
        else:
            if not (5 <= v <= 90):
                warn.append(f"属性 {key}={v} 超出常规 5-90 范围，请确认")

    luck = attr.get("LUCK")
    if luck is None:
        missing.append("幸运 LUCK")
    elif isinstance(luck, int):
        lo, hi = DICE_RANGE[O["LUCK_ROLL"]]
        if not (lo <= luck <= hi):
            invalid.append(f"幸运={luck} 超出 3D6×5 的可能范围 {lo}-{hi}")
    else:
        invalid.append("幸运 LUCK 必须是整数")

    # ---------- 年龄调整 ----------
    age = ident.get("age")
    if isinstance(age, int):
        row = age_row(age, O["AGE_TABLE"])
        if row is None:
            invalid.append(f"年龄 {age} 不在 15-89 的建卡区间内")
        else:
            if not adj.get("applied"):
                warn.append(f"年龄 {age} 属于「{row['range']}」档，尚未应用年龄调整（age_adjustment.applied=false）")
            else:
                if adj.get("str_con_dex_total", 0) != row["str_con_dex_total"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 STR+CON+DEX 合计减值应为 {row['str_con_dex_total']}，"
                        f"当前 {adj.get('str_con_dex_total')}（请在 age_adjustment.str_con_dex_total 填写该合计）")
                if adj.get("app_penalty", 0) != row["app"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 APP 减值应为 {row['app']}，当前 {adj.get('app_penalty')}"
                        f"（请在 age_adjustment.app_penalty 填写）")
                if adj.get("mov_penalty", 0) != row["mov"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 MOV 减值应为 {row['mov']}，当前 {adj.get('mov_penalty')}"
                        f"（请在 age_adjustment.mov_penalty 填写）")
                split = adj.get("str_con_dex_split") or {}
                s = sum(split.get(k, 0) for k in ("STR", "CON", "DEX"))
                if row["str_con_dex_total"] != 0 and s != row["str_con_dex_total"]:
                    invalid.append(
                        f"STR/CON/DEX 减值分配合计应为 {row['str_con_dex_total']}，当前为 {s}"
                        f"（请在 age_adjustment.str_con_dex_split={{STR,CON,DEX}} 填写各项分配）")
                if row["str_siz_total"] != 0 and adj.get("str_siz_total", 0) != row["str_siz_total"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 STR+SIZ 合计减值应为 {row['str_siz_total']}，"
                        f"当前 {adj.get('str_siz_total')}")
                checks = adj.get("edu_checks") or []
                if isinstance(checks, int):  # 兼容直接把次数写成整数的草稿形态
                    checks = [None] * checks
                if len(checks) < row["edu_checks"]:
                    warn.append(
                        f"年龄档「{row['range']}」需进行 {row['edu_checks']} 次 EDU 增强检定，"
                        f"当前记录 {len(checks)} 次")
                # 20-39 岁强制最多 1 次 EDU 增强（规则原文）
                if row["range"] == "20-39" and len(checks) > 1:
                    invalid.append("20-39 岁只能进行 1 次 EDU 增强检定")

    # ---------- 衍生属性 ----------
    CON, SIZ, POW, DEX, STR = (attr.get(k) for k in ("CON", "SIZ", "POW", "DEX", "STR"))
    if all(isinstance(x, int) for x in (CON, SIZ)):
        hp = (CON + SIZ) // 10
        if der.get("hp") is None:
            missing.append("生命值 HP（derived.hp）")
        elif der["hp"] != hp:
            invalid.append(f"HP 应为 (CON+SIZ)/10 = ({CON}+{SIZ})/10 = {hp}，当前 {der['hp']}")
        if der.get("hp_max") is not None and der["hp_max"] != hp:
            invalid.append(f"HP 上限应为 {hp}，当前 {der['hp_max']}")

    mythos = skills.get("克苏鲁神话") or 0
    if isinstance(POW, int):
        if der.get("san") is None:
            missing.append("理智 SAN 初始值（derived.san）")
        else:
            san_max = 99 - mythos
            if der["san"] > san_max:
                invalid.append(f"SAN 初始值 {der['san']} 超过理智上限 {san_max}（99 − 克苏鲁神话 {mythos}）")
            if der.get("san_max") is not None and der["san_max"] != san_max:
                invalid.append(f"理智上限应为 99 − 克苏鲁神话 = {san_max}，当前 {der['san_max']}")
        mp = POW // 5
        if der.get("mp") is None:
            missing.append("魔法值 MP（derived.mp）")
        elif der["mp"] != mp:
            invalid.append(f"MP 应为 POW/5 = {POW}/5 = {mp}，当前 {der['mp']}")

    if isinstance(DEX, int):
        dodge = DEX // 2
        if der.get("dodge") is not None and der["dodge"] != dodge:
            invalid.append(f"闪避应为 DEX/2 向下取整 = {dodge}，当前 {der['dodge']}")
        dodge_skill = skills.get("闪避")
        if isinstance(dodge_skill, dict):
            dodge_skill = dodge_skill.get("total", dodge + (dodge_skill.get("occupational") or 0) + (dodge_skill.get("interest") or 0))
        if isinstance(dodge_skill, int) and dodge_skill < dodge:
            invalid.append(f"技能「闪避」不应低于 DEX/2 = {dodge}，当前 {dodge_skill}")

    if isinstance(STR, int) and isinstance(SIZ, int):
        db, build = db_lookup(STR + SIZ, O["DB_TABLE"])
        if der.get("db") is None:
            missing.append("伤害加值 DB（derived.db）")
        elif db is not None and norm_name(str(der["db"])) != norm_name(db):
            invalid.append(f"伤害加值应为 {db}（STR+SIZ={STR + SIZ} 查表），当前 {der['db']}")
        if der.get("build") is None:
            missing.append("体格 Build（derived.build）")
        elif build is not None and der["build"] != build:
            invalid.append(f"体格应为 {build}（STR+SIZ={STR + SIZ} 查表），当前 {der['build']}")

    # MOV
    if all(isinstance(x, int) for x in (STR, DEX, SIZ)):
        mov = 8
        if STR > SIZ and DEX > SIZ:
            mov += 1
        elif STR <= SIZ and DEX <= SIZ:
            mov -= 1
        mov += adj.get("mov_penalty", 0) or 0
        if der.get("mov") is None:
            missing.append("移动力 MOV（derived.mov）")
        elif der["mov"] != mov:
            invalid.append(f"MOV 应为 {mov}，当前 {der['mov']}")

    # ---------- 职业 ----------
    pname = (prof.get("name") or ident.get("occupation") or "").strip()
    p = O["PROFESSIONS"].get(pname)
    if pname and p is None:
        invalid.append(f"职业「{pname}」不在本规则职业表内（共 {len(O['PROFESSIONS'])} 项）；不得自创职业")
    if p:
        rng = (p.get("credit_range") or "").strip()
        cr = prof.get("credit_rating")
        if cr is None:
            cr = d.get("credit_rating")  # 兼容顶层 credit_rating 写法
        if cr is None:
            missing.append("信用评级（profession.credit_rating）")
        elif rng:
            lo, hi = p.get("credit_min"), p.get("credit_max")
            if lo is not None and hi is not None:
                if not (lo <= cr <= hi):
                    invalid.append(f"信用评级 {cr} 不在职业「{pname}」的范围 {rng} 内")
            elif rng.strip().isdigit() and cr != int(rng):
                invalid.append(f"信用评级应为 {rng}，当前 {cr}")
        if not prof.get("skill_points_formula") and p.get("skill_points"):
            warn.append(f"职业「{pname}」的技能点公式未记录（应为 {p['skill_points']}）")

    # ---------- 技能点 ----------
    if isinstance(attr.get("INT"), int):
        interest_total = attr["INT"] * 2
        if sp.get("interest_total") is None:
            missing.append("兴趣技能点总额（skill_points.interest_total = INT×2）")
        elif sp["interest_total"] != interest_total:
            invalid.append(f"兴趣技能点应为 INT×2 = {interest_total}，当前 {sp['interest_total']}")

    formula = (p or {}).get("skill_points") or prof.get("skill_points_formula")
    allowed_totals = _formula_totals((p or {}).get("skill_points_terms", []), attr)
    occ_total = parse_skill_formula(formula, attr)
    declared_formula = prof.get("skill_points_formula")
    declared_total = parse_skill_formula(declared_formula, attr)
    if p and declared_formula and declared_total is not None and allowed_totals and not _formula_is_allowed(declared_formula, p["skill_points_terms"]):
        invalid.append(f"草稿职业技能点公式「{declared_formula}」与职业规则「{formula}」不一致")
    if allowed_totals:
        if sp.get("occupational_total") is None:
            missing.append(f"本职技能点总额（可选值：{sorted(allowed_totals)}）")
        elif sp["occupational_total"] not in allowed_totals:
            invalid.append(f"本职技能点须符合职业公式，可选值：{sorted(allowed_totals)}；当前 {sp['occupational_total']}")
        elif declared_total is not None and declared_total != sp["occupational_total"]:
            invalid.append("本职技能点与玩家所选公式不一致")
    elif formula and occ_total is None:
        warn.append(f"无法解析技能点公式「{formula}」，请人工核对本职技能点总额")
    elif occ_total is not None:
        if sp.get("occupational_total") is None:
            missing.append(f"本职技能点总额（skill_points.occupational_total，应为 {formula} = {occ_total}）")
        elif sp["occupational_total"] != occ_total:
            invalid.append(f"本职技能点应为「{formula}」= {occ_total}，当前 {sp['occupational_total']}")

    o_spent, i_spent = sp.get("occupational_spent"), sp.get("interest_spent")
    if o_spent is not None and sp.get("occupational_total") is not None:
        if o_spent > sp["occupational_total"]:
            invalid.append(f"本职技能点超支：已用 {o_spent}，总额 {sp['occupational_total']}")
        elif o_spent < sp["occupational_total"]:
            warn.append(f"本职技能点未用完：已用 {o_spent}，总额 {sp['occupational_total']}")
    if i_spent is not None and sp.get("interest_total") is not None:
        if i_spent > sp["interest_total"]:
            invalid.append(f"兴趣技能点超支：已用 {i_spent}，总额 {sp['interest_total']}")
        elif i_spent < sp["interest_total"]:
            warn.append(f"兴趣技能点未用完：已用 {i_spent}，总额 {sp['interest_total']}")

    # ---------- 技能 ----------
    filled = 0
    occ_max = O["LIMITS"].get("occupation_skill_max", 80)
    int_max = O["LIMITS"].get("interest_skill_max", 60)
    prof_skills_text = (p.get("occupational_skills") or "") if p else ""
    allocations = sp.get("allocations") or {}

    # A recorded budget cannot be verified without its individual allocations.
    if not allocations and (sp.get("occupational_total") or sp.get("interest_total")):
        missing.append("技能点分配明细（skill_points.allocations）")
    # Validate the detailed budget against the authoritative profession and scores.
    if allocations:
        if not isinstance(allocations, dict):
            invalid.append("skill_points.allocations 必须是对象")
            allocations = {}
        spent = {"occupational": 0, "interest": 0}
        for name, detail in allocations.items():
            if name not in O["SKILLS"] or not isinstance(detail, dict):
                invalid.append(f"技能分配「{name}」不是有效技能或分配对象")
                continue
            for kind in spent:
                points = detail.get(kind, 0)
                if isinstance(points, bool) or not isinstance(points, int) or points < 0:
                    invalid.append(f"技能「{name}」的 {kind} 必须是非负整数")
                    continue
                spent[kind] += points
                if kind == "occupational" and points and p and not _is_skill_occupational(name, skills.get("specializations") or {}, prof_skills_text):
                    invalid.append(f"技能「{name}」不是职业「{pname}」的本职技能，不能分配职业技能点")
            value = skills.get(name)
            base = O["SKILLS"][name].get("base")
            if name == "闪避" and isinstance(DEX, int):
                base = DEX // 2
            elif name == "母语" and isinstance(attr.get("EDU"), int):
                base = attr["EDU"]
            if isinstance(value, int) and isinstance(base, int) and all(isinstance(detail.get(k, 0), int) and not isinstance(detail.get(k, 0), bool) for k in spent):
                expected = base + detail.get("occupational", 0) + detail.get("interest", 0)
                if value != expected:
                    invalid.append(f"技能「{name}」终值应为 {expected}，当前 {value}")
        for kind in spent:
            budget = sp.get(f"{kind}_total")
            if isinstance(budget, int) and spent[kind] != budget:
                invalid.append(f"{kind} 技能点分配合计为 {spent[kind]}，应为 {budget}")
            claimed = sp.get(f"{kind}_spent")
            if claimed is not None and claimed != spent[kind]:
                invalid.append(f"{kind} 已用点数记录为 {claimed}，实际分配为 {spent[kind]}")

    for name, meta in O["SKILLS"].items():
        v = skills.get(name)
        if v is None:
            continue
        filled += 1
        base = meta.get("base")
        if name == "闪避" and isinstance(DEX, int):
            base = DEX // 2
        elif name == "母语" and isinstance(attr.get("EDU"), int):
            base = attr["EDU"]

        # 技能值支持两种形态：
        #   整数 total（老形态）；对象 {base?, occupational?, interest?, total?}（分解形态，便于验证相加）
        if isinstance(v, dict):
            occ_added = v.get("occupational") or 0
            int_added = v.get("interest") or 0
            if not isinstance(occ_added, int) or not isinstance(int_added, int):
                invalid.append(f"技能「{name}」的 occupational/interest 必须是整数，当前 {v!r}")
                continue
            comp_occ = bool(v.get("occupational"))
            comp_int = bool(v.get("interest"))
            total = v.get("total")
            if total is not None:
                if not isinstance(total, int):
                    invalid.append(f"技能「{name}」的 total 必须是整数，当前 {total!r}")
                    continue
                # 若同时给了 base 与分解项，允许 total = base+occ+int 或显式 total
                if base is not None and comp_occ and comp_int and total < (base + occ_added + int_added):
                    invalid.append(
                        f"技能「{name}」total={total} 低于 base+职业+兴趣 = "
                        f"{base}+{occ_added}+{int_added}={base + occ_added + int_added}"
                    )
            else:
                total = (base or 0) + occ_added + int_added
            v = total
        else:
            comp_occ = False
            comp_int = False
            occ_added = allocations.get(name, {}).get("occupational", 0)
            int_added = allocations.get(name, {}).get("interest", 0)
        if not isinstance(v, int):
            invalid.append(f"技能「{name}」的值必须是整数，当前 {v!r}")
            continue
        if v > 99:
            invalid.append(f"技能「{name}」={v} 超过上限 99")
        if base is not None and v < base:
            invalid.append(f"技能「{name}」={v} 低于基础成功率 {base}")

        # 本职/兴趣上限校验
        is_occ = _is_skill_occupational(name, skills.get("specializations") or {}, prof_skills_text)
        if is_occ and base is not None and comp_occ and v > occ_max:
            invalid.append(f"本职技能「{name}」={v} 超过创建上限 {occ_max}（不含掌局者放宽）")
        if not is_occ and base is not None and comp_int and v > int_max:
            invalid.append(f"兴趣技能「{name}」={v} 超过创建上限 {int_max}（不含掌局者放宽）")

    # 反向检查
    for name in skills:
        if name in ("specializations", "custom"):
            continue
        if name not in O["SKILLS"]:
            invalid.append(
                f"技能「{name}」不在本规则技能表内（共 {len(O['SKILLS'])} 项）；不得自创技能"
            )
    if skills.get("custom"):
        invalid.append(
            "skills.custom 不允许写入自创技能（本规则技能全部来自规则数据）；"
            "专攻方向请填 skills.specializations"
        )
    if filled < 8:
        warn.append(f"已填技能仅 {filled} 项，通常建卡后会有较多技能有值")

    specs = skills.get("specializations") or {}
    for s in O["SPECIALIZED"]:
        if skills.get(s) is not None and not specs.get(s):
            warn.append(f"专攻技能「{s}」已填值但未写明专攻方向（skills.specializations.{s}）")
    for s in O["SPECIALIZED"]:
        if specs.get(s) and not skills.get(s):
            warn.append(f"专攻技能「{s}」写了专攻方向但未填技能值")

    # ---------- 装备 ----------
    for w in equip.get("weapons") or []:
        nm = w.get("name") if isinstance(w, dict) else str(w)
        if nm and norm_name(nm) not in O["WEAPONS"]:
            invalid.append(f"武器「{nm}」不在本规则武器表内；不得自创或改写武器数据")
    for a in equip.get("armors") or []:
        nm = a.get("name") if isinstance(a, dict) else str(a)
        if nm and norm_name(nm) not in O["ARMORS"]:
            invalid.append(f"防护物「{nm}」不在规则书内防护物表内；非规则书装备须先与掌局者商议")
    for v in equip.get("vehicles") or []:
        nm = v.get("name") if isinstance(v, dict) else str(v)
        if nm and norm_name(nm) not in O["VEHICLES"]:
            invalid.append(f"载具「{nm}」不在规则书内载具表内；非规则书装备须先与掌局者商议")

    # ---------- 背景（软门禁） ----------
    bg = d.get("background") or {}
    for key, label in (("personal_description", "个人描述"), ("ideology_beliefs", "思想与信念"),
                       ("significant_people", "重要之人"), ("meaningful_locations", "意义非凡之地"),
                       ("treasured_possessions", "宝贵之物"), ("traits", "特质")):
        if not (bg.get(key) or "").strip():
            warn.append(f"背景「{label}」尚未填写（background.{key}）")

    # ---------- 物品/武器/护甲询问 ----------
    if not flags.get("asked_equipment"):
        warn.append("尚未询问用户希望携带什么武器/护甲/装备（flags.asked_equipment=false）")
    if not flags.get("asked_items"):
        warn.append("尚未询问用户希望携带什么个人物品（flags.asked_items=false）")

    # ---------- 冲突检测 ----------
    conflicts = detect_conflicts(d)
    for c in conflicts:
        invalid.append(f"背景冲突：{c}")

    # ---------- 最终汇总 ----------
    if not flags.get("confirmed_final_review"):
        warn.append("尚未进行最终汇总校验（flags.confirmed_final_review=false）；完成前请再次逐项确认")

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
