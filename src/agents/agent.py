import json
import os
from typing import Annotated, NotRequired

from coze_coding_utils.runtime_ctx.context import default_headers
from langchain.agents import create_agent
from langchain_core.messages import AnyMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import MessagesState
from langgraph.graph.message import add_messages

from storage.memory.memory_saver import get_memory_saver
from tools.dice_tool import roll
from tools.draft_tool import get_draft, merge_draft, update_draft
from tools.export_sheet_tool import export_sheet
from tools.validate_sheet_tool import validate_sheet
from tools.options_tool import list_options, resolve_choice, init_skills
from tools.avatar_tool import set_avatar
from tools.derive_tool import derive_stats

LLM_CONFIG = "config/agent_llm_config.json"

# 短期记忆：默认保留最近 20 轮对话（40 条消息）
MAX_MESSAGES = 40


def _windowed_messages(old, new):
    """滑动窗口：只保留最近 MAX_MESSAGES 条消息"""
    return add_messages(old, new)[-MAX_MESSAGES:]  # type: ignore


def _load_persona(workspace_path: str) -> str:
    """读取多规则人设全文 shared/system-prompt.md 作为 system_prompt；缺失时回退到配置文件 sp。"""
    persona_path = os.path.join(workspace_path, "shared", "system-prompt.md")
    if os.path.exists(persona_path):
        with open(persona_path, "r", encoding="utf-8") as f:
            text = f.read().strip()
        if text:
            return text
    with open(os.path.join(workspace_path, LLM_CONFIG), "r", encoding="utf-8") as f:
        return (json.load(f) or {}).get("sp", "")


class AgentState(MessagesState):
    messages: Annotated[list[AnyMessage], _windowed_messages]
    # 角色卡草稿硬状态：update_draft 工具写入、随检查点持久化（reducer 由 draft_tool.merge_draft 提供）
    draft: NotRequired[Annotated[dict, merge_draft]]


def build_agent(ctx=None):
    workspace_path = os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects")
    config_path = os.path.join(workspace_path, LLM_CONFIG)
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    api_key = os.getenv("COZE_WORKLOAD_IDENTITY_API_KEY")
    base_url = os.getenv("COZE_INTEGRATION_MODEL_BASE_URL")

    # 人设全文取自权威多规则资产 shared/system-prompt.md（推荐实现 Agent 采用其全文作为 system_prompt）
    persona = _load_persona(workspace_path)

    llm = ChatOpenAI(
        model=cfg["config"].get("model"),
        api_key=api_key,
        base_url=base_url,
        temperature=cfg["config"].get("temperature", 0.7),
        streaming=True,
        timeout=cfg["config"].get("timeout", 600),
        extra_body={"thinking": {"type": cfg["config"].get("thinking", "disabled")}},
        default_headers=default_headers(ctx) if ctx else {},
    )

    return create_agent(
        model=llm,
        system_prompt=persona,
        tools=[roll, list_options, resolve_choice, init_skills, derive_stats, set_avatar,
               update_draft, get_draft, validate_sheet, export_sheet],
        checkpointer=get_memory_saver(),
        state_schema=AgentState,
    )