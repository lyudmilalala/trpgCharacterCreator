#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""角色卡草稿校验器（多规则版）

用法:
    python3 validate_sheet.py <草稿.json>

草稿须在 meta.ruleset 标注规则系统标识（如 delta-green）。校验器按《规则注册表.json》
加载对应规则的可选项清单后判定：
  - missing   硬门禁缺失项（存在即不可导出）
  - invalid   硬门禁不合规项（存在即不可导出）
  - warnings  软门禁警告（不阻断，供引导用）
  - can_export 布尔（missing 与 invalid 均为空时为 true）

数据源：规则注册表 + 各规则的可选项清单（单一事实来源，本文件不硬编码任何规则枚举）。
"""

import json
import os
import re
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_DIR))          # .../multi-ruleset
_REGISTRY_PATH = os.path.join(_ROOT, "shared", "rules-registry.json")

# 本文件所属的规则标识（rules/<OWN_RULESET>/）；用于拒绝跨规则误用
OWN_RULESET = os.path.basename(_DIR)
with open(_REGISTRY_PATH, "r", encoding="utf-8") as _f:
    REGISTRY = json.load(_f)


def norm_name(s):
    s = re.sub(r"[（(].*?[）)]", "", s)  # 去中英文括号及内容
    return re.sub(r"[\s　]+", "", s)      # 去空白


def ceil_div(a, b):
    return (a + b - 1) // b


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_options(ruleset_id):
    """按规则标识从注册表找到并加载可选项清单；返回 (options, error)"""
    entry = next((r for r in REGISTRY["rulesets"] if r["id"] == ruleset_id), None)
    if entry is None:
        known = ", ".join(r["id"] for r in REGISTRY["rulesets"])
        return None, f"规则系统「{ruleset_id}」未登记（已登记：{known}）"
    if entry.get("status") != "available":
        return None, f"规则系统「{ruleset_id}」（{entry.get('name', '')}）数据包尚未接入"
    path = os.path.join(_ROOT, entry["dir"], entry["options"])
    if not os.path.exists(path):
        return None, f"规则「{ruleset_id}」的数据文件缺失：{entry['options']}"
    return load(path), None


def derive(options):
    """从可选项清单派生校验用枚举与参数"""
    o = {
        "ATTRS": [a["key"] for a in options["attributes"]["list"]],
        "ATTR_CN": {a["key"]: a["name"] for a in options["attributes"]["list"]},
        "POINT_BUY_TOTAL": next(
            (m["total"] for m in options["attributes"]["generation_methods"] if m["key"] == "point_buy"),
            None,
        ),
        "SKILLS": [s["name"] for s in options["skills"]],
        "SPECIALIZED": [s["name"] for s in options["skills"] if s.get("specialized")],
        "SKILL_CAP": options["extra_skill_points"]["single_skill_cap"],
        "EXTRA_COUNT": options["extra_skill_points"]["count"],
        "EXTRA_PER": options["extra_skill_points"]["value_per"],
        "PROFESSIONS": {p["name"]: p["bonds"] for p in options["professions"]},
        "ARMORS": [a["name"] for a in options["armors"]],
        "TRAUMAS": [t["name"] for t in options["traumas"]],
    }
    weapon_names = set()
    for w in options["weapons"]:
        weapon_names.add(norm_name(w["name"]))
        for alias in w.get("aliases", []):
            weapon_names.add(norm_name(alias))
    o["WEAPON_NAMES"] = weapon_names
    return o


def validate(d):
    missing, invalid, warn = [], [], []

    # ---- 第 0 关：规则系统 ----
    ruleset_id = ((d.get("meta") or {}).get("ruleset") or "").strip()
    if not ruleset_id:
        missing.append("规则系统未指定（meta.ruleset）；生成前必须先确认要用的规则与版本")
        return {"ruleset": None, "missing": missing, "invalid": invalid, "warnings": warn,
                "can_export": False}
    # 本校验器只处理自己所属规则：跨规则草稿一律拒绝，避免用错数据表算错值
    if ruleset_id != OWN_RULESET:
        invalid.append(
            f"规则系统不匹配：本校验器属于「{OWN_RULESET}」，草稿标注为「{ruleset_id}」。"
            f"请改用 rules/{ruleset_id}/validate_sheet.py 校验，不得跨规则混用。"
        )
        return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid, "warnings": warn,
                "can_export": False}

    options, err = load_options(ruleset_id)
    if err:
        invalid.append(err)
        return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid, "warnings": warn,
                "can_export": False}

    O = derive(options)
    ATTRS = O["ATTRS"]
    ATTR_CN = O["ATTR_CN"]
    POINT_BUY_TOTAL = O["POINT_BUY_TOTAL"]
    SKILLS = O["SKILLS"]
    SKILL_CAP = O["SKILL_CAP"]
    PROFESSIONS = O["PROFESSIONS"]
    ARMORS = O["ARMORS"]
    TRAUMAS = O["TRAUMAS"]
    WEAPON_NAMES = O["WEAPON_NAMES"]

    # ---- 身份信息 ----
    idn = d.get("identity", {})
    if not (idn.get("name") or "").strip():
        missing.append("姓名未填写")
    prof = (idn.get("profession") or "").strip()
    if not prof:
        missing.append("职业未选择")
    elif prof not in PROFESSIONS:
        warn.append(f"职业「{prof}」不在规定 {len(PROFESSIONS)} 职业表；若为自建新职业请确认符合规则「创建新职业」一节")

    # ---- 基础属性 ----
    attrs = d.get("attributes", {})
    method = (attrs.get("method") or "").strip()
    if not method:
        missing.append("属性生成方式（掷骰/购点）未选择")
    elif method not in ("掷骰", "购点", "roll", "point-buy", "pointbuy"):
        invalid.append(f"属性生成方式「{method}」非法，应为 掷骰 或 购点")
    vals = {}
    for k in ATTRS:
        v = attrs.get(k)
        if v is None or v == "":
            missing.append(f"属性 {ATTR_CN[k]}({k}) 未填写")
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            invalid.append(f"属性 {ATTR_CN[k]}({k}) 非整数")
            continue
        vals[k] = n
        if n < 3 or n > 18:
            invalid.append(f"属性 {ATTR_CN[k]}({k})={n} 超出 3–18")
    if method in ("购点", "point-buy", "pointbuy") and len(vals) == 6 and POINT_BUY_TOTAL:
        total = sum(vals.values())
        if total != POINT_BUY_TOTAL:
            invalid.append(f"购点六项总和须为 {POINT_BUY_TOTAL}，当前 {total}")

    # ---- 衍生属性（自洽性，软校验） ----
    der = d.get("derived", {})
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
        unn = d.get("skills", {}).get("非自然知识")
        if unn is not None and unn != "":
            try:
                sm = 99 - int(unn)
                dv = der.get("san_max")
                if dv is not None and dv != "" and int(dv) != sm:
                    warn.append(f"理智上限应为 {sm}（99−非自然知识）")
            except (TypeError, ValueError):
                pass

    # ---- 技能 ----
    skills = d.get("skills", {})
    for sk in SKILLS:
        v = skills.get(sk)
        if v is None or v == "":
            missing.append(f"技能「{sk}」未确定")
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            invalid.append(f"技能「{sk}」非整数")
            continue
        if n < 0 or n > 99:
            invalid.append(f"技能「{sk}」={n} 超出 0–99")
        elif n > SKILL_CAP:
            warn.append(f"技能「{sk}」={n} 超过 {SKILL_CAP}，需掌局者允许")

    # 反向检查：草稿里的技能名必须来自本规则技能表，防止自创技能
    # specializations / custom 是草稿结构键，不是技能名
    for sk in skills:
        if sk in ("specializations", "custom"):
            continue
        if sk not in SKILLS:
            invalid.append(
                f"技能「{sk}」不在本规则技能表内（共 {len(SKILLS)} 项）；不得自创技能"
            )
    if skills.get("custom"):
        invalid.append(
            "skills.custom 不允许写入自创技能（本规则技能全部来自规则数据）；"
            "专攻方向请填 skills.specializations"
        )

    # ---- 额外技能点 ----
    extra = d.get("profession", {}).get("extra_points", [])
    if len(extra) < O["EXTRA_COUNT"]:
        missing.append(f"额外技能点需分配 {O['EXTRA_COUNT']} 个（各 +{O['EXTRA_PER']}），当前 {len(extra)} 个")

    # ---- 重要关系 ----
    bonds = d.get("bonds", [])
    if prof in PROFESSIONS:
        need = PROFESSIONS[prof]
        if len(bonds) != need:
            invalid.append(f"重要关系数量应为 {need}，当前 {len(bonds)}")
    cha = vals.get("CHA")
    for i, b in enumerate(bonds):
        if not (b.get("desc") or "").strip():
            invalid.append(f"第 {i + 1} 个重要关系缺少描述")
        bv = b.get("value")
        if bv is None or bv == "":
            missing.append(f"第 {i + 1} 个重要关系缺少数值")
            bv = None
        else:
            try:
                bv = int(bv)
            except (TypeError, ValueError):
                invalid.append(f"第 {i + 1} 个重要关系数值非整数")
                bv = None
        if bv is not None and cha is not None and bv > cha:
            invalid.append(f"第 {i + 1} 个重要关系数值 {bv} 超过魅力 {cha}")

    # ---- 装备与武器 ----
    eq = d.get("equipment", {})
    armor = (eq.get("armor") or "").strip()
    if armor and armor not in ARMORS:
        invalid.append(f"护甲「{armor}」不在规定 {len(ARMORS)} 种")
    for w in eq.get("weapons", []):
        if not (w or "").strip():
            continue
        if norm_name(w) not in WEAPON_NAMES:
            invalid.append(f"武器「{w}」不在规定武器表")

    # ---- 人生动力与创伤 ----
    mt = d.get("motivation_trauma", {})
    if len(mt.get("motivations", [])) > 5:
        warn.append("人生动力超过 5 条")
    trauma = (mt.get("trauma") or "").strip()
    if trauma and trauma not in TRAUMAS:
        invalid.append(f"创伤经历「{trauma}」需 {len(TRAUMAS)} 选一")

    can_export = (len(missing) == 0 and len(invalid) == 0)
    return {"ruleset": ruleset_id, "missing": missing, "invalid": invalid,
            "warnings": warn, "can_export": can_export}


def main():
    if len(sys.argv) < 2:
        print("用法: python3 validate_sheet.py <草稿.json>")
        sys.exit(2)
    d = load(sys.argv[1])
    r = validate(d)
    print(json.dumps(r, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
