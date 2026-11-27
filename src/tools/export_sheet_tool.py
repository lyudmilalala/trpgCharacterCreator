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
from openpyxl.styles import Alignment, Font, PatternFill, Side

from tools.authoritative import get_template_path, load_filler, load_options, load_validator
from tools.draft_tool import get_draft_store, read_draft


def _safe_filename(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", name or "agent").strip("_") or "agent"
    return f"character_{stem[:48]}"


# 各规则头像嵌入锚点（主体 sheet 的空余区域）
_AVATAR_ANCHORS = {
    "coc7": "AL3",
    "delta-green": "Q2",
    "mothership": "O3",
    "dnd5e": "S3",
}
_MAIN_SHEET_NAME = {
    "coc7": "人物卡",
    "delta-green": "人物卡",
    "mothership": "SHEET0",
    "dnd5e": "主要",
}
_AVATAR_SIZE = 190


def _embed_avatar(filled_path: str, ruleset: str, draft: dict) -> None:
    """若草稿含头像 data URI，将其嵌入模板对应锚点（静默失败，不阻塞导出）。"""
    try:
        avatar = ((draft.get("identity") or {}).get("avatar") or "").strip()
        if not avatar:
            return
        anchor = _AVATAR_ANCHORS.get(ruleset)
        sheet = _MAIN_SHEET_NAME.get(ruleset)
        if not anchor or not sheet or not avatar.startswith("data:image"):
            return
        import base64 as _b64
        from openpyxl import load_workbook
        from openpyxl.drawing.image import Image as XLImage
        b64 = avatar.split(",", 1)[1]
        raw = _b64.b64decode(b64)
        wb = load_workbook(filled_path)
        if sheet not in wb.sheetnames:
            return
        ws = wb[sheet]
        img = XLImage(io.BytesIO(raw))
        img.width = _AVATAR_SIZE
        img.height = _AVATAR_SIZE
        ws.add_image(img, anchor)
        wb.save(filled_path)
    except Exception:  # noqa: BLE001
        # 头像异常不应阻塞导出主流程
        pass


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
    """通用回退：把 draft 展平为 key-value 表格写入单 sheet。"""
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
        c1.border = c2.border = Side(style="thin", color="9DB6D2")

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
    """导出角色卡（导出门禁：权威校验 can_export=false 时一律拒绝，绝不导出）。

    校验通过后，优先使用对应规则的 tools/fill/<ruleset>/fill_*.py 填充 raw/<ruleset>/ 中的
    空白人物卡模板；若该规则尚未实现 fill 脚本，则回退到通用键值对 XLSX。

    Args:
        draft_json: 角色卡草稿 JSON 字符串（建议留空，自动使用最近一次 update_draft
            保存的会话级草稿硬状态，避免模型凭记忆转写）。导出前请先确认 update_draft
            已固化最新事实且 validate_sheet 返回 can_export=true。

    Returns:
        JSON 字符串：ok=true 时含 url；被门禁拒绝或失败时含明确错误信息（不生成文件）。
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

    # 优先使用规则专属 fill 脚本
    filled_path: str | None = None
    try:
        filler = load_filler(ruleset)
        template_path = get_template_path(ruleset)
        if not os.path.exists(template_path):
            raise FileNotFoundError(f"模板文件不存在：{template_path}")
        filled_path = os.path.join(tempfile.gettempdir(), f"{safe}_{ruleset}_filled.xlsx")
        if hasattr(filler, "fill_sheet"):
            filler.fill_sheet(template_path, draft, filled_path)
        elif hasattr(filler, "fill"):
            filler.fill(template_path, draft, filled_path)
        else:
            raise AttributeError("filler 模块缺少 fill_sheet / fill 函数")
        _embed_avatar(filled_path, ruleset, draft)
        with open(filled_path, "rb") as f:
            xlsx_bytes = f.read()
        display_name = os.path.basename(template_path)
        obj_name = f"{safe}_{ruleset}_filled.xlsx"
        return _upload_xlsx(xlsx_bytes, obj_name, display_name)
    except FileNotFoundError as e:
        # 模板或 filler 不存在，回退到通用展平 XLSX
        xlsx_bytes = _build_generic_workbook_bytes(draft, ruleset_name)
        obj_name = f"{safe}_{ruleset}_generic.xlsx"
        return _upload_xlsx(xlsx_bytes, obj_name, f"{ruleset_name}_generic.xlsx")
    except Exception as e:  # noqa: BLE001
        # filler 执行失败也回退，避免导出链路完全卡死
        xlsx_bytes = _build_generic_workbook_bytes(draft, ruleset_name)
        obj_name = f"{safe}_{ruleset}_generic.xlsx"
        return _upload_xlsx(xlsx_bytes, obj_name, f"{ruleset_name}_generic.xlsx")
