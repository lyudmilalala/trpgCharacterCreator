"""角色卡导出工具。

仅在 validate_sheet（权威 assets/validate_sheet.py）判定 can_export=true 时允许导出：
1. 用权威校验做最终门禁（can_export=false 时明确拒绝，绝不导出）；
2. 以权威 assets/character-sheet.html 为版式基底，注入草稿数据生成填充好的互动网页角色卡；
3. 写入 /tmp → 上传对象存储 → 返回可下载的签名 URL。

导出门禁与版式均严格取自权威资产，不写死任何规则数据。
"""
from __future__ import annotations

import json
import os
import re
import tempfile

from langchain.tools import tool

from tools.authoritative import load_options, load_validator, read_card_html


def _safe_filename(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", name or "agent").strip("_") or "agent"
    return f"deltagreen_character_{stem[:48]}"


def _weapon_defs(options: dict) -> dict:
    """把可选项清单的武器表映射为 {名称或别名: 展示定义}，供网页角色卡渲染武器行。"""
    defs: dict = {}
    for w in options.get("weapons", []):
        note_parts = []
        if w.get("restricted"):
            note_parts.append("受限")
        if w.get("special_training"):
            note_parts.append("需特训")
        if w.get("note"):
            note_parts.append(w["note"])
        d = {
            "name": w.get("name", ""),
            "skill": w.get("skill") or "—",
            "range": w.get("range") or "—",
            "damage": w.get("damage") or "—",
            "ap": w.get("armor_piercing") or "—",
            "leth": w.get("lethality") or "—",
            "rad": w.get("radius") or "—",
            "ammo": w.get("ammo") or "—",
            "cost": w.get("cost") or "无",
            "note": "；".join(note_parts) if note_parts else "",
        }
        defs[d["name"]] = d
        for alias in w.get("aliases") or []:
            defs[alias] = d
    return defs


def _build_filled_html(auth_html: str, draft: dict, options: dict) -> str:
    """以权威 HTML 为基底，注入草稿数据（DOM 填充脚本），返回填充版页面。"""
    draft_json = json.dumps(draft, ensure_ascii=False)
    weapons_json = json.dumps(_weapon_defs(options), ensure_ascii=False)

    inject = """
<script id="draft-inject">
window.__DRAFT__ = __DRAFTJSON__;
window.__WEAPONS__ = __WEAPONSJSON__;
(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function fire(el, ev) { if (el) { el.dispatchEvent(new Event(ev, { bubbles: true })); } }
  function setField(sel, val) {
    if (val === undefined || val === null || val === "") return;
    var el = document.querySelector(sel);
    if (el) { el.value = val; fire(el, "input"); }
    return el;
  }
  function setByLabel(keyword, value) {
    if (value === undefined || value === null || value === "") return;
    var fs = document.querySelectorAll("main .field, #details .field, #background .field, #gear .field");
    for (var i = 0; i < fs.length; i++) {
      var lab = fs[i].querySelector("label");
      if (lab && lab.textContent.indexOf(keyword) !== -1) {
        var inp = fs[i].querySelector("input, select, textarea");
        if (inp) { inp.value = value; fire(inp, "input"); }
        break;
      }
    }
  }
  function join(a) {
    return (a || []).filter(function (v) {
      return v !== undefined && v !== null && String(v).trim() !== "";
    }).join(" / ");
  }
  function run() {
    var D = window.__DRAFT__ || {};
    var ATTR_CN = ["力量", "敏捷", "体质", "智力", "意志", "魅力"];
    var ATTR_EN = ["STR", "DEX", "CON", "INT", "POW", "CHA"];
    var a = D.attributes || {};
    ATTR_EN.forEach(function (en, i) {
      if (a[en] !== undefined && a[en] !== null && a[en] !== "") {
        setField('[data-attr="' + ATTR_CN[i] + '"]', a[en]);
      }
    });
    var idn = D.identity || {};
    var prof = (idn.profession || "").trim();
    var sel = $("prof-sel");
    if (prof && sel) { sel.value = prof; fire(sel, "change"); }
    var sk = D.skills || {};
    Object.keys(sk).forEach(function (name) {
      var v = sk[name];
      if (v !== null && v !== undefined && v !== "") {
        setField('[data-skill="' + name + '"]', v);
      }
    });
    var eq = D.equipment || {};
    if (eq.armor) { var as = $("armor-sel"); if (as) { as.value = eq.armor; fire(as, "change"); } }
    var wb = $("weapon-body");
    if (wb && (eq.weapons || []).length) {
      wb.innerHTML = "";
      var W = window.__WEAPONS__ || {};
      (eq.weapons || []).forEach(function (nm) {
        var wd = W[nm]; if (!wd) return;
        var tr = document.createElement("tr"); tr.className = "wd-row";
        var cols = [wd.name, wd.skill, wd.range, wd.damage, wd.ap, wd.leth, wd.rad, wd.ammo, wd.cost];
        cols.forEach(function (v, idx) {
          var td = document.createElement("td");
          if (idx === 0) { td.innerHTML = v + (wd.note ? '<div class="tn">' + wd.note + "</div>" : ""); }
          else { td.textContent = v; }
          tr.appendChild(td);
        });
        var tdBtn = document.createElement("td");
        var btn = document.createElement("button"); btn.type = "button"; btn.textContent = "移除";
        btn.addEventListener("click", function () { tr.parentNode.removeChild(tr); });
        tdBtn.appendChild(btn); tr.appendChild(tdBtn); wb.appendChild(tr);
      });
    }
    var bonds = D.bonds || [];
    var bc = $("bond-count"); if (bc) { bc.textContent = bonds.length; }
    var bl = $("bonds-list");
    if (bl && bonds.length) {
      bl.innerHTML = "";
      bonds.forEach(function (b, i) {
        var f1 = document.createElement("div"); f1.className = "field";
        var l1 = document.createElement("label"); l1.textContent = "重要关系 " + (i + 1) + "（对象 / 关系描述）";
        var i1 = document.createElement("input"); i1.type = "text"; i1.value = b.desc || "";
        f1.appendChild(l1); f1.appendChild(i1); bl.appendChild(f1);
        var f2 = document.createElement("div"); f2.className = "field";
        var l2 = document.createElement("label"); l2.textContent = "关系值";
        var i2 = document.createElement("input"); i2.type = "number"; i2.min = "0";
        i2.value = (b.value === undefined || b.value === null) ? "" : b.value;
        f2.appendChild(l2); f2.appendChild(i2); bl.appendChild(f2);
      });
    }
    setByLabel("姓名", idn.name);
    setByLabel("代号 / 别名", idn.alias);
    setByLabel("年龄 / 生日", join([idn.age, idn.birthday]));
    setByLabel("国籍 / 性别", join([idn.nationality, idn.gender]));
    setByLabel("教育及职业经历", idn.education);
    var mt = D.motivation_trauma || {};
    setByLabel("人生动力", (mt.motivations || []).join("；"));
    setByLabel("创伤经历", mt.trauma);
    var bg = D.background || {};
    setByLabel("外貌与特征", bg.appearance);
    setByLabel("个人细项与注释", bg.personal_notes);
    setByLabel("对家庭和亲友", bg.family_impact);
    setByLabel("特殊训练", bg.special_training);
    setByLabel("征召此名特工", bg.recruitment);
    if (eq.gear_other) { setByLabel("随身装备 / 配给", eq.gear_other); }
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", run); } else { run(); }
})();
</script>
""".replace("__DRAFTJSON__", draft_json).replace("__WEAPONSJSON__", weapons_json)

    if "</body>" in auth_html:
        filled = auth_html.replace("</body>", inject + "\n</body>", 1)
    else:
        filled = auth_html + inject
    return filled


@tool
def export_sheet(draft_json: str) -> str:
    """导出角色卡（导出门禁：权威校验 can_export=false 时一律拒绝，绝不导出）。

    校验通过后，以权威 character-sheet.html 版式为基底渲染（填充草稿数值的互动网页角色卡），
    写入临时文件并上传对象存储，返回可下载的签名 URL（可打印 / 存为 PDF）。

    Args:
        draft_json: 通过 validate_sheet 校验（can_export=true）的角色卡草稿 JSON 字符串。

    Returns:
        JSON 字符串：ok=true 时含 url；被门禁拒绝或失败时含明确错误信息（不生成文件）。
    """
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

    try:
        options = load_options()
        filled_html = _build_filled_html(read_card_html(), draft, options)
        filled_bytes = filled_html.encode("utf-8")
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"渲染角色卡失败：{e}"}, ensure_ascii=False)

    # 写入 /tmp
    agent_name = ((draft.get("identity") or {}).get("name") or "agent")
    tmp_path = os.path.join(tempfile.gettempdir(), _safe_filename(agent_name) + ".html")
    try:
        with open(tmp_path, "wb") as f:
            f.write(filled_bytes)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"写临时文件失败：{e}"}, ensure_ascii=False)

    # 上传对象存储
    try:
        from storage.s3.s3_storage import S3SyncStorage
        bucket = _resolve_bucket_name()
        storage = S3SyncStorage(
            access_key="coze",
            secret_key="coze",
            bucket_name=bucket,
        )
        obj_key = storage.upload_file(
            file_content=filled_bytes,
            file_name=_safe_filename(agent_name) + ".html",
            content_type="text/html; charset=utf-8",
            bucket=bucket,
        )
        url = storage.generate_presigned_url(key=obj_key, bucket=bucket, expire_time=3600)
        return json.dumps({"ok": True, "url": url, "object_key": obj_key}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"上传对象存储失败：{e}"}, ensure_ascii=False)


def _resolve_bucket_name() -> str:
    name = os.environ.get("COZE_BUCKET_NAME")
    if name:
        return name
    # 从工作负载身份中读取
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