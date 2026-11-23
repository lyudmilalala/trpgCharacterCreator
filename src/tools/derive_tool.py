"""衍生属性计算工具（多规则通用版）。

各规则在 options.json 的 `derived` 字段中声明衍生属性及其公式/查表规则。
本工具只负责读取并执行这些声明，不再硬编码任何规则公式。
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, Optional

from langchain.tools import tool
from tools.authoritative import load_options


# ---------------------------------------------------------------------------
# 轻量级公式引擎
# ---------------------------------------------------------------------------

_token_re = re.compile(r"(ceil|floor|round)|([A-Za-z_][A-Za-z0-9_]*)|(\d+)|([+\-*/()])")


def _parse_number_ranges(s: str) -> list[tuple[int, int]]:
    """解析 '2-64' / '65-84' / '125+' 等范围，返回 [(low, high), ...]。"""
    out = []
    for part in s.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            try:
                out.append((int(a), int(b)))
            except ValueError:
                continue
        elif part.endswith("+"):
            try:
                out.append((int(part[:-1]), 9999))
            except ValueError:
                continue
        else:
            try:
                n = int(part)
                out.append((n, n))
            except ValueError:
                continue
    return out


def _lookup_table(value: int, rows: list[dict], default: Any = None) -> Any:
    for r in rows:
        rng = r.get("range") or r.get("str_siz") or ""
        for low, high in _parse_number_ranges(rng):
            if low <= value <= high:
                return r
    return default


def _eval_formula(expr: str, ctx: dict) -> float:
    """计算只含变量、数字、+-*/()、ceil/floor/round 的表达式。"""
    if not expr or not expr.strip():
        return 0.0
    tokens = []
    for m in _token_re.finditer(expr.replace(" ", "")):
        if m.group(1):  # 函数
            tokens.append(m.group(1))
        elif m.group(2):  # 变量/标识符
            key = m.group(2)
            if key in ctx:
                tokens.append(str(ctx[key]))
            elif key in ("true", "false"):
                tokens.append("1" if key == "true" else "0")
            else:
                # 未知变量按 0 处理，避免公式直接报错阻断
                tokens.append("0")
        elif m.group(3):  # 数字
            tokens.append(m.group(3))
        elif m.group(4):  # 运算符
            tokens.append(m.group(4))
    # 直接 eval 已清洗过的数字/运算符/函数串（这里 ctx 已替换为数字字面量）
    safe_expr = "".join(tokens)
    safe_expr = safe_expr.replace("ceil(", "math.ceil(").replace("floor(", "math.floor(").replace("round(", "round(")
    try:
        return float(eval(safe_expr, {"math": math, "__builtins__": {}}, {}))  # noqa: S307
    except Exception as e:
        raise ValueError(f"公式「{expr}」计算失败（{safe_expr}）：{e}") from e


def _round_result(value: float, rule: str) -> int:
    if rule in ("ceil", "向上取整"):
        return math.ceil(value)
    if rule in ("floor", "向下取整"):
        return math.floor(value)
    if rule in ("round", "四舍五入"):
        return round(value)
    return int(value) if value == int(value) else value


def compute_derived_for_ruleset(ruleset_id: str, attributes: dict, extra: Optional[dict] = None) -> dict:
    """根据 options.json 的 derived 字段计算全部衍生属性。"""
    opt = load_options(ruleset_id)
    derived_cfg = opt.get("derived", {})
    if not derived_cfg:
        return {"ok": True, "derived": {}, "formulas": {}, "note": "该规则未配置自动衍生公式。"}

    ctx = {}
    if isinstance(attributes, dict):
        for k, v in attributes.items():
            try:
                ctx[k] = float(v)
            except (TypeError, ValueError):
                ctx[k] = v
    # 一些规则会用到额外变量
    if isinstance(extra, dict):
        ctx.update(extra)

    # 兼容中文变量名映射
    if "非自然知识技能等级" in ctx:
        ctx["unnatural_knowledge"] = ctx["非自然知识技能等级"]
    if "克苏鲁神话" in ctx:
        ctx["cthulhu_mythos"] = ctx["克苏鲁神话"]

    result = {}
    formulas = {}

    def _update_ctx(key: str, value):
        ctx[key] = value
        # 允许衍生项之间互相引用（如 BP = SAN-POW）
        ctx[key.lower()] = value
        ctx[key.upper()] = value

    for key, cfg in derived_cfg.items():
        if isinstance(cfg, dict):
            formula = cfg.get("formula")
            table = cfg.get("table")
            note = cfg.get("note", "")
            if table:
                # 查表
                lookup_expr = cfg.get("lookup_expr", "STR+SIZ")
                lookup_value = _eval_formula(lookup_expr, ctx)
                matched = _lookup_table(int(lookup_value), table)
                result[key] = matched
                formulas[key] = f"查表（{lookup_expr}={lookup_value}）"
                if note:
                    formulas[key] += f"；{note}"
            elif formula:
                try:
                    raw = _eval_formula(formula, ctx)
                    rounded = _round_result(raw, cfg.get("round", ""))
                    result[key] = rounded
                    _update_ctx(key, rounded)
                    formulas[key] = f"{cfg.get('name', key)} = {formula}"
                    if note:
                        formulas[key] += f"（{note}）"
                except Exception as e:
                    result[key] = None
                    formulas[key] = f"计算失败：{e}"
            else:
                result[key] = None
                formulas[key] = cfg.get("name", key)
        else:
            result[key] = cfg
            formulas[key] = str(cfg)

    # 统一键名为小写，方便通用层与测试断言
    result = {k.lower(): v for k, v in result.items()}
    formulas = {k.lower(): v for k, v in formulas.items()}
    return {"ok": True, "derived": result, "formulas": formulas}


@tool
def derive_stats(ruleset_id: str, attributes: dict, unnatural_knowledge: Optional[int] = None,
                 extra: Optional[dict] = None) -> str:
    """根据当前规则的 options.json 自动计算衍生属性。

    Args:
        ruleset_id: 规则标识（delta-green / coc7 / mothership / dnd5e）。
        attributes: 已确定的基础属性，如 {"STR":14, "CON":14, ...}。
        unnatural_knowledge: 非自然知识/克苏鲁神话等级（可选，影响理智上限）。
        extra: 其它公式中会用到的额外变量（可选）。

    Returns:
        JSON：ok=true 时含 derived / formulas / 缺省提示；
              该规则无衍生公式时返回 ok=true 但 derived 为空，并提示按规则书手动计算。
    """
    try:
        if not isinstance(attributes, dict):
            return json.dumps({"ok": False, "error": "attributes 必须是对象"}, ensure_ascii=False)

        extra_ctx = dict(extra) if extra else {}
        if unnatural_knowledge not in (None, ""):
            extra_ctx["unnatural_knowledge"] = int(unnatural_knowledge)
            extra_ctx["非自然知识技能等级"] = int(unnatural_knowledge)
            extra_ctx["克苏鲁神话"] = int(unnatural_knowledge)

        res = compute_derived_for_ruleset(ruleset_id, attributes, extra_ctx)
        res["ruleset_id"] = ruleset_id
        res["hint"] = "请把以上衍生值写入草稿 derived，并把结果主动展示给玩家核对。"
        return json.dumps(res, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"计算衍生属性失败：{e}"}, ensure_ascii=False)


def compute_derived(attrs: dict, unn=None) -> dict:
    """向后兼容旧测试与旧调用：默认按 delta-green 计算衍生属性。"""
    extra = {"unnatural_knowledge": int(unn) if unn not in (None, "") else None}
    derived = compute_derived_for_ruleset("delta-green", attrs, extra).get("derived", {})
    # 旧接口仅返回这 5 项，保持与历史测试严格一致
    return {k: derived.get(k) for k in ("hp", "wp", "san", "bp", "bond_value")}
