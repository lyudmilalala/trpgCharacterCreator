"""骰子工具 —— 复用权威 shared/dice.py 的真实随机逻辑。

关键约束：所有结果来自 dice.py 的 `random.SystemRandom`（加密级熵源），
严禁模型编造掷骰结果。每次调用都返回真实随机明细供玩家核对。

对齐 dice.py 全部骰型：
- 预设骰型 roll_preset：d4 / d6 / d10 / d20（支持数量前缀，如 2d6）
- 百分骰 d100()：两个十面骰组合（一个十位 00-90、一个个位 0-9，00+0 记为 100）
- 通用掷骰 roll：NdM（drop_lowest / keep_highest）
- 属性掷骰 generate_attributes('roll')：4D6 去最低 ×6（未分配）
"""
from __future__ import annotations

import json
import re

from langchain.tools import tool

from tools.authoritative import load_dice

_dice = load_dice()

# 属性掷骰别名 → 4D6 去最低 ×6
_ATTR_ALIASES = {"attributes", "属性", "4d6去最低", "4d6dl", "4d6 drop lowest", "4d6"}
# D100 别名
_D100_ALIASES = {"d100", "1d100", "百分骰", "d%", "dpercent"}
# 预设骰型正则：可选数量 + d4/d6/d10/d20
_PRESET_RE = re.compile(r"^(\d*)(d4|d6|d10|d20)$")


@tool
def roll(expr: str) -> str:
    """真实随机掷骰（复用权威 dice.py，加密级熵源 SystemRandom，绝不编造结果）。

    支持的输入（均返回真实随机明细供核对）：
    - "attributes" / "属性" / "4d6去最低"：掷六次 4D6 去最低，得到 6 个属性原始值（未分配），
      附带每次掷骰明细。六个值由玩家按需分配到力量/敏捷/体质/智力/意志/魅力。
    - 预设骰型：d4 / d6 / d10 / d20（可带数量前缀，如 "2d6" 表示两个六面骰）。
    - "d100" / "1d100"：百分骰，掷两个十面骰（十位 00-90 + 个位 0-9，00+0 记为 100），返回 1–100。
    - 任意 "NdM"（如 "3d6"、"2d10"、"4d6"）：通用掷骰，返回各骰明细与总和。

    参数 expr: 骰子表达式或关键词。
    """
    e = (expr or "").strip()
    low = e.lower().replace(" ", "")
    try:
        # 1) 属性 4D6 去最低 ×6
        if low in _ATTR_ALIASES:
            res = _dice.generate_attributes("roll")
            res["type"] = "attributes"
            return json.dumps(res, ensure_ascii=False)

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