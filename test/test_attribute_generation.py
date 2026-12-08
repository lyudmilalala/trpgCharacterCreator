"""Regression checks for attribute generation methods."""

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("COZE_WORKSPACE_PATH", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tools.dice_tool import _roll_attributes_for_ruleset


class AttributeGenerationTests(unittest.TestCase):
    """Check generated scores, dice details, and allocation guidance."""

    def test_dnd_methods(self):
        """Check D&D methods; updated 2026-12-01; input: self; output: None."""
        result = _roll_attributes_for_ruleset("dnd5e", "roll")
        self.assertEqual(len(result["values"]), 6)
        for value, detail in zip(result["values"], result["details"]):
            self.assertEqual(len(detail["dropped_dice"]), 1)
            self.assertEqual(value, sum(detail["kept"]))
        self.assertEqual(_roll_attributes_for_ruleset("dnd5e", "standard_array")["values"], [15, 14, 13, 12, 10, 8])
        buy = _roll_attributes_for_ruleset("dnd5e", "point_buy")
        self.assertEqual(buy["total"], 27)
        self.assertEqual(buy["costs"], {"8": 0, "9": 1, "10": 2, "11": 3, "12": 4, "13": 5, "14": 7, "15": 9})

    def test_mothership_roll(self):
        """Check four independent rolls; updated 2026-12-01; input: self; output: None."""
        result = _roll_attributes_for_ruleset("mothership", "roll")
        self.assertEqual(len(result["details"]), 4)
        for value, detail in zip(result["values"], result["details"]):
            self.assertEqual(value, sum(detail["all_dice"]) + 20)
            self.assertTrue(22 <= value <= 40)

    def test_unknown_method_rejected(self):
        """Reject unknown methods; updated 2026-12-01; input: self; output: None."""
        with self.assertRaises(ValueError):
            _roll_attributes_for_ruleset("dnd5e", "unknown")
