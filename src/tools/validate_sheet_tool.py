"""角色卡草稿校验工具（铁律② + 导出门禁核心）。

输出结构：{"missing": [...], "invalid": [...], "warnings": [...], "can_export": bool}
- missing   : 必填缺失或为空（阻塞导出）
- invalid   : 取值不合规（越界 / 非法 id / 派生值与公式不符 / 含清单外自创项）（阻塞导出）
- warnings  : 不阻塞但建议（可选字段留空等）
- can_export: missing 且 invalid 均为空 → true；否则 false
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from langchain.tools import tool

from tools.asset_loader import load_options, load_registry

_ATTRIBUTES = ["STR", "CON", "DEX", "INT", "POW", "CHA"]
_DERIVED = ["HP", "WP", "SAN", "BreakingPoint", "Luck"]


def _hp_expect(attr: Dict[str, Any]) -> float:
    # round half up: (STR+CON)/2，小数半进位
    return (int(attr["STR"]) + int(attr["CON"]) + 1) // 2


def _run_validation(draft: Dict[str, Any]) -> Dict[str, Any]:
    options = load_options()
    registry = load_registry()

    # meta
    meta = draft.get("meta") or {}
    if not isinstance(meta, dict):
        meta = {}
    profile = draft.get("profile") or {}
    if not isinstance(profile, dict):
        profile = {}
    personal = profile.get("personal") or {}
    if not isinstance(personal, dict):
        personal = {}
    attributes = draft.get("attributes") or {}
    if not isinstance(attributes, dict):
        attributes = {}
    derived = draft.get("derived") or {}
    if not isinstance(derived, dict):
        derived = {}
    skills = draft.get("skills") or {}
    if not isinstance(skills, dict):
        skills = {}
    weapons = draft.get("weapons") or []
    armor = draft.get("armor") or []
    bonds = draft.get("bonds") or []
    traumas = draft.get("traumas") or []
    motivations = draft.get("motivations") or []

    missing: List[str] = []
    invalid: List[str] = []
    warnings: List[str] = []

    allowed_rulesets = {r["id"] for r in registry.get("registered_rulesets", [])}
    skill_table = options.get("skills", {})
    weapon_names = {w["name_zh"] for w in options.get("weapons", [])}
    weapon_ids = {w["id"] for w in options.get("weapons", [])}
    armor_names = {a["name_zh"] for a in options.get("armor", [])}
    armor_ids = {a["id"] for a in options.get("armor", [])}
    trauma_ids = {t["id"] for t in options.get("traumas", [])}
    motivation_ids = {m["id"] for m in options.get("motivations", [])}
    occ_ids = {o["id"] for o in options.get("occupations", [])}
    bond_min = options.get("bond_rules", {}).get("min_initial_points", 10)
    bond_max = options.get("bond_rules", {}).get("max_score", 18)

    # ---- meta ----
    ruleset = meta.get("ruleset")
    if not ruleset:
        missing.append("meta.ruleset（未选定规则集）")
    elif ruleset not in allowed_rulesets:
        invalid.append(f"meta.ruleset 非法：{ruleset!r}，未接入注册表（可用：{sorted(allowed_rulesets)}）。禁止凭通用印象编造规则。")
    if not meta.get("agent_name"):
        missing.append("meta.agent_name（调查员别名/代号）")

    # ---- profile ----
    occ = profile.get("occupation")
    if not occ:
        missing.append("profile.occupation（职业）")
    elif occ not in occ_ids:
        invalid.append(f"profile.occupation 为清单外自创职业：{occ!r}。请从可选项清单 occupations 中选择。")
    if not personal.get("name"):
        missing.append("profile.personal.name（角色名）")
    age = personal.get("age")
    if age is None or age == "":
        missing.append("profile.personal.age（年龄）")
    else:
        if not isinstance(age, int) or isinstance(age, bool):
            invalid.append(f"profile.personal.age 必须是整数，当前：{age!r}")
        elif not (18 <= age <= 120):
            invalid.append(f"profile.personal.age 需在 18..120，当前：{age}")

    # ---- attributes ----
    for a in _ATTRIBUTES:
        v = attributes.get(a)
        if v is None or v == "":
            missing.append(f"attributes.{a}（属性未掷出/未填写）")
        else:
            if not isinstance(v, int) or isinstance(v, bool):
                invalid.append(f"attributes.{a} 必须是整数（3..18），当前：{v!r}")
            elif not (3 <= v <= 18):
                invalid.append(f"attributes.{a} 需在 3..18，当前：{v}")
    attr_ok = all(isinstance(attributes.get(a), int) and not isinstance(attributes.get(a), bool) and 3 <= attributes[a] <= 18 for a in _ATTRIBUTES)

    # ---- derived ----
    if attr_ok:
        exp = {
            "HP": _hp_expect(attributes),
            "WP": attributes["POW"],
            "SAN": attributes["POW"] * 5,
            "BreakingPoint": attributes["POW"] * 5 - attributes["POW"],
        }
        for k, expect in exp.items():
            got = derived.get(k)
            if got is None or got == "":
                missing.append(f"derived.{k}（派生值）")
            elif not isinstance(got, int) or isinstance(got, bool):
                invalid.append(f"derived.{k} 必须是整数，当前：{got!r}")
            elif got != expect:
                invalid.append(f"derived.{k} 与公式不符（应为 {expect}，当前 {got}）。")
    for d in _DERIVED:
        if not (isinstance(derived.get(d), int) and not isinstance(derived.get(d), bool)) and derived.get(d) not in (None, ""):
            invalid.append(f"derived.{d} 必须是整数，当前：{derived.get(d)!r}")
    if derived.get("Luck") in (None, ""):
        missing.append("derived.Luck（运气，需 D100 掷出）")
    elif isinstance(derived.get("Luck"), int) and not (1 <= derived["Luck"] <= 100):
        invalid.append(f"derived.Luck 需在 1..100，当前：{derived['Luck']}")

    # ---- skills ----
    if not skills:
        missing.append("skills（至少选择一个技能并分配点数）")
    for sid, val in skills.items():
        if sid not in skill_table:
            invalid.append(f"skills 含清单外自创技能：{sid!r}。请从可选项清单 skills 中选择。")
            continue
        base = skill_table[sid].get("base", 0)
        if not isinstance(val, int) or isinstance(val, bool):
            invalid.append(f"技能 {sid} 的点数必须是整数，当前：{val!r}")
        elif not (base <= val <= 99):
            invalid.append(f"技能 {sid} 取值需在 [{base}, 99]，当前：{val}")

    # ---- weapons / armor ----
    for idx, w in enumerate(weapons or []):
        wd = w if isinstance(w, dict) else {"name": w}
        name = wd.get("name")
        if wd.get("id") in weapon_ids:
            continue
        if name and name in weapon_names:
            continue
        invalid.append(f"weapons[{idx}] 为清单外自创武器：{name or wd!r}。请从可选项清单 weapons 中选择。")
    for idx, a in enumerate(armor or []):
        ad = a if isinstance(a, dict) else {"name": a}
        name = ad.get("name")
        if ad.get("id") in armor_ids:
            continue
        if name and name in armor_names:
            continue
        invalid.append(f"armor[{idx}] 为清单外自创护甲：{name or ad!r}。请从可选项清单 armor 中选择。")

    # ---- bonds（重要关系，铁律②）----
    if not bonds:
        missing.append("bonds（重要关系：至少一段 {name, relation, score}）")
    else:
        total_init = 0
        for idx, b in enumerate(bonds):
            if not isinstance(b, dict) or not b.get("name") or not b.get("relation"):
                invalid.append(f"bonds[{idx}] 结构不完整，需含 name 与 relation。")
                continue
            score = b.get("score")
            if not isinstance(score, int) or isinstance(score, bool):
                invalid.append(f"bonds[{idx}] 的 score 必须是整数，当前：{score!r}")
            elif not (1 <= score <= bond_max):
                invalid.append(f"bonds[{idx}] 的 score 需在 1..{bond_max}，当前：{score}")
            else:
                total_init += score
        if total_init < bond_min:
            invalid.append(f"bonds 所有关系初始分数合计需 ≥ {bond_min}，当前合计 {total_init}。")

    # ---- traumas / motivations ----
    for idx, t in enumerate(traumas or []):
        tid = t.get("id") if isinstance(t, dict) else t
        if tid not in trauma_ids:
            invalid.append(f"traumas[{idx}] 不在可选项清单中：{tid!r}。")
    for idx, m in enumerate(motivations or []):
        mid = m.get("id") if isinstance(m, dict) else m
        if mid not in motivation_ids:
            invalid.append(f"motivations[{idx}] 不在可选项清单中：{mid!r}。")

    # ---- warnings ----
    if not weapons:
        warnings.append("未配备武器（可选，但建议填写战斗能力）")
    if not armor:
        warnings.append("未配置护甲（可选）")
    if not traumas:
        warnings.append("未设置创伤（可选）")
    if not motivations:
        warnings.append("未设置动机（可选）")

    can_export = (not missing) and (not invalid)
    return {
        "missing": missing,
        "invalid": invalid,
        "warnings": warnings,
        "can_export": can_export,
    }


@tool
def validate_sheet(draft_json: str) -> str:
    """校验 Delta Green 角色卡草稿（铁律② + 导出门禁）。

    依据《可选项清单》(assets/options-delta-green.json) 与《字段清单》(assets/sheet-fields-delta-green.md)
    判定草稿，输出 missing(必填缺失) / invalid(不合规) / warnings(建议) / can_export(是否允许导出)。

    Args:
        draft_json: 角色卡草稿的 JSON 字符串（结构见 assets/sheet-draft-template-delta-green.json）。

    Returns:
        JSON 字符串：{"missing": [...], "invalid": [...], "warnings": [...], "can_export": bool}。
        can_export=false 时禁止导出角色卡。
    """
    try:
        draft = json.loads(draft_json)
    except Exception as e:  # noqa: BLE001
        return json.dumps(
            {"missing": ["draft_json 无法解析为 JSON"], "invalid": [f"草稿 JSON 解析失败：{e}"], "warnings": [], "can_export": False},
            ensure_ascii=False,
        )
    result = _run_validation(draft if isinstance(draft, dict) else {})
    return json.dumps(result, ensure_ascii=False)