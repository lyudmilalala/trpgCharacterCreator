#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TRPG 通用骰子工具 —— 真实随机掷骰（多规则共用，唯一一份）。

本文件放在 shared/ 下，被所有规则共用；rules/<规则>/ 内不得存在副本。
只提供「掷骰」这一件事，不含任何规则数值与判定逻辑。

通用能力：
1. 预设骰型：d4（四面）、d6（六面）、d10（十面）、d20（二十面）。
2. 百分骰 D100：两个十面骰组合——一个十位一个个位（00+0 记为 100）。
3. 通用掷骰：NdM 求和；可指定去掉最低若干颗或保留最高若干颗。
4. 属性批量掷骰：generate_attributes()，默认 4D6 去最低×6。
5. 返回每次掷骰明细（每颗骰子的点数、被弃骰、总和），供玩家核对。

各规则用法（由调用方按自己规则组合，本文件不做规则判断）：
- Delta Green：属性 = 4D6 去最低 ×6（或购点 72）；检定 = D100。
- CoC 7e：STR/CON/DEX/APP/POW = 3D6 ×5；SIZ/INT/EDU = (2D6+6) ×5；
  幸运 = 3D6 ×5；EDU 增强检定 = D100 与当前值比较，成功再掷 1D10；
  技能检定 = D100。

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


# 预设骰型：四面/六面/十面/二十面
DICE_SIDES = {"d4": 4, "d6": 6, "d10": 10, "d20": 20}


def roll_preset(name, count=1):
    """掷 count 个预设骰型。

    name ∈ d4/d6/d10/d20。返回 dict：expr、dice(各骰明细)、sum。
    """
    key = (name or "").strip().lower()
    if key not in DICE_SIDES:
        raise ValueError(f"未知预设骰型: {name!r}，支持 d4/d6/d10/d20；百分骰请用 d100()")
    if count < 1:
        raise ValueError("骰子数量必须为正")
    sides = DICE_SIDES[key]
    dice, total = roll_dice(count, sides)
    return {"expr": f"{count}{key}", "dice": dice, "sum": total}


def d100():
    """百分骰（D100）：两个十面骰组合，一个作十位、一个作个位。

    十位骰面 0–9 表示 00/10/…/90，个位骰面 0–9 表示 0–9；
    组合值 = 十位×10 + 个位，其中 00+0 按规则记为 100。返回 1–100。
    """
    tens = rng.randint(0, 9)
    units = rng.randint(0, 9)
    value = tens * 10 + units
    if value == 0:
        value = 100
    return {
        "result": value,
        "tens": tens,
        "units": units,
        "detail": f"十位骰[{tens}] + 个位骰[{units}] -> {value}",
    }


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
    print("== 预设骰型 ==")
    print("  d4 :", roll_preset("d4"))
    print("  2d6:", roll_preset("d6", 2))
    print("  d10:", roll_preset("d10"))
    print("  d20:", roll_preset("d20"))

    print("== 百分骰（双十面组合）==")
    for _ in range(3):
        print("  d100:", d100())