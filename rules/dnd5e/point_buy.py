"""Validate recorded D&D point-buy allocations independently of other rules."""

import json
from pathlib import Path

ATTRIBUTES = ("力量", "敏捷", "体质", "智力", "感知", "魅力")


def validate_point_buy(draft: dict) -> tuple[list[str], list[str], list[str]]:
    """Check point-buy records; updated 2026-12-02.

    Input: draft dict with attribute_generation and final attributes.
    Output: tuple of missing, invalid and warning string lists.
    """
    missing, invalid, warnings = [], [], []
    generation = draft.get("attribute_generation") or {}
    if not isinstance(generation, dict):
        return missing, ["attribute_generation 必须是对象"], warnings
    if generation.get("method") not in ("point_buy", "point_buy_27"):
        return missing, invalid, warnings
    try:
        with open(Path(__file__).with_name("character-rules.json"), encoding="utf-8") as source:
            settings = json.load(source)["point_buy"]
        costs = {int(score): cost for score, cost in settings["costs"].items()}
        budget = settings["budget"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return missing, [f"购点配置无法加载：{exc}"], warnings
    base = generation.get("base")
    adjustments = generation.get("adjustments")
    final = draft.get("attributes")
    if not isinstance(base, dict):
        missing.append("attribute_generation.base（六项购点基础值）")
        base = {}
    if not isinstance(adjustments, dict):
        missing.append("attribute_generation.adjustments（六项加值，未加值填 0）")
        adjustments = {}
    if not isinstance(final, dict):
        final = {}
    spent = 0
    complete = True
    for name in ATTRIBUTES:
        initial = base.get(name)
        adjustment = adjustments.get(name)
        score = final.get(name)
        if initial is None:
            missing.append(f"attribute_generation.base.{name}")
            complete = False
        elif isinstance(initial, bool) or not isinstance(initial, int) or initial not in costs:
            invalid.append(f"购点基础属性 {name} 必须是配置中的整数（{min(costs)}–{max(costs)}）")
            complete = False
        else:
            spent += costs[initial]
        if adjustment is None:
            missing.append(f"attribute_generation.adjustments.{name}")
        elif isinstance(adjustment, bool) or not isinstance(adjustment, int):
            invalid.append(f"属性调整值 {name} 必须是整数")
        elif (isinstance(initial, int) and not isinstance(initial, bool) and initial in costs
              and isinstance(score, int) and not isinstance(score, bool)
              and score != initial + adjustment):
            invalid.append(f"属性 {name} 最终值应为基础值 {initial} + 调整值 {adjustment} = {initial + adjustment}，实际为 {score}")
    if complete:
        if spent > budget:
            invalid.append(f"购点消耗 {spent} 点，超过 {budget} 点预算")
        elif spent < budget:
            warnings.append(f"购点消耗 {spent} / {budget} 点，剩余 {budget - spent} 点")
    return missing, invalid, warnings
