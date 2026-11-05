"""权威数据资产加载器。

统一从 assets/ 加载本次挂载的权威文件，供骰子/校验/导出工具复用：
- dice.py            → 骰子逻辑（真实随机）
- validate_sheet.py  → 校验逻辑（多规则版：meta.ruleset → 注册表 → 动态加载数据包）
- 可选项清单.json     → 单一事实来源
- 规则注册表.json     → 多规则入口
- 角色卡草稿.json     → 草稿模板
- character-sheet.html → 角色卡版式（导出渲染基底）

任何规则数据都不得在工具内硬编码，必须取自这些权威资产。
"""
from __future__ import annotations

import importlib.util
import json
import os
from typing import Any, Dict

_ASSET_DIR = os.path.join(os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects"), "assets")


def _load_module(filename: str, module_name: str):
    path = os.path.join(_ASSET_DIR, filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载权威模块：{path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_MODULE_CACHE: Dict[str, Any] = {}


def load_dice() -> Any:
    """权威骰子模块（assets/dice.py）。"""
    if "dice" not in _MODULE_CACHE:
        _MODULE_CACHE["dice"] = _load_module("dice.py", "auth_dice")
    return _MODULE_CACHE["dice"]


def load_validator() -> Any:
    """权威校验模块（assets/validate_sheet.py）。"""
    if "validate" not in _MODULE_CACHE:
        _MODULE_CACHE["validate"] = _load_module("validate_sheet.py", "auth_validate")
    return _MODULE_CACHE["validate"]


def _load_json(name: str) -> Dict[str, Any]:
    with open(os.path.join(_ASSET_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def load_options() -> Dict[str, Any]:
    """可选项清单（单一事实来源）。"""
    return _load_json("可选项清单.json")


def load_registry() -> Dict[str, Any]:
    """多规则注册表。"""
    return _load_json("规则注册表.json")


def load_draft_template() -> Dict[str, Any]:
    """草稿模板。"""
    return _load_json("角色卡草稿.json")


def read_card_html() -> str:
    """读取权威角色卡 HTML 版式（character-sheet.html，原样返回）。"""
    with open(os.path.join(_ASSET_DIR, "character-sheet.html"), "r", encoding="utf-8") as f:
        return f.read()