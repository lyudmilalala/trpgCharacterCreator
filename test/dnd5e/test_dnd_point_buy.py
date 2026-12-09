"""Check point-buy accounting and compatibility with legacy drafts."""

import importlib.util
from pathlib import Path

_path = Path(__file__).resolve().parents[2] / "rules/dnd5e/point_buy.py"
_spec = importlib.util.spec_from_file_location("point_buy_under_test", _path)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)


def test_valid_point_buy_and_legacy():
    """Accept valid allocations and legacy drafts; updated 2026-12-02. Input: none; output: None."""
    names = _module.ATTRIBUTES
    base = dict(zip(names, (15, 14, 13, 12, 10, 8)))
    changes = dict.fromkeys(names, 0)
    changes["智力"] = 2
    final = {name: base[name] + changes[name] for name in names}
    assert _module.validate_point_buy({"attribute_generation": {"method": "point_buy", "base": base, "adjustments": changes}, "attributes": final}) == ([], [], [])
    assert _module.validate_point_buy({"attributes": final}) == ([], [], [])


def test_invalid_point_buy():
    """Reject overspending and inconsistent totals; updated 2026-12-02. Input: none; output: None."""
    names = _module.ATTRIBUTES
    base = dict.fromkeys(names, 15)
    changes = dict.fromkeys(names, 0)
    final = dict.fromkeys(names, 15)
    final["力量"] = 16
    missing, invalid, warnings = _module.validate_point_buy({"attribute_generation": {"method": "point_buy", "base": base, "adjustments": changes}, "attributes": final})
    assert not missing and not warnings
    assert any("超过" in message for message in invalid)
    assert any("力量" in message for message in invalid)


def test_missing_and_invalid_records():
    """Reject incomplete or malformed records; updated 2026-12-02. Input: none; output: None."""
    missing, invalid, _ = _module.validate_point_buy({"attribute_generation": {"method": "point_buy", "base": {"力量": True}, "adjustments": {}}, "attributes": {}})
    assert missing and invalid


def test_unspent_points_are_reported():
    """Report remaining points; updated 2026-12-02. Input: none; output: None."""
    base = dict.fromkeys(_module.ATTRIBUTES, 8)
    adjustments = dict.fromkeys(_module.ATTRIBUTES, 0)
    missing, invalid, warnings = _module.validate_point_buy({"attribute_generation": {"method": "point_buy", "base": base, "adjustments": adjustments}, "attributes": base})
    assert not missing and not invalid
    assert any("剩余 27" in message for message in warnings)


def test_main_validator_rejects_inconsistent_point_buy():
    """Check integration with export validation; updated 2026-12-02. Input: none; output: None."""
    path = _path.with_name("validate_sheet.py")
    spec = importlib.util.spec_from_file_location("dnd_validator_point_buy_test", path)
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    base = dict(zip(_module.ATTRIBUTES, (15, 14, 13, 12, 10, 8)))
    adjustments = dict.fromkeys(_module.ATTRIBUTES, 0)
    final = dict(base)
    final["力量"] = 16
    draft = {"meta": {"ruleset": "dnd5e"}, "identity": {"name": "Test", "race": "人类", "class": "战士"},
             "attributes": final, "derived": {"hp": 10},
             "attribute_generation": {"method": "point_buy", "base": base, "adjustments": adjustments}}
    result = validator.validate(draft)
    assert not result["can_export"]
    assert any("最终值" in item for item in result["invalid"])
