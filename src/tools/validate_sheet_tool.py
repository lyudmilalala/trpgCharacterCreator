"""校验工具 —— 直接复用权威 assets/validate_sheet.py 的校验逻辑。

多规则版：validate() 内部先读草稿 meta.ruleset → 查规则注册表 → 动态加载对应规则数据包，
仅在 missing 与 invalid 均为空时才能导出（can_export=true）。
"""
from __future__ import annotations

import json

from langchain.tools import tool

from tools.authoritative import load_validator

_validator = load_validator()


@tool
def validate_sheet(draft_json: str) -> str:
    """校验角色卡草稿（复用权威 validate_sheet.py）。

    输入 draft_json: 角色卡草稿的 JSON 字符串（含 meta.ruleset 指明规则系统）。
    输出: JSON 对象，包含:
      - ruleset: 识别的规则系统
      - missing:   缺失的必填项（列表）
      - invalid:   不合规项（列表，如属性超界、非法取值、加点不足、关系数不符等）
      - warnings:  提醒项（列表，如职业不在官方表内等）
      - can_export: 布尔值。仅当 missing 与 invalid 均为空时才为 true，否则绝不允许导出。
    """
    try:
        draft = json.loads(draft_json)
        if not isinstance(draft, dict):
            return json.dumps({
                "ruleset": None, "missing": ["草稿必须是 JSON 对象"],
                "invalid": [], "warnings": [], "can_export": False,
            }, ensure_ascii=False)
    except Exception as ex:  # noqa: BLE001
        return json.dumps({
            "ruleset": None, "missing": [f"草稿 JSON 解析失败: {ex}"],
            "invalid": [], "warnings": [], "can_export": False,
        }, ensure_ascii=False)
    result = _validator.validate(draft)
    return json.dumps(result, ensure_ascii=False)