"""Exercise export gates and fallback behavior without cloud services."""

import base64
import importlib.util
import io
import json
import sys
import types
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def exporter(monkeypatch):
    """Load export tool with isolated service dependencies. Updated 2026-12-01.

    Args: monkeypatch (pytest fixture): module isolation. Returns: loaded module.
    """
    lc = types.ModuleType("langchain")
    lc_tools = types.ModuleType("langchain.tools")
    lc_tools.tool = lambda fn: fn
    core = types.ModuleType("langchain_core")
    runnables = types.ModuleType("langchain_core.runnables")
    runnables.RunnableConfig = dict
    auth = types.ModuleType("tools.authoritative")
    for name in ("get_template_path", "load_filler", "load_options", "load_registry", "load_validator"):
        setattr(auth, name, lambda *args: None)
    drafts = types.ModuleType("tools.draft_tool")
    drafts.get_draft_store = lambda: None
    drafts.read_draft = lambda *args: None
    for name, module in (("langchain", lc), ("langchain.tools", lc_tools),
                         ("langchain_core", core), ("langchain_core.runnables", runnables),
                         ("tools.authoritative", auth), ("tools.draft_tool", drafts)):
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("export_safety_under_test", ROOT / "src/tools/export_sheet_tool.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "load_validator", lambda _: types.SimpleNamespace(validate=lambda draft: {"can_export": True}))
    monkeypatch.setattr(module, "load_options", lambda _: {})
    monkeypatch.setattr(module, "_upload_xlsx", lambda *args: json.dumps({"ok": True, "url": "test"}))
    return module


def test_mothership_avatar_is_embedded(exporter, tmp_path):
    """Embed the avatar in the actual Mothership sheet. Updated 2026-12-01.

    Args: exporter (module), tmp_path (Path): isolated test inputs. Returns: None.
    """
    path = tmp_path / "sheet.xlsx"
    workbook = Workbook()
    workbook.active.title = "角色档案"
    workbook.save(path)
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(buffer, format="PNG")
    avatar = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    exporter._embed_avatar(str(path), "mothership", {"identity": {"avatar": avatar}})
    images = load_workbook(path)["角色档案"]._images
    assert len(images) == 1
    assert (images[0].anchor._from.col, images[0].anchor._from.row) == (14, 2)


def test_pending_avatar_blocks_export(exporter):
    """Reject pending replacements even with an older avatar. Updated 2026-12-01.

    Args: exporter (module): isolated tool. Returns: None.
    """
    result = json.loads(exporter.export_sheet(json.dumps({"identity": {"avatar": "old", "pending_avatar": "new"}})))
    assert not result["ok"]
    assert "头像" in result["error"]


def test_invalid_avatar_is_not_silently_ignored(exporter):
    """Reject invalid avatar data. Updated 2026-12-03. Input: exporter fixture; output: None."""
    with pytest.raises(ValueError, match="头像"):
        exporter._embed_avatar("unused.xlsx", "coc7", {"identity": {"avatar": "https://example.com/avatar.png"}})
    with pytest.raises(ValueError, match="头像"):
        exporter._embed_avatar("unused.xlsx", "coc7", {"identity": {"avatar": "data:image/png;base64,AAAA"}})


def test_rectangular_upload_keeps_aspect_ratio(exporter, tmp_path):
    """Fit a non-square upload without distortion. Updated 2026-12-03. Inputs: fixtures; output: None."""
    path = tmp_path / "portrait.xlsx"
    workbook = Workbook()
    workbook.active.title = "角色档案"
    workbook.save(path)
    raw = io.BytesIO()
    Image.new("RGB", (8, 6), "blue").save(raw, format="PNG")
    avatar = "data:image/png;base64," + base64.b64encode(raw.getvalue()).decode("ascii")
    assert exporter._embed_avatar(str(path), "mothership", {"identity": {"avatar": avatar}})
    saved = load_workbook(path)
    try:
        size = saved["角色档案"]._images[0].anchor.ext
        assert abs(size.cx / size.cy - 8 / 6) < 0.02
    finally:
        saved.close()


def test_missing_template_configuration_is_explicit_fallback(exporter, monkeypatch):
    """Mark generic output when template configuration is absent. Updated 2026-12-01.

    Args: exporter (module), monkeypatch (fixture): stubs. Returns: None.
    """
    monkeypatch.setattr(exporter, "load_registry", lambda: {"rulesets": [{"id": "dnd5e", "filler": "filler.py"}]})
    result = json.loads(exporter.export_sheet(json.dumps({"meta": {"ruleset": "dnd5e"}})))
    assert result["ok"] and result["fallback"] and result["warning"]


def test_filler_exception_is_error(exporter, monkeypatch):
    """Do not hide a filler failure behind generic output. Updated 2026-12-01.

    Args: exporter (module), monkeypatch (fixture): stubs. Returns: None.
    """
    monkeypatch.setattr(exporter, "load_registry", lambda: {"rulesets": [{"id": "dnd5e", "template_file": "template", "filler": "filler"}]})
    monkeypatch.setattr(exporter, "get_template_path", lambda _: "template")
    monkeypatch.setattr(exporter.os.path, "isfile", lambda _: True)
    def fail(*args):
        """Raise a filler failure. Updated 2026-12-01. Args: arbitrary. Returns: never."""
        raise RuntimeError("filler failed")
    monkeypatch.setattr(exporter, "load_filler", lambda _: types.SimpleNamespace(fill_sheet=fail))
    result = json.loads(exporter.export_sheet(json.dumps({"meta": {"ruleset": "dnd5e"}})))
    assert not result["ok"] and "filler failed" in result["error"]
    assert "fallback" not in result


def test_successful_filler_uploads_formal_workbook(exporter, monkeypatch, tmp_path):
    """Return the normal upload result when filling succeeds. Updated 2026-12-01.

    Args: exporter (module), monkeypatch (fixture), tmp_path (Path). Returns: None.
    """
    template = tmp_path / "template.xlsx"
    filler_path = tmp_path / "filler.py"
    Workbook().save(template)
    filler_path.touch()
    monkeypatch.setenv("COZE_WORKSPACE_PATH", str(tmp_path))
    monkeypatch.setattr(exporter, "load_registry", lambda: {"rulesets": [{"id": "dnd5e", "template_file": "template.xlsx", "filler": "filler.py"}]})
    monkeypatch.setattr(exporter, "get_template_path", lambda _: str(template))
    monkeypatch.setattr(exporter.tempfile, "gettempdir", lambda: str(tmp_path))
    def fill(template_path, draft, output):
        """Write a valid workbook. Updated 2026-12-01. Args: paths and draft. Returns: None."""
        Workbook().save(output)
    monkeypatch.setattr(exporter, "load_filler", lambda _: types.SimpleNamespace(fill_sheet=fill))
    result = json.loads(exporter.export_sheet(json.dumps({"meta": {"ruleset": "dnd5e"}})))
    assert result["ok"] and result["url"] == "test" and "fallback" not in result
    assert result["avatar_embedded"] is False and result["avatar_warning"]
