"""权威数据资产加载器（多规则感知，注册表驱动）。

新目录结构（v2，见 shared/rules-registry.json）：
    shared/
      rules-registry.json   全局多规则入口（唯一）
      system-prompt.md      全局智能体人设（唯一）
      dice.py               唯一一份通用骰子（所有规则共用）
    rules/
      <ruleset>/            规则专属目录（每套一个，互不引用）
        rules.md / options.json / fields.md / draft-template.json
        validate_sheet.py / character-sheet.html

说明：
- 骰子是**通用**能力，所有规则共用同一套固定骰型，故唯一放置在 shared/dice.py。
- 各类规则数据按 rules/<ruleset>/ 目录隔离，工具通过
  「草稿 meta.ruleset → shared/rules-registry.json → rules/<rule>/…」动态解析，
  任何规则数据都不在工具内硬编码，必须取自权威资产。
"""
from __future__ import annotations

import importlib.util
import json
import os
from typing import Any, Dict

_ROOT = os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects")
_SHARED_DIR = os.path.join(_ROOT, "shared")
_REGISTRY_PATH = os.path.join(_SHARED_DIR, "rules-registry.json")
_DEFAULT_RULESET = "delta-green"


def load_registry() -> Dict[str, Any]:
    """多规则注册表（全局唯一，位于 shared/）。"""
    with open(_REGISTRY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _registry_entry(ruleset_id: str) -> Dict[str, Any]:
    reg = load_registry()
    entry = next((r for r in reg["rulesets"] if r["id"] == ruleset_id), None)
    if entry is None:
        raise ValueError(f"规则系统「{ruleset_id}」未登记于规则注册表（shared/rules-registry.json）")
    if entry.get("status") != "available":
        raise ValueError(f"规则系统「{ruleset_id}」（{entry.get('name', '')}）数据包尚未接入")
    return entry


def _rule_dir(ruleset_id: str) -> str:
    return os.path.join(_ROOT, _registry_entry(ruleset_id)["dir"])


def _load_module(path: str, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载权威模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_shared_module(filename: str, module_name: str):
    """从全局共享层（shared/）加载模块（如唯一骰子 dice.py）。"""
    return _load_module(os.path.join(_SHARED_DIR, filename), module_name)


_MODULE_CACHE: Dict[str, Any] = {}


def _module_key(tag: str, ruleset_id: str) -> str:
    return f"{tag}#{ruleset_id}"


def load_dice(ruleset_id: str = _DEFAULT_RULESET) -> Any:
    """权威**通用**骰子模块（唯一一份 shared/dice.py，所有规则共用同一套骰型）。"""
    key = "dice#shared"
    if key not in _MODULE_CACHE:
        _MODULE_CACHE[key] = _load_shared_module("dice.py", "auth_dice_shared")
    return _MODULE_CACHE[key]


def load_validator(ruleset_id: str = _DEFAULT_RULESET) -> Any:
    """权威校验模块（rules/<ruleset>/validate_sheet.py）。"""
    key = _module_key("validator", ruleset_id)
    if key not in _MODULE_CACHE:
        entry = _registry_entry(ruleset_id)
        path = os.path.join(_rule_dir(ruleset_id), entry["validator"])
        _MODULE_CACHE[key] = _load_module(path, f"auth_validate_{ruleset_id.replace('-', '_')}")
    return _MODULE_CACHE[key]


def _str(entry: Dict[str, Any], key: str) -> str:
    v = entry.get(key, "")
    return v if isinstance(v, str) else ""


def _load_json_from_rule(ruleset_id: str, filename: str) -> Dict[str, Any]:
    with open(os.path.join(_rule_dir(ruleset_id), filename), "r", encoding="utf-8") as f:
        return json.load(f)


def load_options(ruleset_id: str = _DEFAULT_RULESET) -> Dict[str, Any]:
    """Load options and required runtime restrictions. Updated 2026-12-09.

    Input: registered ruleset ID (str); output: options dict.
    """
    entry = _registry_entry(ruleset_id)
    options = _load_json_from_rule(ruleset_id, _str(entry, "options"))
    if ruleset_id in ("delta-green", "coc7", "dnd5e"):
        return load_validator(ruleset_id).merge_options(options, load_character_rules(ruleset_id))
    return options


def load_character_rules(ruleset_id: str) -> Dict[str, Any]:
    """Load character restrictions. Updated 2026-12-09.

    Input: registered ruleset ID (str); output: character rules (dict).
    """
    return _load_json_from_rule(ruleset_id, "character-rules.json")


def load_skill_tree(ruleset_id: str) -> Dict[str, Any]:
    """Load the referenced skill tree. Updated 2026-12-09.

    Input: registered ruleset ID (str); output: skill tree (dict).
    """
    name = load_character_rules(ruleset_id)["skill_tree_file"]
    if os.path.basename(name) != name:
        raise ValueError("skill_tree_file must be a local filename")
    return _load_json_from_rule(ruleset_id, name)


def load_range_labels(ruleset_id: str, locale: str = "zh-CN") -> Dict[str, str]:
    """Load localized range labels. Updated 2026-12-09.

    Inputs: registered ruleset ID and locale strings; output: range label dict.
    """
    if locale not in ("zh-CN", "en"):
        raise ValueError(f"unsupported locale: {locale}")
    return _load_json_from_rule(ruleset_id, os.path.join("locales", f"{locale}.json"))["range_bands"]


def load_draft_template(ruleset_id: str = _DEFAULT_RULESET) -> Dict[str, Any]:
    """草稿模板，取自 rules/<ruleset>/。"""
    entry = _registry_entry(ruleset_id)
    return _load_json_from_rule(ruleset_id, _str(entry, "draft_template"))


def read_rule_doc(ruleset_id: str = _DEFAULT_RULESET) -> str:
    """读取规则数据字典 rules.md（原样返回）。"""
    entry = _registry_entry(ruleset_id)
    with open(os.path.join(_rule_dir(ruleset_id), _str(entry, "rules_doc")), "r", encoding="utf-8") as f:
        return f.read()


def read_fields(ruleset_id: str = _DEFAULT_RULESET) -> str:
    """读取字段清单 fields.md（原样返回）。"""
    entry = _registry_entry(ruleset_id)
    with open(os.path.join(_rule_dir(ruleset_id), _str(entry, "fields")), "r", encoding="utf-8") as f:
        return f.read()


def read_card_html(ruleset_id: str = _DEFAULT_RULESET) -> str:
    """读取对应规则的角色卡 HTML 版式（character-sheet.html，原样返回）。"""
    entry = _registry_entry(ruleset_id)
    with open(os.path.join(_rule_dir(ruleset_id), _str(entry, "sheet_html")), "r", encoding="utf-8") as f:
        return f.read()


def get_template_path(ruleset_id: str = _DEFAULT_RULESET) -> str:
    """返回 raw/<ruleset>/ 下的空白人物卡模板文件绝对路径（xlsx/ods）。"""
    entry = _registry_entry(ruleset_id)
    rel = _str(entry, "template_file")
    if not rel:
        raise ValueError(f"规则「{ruleset_id}」未在注册表配置 template_file")
    return os.path.join(_ROOT, rel)


def load_filler(ruleset_id: str = _DEFAULT_RULESET) -> Any:
    """加载对应规则的填卡脚本 tools/fill/<ruleset>/fill_<ruleset>.py。"""
    key = _module_key("filler", ruleset_id)
    if key not in _MODULE_CACHE:
        entry = _registry_entry(ruleset_id)
        rel = _str(entry, "filler")
        if not rel:
            raise ValueError(f"规则「{ruleset_id}」未在注册表配置 filler")
        path = os.path.join(_ROOT, rel)
        if not os.path.exists(path):
            raise FileNotFoundError(f"规则「{ruleset_id}」的填卡脚本不存在：{path}")
        _MODULE_CACHE[key] = _load_module(path, f"auth_fill_{ruleset_id.replace('-', '_')}")
    return _MODULE_CACHE[key]


def list_option_keys(ruleset_id: str = _DEFAULT_RULESET) -> list:
    """返回该规则 options.json 建议的可查询顶层键名列表（来自注册表 option_keys）。"""
    entry = _registry_entry(ruleset_id)
    keys = entry.get("option_keys") or []
    return list(keys)


def get_option_key_info(ruleset_id: str = _DEFAULT_RULESET) -> dict:
    """返回该规则 options.json 的顶层键名及其条目数摘要，供 list_options 使用。"""
    opt = load_options(ruleset_id)
    info = {}
    for k, v in opt.items():
        if isinstance(v, list):
            info[k] = {"type": "list", "count": len(v)}
        elif isinstance(v, dict):
            info[k] = {"type": "dict", "keys": list(v.keys())[:8]}
        else:
            info[k] = {"type": type(v).__name__}
    return info


def read_system_prompt() -> str:
    """全局智能体人设（shared/system-prompt.md 全文）。"""
    reg = load_registry()
    with open(os.path.join(_ROOT, reg["shared"]["system_prompt"]), "r", encoding="utf-8") as f:
        return f.read()


def list_rulesets() -> list:
    """已接入规则清单（供第 0 步向玩家展示）。"""
    return [r for r in load_registry().get("rulesets", []) if r.get("status") == "available"]
