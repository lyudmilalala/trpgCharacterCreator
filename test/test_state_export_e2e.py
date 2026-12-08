"""Exercise full fixture states through the actual Agent draft and export tools."""

import base64
import io
import json
import os
from pathlib import Path
import sys
import uuid

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("COZE_WORKSPACE_PATH", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tools.draft_tool import get_draft, update_draft
from tools.export_sheet_tool import export_sheet
import tools.export_sheet_tool as export_module
from tools.validate_sheet_tool import validate_sheet


@pytest.mark.parametrize("ruleset", ["coc7", "delta-green", "mothership", "dnd5e"])
def test_fixture_round_trips_through_agent_store_and_export(ruleset, monkeypatch):
    """Validate and export stored JSON state. Updated 2026-12-02.

    Inputs: ruleset (str), pytest monkeypatch fixture. Output: None; asserts the complete tool path.
    """
    draft = json.loads((ROOT / "test" / "fixtures" / f"{ruleset}.json").read_text(encoding="utf-8"))
    filename = "chelsea-avatar.png" if ruleset == "coc7" else f"{ruleset}-avatar.png"
    raw = (ROOT / "test/fixtures/assets" / filename).read_bytes()
    # An uploaded or generated avatar can already be present in the initial state.
    draft.setdefault("identity", {})["avatar"] = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
    config = {"configurable": {"thread_id": f"fixture-{ruleset}-{uuid.uuid4()}"}}
    update_draft.invoke({"patch_json": json.dumps({"set": draft}, ensure_ascii=False)}, config=config)
    stored = json.loads(get_draft.invoke({}, config=config))
    assert stored == draft
    validation = json.loads(validate_sheet.invoke({}, config=config))
    assert validation["can_export"], validation

    # Only the external upload is replaced: validation and template filling stay real.
    uploaded = {}
    def capture(content, name, display_name):
        """Capture workbook bytes. Updated 2026-12-02. Inputs: bytes and two names; output: JSON string."""
        uploaded["content"] = content
        return json.dumps({"ok": True, "filename": display_name})
    monkeypatch.setattr(export_module, "_upload_xlsx", capture)
    outcome = json.loads(export_sheet.invoke({}, config=config))
    assert outcome.get("ok") and not outcome.get("fallback") and outcome.get("avatar_embedded"), outcome
    wb = load_workbook(io.BytesIO(uploaded["content"]), data_only=False)
    try:
        sheet, cell = {"coc7": ("人物卡", "B3"), "delta-green": ("人物卡", "E3"),
                       "mothership": ("角色档案", "C4"), "dnd5e": ("主要", "B3")}[ruleset]
        if ruleset == "delta-green":
            assert wb[sheet][cell].value == draft["identity"]["player"]
            assert draft["identity"]["name"] in wb[sheet]["B2"].value
        else:
            assert wb[sheet][cell].value == draft["identity"]["name"]
        anchor = {"coc7": (37, 1), "delta-green": (60, 1), "mothership": (14, 2), "dnd5e": (27, 2)}[ruleset]
        assert any((image.anchor._from.col, image.anchor._from.row) == anchor for image in wb[sheet]._images)
    finally:
        wb.close()


@pytest.mark.parametrize("ruleset", ["coc7", "delta-green", "mothership", "dnd5e"])
def test_missing_player_blocks_stored_export(ruleset, monkeypatch):
    """Block stored drafts without a player nickname. Updated 2026-12-03.

    Inputs: ruleset string and pytest monkeypatch fixture; output: None.
    """
    draft = json.loads((ROOT / "test" / "fixtures" / f"{ruleset}.json").read_text(encoding="utf-8"))
    draft["identity"].pop("player", None)
    config = {"configurable": {"thread_id": f"no-player-{ruleset}-{uuid.uuid4()}"}}
    update_draft.invoke({"patch_json": json.dumps({"set": draft}, ensure_ascii=False)}, config=config)
    result = json.loads(validate_sheet.invoke({}, config=config))
    assert not result["can_export"]
    assert any("玩家" in item or "identity.player" in item for item in result["missing"] + result["invalid"])
    monkeypatch.setattr(export_module, "_upload_xlsx", lambda *args: pytest.fail("invalid state reached upload"))
    assert not json.loads(export_sheet.invoke({}, config=config))["ok"]
