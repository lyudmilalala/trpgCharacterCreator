"""骰子工具 —— 复用权威 shared/dice.py 的真实随机逻辑。

关键约束：所有结果来自 dice.py 的 `random.SystemRandom`（加密级熵源），
严禁模型编造掷骰结果。每次调用都返回真实随机明细供玩家核对。

对齐 dice.py 全部骰型：
- 预设骰型 roll_preset：d4 / d6 / d10 / d20（支持数量前缀，如 2d6）
- 百分骰 d100()：两个十面骰组合（一个十位 00-90、一个个位 0-9，00+0 记为 100）
- 通用掷骰 roll：NdM（drop_lowest / keep_highest）
- 属性批量掷骰 roll_attributes：按当前规则生成属性原始值（未分配）
"""
from __future__ import annotations

import json
import re

from langchain.tools import tool

from tools.authoritative import load_dice, load_options

_dice = load_dice()

# 属性掷骰别名 → 由 roll_attributes 按规则分发
_ATTR_ALIASES = {"attributes", "属性", "4d6去最低", "4d6dl", "4d6 drop lowest", "4d6"}
# D100 别名
_D100_ALIASES = {"d100", "1d100", "百分骰", "d%", "dpercent"}
# 预设骰型正则：可选数量 + d4/d6/d10/d20
_PRESET_RE = re.compile(r"^(\d*)(d4|d6|d10|d20)$")


def _parse_attr_roll(roll_text: str):
    """解析属性骰型文本，如 '3D6×5' / '(2D6+6)×5' / '3D6×5'。

    返回 (count, sides, add, multiplier) 或 None。
    """
    t = (roll_text or "").strip().lower().replace(" ", "").replace("×", "x")
    # 去掉括号
    t = t.replace("(", "").replace(")", "")
    m = re.fullmatch(r"(\d+)d(\d+)(?:([+-]\d+))?x(\d+)", t)
    if not m:
        # 试试无乘数，如 3d6
        m2 = re.fullmatch(r"(\d+)d(\d+)(?:([+-]\d+))?", t)
        if m2:
            return int(m2.group(1)), int(m2.group(2)), int(m2.group(3) or 0), 1
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), int(m.group(4))


def _roll_attr_one(count: int, sides: int, add: int, multiplier: int):
    detail = _dice.roll(f"{count}d{sides}")
    raw = detail["sum"] + add
    value = raw * multiplier
    detail["add"] = add
    detail["multiplier"] = multiplier
    detail["raw"] = raw
    detail["value"] = value
    return detail


def _roll_attributes_for_ruleset(ruleset_id: str, method_key: str):
    """Generate unassigned scores or allocation guidance.

    Updated: 2026-12-01. Inputs: ruleset_id and method_key are strings.
    Output: dict containing scores and details, or allocation guidance.
    """
    if ruleset_id == "delta-green":
        if method_key == "point_buy":
            return {
                "method": "point_buy",
                "note": "DG 购点：将 72 点自由分配给六项属性（每项 3–18），本工具不代做分配，请玩家手动分配。",
            }
        detail = _dice.generate_attributes("roll")
        return {
            "method": "roll",
            "engine": "4d6 drop lowest",
            "values": detail["values"],
            "details": detail["details"],
            "note": "六个值为未分配原始值，由玩家自由分配到 STR/CON/DEX/INT/POW/CHA。",
        }

    if ruleset_id == "coc7":
        opt = load_options("coc7")
        attrs = opt.get("attributes", {})
        if method_key == "point_buy":
            total = 480
            for m in attrs.get("generation_methods", []):
                if m.get("key") == "point_buy" and "total" in m:
                    total = m["total"]
                    break
            return {
                "method": "point_buy",
                "total": total,
                "note": f"购点法：在八项属性中自由分配 {total} 点（幸运独立，不占购点池）。本工具不代做分配，请玩家手动分配。",
            }
        if method_key == "luck":
            luck = attrs.get("luck", {})
            parsed = _parse_attr_roll(luck.get("roll", "3d6x5"))
            if parsed:
                d = _roll_attr_one(*parsed)
                return {
                    "method": "luck",
                    "attribute": "LUCK",
                    "value": d["value"],
                    "detail": d,
                    "note": "幸运为独立值，不占八项属性。",
                }
        results = {}
        details = []
        for a in attrs.get("list", []):
            parsed = _parse_attr_roll(a.get("roll", ""))
            if not parsed:
                continue
            d = _roll_attr_one(*parsed)
            results[a["key"]] = d["value"]
            details.append({"key": a["key"], "name": a["name"], **d})
        return {
            "method": "roll",
            "values": results,
            "details": details,
            "note": "STR/CON/DEX/APP/POW 为 3D6×5，SIZ/INT/EDU 为 (2D6+6)×5；玩家可自由分配同一骰型内的结果。",
        }

    # 其它规则暂由通用 engine 解析（未来在 options.json 的 generation_methods[].engine 中声明）
    opt = load_options(ruleset_id)
    methods = opt.get("attributes", {}).get("generation_methods", [])
    method = next((m for m in methods if m.get("key") == method_key), None)
    if not method:
        raise ValueError(f"规则「{ruleset_id}」未声明属性生成方式")
    engine = method.get("engine")
    if not engine:
        raise ValueError(f"规则「{ruleset_id}」的生成方式「{method.get('key')}」尚未配置 engine，无法自动掷骰")
    if engine == "4d6dl":
        detail = _dice.generate_attributes("roll")
        return {"method": method_key, "engine": engine, "values": detail["values"],
                "details": detail["details"], "note": "六个结果由玩家分配到属性。"}
    if engine == "standard_array":
        return {"method": method_key, "engine": engine, "values": [15, 14, 13, 12, 10, 8],
                "note": "将六个值各分配给一项属性。"}
    if engine == "point_buy_27":
        from tools.authoritative import load_character_rules
        point_buy = load_character_rules(ruleset_id)["point_buy"]
        return {"method": method_key, "engine": engine, "total": point_buy["budget"],
                "costs": point_buy["costs"],
                "note": f"六项属性各选 {min(map(int, point_buy['costs']))}–{max(map(int, point_buy['costs']))}，成本合计不得超过 {point_buy['budget']}；由玩家决定分配。"}
    if engine == "2d10+20x4":
        # Here x4 denotes four independent scores, not a multiplier on one roll.
        details = [_roll_attr_one(2, 10, 20, 1) for _ in range(4)]
        return {"method": method_key, "engine": engine, "values": [d["value"] for d in details],
                "details": details, "note": "四个结果由玩家分配到力量、速度、智力和战斗。"}
    raise ValueError(f"规则「{ruleset_id}」的 engine「{engine}」暂不支持自动掷骰，请用通用 roll 工具手动掷骰")


