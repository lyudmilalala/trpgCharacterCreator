"""角色卡草稿硬状态：存储、工具与校验（P0/P1 稳固版）。

设计要点（与 MVP 的区别）
------------------------
1. 权威源唯一：草稿只存在 LangGraph BaseStore（per-thread namespace=("trpg","draft")，
   key=thread_id），不再写入 AgentState.draft，消除双真相。
2. 可插拔后端：代码只依赖 BaseStore 接口。项目当前用 InMemoryStore（与整体单实例
   内存 checkpointer 一致）；未来接外部持久化后端（S3/DB）只需替换 get_draft_store 的实现。
3. 原子性：同进程内 read-modify-write 用线程锁保护，防止并发请求读到中间态。
4. 规则切换：set.meta.ruleset 与旧值不同（或显式 reset:true）时自动重建草稿，
   避免跨规则脏数据残留。
5. 保存前初校验：草稿含 meta.ruleset 时，保存前用该规则的校验器跑轻量检查，
   只报 invalid/warnings（不报 missing），错误前移到保存那一刻。
6. 摘要回显：update_draft 回显「变更键 + 规则切换提示 + 初校验结果」，不回显全文，
   避免刷爆消息窗口；需要全文时用 get_draft。
"""
import json
import threading
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

# 草稿存储命名空间（规则类别, 类型）
_NS: tuple[str, str] = ("trpg", "draft")

# 同进程内存实现；如需跨实例，替换为外部 BaseStore 实现并保证 get_draft_store 返回之
_DEFAULT_STORE = InMemoryStore()
_STORE_LOCK = threading.Lock()


def get_draft_store() -> BaseStore:
    """返回草稿存储单例（可插拔：未来替换外部后端只改这里）。"""
    return _DEFAULT_STORE


def read_draft(store: BaseStore, thread_id: str) -> dict:
    """读取会话草稿；不存在返回 {}。"""
    item = store.get(_NS, thread_id)
    if item is None:
        return {}
    value = item.value
    return value if isinstance(value, dict) else {}


def write_draft(store: BaseStore, thread_id: str, draft: dict) -> None:
    """写入会话草稿（整体覆盖）。"""
    store.put(_NS, thread_id, draft)


# ---------------------------------------------------------------------------
# 纯函数：patch 应用（不触碰 store，便于单测）
# ---------------------------------------------------------------------------

def _deep_merge(base: dict, patch: dict) -> dict:
    """递归深合并：dict 逐层合并，非 dict / list 整体覆盖。"""
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return patch
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out.get(k), v)
        else:
            out[k] = v
    return out


def _unset_path(obj: dict, path: str) -> dict:
    """按点路径删除键，如 'skills.驾驶'。"""
    parts = [p for p in str(path).split(".") if p]
    if not parts:
        return obj
    cur = obj
    for p in parts[:-1]:
        if isinstance(cur, dict) and p in cur and isinstance(cur[p], dict):
            cur = cur[p]
        else:
            return obj
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)
    return obj


def _op_form(patch: dict) -> bool:
    """是否为操作形态（set/unset），而非整卡。"""
    return isinstance(patch, dict) and ("set" in patch or "unset" in patch)


def _patch_ruleset(patch: dict):
    """从 patch 中读取新规则 id（操作形态的 set.meta.ruleset 或整卡 meta.ruleset）。"""
    if not isinstance(patch, dict):
        return None
    if _op_form(patch):
        meta = (patch.get("set") or {}).get("meta")
        if isinstance(meta, dict):
            return meta.get("ruleset") or meta.get("規則")
        return None
    meta = patch.get("meta")
    if isinstance(meta, dict):
        return meta.get("ruleset") or meta.get("規則")
    return None


def apply_draft_patch(draft: dict, patch: dict) -> dict:
    """把补丁应用到草稿，返回新草稿（不修改入参）。

    patch 支持三种形态：
      - 操作形态 {"set": {...}, "unset": ["path", ...]}
        set 为递归深合并；unset 用点路径删除。
      - 整卡形态：任意不含 set/unset 的对象 → 与旧草稿深合并（可覆盖/清字段）。
    reset / 规则切换由 update_draft 在调用本函数前选择 base，本函数只做合并语义。
    """
    base = json.loads(json.dumps(draft)) if isinstance(draft, dict) else {}
    if not isinstance(patch, dict):
        return base
    if _op_form(patch):
        out = base
        for k, v in (patch.get("set") or {}).items():
            out = _deep_merge(out, {k: v})
        for path in (patch.get("unset") or []):
            out = _unset_path(out, path)
        return out
    # 整卡形态：以传入对象为准整体替换（避免旧字段残留）
    return json.loads(json.dumps(patch))


