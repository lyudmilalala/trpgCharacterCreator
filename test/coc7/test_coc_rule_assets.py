"""Test CoC option and character rule asset integration."""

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
OPTIONS = json.loads((ROOT / "rules/coc7/options.json").read_text(encoding="utf-8"))
RULES = json.loads((ROOT / "rules/coc7/character-rules.json").read_text(encoding="utf-8"))
MOD = runpy.run_path(str(ROOT / "rules/coc7/validate_sheet.py"))


def test_profession_options_and_rules_are_separate():
    """Join all profession restrictions without data loss. Updated 2026-12-09.

    Input: none; output: None.
    """
    assert len(OPTIONS["professions"]) == len(RULES["professions"]) == 224
    assert all("occupational_skills" not in p for p in OPTIONS["professions"])
    merged = MOD["merge_options"](OPTIONS, RULES)
    assert all(p["skill_points_terms"] and p["occupational_skills"] for p in merged["professions"])
    broken = copy.deepcopy(RULES)
    broken["professions"].pop(next(iter(broken["professions"])))
    with pytest.raises(ValueError):
        MOD["merge_options"](OPTIONS, broken)


def test_skill_formula_choices_are_evaluated():
    """Allow either configured attribute in a formula. Updated 2026-12-09.

    Input: none; output: None.
    """
    terms = [{"attributes": ["EDU"], "multiplier": 2}, {"attributes": ["STR", "DEX"], "multiplier": 2}]
    assert MOD["_formula_totals"](terms, {"EDU": 60, "STR": 50, "DEX": 70}) == {220, 260}
    assert MOD["parse_skill_formula"]("教育×2＋敏捷×2", {"EDU": 60, "DEX": 70}) == 260
    assert MOD["parse_skill_formula"]("教育×2＋力量或敏捷×2", {"EDU": 60, "STR": 50, "DEX": 70}) is None
    assert MOD["_formula_is_allowed"]("教育×2＋敏捷×2", terms)
    assert not MOD["_formula_is_allowed"]("智力×2＋敏捷×2", terms)


def test_items_keep_numeric_fields_and_source_meaning():
    """Check explicit units and preserve ambiguous source values. Updated 2026-12-09.

    Input: none; output: None.
    """
    bow = next(item for item in OPTIONS["weapons"] if item["name"] == "弓箭")
    assert bow["range_values"] == [30] and bow["range_unit"] == "yard"
    assert bow["price_1920s"] == 7 and bow["price_modern"] == 75
    assert "range" not in bow and "price" not in bow
    merged = MOD["merge_options"](OPTIONS, RULES)
    display = next(item for item in merged["weapons"] if item["name"] == "弓箭")
    assert display["range"] == "30码" and display["price"] == "7/75"
    assert any("price_description" in item for item in OPTIONS["weapons"])


def test_agent_can_retrieve_profession_rules():
    """Expose standalone rules to the agent. Updated 2026-12-09.

    Input: none; output: None.
    """
    from tools.options_tool import list_options
    result = json.loads(list_options.invoke({"ruleset_id": "coc7", "options_type": "character_rules"}))
    assert result["ok"] and len(result["data"]["professions"]) == 224
    weapons = json.loads(list_options.invoke({"ruleset_id": "coc7", "options_type": "weapons"}))
    bow = next(item for item in weapons["items"] if item["name"] == "弓箭")
    assert bow["range_values"] == [30] and bow["range_unit"] == "yard"
    assert bow["price_1920s"] == 7 and bow["price_modern"] == 75
