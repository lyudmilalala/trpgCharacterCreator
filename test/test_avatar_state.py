"""Verify generated and user-supplied avatars in the actual draft store."""

import base64
import io
import json
import uuid

from PIL import Image
import pytest

from tools import avatar_tool
from tools.draft_tool import get_draft, update_draft


def _image_uri() -> str:
    """Create a test upload. Updated 2026-12-03. Input: none; output: PNG data URI string."""
    data = io.BytesIO()
    Image.new("RGB", (8, 6), "blue").save(data, format="PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode("ascii")


def test_existing_input_avatar_is_preserved(monkeypatch):
    """Keep an avatar supplied with the initial state. Updated 2026-12-03.

    Input: pytest monkeypatch fixture; output: None.
    """
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    avatar = _image_uri()
    update_draft.invoke({"patch_json": json.dumps({"set": {"identity": {"avatar": avatar}}})}, config=config)
    monkeypatch.setattr(avatar_tool, "_generate_avatar", lambda _: pytest.fail("existing avatar was replaced"))
    result = json.loads(avatar_tool.set_avatar.invoke({"appearance": "短发"}, config=config))
    assert result["ok"] and result["confirmed"] and result["source"] == "existing"
    assert json.loads(get_draft.invoke({}, config=config))["identity"]["avatar"] == avatar


def test_uploaded_data_uri_and_generated_context(monkeypatch):
    """Confirm an upload and use character context for generation. Updated 2026-12-03.

    Input: pytest monkeypatch fixture; output: None.
    """
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    state = {"identity": {"profession": "药剂师", "gender": "女", "age": 25}, "era": {"era": "1920年代"}}
    update_draft.invoke({"patch_json": json.dumps({"set": state}, ensure_ascii=False)}, config=config)
    upload = json.loads(avatar_tool.set_avatar.invoke({"appearance": "短发", "image_data": _image_uri()}, config=config))
    assert upload["ok"] and not upload["confirmed"] and upload["source"] == "uploaded"
    confirmed = json.loads(avatar_tool.set_avatar.invoke({"appearance": "短发", "confirm": True}, config=config))
    assert confirmed["confirmed"] and confirmed["source"] == "uploaded"
    state = json.loads(get_draft.invoke({}, config=config))
    assert state["identity"]["avatar"].startswith("data:image/jpeg;base64,")
    assert "pending_avatar" not in state["identity"]

    other = {"configurable": {"thread_id": str(uuid.uuid4())}}
    update_draft.invoke({"patch_json": json.dumps({"set": state}, ensure_ascii=False)}, config=other)
    update_draft.invoke({"patch_json": json.dumps({"unset": ["identity.avatar"]})}, config=other)
    seen = []
    monkeypatch.setattr(avatar_tool, "_generate_avatar", lambda text: (seen.append(text) or base64.b64decode(_image_uri().split(",")[1]), "png"))
    generated = json.loads(avatar_tool.set_avatar.invoke({"appearance": "短发"}, config=other))
    assert generated["ok"] and generated["source"] == "generated"
    assert all(part in seen[0] for part in ("短发", "药剂师", "25", "1920年代"))


def test_uploaded_url_replaces_pending_image(monkeypatch):
    """Prefer a newly supplied upload over an older pending image. Updated 2026-12-03.

    Input: pytest monkeypatch fixture; output: None.
    """
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    old = _image_uri()
    update_draft.invoke({"patch_json": json.dumps({"set": {"identity": {"pending_avatar": old}}})}, config=config)
    requested = []
    monkeypatch.setattr(avatar_tool, "_download", lambda url: requested.append(url) or base64.b64decode(old.split(",")[1]))
    result = json.loads(avatar_tool.set_avatar.invoke({"appearance": "短发", "image_url": "https://example.com/avatar.png", "confirm": True}, config=config))
    assert result["ok"] and result["source"] == "uploaded" and result["confirmed"]
    assert requested == ["https://example.com/avatar.png"]
    assert result["data_uri"].startswith("data:image/jpeg;base64,")
