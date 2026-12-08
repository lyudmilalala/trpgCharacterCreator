"""角色卡导出工具（多规则通用版）。

流程：
1. 最终门禁：调用 rules/<ruleset>/validate_sheet.py 判定 can_export；false 一律拒绝导出。
2. 读取 raw/<ruleset>/ 下的空白人物卡模板（xlsx/ods），由对应规则的 tools/fill/<ruleset>/fill_*.py
   把 draft 中的字段写入模板，生成预填 output 文件。
3. 若某规则尚未实现 fill 脚本，回退到通用「键值对展平」XLSX（仅保证可下载，不追求版式）。
4. 上传对象存储 → 返回签名 URL。

不 mock、不伪造；导出内容只来自已通过权威校验的草稿。
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import tempfile
from typing import Any, Dict

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from tools.authoritative import get_template_path, load_filler, load_options, load_registry, load_validator
from tools.draft_tool import get_draft_store, read_draft


def _safe_filename(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", name or "agent").strip("_") or "agent"
    return f"character_{stem[:48]}"


# 各规则头像嵌入锚点（主体 sheet 的空余区域）
_AVATAR_ANCHORS = {
    "coc7": "AL2",
    "delta-green": "BI2",
    "mothership": "O3",
    "dnd5e": "AB3",
}
_MAIN_SHEET_NAME = {
    "coc7": "人物卡",
    "delta-green": "人物卡",
    "mothership": "角色档案",
    "dnd5e": "主要",
}
_AVATAR_SIZES = {"coc7": 160, "delta-green": 165, "mothership": 145, "dnd5e": 300}


def _embed_avatar(filled_path: str, ruleset: str, draft: dict) -> bool:
    """Embed a confirmed avatar or report absence. Updated 2026-12-03.

    Inputs: workbook path (str), ruleset (str), draft (dict); output: bool.
    Invalid supplied images raise ValueError instead of producing a misleading export.
    """
    avatar = (draft.get("identity") or {}).get("avatar")
    if not avatar:
        return False
    if not isinstance(avatar, str):
        raise ValueError("头像必须是 PNG 或 JPEG 的 data URI；请先通过 set_avatar 处理上传图片")
    match = re.fullmatch(r"data:image/(?:png|jpeg|jpg);base64,([A-Za-z0-9+/=]+)", avatar.strip(), flags=re.IGNORECASE)
    if not match:
        raise ValueError("头像格式不受支持；请使用 PNG/JPEG data URI 或通过 set_avatar 处理上传图片")
    try:
        raw = base64.b64decode(match.group(1), validate=True)
        if len(raw) > 10 * 1024 * 1024:
            raise ValueError("头像超过 10 MiB")
        from PIL import Image as PILImage
        with PILImage.open(io.BytesIO(raw)) as image:
            image.verify()
    except Exception as exc:
        raise ValueError(f"头像图片无法读取：{exc}") from exc
    anchor = _AVATAR_ANCHORS.get(ruleset)
    sheet = _MAIN_SHEET_NAME.get(ruleset)
    if not anchor or not sheet:
        raise ValueError(f"规则「{ruleset}」没有配置头像位置")
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XLImage
    wb = load_workbook(filled_path)
    try:
        if sheet not in wb.sheetnames:
            raise ValueError(f"头像目标工作表不存在：{sheet}")
        img = XLImage(io.BytesIO(raw))
        # Keep an uploaded image's aspect ratio while fitting inside the portrait area.
        scale = min(_AVATAR_SIZES[ruleset] / img.width, _AVATAR_SIZES[ruleset] / img.height)
        img.width = max(1, round(img.width * scale))
        img.height = max(1, round(img.height * scale))
        wb[sheet].add_image(img, anchor)
        wb.save(filled_path)
    finally:
        wb.close()
    return True


# ---------- 通用键值对展平回退样式 ----------
_TITLE_FILL = PatternFill("solid", fgColor="1F3864")
_WHITE_F = Font(color="FFFFFF", bold=True, size=11)
_BASE_F = Font(size=10)
_THIN = Side(style="thin", color="9DB6D2")
_WRAP = Alignment(vertical="top", wrap_text=True)


def _flatten(obj: Any, prefix: str = "") -> Dict[str, str]:
    """把任意嵌套 dict/list 展平为 key→str。"""
    out: Dict[str, str] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            out.update(_flatten(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            p = f"{prefix}[{i}]"
            out.update(_flatten(v, p))
    else:
        out[prefix] = "" if obj is None else str(obj)
    return out


def _build_generic_workbook_bytes(draft: dict, ruleset_name: str = "") -> bytes:
    """Build a generic workbook. Updated 2026-12-01: use valid cell borders.

    Args: draft (dict): character data; ruleset_name (str): display name.
    Returns: bytes containing the XLSX workbook.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "人物卡"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 80

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=2)
    title_cell = ws.cell(row=1, column=1, value=f"{ruleset_name or '角色卡'}（通用回退导出）")
    title_cell.font = _WHITE_F
    title_cell.fill = _TITLE_FILL
    title_cell.alignment = Alignment(horizontal="center", vertical="center")

    flat = _flatten(draft)
    for i, (k, v) in enumerate(sorted(flat.items()), start=2):
        c1 = ws.cell(row=i, column=1, value=k)
        c1.font = Font(bold=True, size=10)
        c2 = ws.cell(row=i, column=2, value=v)
        c2.alignment = _WRAP
        thin = Side(style="thin", color="9DB6D2")
        c1.border = c2.border = Border(left=thin, right=thin, top=thin, bottom=thin)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _resolve_bucket_name() -> str:
    name = os.environ.get("COZE_BUCKET_NAME")
    if name:
        return name
    try:
        from coze_workload_identity import Client as CozeEnvClient
        c = CozeEnvClient()
        try:
            for ev in c.get_project_env_vars():
                if ev.key == "COZE_BUCKET_NAME" and ev.value:
                    return ev.value
        finally:
            c.close()
    except Exception:  # noqa: BLE001
        pass
    return ""


