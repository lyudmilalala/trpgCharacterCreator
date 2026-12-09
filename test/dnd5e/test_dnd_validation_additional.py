"""Regression coverage for D&D validation and source provenance."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("dnd_validator", ROOT / "rules/dnd5e/validate_sheet.py")
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def test_unknown_optional_choices_warn_and_numbers_are_checked():
    """Reject unknown subclasses and malformed numeric inputs. Updated 2026-12-02.

    Args: none. Returns: None; assertions describe the contract.
    """
    options = VALIDATOR._load_options()
    draft = {
        "meta": {"ruleset": "dnd5e"},
        "identity": {"name": "test", "race": options["races"][0]["name"],
                     "class": options["classes"][0]["name"], "subclass": "not-in-data"},
        "attributes": {name: 10 for name in ("力量", "敏捷", "体质", "智力", "感知", "魅力")},
        "derived": {"hp": "bad", "ac": 10},
    }
    result = VALIDATOR.validate(draft)
    assert any("子职业" in item for item in result["invalid"])
    assert any("生命值" in item for item in result["invalid"])


def test_subclass_source_scope():
    """Check template membership and source gating. Updated 2026-12-02. Input: none; output: None."""
    draft = {"meta": {"ruleset": "dnd5e"}, "identity": {"name": "test", "player": "示例玩家", "race": "人类", "class": "游荡者", "subclass": "盗贼"}, "attributes": {key: 10 for key in ("力量", "敏捷", "体质", "智力", "感知", "魅力")}, "derived": {"hp": 8}}
    assert VALIDATOR.validate(draft)["can_export"]
    draft["meta"]["allowed_sources"] = []
    assert any("未开放" in item for item in VALIDATOR.validate(draft)["invalid"])
    draft["identity"]["subclass"] = "鬼魅"
    assert any("未开放" in item for item in VALIDATOR.validate(draft)["invalid"])
    draft["meta"]["allowed_sources"] = ["TCE"]
    assert VALIDATOR.validate(draft)["can_export"]


def test_unverified_sources_are_explicit():
    """Keep unverified provenance distinct from indexed records. Updated 2026-12-02.

    Args: none. Returns: None; assertions describe the contract.
    """
    options = json.loads((ROOT / "rules/dnd5e/options.json").read_text(encoding="utf-8"))
    for key in ("feats", "gifts"):
        assert options[key]
        assert any(item["source"] == "未知" for item in options[key])
    assert next(item for item in options["feats"] if item["name"] == "幸运")["source"] == "PHB 2024"
    assert next(item for item in options["gifts"] if item["name"] == "空洞者")["source"] == "EGtW"