@tool
def roll(expr: str) -> str:
    """真实随机掷骰（复用权威 dice.py，加密级熵源 SystemRandom，绝不编造结果）。

    支持的输入（均返回真实随机明细供核对）：
    - "attributes" / "属性" / "4d6去最低"：等价于 roll_attributes('delta-green', 'roll')，
      掷六次 4D6 去最低，得到 6 个属性原始值（未分配）。
    - 预设骰型：d4 / d6 / d10 / d20（可带数量前缀，如 "2d6" 表示两个六面骰）。
    - "d100" / "1d100"：百分骰，掷两个十面骰（十位 00-90 + 个位 0-9，00+0 记为 100），返回 1–100。
    - 任意 "NdM"（如 "3d6"、"2d10"、"4d6"）：通用掷骰，返回各骰明细与总和。

    参数 expr: 骰子表达式或关键词。
    """
    e = (expr or "").strip()
    low = e.lower().replace(" ", "")
    try:
        # 1) 属性 4D6 去最低 ×6（向后兼容）
        if low in _ATTR_ALIASES:
            return json.dumps(_roll_attributes_for_ruleset("delta-green", "roll"), ensure_ascii=False)

        # 2) 百分骰 d100（双十面组合）
        if low in _D100_ALIASES or low in {"d100", "1d100"}:
            res = _dice.d100()
            res["type"] = "d100"
            return json.dumps(res, ensure_ascii=False)

        # 3) 预设骰型 d4 / d6 / d10 / d20（可带数量前缀）
        m = _PRESET_RE.fullmatch(low)
        if m:
            count = int(m.group(1)) if m.group(1) else 1
            name = m.group(2)
            res = _dice.roll_preset(name, count)
            res["type"] = "preset"
            return json.dumps(res, ensure_ascii=False)

        # 4) 通用 NdM
        res = _dice.roll(e)
        res["type"] = "generic"
        return json.dumps(res, ensure_ascii=False)
    except Exception as ex:  # noqa: BLE001 —— 把可读错误返回给 Agent，不阻断
        return json.dumps({"error": f"骰子表达式无法解析或非法: {ex}"}, ensure_ascii=False)


@tool
def roll_attributes(ruleset_id: str, method_key: str = "roll") -> str:
    """Generate unassigned attribute scores or player allocation guidance.

    Delta Green supports roll and point_buy; CoC supports roll, point_buy,
    and luck; D&D supports roll, point_buy and standard_array. Mothership
    supports roll; custom scores require agreement with the referee.
    Random results include dice details for player verification.

    Updated 2026-12-01: added D&D and Mothership generation methods.
    Inputs: ruleset_id (str), method_key (str, defaults to roll).
    Output: str containing JSON scores, allocation guidance, or an error.
    """
    try:
        res = _roll_attributes_for_ruleset(ruleset_id, method_key)
        return json.dumps({"ok": True, **res}, ensure_ascii=False)
    except Exception as ex:  # noqa: BLE001
        return json.dumps({"ok": False, "error": str(ex)}, ensure_ascii=False)
