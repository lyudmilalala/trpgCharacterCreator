import json
import os
from typing import Annotated

from coze_coding_utils.runtime_ctx.context import default_headers
from langchain.agents import create_agent
from langchain_core.messages import AnyMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import MessagesState
from langgraph.graph.message import add_messages

from storage.memory.memory_saver import get_memory_saver
from tools.dice_tool import roll
from tools.draft_tool import get_draft, get_draft_store, update_draft
from tools.export_sheet_tool import export_sheet
from tools.validate_sheet_tool import validate_sheet
from tools.options_tool import list_options, resolve_choice, init_skills
from tools.avatar_tool import set_avatar
from tools.derive_tool import derive_stats

# 运行时真正注册给 create_agent 的工具清单。
# config/agent_llm_config.json 的 `tools` 字段应与此列表保持一致（由测试自动校验）。
REGISTERED_TOOLS = [
    roll,
    list_options,
    resolve_choice,
    init_skills,
    derive_stats,
    set_avatar,
    update_draft,
    get_draft,
    validate_sheet,
    export_sheet,
]

LLM_CONFIG = "config/agent_llm_config.json"

def _load_memory_window() -> int:
    """从 config/agent_llm_config.json 读取记忆窗口大小；缺省 40 条消息。"""
    workspace_path = os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects")
    config_path = os.path.join(workspace_path, LLM_CONFIG)
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        val = cfg.get("config", {}).get("memory_window", 40)
        return max(2, int(val))
    except Exception:
        return 40


# 短期记忆：保留最近 memory_window 条消息（默认 40）
MAX_MESSAGES = _load_memory_window()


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
        tools=REGISTERED_TOOLS,
        checkpointer=get_memory_saver(),
        state_schema=AgentState,
        store=get_draft_store(),  # 草稿硬状态（per-thread BaseStore，唯一权威源）
    )