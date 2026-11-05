"""角色卡导出工具。

仅在 validate_sheet 判定 can_export=true 时允许导出：
1. 复用 _run_validation 完成门禁校验（can_export=false 时明确拒绝，绝不导出）；
2. 将草稿渲染进 assets/character-sheet.html 版式（Jinja2）；
3. 写入 /tmp → 上传对象存储 → 返回可下载的签名 URL。

导出产物为网页互动版角色卡，可打印/存为 PDF。
"""
from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy

from jinja2 import Template
from langchain.tools import tool

from tools.asset_loader import load_draft_template
from tools.validate_sheet_tool import _run_validation

_ASSETS = os.path.join(os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects"), "assets")
_HTML_TEMPLATE = os.path.join(_ASSETS, "character-sheet.html")


def _safe_filename(name: str) -> str:
    import re
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", name or "agent").strip("_") or "agent"
    return f"deltagreen_character_{stem[:48]}"


@tool
def export_sheet(draft_json: str) -> str:
    """导出角色卡（导出门禁：can_export=false 时拒绝导出）。

    校验通过后，将草稿渲染为互动网页角色卡并上传对象存储，返回可下载链接（支持打印/存为 PDF）。

    Args:
        draft_json: 通过 validate_sheet 校验（can_export=true）的角色卡草稿 JSON 字符串。

    Returns:
        字符串：成功返回下载 URL；gated 拒绝或失败则返回明确错误信息（不生成文件）。
    """
    try:
        draft = json.loads(draft_json)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"草稿 JSON 解析失败：{e}"}, ensure_ascii=False)

    if not isinstance(draft, dict):
        return json.dumps({"ok": False, "error": "草稿必须是 JSON 对象"}, ensure_ascii=False)

    # 门禁：以模板结构兜底，再做一次最终校验
    normalized = deepcopy(load_draft_template())
    for k, v in draft.items():
        if isinstance(v, dict) and isinstance(normalized.get(k), dict):
            normalized[k].update(v)
        else:
            normalized[k] = v

    check = _run_validation(normalized)
    if not check["can_export"]:
        return json.dumps(
            {
                "ok": False,
                "error": "导出被拒绝：角色卡尚未通过全部校验（导出门禁）。",
                "missing": check["missing"],
                "invalid": check["invalid"],
                "can_export": False,
            },
            ensure_ascii=False,
        )

    # 渲染 HTML
    try:
        with open(_HTML_TEMPLATE, "r", encoding="utf-8") as f:
            tpl = Template(f.read())
        html = tpl.render(draft=normalized)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"角色卡渲染失败：{e}"}, ensure_ascii=False)

    # 写 /tmp 并上传对象存储
    tmp_path = os.path.join(tempfile.gettempdir(), f"{_safe_filename(normalized.get('meta', {}).get('agent_name'))}.html")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(html)
        from storage.s3.s3_storage import S3SyncStorage

        storage = S3SyncStorage(
            endpoint_url=os.getenv("COZE_BUCKET_ENDPOINT_URL"),
            access_key="",
            secret_key="",
            bucket_name=os.getenv("COZE_BUCKET_NAME"),
            region="cn-beijing",
        )
        key = storage.upload_file(
            file_content=html.encode("utf-8"),
            file_name=f"{_safe_filename(normalized.get('meta', {}).get('agent_name'))}.html",
            content_type="text/html; charset=utf-8",
        )
        url = storage.generate_presigned_url(key=key, expire_time=3600)
        return json.dumps({"ok": True, "url": url, "file_key": key, "local_path": tmp_path}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"导出上传失败：{e}"}, ensure_ascii=False)