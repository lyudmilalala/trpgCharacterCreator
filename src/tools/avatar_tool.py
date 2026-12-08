"""头像工具。

照片/头像属于人物卡必填部分（外貌）。根据玩家输入得到头像：
1. 若玩家上传了图片：下载原图 → 居中正方形裁切 → 缩放为小尺寸（data URI 返回给 Agent 记入草稿 identity.avatar）；
2. 若玩家仅提供外貌描述：调用 image-generation 大模型按描述真实生成头像 → 居中正方形裁切 → data URI。

工具本身不 mock、不伪造：人脸/头像一律来自原图或真实模型生成结果。
"""
from __future__ import annotations

import base64
import io
import json
import re
import tempfile
from typing import Optional

import requests
from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from coze_coding_utils.log.write_log import request_context
from coze_coding_utils.runtime_ctx.context import new_context

from tools.authoritative import load_options

AVATAR_SIZE = 256


def _to_data_uri(raw: bytes, ext: str) -> str:
    mime = "image/png" if ext in ("png") else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def _crop_square(raw: bytes, size: int = AVATAR_SIZE):
    """居中正方形裁切 + 缩放，返回 (bytes, ext)。失败返回 (None, None)。"""
    try:
        from PIL import Image as PILImage
    except Exception:  # noqa: BLE001
        return None, None
    try:
        img = PILImage.open(io.BytesIO(raw))
        img.load()
        w, h = img.size
        side = min(w, h)
        left, top = (w - side) // 2, (h - side) // 2
        img = img.crop((left, top, left + side, top + side)).resize((size, size))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=90)
        return buf.getvalue(), "jpg"
    except Exception:  # noqa: BLE001
        return None, None


def _download(url: str, timeout: int = 30):
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    return resp.content


def _decode_image_data(image_data: str) -> bytes:
    """Decode a supplied image data URI. Updated 2026-12-03.

    Input: PNG or JPEG data URI (str). Output: image bytes; raises ValueError for invalid input.
    """
    match = re.fullmatch(r"data:image/(?:png|jpeg|jpg);base64,([A-Za-z0-9+/=]+)", image_data.strip(), re.IGNORECASE)
    if not match:
        raise ValueError("上传的头像必须是 PNG/JPEG data URI")
    raw = base64.b64decode(match.group(1), validate=True)
    if len(raw) > 10 * 1024 * 1024:
        raise ValueError("上传头像超过 10 MiB")
    return raw


def _portrait_description(appearance: str, draft: dict) -> str:
    """Combine visible character traits for generation. Updated 2026-12-03.

    Inputs: appearance (str) and draft (dict); output: description string.
    """
    identity = draft.get("identity") or {}
    era = draft.get("era") or {}
    parts = [appearance.strip()] if appearance and appearance.strip() else []
    for key, label in (("gender", "性别"), ("age", "年龄"), ("race", "种族"),
                       ("profession", "职业"), ("class", "职业")):
        value = identity.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            parts.append(f"{label}：{value}")
    period = era.get("era") if isinstance(era, dict) else era
    period = period or identity.get("era")
    if isinstance(period, str) and period.strip():
        parts.append(f"时代：{period}")
    return "；".join(parts)


def _generate_avatar(description: str):
    """根据外貌描述真实生成头像图片，返回 (bytes, 'png')。"""
    from coze_coding_dev_sdk import ImageGenerationClient

    ctx = request_context.get() or new_context(method="set_avatar")
    client = ImageGenerationClient(ctx=ctx)
    prompt = (
        f"半身人物头像照，证件照风格，写实，正面、中性背景；角色外貌：{description}。"
    )
    resp = client.generate(
        model="doubao-seedream-5-0-flash-260915",
        prompt=prompt,
        size="2K",
    )
    if not resp.success:
        raise RuntimeError("；".join(resp.error_messages or ["头像生成失败"]))
    urls = client.extract_urls(resp)
    if not urls:
        raise RuntimeError("头像生成成功但未返回图片地址")
    raw = _download(urls[0])
    return raw, "png"


