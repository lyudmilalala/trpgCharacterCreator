"""list_options 工具：向智能体提供「权威可选项清单」的唯一读取入口。

用途：模型在向玩家展示职业/技能/护甲/武器/创伤等选项前，必须先调用本工具取回
权威清单中的精确字符串；清单之外的值一律视为自创，禁止给出，也禁止导出。

数据来源严格为 assets/<规则包>/可选项清单.json（单一事实来源），不做任何推断。
"""
import json
from langchain.tools import tool

from tools.authoritative import load_registry, load_options, rule_folder


@tool
def list_options(ruleset_id: str = "delta-green") -> str:
    """读取指定规则（默认 delta-green）的『权威可选项清单』，返回该规则下所有可选职业/技能/护甲/武器/创伤等合法取值的精确字符串。

    给出任何职业/技能/护甲/武器/创伤选项之前必须先调用本工具，且只能使用返回结果中存在的精确名称。
    """
    try:
        options = load_options(ruleset_id)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"无法加载规则 {ruleset_id} 的可选项清单：{e}"}, ensure_ascii=False)

    # 注册表入口（用于展示名）
    meta = {}
    try:
        for r in load_registry().get("rulesets", []):
            if r.get("id") == ruleset_id:
                meta = r
                break
    except Exception:  # noqa: BLE001
        meta = {}

    attrs = options.get("attributes", {})
    methods = []
    for gm in attrs.get("generation_methods", []):
        d = {"key": gm.get("key"), "name": gm.get("name")}
        if gm.get("total") is not None:
            d["total"] = gm["total"]
        methods.append(d)

    weapons = [
        {
            "name": w.get("name"),
            "restricted": bool(w.get("restricted")),
            "special_training": bool(w.get("special_training")),
        }
        for w in options.get("weapons", [])
    ]

    payload = {
        "ok": True,
        "ruleset_id": ruleset_id,
        "ruleset_display": meta.get("display_name") or meta.get("name") or ruleset_id,
        "ruleset_folder": rule_folder(ruleset_id),
        "attribute_min": attrs.get("min"),
        "attribute_max": attrs.get("max"),
        "attribute_generation_methods": methods,
        "professions": [
            {"name": p.get("name"), "bonds": p.get("bonds")} for p in options.get("professions", [])
        ],
        "skills": [s.get("name") for s in options.get("skills", [])],
        "extra_skill_points": options.get("extra_skill_points"),
        "armors": [a.get("name") for a in options.get("armors", [])],
        "weapons": weapons,
        "traumas": [t.get("name") for t in options.get("traumas", [])],
        "_note": (
            "职业/技能/武器/护甲/创伤必须逐字使用以上精确名称，禁止拆分组合名（如只能用『飞行员或水手』，"
            "不可单写『飞行员』或『水手』），禁止给出清单外的任何值（如『学生』不在清单内，禁止提供）。"
        ),
    }
    return json.dumps(payload, ensure_ascii=False)