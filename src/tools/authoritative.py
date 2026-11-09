"""权威数据资产加载器（多规则感知）。

目录结构：
    assets/
      规则注册表.json          全局多规则入口（唯一，位于根）
      系统提示词.md            全局智能体人设（唯一，位于根）
      dice.py                 通用骰子（所有规则共用 d4/d6/d10/d20/d100/NdM/4D6去最低）
      delta_green/            delta-green 规则包（规则文件夹）
        delta_green_validator_sheet.py   校验逻辑（规则名前缀）
        可选项清单.json                  单一事实来源（规则数据）
        角色卡字段清单.md / 规则说明 / 角色卡草稿.json / character-sheet.html

说明：
- 骰子是**通用**能力，所有规则共用同一套固定骰型，故置于全局共享层（assets/dice.py），
  不归入任何单一规则文件夹。
- 校验逻辑与规则数据按规则分目录隔离（规则文件夹 + 规则名前缀），避免多规则互相污染。
- 工具通过「草稿 meta.ruleset → 本地注册表 → 查规则文件夹」动态解析数据包，
  任何规则数据都不在工具内硬编码，必须取自权威资产。
"""
from __future__ import annotations

import importlib.util
import json
import os
from typing import Any, Dict

_ASSET_DIR = os.path.join(os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects"), "assets")
_DEFAULT_RULESET = "delta-green"


def rule_folder(ruleset_id: str) -> str:
    """规则 id → 规则文件夹名（delta-green → delta_green）。"""
    return ruleset_id.replace("-", "_").replace(" ", "_")


def _rule_dir(ruleset_id: str) -> str:
    return os.path.join(_ASSET_DIR, rule_folder(ruleset_id))


def _load_module(ruleset_id: str, filename: str, module_name: str):
    path = os.path.join(_rule_dir(ruleset_id), filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载权威模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_MODULE_CACHE: Dict[str, Any] = {}


def _registry_entry(ruleset_id: str) -> Dict[str, Any]:
    reg = load_registry()
    entry = next((r for r in reg["rulesets"] if r["id"] == ruleset_id), None)
    if entry is None:
        raise ValueError(f"规则系统「{ruleset_id}」未登记于规则注册表")
    return entry


def _module_key(tag: str, ruleset_id: str) -> str:
    return f"{tag}#{ruleset_id}"


def _load_shared_module(filename: str, module_name: str):
    """从全局共享层（assets 根）加载模块（如通用骰子 dice.py）。"""
    path = os.path.join(_ASSET_DIR, filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载权威模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_dice(ruleset_id: str = _DEFAULT_RULESET) -> Any:
    """权威**通用**骰子模块（全局共享 assets/dice.py，所有规则共用同一套骰型）。"""
    key = "dice#shared"
    if key not in _MODULE_CACHE:
        _MODULE_CACHE[key] = _load_shared_module("dice.py", "auth_dice_shared")
    return _MODULE_CACHE[key]


def load_validator(ruleset_id: str = _DEFAULT_RULESET) -> Any:
    """权威校验模块（assets/<rule>/delta_green_validator_sheet.py）。"""
    key = _module_key("validator", ruleset_id)
    if key not in _MODULE_CACHE:
        _MODULE_CACHE[key] = _load_module(
            ruleset_id,
            f"{rule_folder(ruleset_id)}_validator_sheet.py",
            f"auth_validate_{rule_folder(ruleset_id)}",
        )
    return _MODULE_CACHE[key]


def _str(entry: Dict[str, Any], key: str) -> str:
    v = entry.get(key, "")
    return v if isinstance(v, str) else ""


def _load_json_from_rule(ruleset_id: str, filename: str) -> Dict[str, Any]:
    with open(os.path.join(_rule_dir(ruleset_id), filename), "r", encoding="utf-8") as f:
        return json.load(f)


def load_options(ruleset_id: str = _DEFAULT_RULESET) -> Dict[str, Any]:
    """可选项清单（单一事实来源），取自规则文件夹。"""
    entry = _registry_entry(ruleset_id)
    return _load_json_from_rule(ruleset_id, _str(entry, "options"))


def load_registry() -> Dict[str, Any]:
    """多规则注册表（全局唯一，位于 assets 根）。"""
    with open(os.path.join(_ASSET_DIR, "规则注册表.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def load_draft_template(ruleset_id: str = _DEFAULT_RULESET) -> Dict[str, Any]:
    """草稿模板，取自规则文件夹。"""
    entry = _registry_entry(ruleset_id)
    return _load_json_from_rule(ruleset_id, _str(entry, "draft_template"))


def read_card_html(ruleset_id: str = _DEFAULT_RULESET) -> str:
    """读取权威角色卡 HTML 版式（character-sheet.html，原样返回）。"""
    with open(os.path.join(_rule_dir(ruleset_id), "character-sheet.html"), "r", encoding="utf-8") as f:
        return f.read()


def read_system_prompt() -> str:
    """全局智能体人设（系统提示词.md 全文）。"""
    with open(os.path.join(_ASSET_DIR, "系统提示词.md"), "r", encoding="utf-8") as f:
        return f.read()