@tool
def set_avatar(appearance: str, image_url: Optional[str] = None, confirm: bool = False,
               config: RunnableConfig = None, image_data: Optional[str] = None) -> str:
    """Prepare or confirm a generated or uploaded character avatar.

    Updated 2026-12-03: preserve existing input avatars and accept uploaded data URIs.
    Inputs: appearance (str); optional image_url or image_data (str); confirm (bool);
    config (RunnableConfig) identifies the session. Output: JSON string.
    Unless confirmed, the image is saved as pending for the player to review.
    A previously confirmed input avatar is preserved unless a replacement is supplied.
    """
    try:
        from tools.draft_tool import apply_draft_patch, get_draft_store, read_draft, write_draft
        tid = ((config or {}).get("configurable") or {}).get("thread_id") or "default"
        store = get_draft_store()
        storage_draft = read_draft(store, tid) or {}
        identity = (storage_draft.get("identity") or {}) if isinstance(storage_draft, dict) else {}
        pending = identity.get("pending_avatar")
        existing = identity.get("avatar")
        if image_url and image_data:
            return json.dumps({"ok": False, "error": "请只提供 image_url 或 image_data 中的一项"}, ensure_ascii=False)
        if existing and not pending and not image_url and not image_data:
            return json.dumps({"ok": True, "data_uri": existing, "source": "existing", "confirmed": True,
                               "hint": "草稿已有头像，已保留；如需替换请提供新图片。"}, ensure_ascii=False)

        # confirm=True 且有已暂存头像 → 复用，避免重复生成
        if confirm and pending and not image_url and not image_data:
            data_uri = pending
            source = identity.get("pending_avatar_source", "pending")
        else:
            if image_data or image_url:
                supplied = image_data or image_url
                raw = _decode_image_data(supplied) if image_data or supplied.startswith("data:") else _download(supplied)
                payload, ext = _crop_square(raw)
                if payload is None:
                    return json.dumps({"ok": False, "error": "原图裁切失败，请尝试重新上传清晰图片"}, ensure_ascii=False)
                source = "uploaded"
            else:
                raw, _ = _generate_avatar(_portrait_description(appearance, storage_draft))
                payload, ext = _crop_square(raw)
                if payload is None:
                    return json.dumps({"ok": False, "error": "头像生成后裁切失败"}, ensure_ascii=False)
                source = "generated"
            data_uri = _to_data_uri(payload, ext)

        # 暂存头像（待确认）始终写入；确认时写入正式 avatar 并清空 pending
        if confirm:
            patch = {"set": {"identity": {"avatar": data_uri, "appearance": appearance}}}
            patch["unset"] = ["identity.pending_avatar", "identity.pending_appearance", "identity.pending_avatar_source"]
        else:
            patch = {"set": {"identity": {"pending_avatar": data_uri, "pending_appearance": appearance, "pending_avatar_source": source}}}
        new = apply_draft_patch(storage_draft, patch)
        write_draft(store, tid, new)

        if confirm:
            return json.dumps({
                "ok": True,
                "data_uri": data_uri,
                "source": source,
                "confirmed": True,
                "hint": "玩家已确认头像，已写入草稿 identity.avatar，导出时自动内嵌。",
            }, ensure_ascii=False)
        return json.dumps({
            "ok": True,
            "data_uri": data_uri,
            "source": source,
            "confirmed": False,
            "hint": ("头像已生成并暂存（identity.pending_avatar）。"
                     "请将 data_uri 以 Markdown 图片形式展示给玩家确认；"
                     "玩家确认后必须再次调用 set_avatar(appearance, confirm=True) 写入卡片，之后才能导出。"),
        }, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"头像设置失败：{e}"}, ensure_ascii=False)


def _placeholder() -> None:  # pragma: no cover
    # 保留 tempfile 引用，避免环境无头像时 import 报错
    tempfile.gettempdir()
