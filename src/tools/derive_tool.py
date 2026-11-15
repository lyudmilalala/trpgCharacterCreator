"""衍生属性计算工具（确定性，严格按权威规则书公式）。

在确定六项基础属性后调用，主动把衍生属性计算给玩家核对，避免口算/编造。

公式（取自 DeltaGreen_角色生成规则_v2.0.1.md 第 6 节与可选项清单衍生字段）：
- 生命值 HP     = (力量 + 体质) / 2，向上取整
- 毅力 WP       = 意志
- 理智 SAN      = 意志 × 5
- 崩溃点 BP     = 理智 − 意志（即 意志 × 4）
- 理智上限      = 99 − 非自然知识技能等级（未填非自然知识时不给）
- 重要关系初始  = 魅力
"""
from __future__ import annotations

import json
from typing import Optional

from langchain.tools import tool


def _ceil_div(a: int, b: int) -> int:
    return (a + b - 1) // b


def compute_derived(attrs: dict, unn: Optional[int] = None) -> dict:
    STR = int(attrs.get("STR") or 0)
    CON = int(attrs.get("CON") or 0)
    POW = int(attrs.get("POW") or 0)
    CHA = int(attrs.get("CHA") or 0)
    out = {
        "hp": _ceil_div(STR + CON, 2),
        "wp": POW,
        "san": POW * 5,
        "bp": POW * 4,
        "bond_value": CHA,
    }
    if unn is not None:
        out["san_max"] = 99 - unn
    return out


@tool
def derive_stats(attributes: dict, unnatural_knowledge: Optional[int] = None) -> str:
    """计算衍生属性（确定六项基础属性后调用，主动告知玩家）。

    Args:
        attributes: 已确定的六项基础属性，如 {"STR":14,"CON":14,"DEX":12,"INT":13,"POW":12,"CHA":11}。
        unnatural_knowledge: 非自然知识技能等级（可选，用于计算理智上限）。

    Returns:
        JSON：ok=true 时含 hp/wp/san/bp/san_max/bond_value 及对应公式说明；缺属性时返回清晰错误。
    """
    try:
        if not isinstance(attributes, dict):
            return json.dumps({"ok": False, "error": "attributes 必须是对象"}, ensure_ascii=False)
        missing = [k for k in ("STR", "CON", "POW", "CHA") if (attributes.get(k) in (None, ""))]
        if missing:
            return json.dumps({"ok": False, "error": f"缺少属性：{missing}（需要 STR/CON/POW/CHA 才能计算衍生属性）"},
                              ensure_ascii=False)
        unn = int(unnatural_knowledge) if unnatural_knowledge not in (None, "") else None
        vals = compute_derived(attributes, unn)
        formulas = {
            "hp": "HP = (力量+体质)/2 向上取整",
            "wp": "WP = 意志",
            "san": "SAN = 意志×5",
            "bp": "BP = 理智−意志 = 意志×4",
            "san_max": "理智上限 = 99−非自然知识",
            "bond_value": "重要关系初始 = 魅力",
        }
        return json.dumps({"ok": True, "derived": vals, "formulas": formulas,
                           "hint": "请把以上衍生值写入草稿 derived，并把结果主动展示给玩家核对。"}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"计算衍生属性失败：{e}"}, ensure_ascii=False)