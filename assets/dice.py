#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Delta Green（绿色三角洲）骰子工具 —— 真实随机掷骰。

职责：
1. 属性掷骰：4D6 去掉最低 ×6（或购点 72 点，由调用方分配）。
2. 通用掷骰：NdM 求和、4D6 去最低、D100，返回每次掷骰明细供玩家核对。
3. 作为「扣子机器人」骰子插件/工具的后端逻辑参考实现。

关键约束：所有结果来自 `random.SystemRandom`（加密级熵源），
严禁用模型编造掷骰结果。
"""
import random
import re
import sys

rng = random.SystemRandom()


def roll_dice(count, sides):
    """掷 count 个 sides 面骰，返回 (各骰明细列表, 总和)。"""
    if count < 1 or sides < 2:
        raise ValueError("骰子数量和面数必须为正，且面数≥2")
    dice = [rng.randint(1, sides) for _ in range(count)]
    return dice, sum(dice)


def parse_dice(expr):
    """解析形如 '4d6'、'2d10'、'd100' 的表达式。"""
    expr = (expr or "").strip().lower().replace(" ", "")
    if expr.startswith("d"):
        expr = "1" + expr
    m = re.fullmatch(r"(\d+)d(\d+)", expr)
    if not m:
        raise ValueError(f"无法解析骰子表达式: {expr!r}")
    count, sides = int(m.group(1)), int(m.group(2))
    if count < 1 or sides < 2:
        raise ValueError("骰子数量和面数必须为正，且面数≥2")
    return count, sides


def roll(expr, drop_lowest=0, keep_highest=0):
    """通用掷骰。

    drop_lowest/keep_highest 二选一，用于「取三/取高」等规则。
    返回 dict：kept(保留骰)、dropped_dice(被丢弃骰)、all_dice、sum。
    """
    count, sides = parse_dice(expr)
    dice, _ = roll_dice(count, sides)
    asc = sorted(dice)
    if drop_lowest and keep_highest:
        raise ValueError("drop_lowest 与 keep_highest 不能同时使用")
    if drop_lowest > 0:
        if drop_lowest >= count:
            raise ValueError("丢弃骰数不能大于等于骰子总数")
        kept = asc[drop_lowest:]
        dropped = asc[:drop_lowest]
    elif keep_highest > 0:
        if keep_highest >= count:
            raise ValueError("保留骰数不能大于等于骰子总数")
        kept = asc[-keep_highest:]
        dropped = asc[:-keep_highest]
    else:
        kept = asc
        dropped = []
    return {
        "expr": f"{count}d{sides}",
        "all_dice": dice,
        "kept": kept,
        "dropped_dice": dropped,
        "sum": sum(kept),
    }


def roll_4d6_drop_lowest():
    """属性掷骰单次：4D6 去掉最低，返回明细。"""
    return roll("4d6", drop_lowest=1)


def generate_attributes(method="roll"):
    """生成六个属性原始值（未分配）。

    method='roll'：掷六次 4D6 去最低。
    购点：由上层交互分配 72 点，本函数不代做。
    """
    if method == "roll":
        details = [roll_4d6_drop_lowest() for _ in range(6)]
        return {
            "method": "roll",
            "values": [d["sum"] for d in details],
            "details": details,
        }
    raise ValueError("购点方式由调用方分配 72 点，不使用本函数生成")


def d100():
    """D100 检定。返回 1–100。"""
    dice, total = roll_dice(1, 100)
    return {"result": total, "detail": dice[0]}


if __name__ == "__main__":
    # 简单自测
    print("== 属性掷骰示例（4D6 去最低 ×6）==")
    attrs = generate_attributes("roll")
    for i, d in enumerate(attrs["details"], 1):
        print(f"  第{i}次: {d['all_dice']} -> 去掉最低{d['dropped_dice']} -> 保留{d['kept']} = {d['sum']}")
    print("  六值(未分配):", attrs["values"])

    print("== 通用掷骰 ==")
    print("  3d6 :", roll("3d6"))
    print("  2d10:", roll("2d10"))
    print("  d100:", d100())