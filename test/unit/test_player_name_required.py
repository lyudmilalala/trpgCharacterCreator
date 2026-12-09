"""Verify every ruleset requires an explicit player nickname."""

import copy
import json
from pathlib import Path
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("ruleset", ["coc7", "delta-green", "dnd5e", "mothership"])
def test_player_nickname_is_required(ruleset):
    """Reject missing, blank, and non-string player names. Updated 2026-12-03.

    Input: ruleset (str); output: None. Uses complete fixture states.
    """
    validator = runpy.run_path(str(ROOT / "rules" / ruleset / "validate_sheet.py"))["validate"]
    valid = json.loads((ROOT / "test" / "fixtures" / f"{ruleset}.json").read_text(encoding="utf-8"))
    assert validator(valid)["can_export"]
    for value in (None, "", "  \t  ", 42, [], {}):
        draft = copy.deepcopy(valid)
        draft["identity"]["player"] = value
        result = validator(draft)
        assert not result["can_export"]
        assert any("identity.player" in item for item in result["missing"] + result["invalid"])
    missing_key = copy.deepcopy(valid)
    del missing_key["identity"]["player"]
    assert not validator(missing_key)["can_export"]