def merge_draft(old: dict, new: dict) -> dict:
    """兼容别名：reducer 语义（保留供测试/文档，agent 已不再用图状态草稿）。"""
    if new is None:
        return old or {}
    return apply_draft_patch(old or {}, new)


# ---------------------------------------------------------------------------
# 保存前初校验（轻量：只报 invalid / warnings，不报 missing）
# ---------------------------------------------------------------------------

def _light_validate(draft: dict) -> list[str]:
    ruleset = (draft.get("meta") or {}).get("ruleset")
    if not ruleset:
        return []
    try:
        from tools.authoritative import load_validator
        validator = load_validator(ruleset)
        res = validator.validate(draft)
    except Exception as e:  # noqa: BLE001 - 初校验失败不应阻断保存
        return [f"初校验跳过（{type(e).__name__}: {e}）"]
    out: list[str] = []
    for it in (res.get("invalid") or [])[:8]:
        out.append("问题：" + str(it))
    for it in (res.get("warnings") or [])[:8]:
        out.append("提示：" + str(it))
    return out


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

@tool
def update_draft(patch_json: str, config: RunnableConfig) -> str:
    """把本轮确认的角色卡事实增量保存到草稿硬状态。

    何时调用：玩家确认基础属性、选择职业/技能/装备、修改任何数值后，且在进入下一步
    或导出前，都应调用本工具把最新事实固化。

    patch_json 三选一：
      1. {"set": {"attributes": {"STR": 14}, "identity": {"profession": "考古学家"}}}
         —— 增量深合并；同键覆盖。
      2. {"unset": ["skills.驾驶"]}  用点路径删除某个字段。
      3. 整卡对象 {"meta": {...}, "attributes": {...}} —— 与草稿整体合并。
    若 set.meta.ruleset 与当前草稿规则不同（或显式加 "reset": true），
    会自动重建草稿（清空旧规则字段后应用本次 patch），避免跨规则脏数据。

    返回：保存摘要（变更键、规则切换提示、保存前初校验的 invalid/warnings），
    不回显全文；需要查看完整草稿时调用 get_draft。
    """
    tid = ((config or {}).get("configurable") or {}).get("thread_id") or "default"
    try:
        patch = json.loads(patch_json)
    except json.JSONDecodeError as e:
        return f"草稿保存失败：patch_json 不是合法 JSON（{e}）。请重试。"
    if not isinstance(patch, dict):
        return "草稿保存失败：patch_json 必须是 JSON 对象（{\"set\": {...}} / {\"unset\": [...]} / 整卡）。"

    store = get_draft_store()
    with _STORE_LOCK:  # 同进程内 read-modify-write 原子
        cur = read_draft(store, tid)
        switched = False
        base = cur
        new_ruleset = _patch_ruleset(patch)
        old_ruleset = (cur.get("meta") or {}).get("ruleset") if isinstance(cur, dict) else None
        if patch.get("reset") is True or (new_ruleset and old_ruleset and old_ruleset != new_ruleset):
            base = {} if patch.get("reset") is True else {"meta": dict(cur.get("meta", {}))}
            switched = True
        merged = apply_draft_patch(base, patch)
        write_draft(store, tid, merged)

    warn_lines = _light_validate(merged)
    changed = []
    if _op_form(patch):
        changed = list((patch.get("set") or {}).keys()) + [f"unset:{p}" for p in (patch.get("unset") or [])]
    else:
        changed = list((merged or {}).keys())

    lines = ["草稿已保存（摘要；完整草稿用 get_draft 查看）"]
    if switched:
        lines.append(f"检测到规则切换/重置，已按本次 patch 重建草稿（旧规则字段已清空）。")
    lines.append("本次变更：" + (", ".join(changed) if changed else "（无显式字段变更）"))
    if warn_lines:
        lines.append("保存前初校验：")
        lines += ["  " + w for w in warn_lines]
    return "\n".join(lines)


@tool
def get_draft(config: RunnableConfig) -> str:
    """读取当前会话的角色卡草稿全文（JSON）。未保存时返回提示。"""
    tid = ((config or {}).get("configurable") or {}).get("thread_id") or "default"
    d = read_draft(get_draft_store(), tid)
    if not d:
        return "当前会话还没有草稿。请先用 update_draft 保存建卡进度。"
    return json.dumps(d, ensure_ascii=False, indent=2)