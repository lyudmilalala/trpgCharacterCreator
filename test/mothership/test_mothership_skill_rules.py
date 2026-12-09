"""Exercise Mothership skill paths, class grants, and tool integration."""

import copy
import json
import os
from pathlib import Path
import runpy
import sys
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("COZE_WORKSPACE_PATH", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
VALIDATE = runpy.run_path(str(ROOT / "rules/mothership/validate_sheet.py"))["validate"]
FIXTURE = json.loads((ROOT / "test/fixtures/mothership.json").read_text(encoding="utf-8"))
OPTIONS = json.loads((ROOT / "rules/mothership/options.json").read_text(encoding="utf-8"))
TREE = json.loads((ROOT / "rules/mothership/skill-tree.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("prerequisite", ["运动", "外环门道", "军事训练"])
def test_any_single_prerequisite_allows_expert(prerequisite):
    """Accept each alternative prerequisite. Updated 2026-12-09.

    Input: trained skill name (str); output: None.
    """
    draft = copy.deepcopy(FIXTURE)
    draft["identity"]["class"] = "技工"
    draft["skills"] = {"trained": ["工业装备", "零重力", prerequisite], "expert": ["近身搏斗"], "master": []}
    result = VALIDATE(draft)
    assert result["can_export"], result


def test_missing_prerequisite_is_invalid():
    """Reject an expert without a predecessor. Updated 2026-12-09. Input: none; output: None."""
    draft = copy.deepcopy(FIXTURE)
    draft["identity"]["class"] = "仿生人"
    draft["skills"] = {"trained": ["语言学", "计算机", "数学"], "expert": ["近身搏斗"], "master": []}
    result = VALIDATE(draft)
    assert not result["can_export"]
    assert any("近身搏斗」缺少前置" in item for item in result["invalid"])


@pytest.mark.parametrize("trained,expert", [("动物学", "病理学"), ("植物学", "病理学"), ("动物学", "战地医疗")])
def test_scientist_path_requires_only_one_edge_per_level(trained, expert):
    """Accept complete alternate scientist paths. Updated 2026-12-09.

    Inputs: trained and expert names (str); output: None.
    """
    draft = copy.deepcopy(FIXTURE)
    draft["skills"] = {"trained": [trained, "语言学"], "expert": [expert], "master": ["手术"]}
    assert VALIDATE(draft)["can_export"]


def test_master_requires_expert_and_class_counts():
    """Reject broken paths and excess class grants. Updated 2026-12-09. Input: none; output: None."""
    draft = copy.deepcopy(FIXTURE)
    draft["skills"]["expert"] = ["心理学"]
    assert any("手术」缺少前置" in error for error in VALIDATE(draft)["invalid"])
    draft = copy.deepcopy(FIXTURE)
    draft["skills"]["trained"].append("运动")
    assert any("技能数量" in error for error in VALIDATE(draft)["invalid"])


def test_reject_wrong_level_and_repeated_skill():
    """Reject duplicated and misclassified selected skills. Updated 2026-12-09.

    Input: none; output: None.
    """
    draft = copy.deepcopy(FIXTURE)
    draft["skills"]["trained"] += ["病理学", "动物学"]
    result = VALIDATE(draft)
    assert any("受训技能「病理学」不在" in item for item in result["invalid"])
    assert any("受训技能存在重复" in item for item in result["invalid"])


def test_class_fixed_skills_and_alternative_choices():
    """Require fixed grants and accept a trained-only alternative. Updated 2026-12-09.

    Input: none; output: None.
    """
    draft = copy.deepcopy(FIXTURE)
    draft["identity"]["class"] = "陆战队员"
    draft["skills"] = {"trained": ["军事训练", "运动", "动物学", "植物学"], "expert": [], "master": []}
    assert VALIDATE(draft)["can_export"]
    draft["skills"]["trained"].remove("运动")
    assert any("固定技能" in item for item in VALIDATE(draft)["missing"])


@pytest.mark.parametrize("class_name,trained,expert", [
    ("陆战队员", ["军事训练", "运动"], ["近身搏斗"]),
    ("仿生人", ["语言学", "计算机", "数学"], ["物理学"]),
    ("技工", ["工业装备", "零重力", "数学"], ["物理学"]),
])
def test_class_skill_grants(class_name, trained, expert):
    """Accept valid class-specific grants. Updated 2026-12-09.

    Inputs: class name, trained and expert lists; output: None.
    """
    draft = copy.deepcopy(FIXTURE)
    draft["identity"]["class"] = class_name
    draft["skills"] = {"trained": trained, "expert": expert, "master": []}
    result = VALIDATE(draft)
    assert result["can_export"], result


def test_tree_levels_are_unique_and_all_edges_are_adjacent():
    """Verify tree references and unique levels. Updated 2026-12-09. Input: none; output: None."""
    trained, expert, master = (set(OPTIONS["skills"][level]) for level in ("受训", "专家", "大师"))
    assert not (trained & expert or trained & master or expert & master)
    levels = (("trained", trained), ("expert", expert), ("master", master))
    for index, (key, current) in enumerate(levels):
        assert set(TREE[key]) == current
        for name, node in TREE[key].items():
            for field, neighbor in (("prerequisites", index - 1), ("postrequisites", index + 1)):
                refs = node[field]
                assert len(refs) == len(set(refs))
                if 0 <= neighbor < len(levels):
                    assert set(refs) <= levels[neighbor][1]
                    reverse = "postrequisites" if field == "prerequisites" else "prerequisites"
                    assert all(name in TREE[levels[neighbor][0]][ref][reverse] for ref in refs)
                else:
                    assert not refs
                if field == "prerequisites" and index:
                    assert refs


def test_asymmetric_tree_is_rejected(monkeypatch):
    """Reject mismatched forward and reverse edges. Updated 2026-12-09.

    Input: pytest monkeypatch fixture; output: None.
    """
    validate_module = VALIDATE.__globals__
    rules, tree = validate_module["_load_skill_rules"]()
    tree["trained"]["运动"]["postrequisites"].remove("近身搏斗")
    monkeypatch.setitem(validate_module, "_load_skill_rules", lambda: (rules, tree))
    result = VALIDATE(FIXTURE)
    assert not result["can_export"]
    assert any("双向关系不一致" in item for item in result["invalid"])


def test_duplicate_tree_keys_are_rejected():
    """Reject repeated JSON object keys before they can be lost. Updated 2026-12-09.

    Input: none; output: None.
    """
    unique_object = runpy.run_path(str(ROOT / "rules/mothership/validate_sheet.py"))["_unique_object"]
    with pytest.raises(ValueError, match="duplicate"):
        json.loads('{"expert": {"x": [], "x": []}}', object_pairs_hook=unique_object)


def test_reextract_preserves_options_and_locales():
    """Verify generated options and localized range names. Updated 2026-12-09.

    Input: none; output: None.
    """
    extractor = runpy.run_path(str(ROOT / "tools/extract/mothership/extract_mothership.py"))["extract"]
    assert extractor(str(next((ROOT / "raw/mothership").glob("*.xlsx")))) == OPTIONS
    languages = [json.loads((ROOT / "rules/mothership/locales" / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("zh-CN", "en")]
    assert set(languages[0]["range_bands"]) == set(languages[1]["range_bands"]) == {"adjacent", "close", "long", "extreme"}
    assert all(item["range_band"] in {*languages[0]["range_bands"], None} for item in OPTIONS["weapons"])


def test_prices_and_oxygen_have_separate_numeric_units():
    """Check normalized values and per-unit prices. Updated 2026-12-09.

    Input: none; output: None.
    """
    for category in ("weapons", "armors", "equipment"):
        assert all(type(item["cost_cr"]) is int and "cost" not in item for item in OPTIONS[category])
    all_items = [item for category in ("weapons", "armors", "equipment") for item in OPTIONS[category]]
    assert any(item["cost_cr"] == 4500 for item in all_items)
    assert any(item["cost_cr"] == 1500 for item in all_items)
    assert any(item["cost_cr"] == 400 and item.get("cost_per") == "piece" for item in all_items)
    assert any(item["cost_cr"] == 1000 and item.get("cost_per") == "portion" for item in all_items)
    assert any(item["cost_cr"] == 0 for item in all_items)
    assert all("oxygen" not in item and (item["oxygen_hours"] is None or type(item["oxygen_hours"]) is int) for item in OPTIONS["armors"])


@pytest.mark.parametrize("value", ["1kcr (2000cr)", "unknown", "0.1cr"])
def test_invalid_cost_is_not_silently_guessed(value):
    """Reject ambiguous and conflicting prices. Updated 2026-12-09.

    Input: source price string; output: None.
    """
    normalize = runpy.run_path(str(ROOT / "tools/extract/mothership/extract_mothership.py"))["_normalize_cost"]
    with pytest.raises(ValueError):
        normalize({"name": "test", "cost": value})


def test_export_marks_canonical_hacking_skill(tmp_path):
    """Map the canonical skill to its workbook cell. Updated 2026-12-09.

    Input: pytest tmp_path (Path); output: None.
    """
    from openpyxl import load_workbook
    draft = copy.deepcopy(FIXTURE)
    draft["identity"]["class"] = "仿生人"
    draft["skills"] = {"trained": ["语言学", "计算机", "数学"], "expert": ["骇入"], "master": []}
    assert VALIDATE(draft)["can_export"]
    filler = runpy.run_path(str(ROOT / "tools/fill/mothership/fill_mothership.py"))["fill_sheet"]
    output = tmp_path / "hacking.xlsx"
    filler(str(next((ROOT / "raw/mothership").glob("*.xlsx"))), draft, str(output))
    wb = load_workbook(output)
    try:
        assert wb["角色档案"]["L19"].value == "☑"
    finally:
        wb.close()


def test_agent_tools_reject_invalid_path_and_expose_tree():
    """Check the actual agent tools. Updated 2026-12-09. Input: none; output: None."""
    from tools.draft_tool import update_draft
    from tools.options_tool import list_options
    from tools.validate_sheet_tool import validate_sheet
    draft = copy.deepcopy(FIXTURE)
    draft["skills"]["expert"] = []
    config = {"configurable": {"thread_id": "ms-test-" + uuid.uuid4().hex}}
    update_draft.invoke({"patch_json": json.dumps({"set": draft}, ensure_ascii=False)}, config=config)
    result = json.loads(validate_sheet.invoke({}, config=config))
    assert not result["can_export"]
    assert any("手术」缺少前置" in item for item in result["invalid"])
    tree = json.loads(list_options.invoke({"ruleset_id": "mothership", "options_type": "skill_tree"}))
    assert tree["ok"] and tree["data"]["master"]["手术"]["prerequisites"] == ["病理学", "战地医疗"]
    assert "手术" in tree["data"]["expert"]["病理学"]["postrequisites"]
    en = json.loads(list_options.invoke({"ruleset_id": "mothership", "options_type": "range_bands", "locale": "en"}))
    zh = json.loads(list_options.invoke({"ruleset_id": "mothership", "options_type": "range_bands", "locale": "zh-CN"}))
    assert en["data"]["close"]["label"] == "Close Range"
    assert zh["data"]["close"]["label"] == "临近"
    weapons = json.loads(list_options.invoke({"ruleset_id": "mothership", "options_type": "weapons"}))
    grenade = next(item for item in weapons["items"] if item["name"] == "破片手雷")
    assert grenade["cost_cr"] == 400 and grenade["cost_per"] == "piece"
    assert grenade["range_band"] == "close"
