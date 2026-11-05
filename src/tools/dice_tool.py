"""骰子工具 —— 复用权威 assets/dice.py 的真实随机逻辑。

关键约束：所有结果来自 dice.py 的 `random.SystemRandom`（加密级熵源），
严禁模型编造掷骰结果。每次调用都返回真实随机明细供玩家核对。
"""
from __future__ import annotations

import json

from langchain.tools import tool

from tools.authoritative import load_dice

_dice = load_dice()

# 属性掷骰的关键词别名 → 统一触发 4D6 去最低 ×6
_ATTR_ALIASES = {"attributes", "属性", "4d6去最低", "4d6dl", "4d6 drop lowest", "4d6"}
# D100 别名
_D100_ALIASES = {"d100", "1d100", "百分骰", "d%", "dpercent"}


@tool
def roll(expr: str) -> str:
    """真实随机掷骰（复用权威 dice.py，加密级熵源 SystemRandom，绝不编造结果）。

    支持的输入：
    - "attributes" / "属性" / "4d6去最低"：掷六次 4D6 去最低，得到 6 个属性的原始值（未分配），
      并附每次掷骰明细供玩家核对。六个值由玩家/规则按需分配到力量/敏捷/体质/智力/意志/魅力。
    - "d100" / "1d100"：D100 检定，返回 1–100。
    - 任意 "NdM"（如 "3d6"、"2d10"、"4d6"）：通用掷骰，返回各骰明细与总和。

    参数 expr: 骰子表达式或关键词。
    """
    e = (expr or "").strip()
    try:
        if e.lower() in _ATTR_ALIASES:
            return json.dumps(_dice.generate_attributes("roll"), ensure_ascii=False)
        if e.lower().replace(" ", "") in {"d100", "1d100"} or e.lower() in _D100_ALIASES:
            return json.dumps(_dice.d100(), ensure_ascii=False)
        return json.dumps(_dice.roll(e), ensure_ascii=False)
    except Exception as ex:  # noqa: BLE001 —— 把可读错误返回给 Agent，不阻断
        return json.dumps({"error": f"骰子表达式无法解析或非法: {ex}"}, ensure_ascii=False)