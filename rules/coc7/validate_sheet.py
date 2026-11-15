#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""克苏鲁的呼唤 第七版 · 角色卡草稿校验器

用法:
    python3 rules/coc7/validate_sheet.py <草稿.json>

只服务 coc7 一套规则，不与其他规则共享校验逻辑。规则数据（职业/技能/武器/防护物/
衍生公式）全部来自本规则目录下的 options.json，本文件不硬编码任何枚举值。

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
_ROOT = os.path.dirname(os.path.dirname(_DIR))          # .../multi-ruleset
_REGISTRY_PATH = os.path.join(_ROOT, "shared", "rules-registry.json")
_OPTIONS_PATH = os.path.join(_DIR, "options.json")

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
    if not os.path.exists(_OPTIONS_PATH):
        return None, f"本规则数据文件缺失：{_OPTIONS_PATH}"
    return load(_OPTIONS_PATH), None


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
    }
    return d


def parse_skill_formula(formula, attrs):
    """解析「教育×4」「教育×2＋敏捷×2」→ 数值；多方案取第一个"""
    if not formula:
        return None
    f = re.split(r"[或/]", formula)[0]
    total = 0
    found = False
    for cn, n in re.findall(r"([\u4e00-\u9fa5]+)\s*[×xX*]\s*(\d+)", f):
        key = CN2KEY.get(cn)
        if key and isinstance(attrs.get(key), int):
            total += attrs[key] * int(n)
            found = True
    return total if found else None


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


def validate(d):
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
    prof = d.get("profession") or {}
    sp = d.get("skill_points") or {}
    skills = d.get("skills") or {}
    equip = d.get("equipment") or {}

    # ---------- 身份 ----------
    if not (ident.get("name") or "").strip():
        missing.append("姓名（identity.name）")
    if ident.get("age") is None:
        missing.append("年龄（identity.age）—— 年龄决定属性减值与 EDU 增强检定次数")
    if not (ident.get("occupation") or prof.get("name") or "").strip():
        missing.append("职业（identity.occupation / profession.name）")

    # ---------- 属性 ----------
    if not (attr.get("method") or "").strip():
        missing.append("属性生成方式（attributes.method），本规则只有 roll")
    elif attr["method"] != "roll":
        invalid.append("属性生成方式只能是 roll（本规则包无购点法）")

    for key in O["ATTRS"]:
        v = attr.get(key)
        if v is None:
            missing.append(f"属性 {key}")
            continue
        if not isinstance(v, int):
            invalid.append(f"属性 {key} 必须是整数，当前为 {v!r}")
            continue
        roll = O["ATTR_ROLL"][key]
        lo, hi = DICE_RANGE[roll]
        if not (lo <= v <= hi):
            invalid.append(f"属性 {key}={v} 超出 {roll} 的可能范围 {lo}-{hi}")
        if v % 5 != 0:
            warn.append(f"属性 {key}={v} 不是 5 的倍数，{roll} 的结果应为 5 的倍数")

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
                        f"当前 {adj.get('str_con_dex_total')}")
                if adj.get("app_penalty", 0) != row["app"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 APP 减值应为 {row['app']}，当前 {adj.get('app_penalty')}")
                if adj.get("mov_penalty", 0) != row["mov"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 MOV 减值应为 {row['mov']}，当前 {adj.get('mov_penalty')}")
                split = adj.get("str_con_dex_split") or {}
                s = sum(split.get(k, 0) for k in ("STR", "CON", "DEX"))
                if row["str_con_dex_total"] != 0 and s != row["str_con_dex_total"]:
                    invalid.append(
                        f"STR/CON/DEX 减值分配合计应为 {row['str_con_dex_total']}，当前为 {s}")
                if row["str_siz_total"] != 0 and adj.get("str_siz_total", 0) != row["str_siz_total"]:
                    invalid.append(
                        f"年龄档「{row['range']}」的 STR+SIZ 合计减值应为 {row['str_siz_total']}，"
                        f"当前 {adj.get('str_siz_total')}")
                checks = adj.get("edu_checks") or []
                if len(checks) < row["edu_checks"]:
                    warn.append(
                        f"年龄档「{row['range']}」需进行 {row['edu_checks']} 次 EDU 增强检定，"
                        f"当前记录 {len(checks)} 次")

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
        if der.get("dodge") is not None and der["dodge"] < dodge:
            invalid.append(f"闪避不应低于 DEX/2 = {dodge}，当前 {der['dodge']}")
        if skills.get("闪避") is not None and skills["闪避"] < dodge:
            invalid.append(f"技能「闪避」不应低于 DEX/2 = {dodge}，当前 {skills['闪避']}")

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
            missing.append("信用评级（profession.credit_rating）")
        elif rng:
            m = re.match(r"(\d+)\s*-\s*(\d+)", rng)
            if m:
                lo, hi = int(m.group(1)), int(m.group(2))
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

    formula = prof.get("skill_points_formula") or (p or {}).get("skill_points")
    occ_total = parse_skill_formula(formula, attr)
    if formula and occ_total is None:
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
    for name, meta in O["SKILLS"].items():
        v = skills.get(name)
        if v is None:
            continue
        filled += 1
        if not isinstance(v, int):
            invalid.append(f"技能「{name}」的值必须是整数，当前 {v!r}")
            continue
        if v > 99:
            invalid.append(f"技能「{name}」={v} 超过上限 99")
        if v > 90:
            warn.append(f"技能「{name}」={v} 超过 90，创建阶段需掌局者允许")
        base = meta.get("base")
        if name == "闪避" and isinstance(DEX, int):
            base = DEX // 2
        elif name == "母语" and isinstance(attr.get("EDU"), int):
            base = attr["EDU"]
        if base is not None and v < base:
            invalid.append(f"技能「{name}」={v} 低于基础成功率 {base}")
    # 反向检查：草稿里出现的技能名必须来自本规则技能表。
    # 只遍历规则表无法发现「玩家/模型自己编了一个技能」的情况。
    # specializations / custom 是草稿结构键，不是技能名。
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

    can_export = (len(missing) == 0 and len(invalid) == 0)
    return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid,
            "warnings": warn, "can_export": can_export}


def main():
    if len(sys.argv) < 2:
        print("用法: python3 validate_sheet.py <草稿.json>", file=sys.stderr)
        sys.exit(2)
    draft = load(sys.argv[1])
    print(json.dumps(validate(draft), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
