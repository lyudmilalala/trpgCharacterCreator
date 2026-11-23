"""角色卡草稿硬状态工具 —— 提供会话级结构化草稿的读写，让草稿成为程序可读的硬状态。

设计背景：
- LangGraph 1.0 中 create_agent 的模型节点只把 messages 喂给模型；若草稿只存在于对话文本中，
  长流程（40 条消息滑动窗口）会把早期确定的事实截掉，且 validate/export 只能靠模型"凭记忆
  转写 JSON"，这是最容易出错的环节。
- 本模块提供 thread_id 维度的草稿存储（_DRAFT_STORE）作为工具读写通道，同时通过
  Command(update={"draft": ...}) 把草稿快照同步进 AgentState.draft 随检查点持久化。
- update_draft 返回合并后的完整草稿回显，作为后续 validate/export 勾稽的权威事实源。
"""
from __future__ import annotations

import json
from typing import Annotated, Any

from langchain.tools import InjectedToolCallId, tool
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

# 会话级草稿存储：thread_id -> dict（同一场会话内为唯一权威草稿）
_DRAFT_STORE: dict[str, dict] = {}
_DEFAULT_THREAD = "default"


def get_thread_draft(thread_id: str | None) -> dict:
    """读取指定会话的草稿（不存在时返回空草稿，不抛异常）。"""
    return dict(_DRAFT_STORE.get(thread_id or _DEFAULT_THREAD, {}))


def set_thread_draft(thread_id: str | None, draft: dict) -> None:
    """写回指定会话的草稿。"""
    _DRAFT_STORE[thread_id or _DEFAULT_THREAD] = dict(draft)


def _deep_merge(base: dict, patch: dict) -> dict:
    """递归深合并：dict 逐层合并，非 dict 与列表整体覆盖。"""
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _unset_path(obj: dict, path: str) -> dict:
    """按点路径删除键：'skills.驾驶' 删除 skills['驾驶']；路径不存在时保持原样。"""
    parts = [p for p in str(path).split(".") if p]
    if not parts:
        return obj
    cur = obj
    for p in parts[:-1]:
        if not isinstance(cur, dict) or p not in cur:
            return obj
        cur = cur[p]
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)
    return obj


def apply_draft_patch(draft: dict | None, patch: dict | None) -> dict:
    """把规范化补丁应用到草稿，返回新草稿（不改入参）。

    支持两种形态：
      - 操作形态：{"set": {k: v, ...}, "unset": ["path.to.key", ...]}
        set 做递归深合并（已有 dict 子键合并、非 dict 整体覆盖）；unset 用点路径删除。
      - 整卡形态：对象里既没有 set 也没有 unset 键 → 整体替换。
    非法输入（非 dict 的 patch）原样返回，不抛异常。
    """
    base = json.loads(json.dumps(draft)) if isinstance(draft, dict) else {}
    if not isinstance(patch, dict):
        return base
    if "set" in patch or "unset" in patch:
        out = base
        for k, v in (patch.get("set") or {}).items():
            out = _deep_merge(out, {k: v}) if isinstance(v, dict) else {**out, k: v}
        for path in (patch.get("unset") or []):
            out = _unset_path(out, path)
        return out
    return _deep_merge({}, patch)


def merge_draft(old: Any, new: Any) -> dict:
    """AgentState.draft 字段的 reducer：new 为操作形态或整卡形态时合并/替换。"""
    if new is None:
        return old or {}
    return apply_draft_patch(old or {}, new)


def _extract_thread_id(config: RunnableConfig | None) -> str:
    if config:
        return str(((config.get("configurable") or {}).get("thread_id")) or _DEFAULT_THREAD)
    return _DEFAULT_THREAD


@tool
def update_draft(
    patch_json: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    config: RunnableConfig = None,
) -> Command:
    """把本轮新确定的角色卡事实增量写入草稿硬状态（会话级草稿存储 + 图状态快照）。

    patch_json 支持两种 JSON 形态：
      1) 操作形态（推荐，增量）：
         {"set": {"attributes": {"STR": 14}, "identity": {"name": "张三"}}, "unset": ["skills.闪避"]}
         —— set 会递归合并进现有草稿（已有 dict 子键合并、非 dict 整体覆盖）；unset 按点路径删除。
      2) 整卡形态：直接传整个草稿对象（不含 set/unset 键）→ 整体替换草稿。

    工具返回「合并后的完整草稿 JSON（权威回显）」。使用守则：玩家确认任何新数值
    （属性/职业/技能/装备/衍生/背景）后、进入下一步之前；导出前必须再次调用本工具，
    确保最新事实已固化。validate_sheet / export_sheet 的 draft_json 参数留空时，
    会自动使用最近一次本工具保存的草稿。
    """
    try:
        patch = json.loads(patch_json)
        if not isinstance(patch, dict):
            raise ValueError("patch 必须是 JSON 对象")
    except Exception as e:  # noqa: BLE001
        return Command(update={"messages": [ToolMessage(
            content=f"update_draft 参数解析失败（{e}），草稿未更新；请传入合法 JSON。",
            tool_call_id=tool_call_id)]})

    tid = _extract_thread_id(config)
    current = get_thread_draft(tid)
    merged = apply_draft_patch(current, patch)
    set_thread_draft(tid, merged)
    echo = json.dumps(merged, ensure_ascii=False, indent=2)
    return Command(update={
        "draft": merged,
        "messages": [ToolMessage(
            content=f"草稿已保存（会话 {tid}）。当前草稿（权威版本）：\n{echo}",
            tool_call_id=tool_call_id)],
    })


@tool
def get_draft(config: RunnableConfig = None) -> str:
    """返回当前会话已保存的角色卡草稿 JSON（与 update_draft 同一份硬状态）。

    用于模型核对当前已确定的事实；尚未保存任何内容时返回空草稿说明。
    """
    tid = _extract_thread_id(config)
    draft = get_thread_draft(tid)
    if not draft:
        return json.dumps(
            {"draft_empty": True, "note": "当前会话还没有保存任何草稿；请先用 update_draft 固化已确定的事实。"},
            ensure_ascii=False)
    return json.dumps(draft, ensure_ascii=False)