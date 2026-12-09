"""Test D&D option and character rule asset integration."""

import copy
import json
import os
from pathlib import Path
import runpy
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("COZE_WORKSPACE_PATH", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
OPTIONS = json.loads((ROOT / "rules/dnd5e/options.json").read_text(encoding="utf-8"))
RULES = json.loads((ROOT / "rules/dnd5e/character-rules.json").read_text(encoding="utf-8"))
MOD = runpy.run_path(str(ROOT / "rules/dnd5e/validate_sheet.py"))


def test_rules_are_separate_and_recombine():
    """Join class and race restrictions. Updated 2026-12-09.

    Input: none; output: None.
    """
    assert all("subclasses" not in item for item in OPTIONS["classes"])
    assert all("subraces" not in item for item in OPTIONS["races"])
    merged = MOD["merge_options"](OPTIONS, RULES)
    assert all("subclasses" in item and "hit_die" in item for item in merged["classes"])
    broken = copy.deepcopy(RULES)
    broken["classes"].pop(next(iter(broken["classes"])))
    with pytest.raises(ValueError):
        MOD["merge_options"](OPTIONS, broken)


def test_agent_tools_use_point_buy_config():
    """Expose rules and configured point-buy costs. Updated 2026-12-09.

    Input: none; output: None.
    """
    from tools.options_tool import list_options
    from tools.dice_tool import roll_attributes
    rules = json.loads(list_options.invoke({"ruleset_id": "dnd5e", "options_type": "character_rules"}))
    assert rules["ok"] and rules["data"]["point_buy"]["budget"] == 27
    result = json.loads(roll_attributes.invoke({"ruleset_id": "dnd5e", "method_key": "point_buy"}))
    assert result["total"] == RULES["point_buy"]["budget"]
    assert result["costs"] == RULES["point_buy"]["costs"]


def test_extractor_reproduces_split_options():
    """Re-extract option data without overwriting rules. Updated 2026-12-09.

    Input: none; output: None.
    """
    extractor = runpy.run_path(str(ROOT / "tools/extract/dnd5e/extract_dnd5e.py"))
    assert extractor["compare"](extractor["extract"](), OPTIONS)


def test_spellcaster_limits_are_not_invented():
    """Warn rather than apply the same capacity to all casters. Updated 2026-12-09.

    Input: none; output: None.
    """
    draft = json.loads((ROOT / "test/fixtures/dnd5e.json").read_text(encoding="utf-8"))
    draft["identity"]["class"] = "术士"
    draft["identity"].pop("subclass", None)
    result = MOD["validate"](draft)
    assert any("尚未配置" in warning for warning in result["warnings"])
    assert not any("超出容量" in error for error in result["invalid"])