def _upload_xlsx(xlsx_bytes: bytes, obj_name: str, display_filename: str) -> str:
    from storage.s3.s3_storage import S3SyncStorage
    bucket = _resolve_bucket_name()
    storage = S3SyncStorage(access_key="coze", secret_key="coze", bucket_name=bucket)
    obj_key = storage.upload_file(
        file_content=xlsx_bytes,
        file_name=obj_name,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        bucket=bucket,
    )
    url = storage.generate_presigned_url(key=obj_key, bucket=bucket, expire_time=3600)
    return json.dumps({"ok": True, "url": url, "object_key": obj_key,
                       "filename": display_filename}, ensure_ascii=False)


@tool
def export_sheet(draft_json: str = "", config: RunnableConfig = None) -> str:
    """Validate and export a character using its registered template.

    Updated 2026-12-01: reject pending avatars and expose fallback failures.

    Args:
        draft_json (str): Character draft as JSON, or empty to use stored state.
        config (RunnableConfig | None): Session configuration containing thread_id.

    Returns:
        str: JSON with a download URL, or an error when validation/export fails.
    """
    if not draft_json or not str(draft_json).strip():
        tid = ((config.get("configurable") or {}).get("thread_id") if config else None)
        stored = read_draft(get_draft_store(), tid or "default")
        if not stored:
            return json.dumps({"ok": False, "error": "草稿为空：尚未通过 update_draft 保存任何草稿，请先固化事实后重试。"}, ensure_ascii=False)
        draft_json = json.dumps(stored, ensure_ascii=False)

    try:
        draft = json.loads(draft_json)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"草稿 JSON 解析失败：{e}"}, ensure_ascii=False)
    if not isinstance(draft, dict):
        return json.dumps({"ok": False, "error": "草稿必须是 JSON 对象"}, ensure_ascii=False)

    # A pending replacement must be confirmed even if an older avatar exists.
    if (draft.get("identity") or {}).get("pending_avatar"):
        return json.dumps({"ok": False, "error": "头像尚未确认，请确认或取消待处理头像后再导出。"}, ensure_ascii=False)

    # 最终门禁：复用权威校验，绝不在 can_export=false 时导出
    ruleset = (draft.get("meta") or {}).get("ruleset") or "delta-green"
    try:
        validator = load_validator(ruleset)
        check = validator.validate(draft)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"调用规则校验器失败：{e}"}, ensure_ascii=False)
    if not check.get("can_export"):
        return json.dumps({
            "ok": False,
            "error": "导出门禁未通过：missing=" + json.dumps(check.get("missing", []), ensure_ascii=False)
                    + " invalid=" + json.dumps(check.get("invalid", []), ensure_ascii=False),
        }, ensure_ascii=False)

    try:
        options = load_options(ruleset)
        ruleset_name = options.get("ruleset_name", ruleset)
    except Exception:  # noqa: BLE001
        ruleset_name = ruleset

    agent_name = ((draft.get("identity") or {}).get("name") or "agent")
    safe = _safe_filename(agent_name)

    # Check asset existence before loading so runtime failures never trigger fallback.
    try:
        entry = next(r for r in load_registry()["rulesets"] if r["id"] == ruleset)
        template_path = get_template_path(ruleset) if entry.get("template_file") else None
        filler_rel = entry.get("filler")
        root = os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects")
        missing_asset = not template_path or not os.path.isfile(template_path) or not filler_rel or not os.path.isfile(os.path.join(root, filler_rel))
        if missing_asset:
            xlsx_bytes = _build_generic_workbook_bytes(draft, ruleset_name)
            result = json.loads(_upload_xlsx(xlsx_bytes, f"{safe}_{ruleset}_generic.xlsx", f"{ruleset_name}_generic.xlsx"))
            result.update({"fallback": True, "warning": "模板或填充脚本缺失，已导出通用键值表而非正式人物卡。"})
            return json.dumps(result, ensure_ascii=False)
        filler = load_filler(ruleset)
        filled_path = os.path.join(tempfile.gettempdir(), f"{safe}_{ruleset}_filled.xlsx")
        if hasattr(filler, "fill_sheet"):
            filler.fill_sheet(template_path, draft, filled_path)
        elif hasattr(filler, "fill"):
            filler.fill(template_path, draft, filled_path)
        else:
            raise AttributeError("filler 模块缺少 fill_sheet / fill 函数")
        avatar_embedded = _embed_avatar(filled_path, ruleset, draft)
        with open(filled_path, "rb") as f:
            xlsx_bytes = f.read()
        display_name = os.path.basename(template_path)
        obj_name = f"{safe}_{ruleset}_filled.xlsx"
        result = json.loads(_upload_xlsx(xlsx_bytes, obj_name, display_name))
        result["avatar_embedded"] = avatar_embedded
        if not avatar_embedded:
            result["avatar_warning"] = "草稿没有已确认头像，导出的人物卡不含头像。"
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"角色卡填充或上传失败：{e}"}, ensure_ascii=False)
