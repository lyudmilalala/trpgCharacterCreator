"""资产加载器：从 COZE_WORKSPACE_PATH 加载数据资产 JSON。
普通函数模块（非 @tool），供 validate_sheet / export_sheet 等工具复用。
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict

_ASSET_DIR = os.path.join(os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects"), "assets")


def _load_json(name: str) -> Dict[str, Any]:
    path = os.path.join(_ASSET_DIR, name)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_options() -> Dict[str, Any]:
    """可选项清单（唯一事实来源）。"""
    return _load_json("options-delta-green.json")


def load_registry() -> Dict[str, Any]:
    """多规则注册表。"""
    return _load_json("rules-registry.json")


def load_draft_template() -> Dict[str, Any]:
    """草稿结构模板。"""
    return _load_json("sheet-draft-template-delta-green.json")