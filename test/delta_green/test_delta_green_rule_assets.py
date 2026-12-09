"""Check Delta Green's split option and character-rule assets."""

import copy
import json
import os
from pathlib import Path
import runpy
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("COZE_WORKSPACE_PATH", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
OPTIONS = json.loads((ROOT / "rules/delta-green/options.json").read_text(encoding="utf-8"))
RULES = json.loads((ROOT / "rules/delta-green/character-rules.json").read_text(encoding="utf-8"))
MODULE = runpy.run_path(str(ROOT / "rules/delta-green/validate_sheet.py"))


def test_rule_assets_are_separate_and_recombine():
    """Recombine restrictions without duplication. Updated 2026-12-09.

    Input: none; output: None.
    """
    assert "limits" not in OPTIONS and "extra_skill_points" not in OPTIONS
    assert all("occupational_fixed" not in p for p in OPTIONS["professions"])
    assert all(set(p) == {"name"} for p in OPTIONS["extra_skill_packages"])
    combined = MODULE["merge_options"](OPTIONS, RULES)
    doctor = next(p for p in combined["professions"] if p["name"] == "医生")
    assert doctor["optional_pick"] == RULES["professions"]["医生"]["optional_pick"]
    assert combined["extra_skill_points"]["count"] == 8


def test_invalid_rule_assets_fail_closed():
    """Reject missing profession or package rules. Updated 2026-12-09.

    Input: none; output: None.
    """
    broken = copy.deepcopy(RULES)
    broken["professions"].pop("医生")
    with pytest.raises(ValueError, match="职业"):
        MODULE["merge_options"](OPTIONS, broken)
    broken = copy.deepcopy(RULES)
    broken["extra_skill_packages"].pop(next(iter(broken["extra_skill_packages"])))
    with pytest.raises(ValueError, match="技能包"):
        MODULE["merge_options"](OPTIONS, broken)


def test_weapon_distances_use_numeric_meters():
    """Normalize range and radius without losing descriptions. Updated 2026-12-09.

    Input: none; output: None.
    """
    assert all("range" not in item and "radius" not in item for item in OPTIONS["weapons"])
    assert all(item["range_m"] is None or isinstance(item["range_m"], (int, float)) for item in OPTIONS["weapons"])
    assert any(item["range_m"] == 100000 for item in OPTIONS["weapons"])
    assert any(item["range_m"] is None and item["range_description"] == "空投" for item in OPTIONS["weapons"])
    assert any(item["radius_m"] == 3 and item["radius_description"] for item in OPTIONS["weapons"])


def test_agent_tools_expose_rules_and_existing_skill_data():
    """Read merged options and standalone rules via tools. Updated 2026-12-09.

    Input: none; output: None.
    """
    from tools.options_tool import init_skills, list_options
    rules = json.loads(list_options.invoke({"ruleset_id": "delta-green", "options_type": "character_rules"}))
    assert rules["ok"] and rules["data"]["professions"]["医生"]["optional_pick"] == 2
    skills = json.loads(init_skills.invoke({"ruleset_id": "delta-green", "profession": "医生"}))
    assert skills["ok"] and skills["optional_pick"] == 2


def test_profession_fixed_choice_is_enforced():
    """Require the chosen fixed skill and its configured value. Updated 2026-12-09.

    Input: none; output: None.
    """
    draft = json.loads((ROOT / "test/fixtures/delta-green.json").read_text(encoding="utf-8"))
    draft["identity"]["profession"] = "人类学家或历史学家"
    draft["profession"]["default_choices"] = []
    result = MODULE["validate"](draft)
    assert any("本职技能选择数量" in error for error in result["invalid"])
    draft["profession"]["default_choices"] = ["人类学"]
    result = MODULE["validate"](draft)
    assert not any("本职技能选择数量" in error for error in result["invalid"])
    assert any("人类学」至少应为 50" in error for error in result["invalid"])
