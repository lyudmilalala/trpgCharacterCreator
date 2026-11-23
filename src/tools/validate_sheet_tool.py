"""校验工具 —— 按草稿 meta.ruleset 动态复用对应规则的权威校验器。

多规则版：根据草稿 meta.ruleset 从 shared/rules-registry.json 定位到
rules/<ruleset>/validate_sheet.py，再调用其 validate()。每个校验器只处理自己所属规则，
跨规则草稿会返回 invalid 拒绝（如用 CoC 草稿喂 DG 校验器会被拒）。
仅在 missing 与 invalid 均为空时才能导出（can_export=true）。

草稿来源：draft_json 留空时，自动使用 update_draft 保存的会话级草稿硬状态
（避免模型凭记忆转写 JSON，保证以 update_draft 回显的权威版本为准）。
"""
from __future__ import annotations

import json

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig

from tools.authoritative import load_validator
from tools.draft_tool import get_draft_store, read_draft

_DEFAULT = "delta-green"


def _payload(ruleset=None, missing=None, invalid=None, warnings=None, can_export=False):
    return json.dumps({
        "ruleset": ruleset, "missing": missing or [],
        "invalid": invalid or [], "warnings": warnings or [], "can_export": can_export,
    }, ensure_ascii=False)


@tool
def validate_sheet(draft_json: str = "", config: RunnableConfig = None) -> str:
    """校验角色卡草稿（复用对应规则的权威 validate_sheet.py，按 meta.ruleset 自动选规则）。

    输入 draft_json: 角色卡草稿的 JSON 字符串（含 meta.ruleset 指明规则系统，如 delta-green / coc7）。
        也可留空：此时自动使用最近一次 update_draft 保存的会话级草稿（推荐，杜绝凭记忆拼接）。
    输出: JSON 对象，包含:
      - ruleset: 识别的规则系统
      - missing:   缺失的必填项（列表）
      - invalid:   不合规项（列表，含跨规则误用、属性超界、非法取值、加点不足等）
      - warnings:  提醒项（列表）
      - can_export: 布尔值。仅当 missing 与 invalid 均为空时才为 true，否则绝不允许导出。
    """
    if not draft_json or not str(draft_json).strip():
        tid = ((config.get("configurable") or {}).get("thread_id") if config else None)
        stored = read_draft(get_draft_store(), tid or "default")
        if not stored:
            return _payload(None, missing=["草稿为空：尚未通过 update_draft 保存任何草稿，请先固化事实后重试。"])
        draft_json = json.dumps(stored, ensure_ascii=False)

    try:
        draft = json.loads(draft_json)
        if not isinstance(draft, dict):
            return _payload(None, missing=["草稿必须是 JSON 对象"])
    except Exception as ex:  # noqa: BLE001
        return _payload(None, missing=[f"草稿 JSON 解析失败: {ex}"])

    ruleset = str((draft.get("meta") or {}).get("ruleset") or "").strip() or _DEFAULT
    try:
        validator = load_validator(ruleset)
    except Exception as ex:  # noqa: BLE001
        return _payload(ruleset, invalid=[f"规则系统「{ruleset}」无法加载校验器: {ex}"])

    result = validator.validate(draft)
    return json.dumps(result, ensure_ascii=False)