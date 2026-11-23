"""角色卡导出工具 —— 输出预填可编辑的 XLSX 人物卡。

流程与铁律：
1. 仅当权威校验（rules/delta-green/validate_sheet.py 等，规则数据与可选项位于 rules/<ruleset>/options.json）判定 can_export=true 才允许导出；
2. 用 openpyxl 生成「绿色三角洲-半自动人物卡 v0.4.6.xlsx」，单 sheet「人物卡」，字段全部预填且可编辑；
   若草稿 identity.avatar 含图片（data URI），裁切后作为头像内嵌；
3. 写入 /tmp → 上传对象存储 → 返回可下载的签名 URL（落盘可编辑，可离线继续改）。

不 mock、不伪造；武器/职业等仅呈现草稿（草稿本身已通过权威校验与可选项门禁）。
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import tempfile

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from tools.authoritative import load_options, load_validator
from tools.draft_tool import get_draft_store, read_draft

SHEET_TITLE = "绿色三角洲-半自动人物卡 v0.4.6"


def _safe_filename(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", name or "agent").strip("_") or "agent"
    return f"deltagreen_character_{stem[:48]}"


# ---------- 样式 ----------
_TITLE_FILL = PatternFill("solid", fgColor="1F3864")
_SEC_FILL = PatternFill("solid", fgColor="2E5395")
_LABEL_FILL = PatternFill("solid", fgColor="D6E4F0")
_WHITE_F = Font(color="FFFFFF", bold=True, size=11)
_BOLD_F = Font(bold=True, size=10)
_BASE_F = Font(size=10)
_THIN = Side(style="thin", color="9DB6D2")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_CTR = Alignment(horizontal="center", vertical="center")
_WRAP = Alignment(vertical="top", wrap_text=True)


def _cell(ws, row, col, value, font=None, fill=None, align=None, border=True):
    c = ws.cell(row=row, column=col, value=value)
    c.font = font or _BASE_F
    if fill:
        c.fill = fill
    if align:
        c.alignment = align
    if border:
        c.border = _BORDER
    return c


def _title(ws, row, text, ncols):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
    _cell(ws, row, 1, text, font=_WHITE_F, fill=_TITLE_FILL, align=_CTR)


def _section(ws, row, text, ncols):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
    _cell(ws, row, 1, text, font=_WHITE_F, fill=_SEC_FILL, align=_CTR)
    ws.row_dimensions[row].height = 20


def _kv(ws, row, label, value, c0=1, align=None):
    _cell(ws, row, c0, label, font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, row, c0 + 1, value, align=align or _WRAP)


def _attrs_block(ws, row, draft, O):
    attrs = draft.get("attributes", {})
    method = (attrs.get("method") or "").strip()
    ATTR_CN = O.get("ATTR_CN", {})
    nrow = row
    for i, key in enumerate(O["ATTRS"]):
        _cell(ws, nrow, 1, f"{ATTR_CN.get(key, key)}({key})", font=_BOLD_F, fill=_LABEL_FILL)
        _cell(ws, nrow, 2, attrs.get(key, ""), align=_CTR)
        nrow += 1
    return nrow


def _skill_rows(ws, row, draft, O):
    skills = draft.get("skills", {})
    SKILLS = O.get("SKILLS", [])
    nrow = row
    for sk in SKILLS:
        _cell(ws, nrow, 1, sk, font=_BASE_F)
        _cell(ws, nrow, 2, skills.get(sk, ""), align=_CTR)
        nrow += 1
    return nrow


def _weapon_lines(draft, options) -> list:
    by_name = {}
    for w in options.get("weapons", []):
        by_name[w["name"]] = w
    lines = []
    for label in draft.get("equipment", {}).get("weapons", []) or []:
        line = {"label": label, "canonical": label, "skill": "", "range": "", "damage": "", "ammo": ""}
        w = by_name.get(label)
        if w:
            line.update(canonical=label, skill=w.get("skill") or "",
                        range=w.get("range") or "", damage=w.get("damage") or "",
                        ammo=w.get("ammo") or "")
        lines.append(line)
    return lines


def _parse_avatar(data_uri: str):
    """data URI → (bytes, ext)。返回 None 表示无图。"""
    if not data_uri:
        return None
    m = re.match(r"data:image/(png|jpe?g|webp|gif);base64,(.+)", data_uri, re.I | re.S)
    if not m:
        return None
    ext = "png" if m.group(1).lower() == "png" else "jpg"
    try:
        raw = base64.b64decode(m.group(2))
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    return raw, ext


def _insert_avatar(ws, data_uri, anchor="B3"):
    parsed = _parse_avatar(data_uri)
    if not parsed:
        return
    raw, ext = parsed
    try:
        from PIL import Image as PILImage
        img = PILImage.open(io.BytesIO(raw))
        # 居中正方形裁切 → 约 180px
        w, h = img.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        img = img.crop((left, top, left + side, top + side)).resize((180, 180))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=90)
        buf.seek(0)
        tmp = os.path.join(tempfile.gettempdir(), f"avatar_{os.getpid()}.jpg")
        with open(tmp, "wb") as f:
            f.write(buf.read())
        from openpyxl.drawing.image import Image as XLImage
        xi = XLImage(tmp)
        ws.add_image(xi, anchor)
    except Exception:  # noqa: BLE001
        pass


def _build_workbook_bytes(draft: dict, options: dict) -> bytes:
    O = load_validator().derive(options if options else load_options())
    wb = Workbook()
    ws = wb.active
    ws.title = "人物卡"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 40
    ws.column_dimensions["C"].width = 24
    ws.column_dimensions["D"].width = 40

    idn = draft.get("identity", {}) or {}
    der = draft.get("derived", {}) or {}
    eq = draft.get("equipment", {}) or {}
    mt = draft.get("motivation_trauma", {}) or {}
    bg = draft.get("background", {}) or {}
    dyn = draft.get("dynamic", {}) or {}
    meta = draft.get("meta", {}) or {}

    r = 1
    _title(ws, r, SHEET_TITLE, 4); r += 1
    _cell(ws, r, 1, "规则系统", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 2, f"{meta.get('game', '')}（{meta.get('ruleset', '')}）")
    _cell(ws, r, 3, "草稿版本", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 4, meta.get("draft_version", "")); r += 1

    # 头像区（放在右上：占用 B/C/D 顶部若干行），先画框
    _insert_avatar(ws, idn.get("avatar"), anchor="C2")

    _section(ws, r, "一、身份信息", 4); r += 1
    for label, key in [("姓名", "name"), ("代号 / 别名", "alias"), ("职业", "profession"),
                       ("军衔 / 职务", "rank"), ("隶属机构", "employer"), ("国籍", "nationality"),
                       ("性别", "gender"), ("年龄", "age"), ("生日", "birthday"),
                       ("教育及职业经历", "education"), ("案件负责官员", "case_officer"),
                       ("特工签名", "agent_signature"), ("外貌与照片", "appearance")]:
        val = idn.get(key) or (bg.get(key) if key in ("appearance",) else "")
        _kv(ws, r, label, val); r += 1

    # 属性 + 衍生 左右分栏
    _section(ws, r, "二、核心属性与衍生数值", 4); r += 1
    _cell(ws, r, 1, "属性", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 2, "数值", font=_BOLD_F, fill=_LABEL_FILL, align=_CTR)
    _cell(ws, r, 3, "衍生", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 4, "数值", font=_BOLD_F, fill=_LABEL_FILL, align=_CTR)
    r += 1
    attrs_start = r
    end_attrs = _attrs_block(ws, r, draft, O)
    derived_keys = [("hp", "生命值 HP"), ("wp", "意志 WP"), ("san", "理智 SAN"),
                    ("san_max", "理智上限"), ("bp", "崩溃点 BP"), ("bond_value", "重要关系值")]
    for i, (key, cn) in enumerate(derived_keys):
        rr = attrs_start + i
        if rr >= end_attrs:
            rr = end_attrs + (i - (end_attrs - attrs_start))
        _cell(ws, rr, 3, cn, font=_BOLD_F, fill=_LABEL_FILL)
        _cell(ws, rr, 4, der.get(key, ""), align=_CTR)
    r = max(end_attrs, attrs_start + len(derived_keys)) + 1

    _section(ws, r, "三、技能", 4); r += 1
    _cell(ws, r, 1, "技能", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 2, "数值", font=_BOLD_F, fill=_LABEL_FILL, align=_CTR)
    _cell(ws, r, 3, "技能", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 4, "数值", font=_BOLD_F, fill=_LABEL_FILL, align=_CTR)
    r += 1
    skills = draft.get("skills", {}) or {}
    SKILLS = O.get("SKILLS", [])
    half = (len(SKILLS) + 1) // 2
    col_a = SKILLS[:half]
    col_b = SKILLS[half:]
    for i in range(half):
        sa = col_a[i] if i < len(col_a) else ""
        sb = col_b[i] if i < len(col_b) else ""
        _cell(ws, r, 1, sa); _cell(ws, r, 2, skills.get(sa, ""), align=_CTR)
        _cell(ws, r, 3, sb); _cell(ws, r, 4, skills.get(sb, ""), align=_CTR)
        r += 1

    _section(ws, r, "四、重要关系", 4); r += 1
    _cell(ws, r, 1, "重要关系", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 2, "数值", font=_BOLD_F, fill=_LABEL_FILL, align=_CTR); r += 1
    for b in draft.get("bonds", []) or []:
        _cell(ws, r, 1, b.get("desc", "")); _cell(ws, r, 2, b.get("value", ""), align=_CTR); r += 1

    _section(ws, r, "五、装备与武器", 4); r += 1
    _kv(ws, r, "护甲", eq.get("armor", "") or ""); r += 1
    _cell(ws, r, 1, "武器", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 2, "技术", font=_BOLD_F, fill=_LABEL_FILL)
    _cell(ws, r, 3, "射程/伤害/弹量", font=_BOLD_F, fill=_LABEL_FILL); r += 1
    for wl in _weapon_lines(draft, options):
        _cell(ws, r, 1, wl["canonical"])
        _cell(ws, r, 2, wl["skill"], align=_CTR)
        _cell(ws, r, 3, " | ".join([x for x in (wl["range"], wl["damage"], wl["ammo"]) if x]), align=_WRAP)
        r += 1
    _kv(ws, r, "随身装备 / 配给", eq.get("gear_other", "") or ""); r += 1

    _section(ws, r, "六、人生动力 / 创伤经历", 4); r += 1
    _kv(ws, r, "人生动力", "；".join(mt.get("motivations", []) or [])); r += 1
    _kv(ws, r, "创伤经历", mt.get("trauma", "") or ""); r += 1

    _section(ws, r, "七、背景与外貌", 4); r += 1
    for label, key in [("外貌与特征", "appearance"), ("个人细项与注释", "personal_notes"),
                       ("对家庭和亲友", "family_impact"), ("特殊训练", "special_training"),
                       ("征召此名特工", "recruitment")]:
        _kv(ws, r, label, bg.get(key, "") or ""); r += 1

    _section(ws, r, "八、动态记录", 4); r += 1
    _kv(ws, r, "伤口", dyn.get("wounds", "") or ""); r += 1
    _kv(ws, r, "精神障碍", dyn.get("mental_disorder", "") or ""); r += 1

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@tool
def export_sheet(draft_json: str = "", config: RunnableConfig = None) -> str:
    """导出角色卡（导出门禁：权威校验 can_export=false 时一律拒绝，绝不导出）。

    校验通过后，生成「绿色三角洲-半自动人物卡 v0.4.6.xlsx」（单 sheet「人物卡」，
    字段全部预填且可编辑；草稿 identity.avatar 若为图片 data URI 则裁切后内嵌为头像），
    写入临时文件并上传对象存储，返回可下载的签名 URL。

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
    check = load_validator().validate(draft)
    if not check.get("can_export"):
        return json.dumps({
            "ok": False,
            "error": "导出门禁未通过：missing=" + json.dumps(check.get("missing", []), ensure_ascii=False)
                    + " invalid=" + json.dumps(check.get("invalid", []), ensure_ascii=False),
        }, ensure_ascii=False)

    ruleset = (draft.get("meta") or {}).get("ruleset") or "delta-green"
    try:
        options = load_options(ruleset)
        xlsx_bytes = _build_workbook_bytes(draft, options)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"生成 XLSX 角色卡失败：{e}"}, ensure_ascii=False)

    agent_name = ((draft.get("identity") or {}).get("name") or "agent")
    filename = "绿色三角洲-半自动人物卡 v0.4.6.xlsx"
    obj_name = f"{_safe_filename(agent_name)}_v0.4.6.xlsx"  # 对象存储键需 ASCII（S3 拒绝中文名）
    tmp_path = os.path.join(tempfile.gettempdir(), obj_name)
    try:
        with open(tmp_path, "wb") as f:
            f.write(xlsx_bytes)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"写临时文件失败：{e}"}, ensure_ascii=False)

    try:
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
                           "filename": filename}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"上传对象存储失败：{e}"}, ensure_ascii=False)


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