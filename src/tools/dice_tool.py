"""骰子工具：真实随机掷骰（铁律③）。

支持：
- 关键字 "attributes"：一次掷出 6 项基础属性（STR/CON/DEX/INT/POW/CHA），每项 4D6 去最低取和。
- 通用 NdM 表达式：如 "2d6"、"1d100"、"3d6+2"、"4d6dl"(drop lowest)。
- 多个表达式可用英文逗号分隔，逐个掷出并返回结果。

使用 secrets.SystemRandom 基于操作系统熵源，保证结果真实随机，不依赖、也不接受任何预设/编造值。
"""
from __future__ import annotations

import json
import random
import re
from typing import List, Optional

from langchain.tools import tool

_rng = random.SystemRandom()

_ATTR_ORDER = ["STR", "CON", "DEX", "INT", "POW", "CHA"]

# NdM[算子][修饰]；算子: dl(去最低) / dh(去最高) / kh(保最高) / kl(保最低)
_DICE_RE = re.compile(
    r"^(?P<n>\d{1,2})d(?P<m>\d{1,4})(?P<op>dl|dh|kh|kl)?(?P<mod>[+-]\d{1,3})?$",
    re.IGNORECASE,
)


def _roll_one_die(sides: int) -> int:
    return _rng.randint(1, sides)


def _roll_group(n: int, sides: int, op: Optional[str]) -> dict:
    """掷 n 个 dSides，按算子处理，返回 rolls / kept / dropped / total。"""
    rolls = [_roll_one_die(sides) for _ in range(n)]
    kept = list(rolls)
    dropped: List[int] = []
    if op:
        norm = op.lower()
        if norm in ("dl", "kh"):  # 去最低 / 保最高 → 丢掉最小的一个
            idx = min(range(len(kept)), key=lambda i: kept[i])
        elif norm in ("dh", "kl"):  # 去最高 / 保最低 → 丢掉最大的一个
            idx = max(range(len(kept)), key=lambda i: kept[i])
        else:
            idx = None
        if idx is not None and len(kept) > 1:
            dropped.append(kept.pop(idx))
    total = sum(kept)
    return {"rolls": rolls, "kept": kept, "dropped": dropped, "total": total}


def _parse_single(expr: str) -> dict:
    m = _DICE_RE.match(expr.strip())
    if not m:
        raise ValueError(
            f"无法识别的掷骰表达式：{expr!r}。合法形式示例：2d6、1d100、3d6+2、4d6dl。"
        )
    n = int(m.group("n"))
    sides = int(m.group("m"))
    if n < 1 or n > 100:
        raise ValueError(f"骰子数量需在 1..100 之间：{expr!r}")
    if sides < 2 or sides > 1000:
        raise ValueError(f"骰子面数需在 2..1000 之间：{expr!r}")
    op = m.group("op")
    mod = int(m.group("mod")) if m.group("mod") else 0
    res = _roll_group(n, sides, op)
    res["expr"] = expr.strip()
    res["modifier"] = mod
    res["total"] = res["total"] + mod
    return res


@tool
def roll(expr: str) -> str:
    """真实随机掷骰（铁律③/铁律③禁止编造骰点）。

    Args:
        expr: 掷骰表达式。可用值：
            - "attributes"：\u4e00次掷出 6 项基础属性 STR/CON/DEX/INT/POW/CHA，每项 4D6 去最低取和（结果即 3..18 的属性值）。
            - 通用 NdM：如 "2d6"、"1d100"、"3d6+2"、"4d6dl"（dl=去最低，dh=去最高，kh=保最高，kl=保最低）。
            - 多个表达式用英文逗号分隔，如 "2d6, 1d100"。

    Returns:
        JSON 字符串：{'results': [...], 'attribute_rolls': {STR:.., ...}（当按 attributes）。每个结果含 expr/rolls/kept/dropped/total。
    """
    raw = (expr or "").strip()
    out: dict = {"results": [], "attribute_rolls": {}}
    if raw.lower() == "attributes":
        for attr in _ATTR_ORDER:
            res = _roll_group(4, 6, "dl")
            out["results"].append(
                {"expr": f"{attr}: 4d6dl", "attribute": attr, **{k: res[k] for k in ("rolls", "kept", "dropped", "total")}}
            )
            out["attribute_rolls"][attr] = res["total"]
        return json.dumps(out, ensure_ascii=False)
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if not parts:
        raise ValueError("掷骰表达式不能为空。例如：attributes、2d6、1d100。")
    for p in parts:
        out["results"].append(_parse_single(p))
    return json.dumps(out, ensure_ascii=False)