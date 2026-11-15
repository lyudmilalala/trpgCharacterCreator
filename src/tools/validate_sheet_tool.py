"""校验工具 —— 按草稿 meta.ruleset 动态复用对应规则的权威校验器。

多规则版：根据草稿 meta.ruleset 从 shared/rules-registry.json 定位到
rules/<ruleset>/validate_sheet.py，再调用其 validate()。每个校验器只处理自己所属规则，
跨规则草稿会返回 invalid 拒绝（如用 CoC 草稿喂 DG 校验器会被拒）。
仅在 missing 与 invalid 均为空时才能导出（can_export=true）。
"""
from __future__ import annotations

import json

from langchain.tools import tool

from tools.authoritative import load_validator

_DEFAULT = "delta-green"


@tool
def validate_sheet(draft_json: str) -> str:
    """校验角色卡草稿（复用对应规则的权威 validate_sheet.py，按 meta.ruleset 自动选规则）。

    输入 draft_json: 角色卡草稿的 JSON 字符串（含 meta.ruleset 指明规则系统，如 delta-green / coc7）。
    输出: JSON 对象，包含:
      - ruleset: 识别的规则系统
      - missing:   缺失的必填项（列表）
      - invalid:   不合规项（列表，含跨规则误用、属性超界、非法取值、加点不足等）
      - warnings:  提醒项（列表）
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

    ruleset = str((draft.get("meta") or {}).get("ruleset") or "").strip() or _DEFAULT
    try:
        validator = load_validator(ruleset)
    except Exception as ex:  # noqa: BLE001
        return json.dumps({
            "ruleset": ruleset, "missing": [],
            "invalid": [f"规则系统「{ruleset}」无法加载校验器: {ex}"],
            "warnings": [], "can_export": False,
        }, ensure_ascii=False)

    result = validator.validate(draft)
    return json.dumps(result, ensure_ascii=False)