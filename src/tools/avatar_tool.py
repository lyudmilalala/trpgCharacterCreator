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
               config: RunnableConfig = None) -> str:
    """生成/裁切头像。默认只生成并暂存（pending），供 Agent 展示给玩家确认；
    玩家确认后再次调用本工具（confirm=True）才会把头像正式写入卡片草稿 identity.avatar。

    照片/头像属于人物卡必填部分。规则：
    - 玩家上传了图片（image_url 传图片地址）：下载 → 居中正方形裁切 → 缩略图，作为头像；
    - 玩家仅描述外貌（appearance，无 image_url）：调用图像生成模型按描述生成头像 → 居中裁切。

    用法（分两步）：
    1. set_avatar(appearance, image_url=None)：
       生成头像并暂存到草稿 identity.pending_avatar，返回 data_uri。
       Agent 必须把 data_uri 展示给玩家确认（这是导出前的必经步骤）。
    2. set_avatar(appearance, confirm=True)：
       复用已暂存头像写入 identity.avatar / identity.appearance；若尚无 pending 才重新生成。

    Args:
        appearance: 角色外貌的文字描述（必填，确认时写入草稿 identity.appearance）。
        image_url: 玩家上传的原图地址（可选）。提供时以原图裁切为头像，否则按描述生成。
        confirm: 是否把暂存头像正式写入草稿。False=仅生成暂存待确认；True=正式写入。
        config: 运行配置（自动传入，用于定位会话级草稿）。

    Returns:
        JSON：ok=true 时含 data_uri 与提示；失败时含清晰错误。
    """
    try:
        from tools.draft_tool import apply_draft_patch, get_draft_store, read_draft, write_draft
        tid = ((config or {}).get("configurable") or {}).get("thread_id") or "default"
        store = get_draft_store()
        storage_draft = read_draft(store, tid) or {}
        pending = ((storage_draft.get("identity") or {}).get("pending_avatar")) if isinstance(storage_draft, dict) else None

        # confirm=True 且有已暂存头像 → 复用，避免重复生成
        if confirm and pending:
            data_uri = pending
        else:
            if image_url:
                raw = _download(image_url)
                payload, ext = _crop_square(raw)
                if payload is None:
                    return json.dumps({"ok": False, "error": "原图裁切失败，请尝试重新上传清晰图片"}, ensure_ascii=False)
            else:
                raw, _ = _generate_avatar(appearance)
                payload, ext = _crop_square(raw)
                if payload is None:
                    return json.dumps({"ok": False, "error": "头像生成后裁切失败"}, ensure_ascii=False)
            data_uri = _to_data_uri(payload, ext)

        # 暂存头像（待确认）始终写入；确认时写入正式 avatar 并清空 pending
        if confirm:
            patch = {"set": {"identity": {"avatar": data_uri, "appearance": appearance}}}
            patch["unset"] = ["identity.pending_avatar"]
        else:
            patch = {"set": {"identity": {"pending_avatar": data_uri, "pending_appearance": appearance}}}
        new = apply_draft_patch(storage_draft, patch)
        write_draft(store, tid, new)

        if confirm:
            return json.dumps({
                "ok": True,
                "data_uri": data_uri,
                "source": "uploaded" if image_url else "generated",
                "confirmed": True,
                "hint": "玩家已确认头像，已写入草稿 identity.avatar，导出时自动内嵌。",
            }, ensure_ascii=False)
        return json.dumps({
            "ok": True,
            "data_uri": data_uri,
            "source": "uploaded" if image_url else "generated",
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