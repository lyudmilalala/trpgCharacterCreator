#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TRPG 角色卡生成助手 · 自动测试 runner

功能：
1. 运行「结构化用例」：确定性回归（校验器/提取链/生成链/骰子/注册表/衍生公式）+ 可选的真实 Agent 对话用例。
2. 每次运行生成一份独立报告（test/reports/report_<时间戳>.md），并同步覆盖 test/reports/latest.md：
   - 成功率统计（确定性 / LLM 对话 两类分开统计 + 总体）
   - 每个用例的期望、实际结果、失败原因、Agent 实际回复全文（日志）
   - 失败用例会打印命令可复现路径

用法：
    python test/run_agent_tests.py                          # 只跑确定性回归（快，不调 LLM）
    python test/run_agent_tests.py --with-llm               # 确定性 + 全部 LLM 对话用例
    python test/run_agent_tests.py --with-llm --llm-limit 3 # 最多跑 3 个 LLM 用例
    python test/run_agent_tests.py --ids enter_no_ruleset,validate_dg_empty  # 只跑指定 id（前缀匹配）

退出码：全部通过=0；任一失败=1。可接入 CI。
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    load_workbook = None
from datetime import datetime
from pathlib import Path

_ROOT = Path(os.getenv("COZE_WORKSPACE_PATH", "/workspace/projects")).resolve()
_SRC = _ROOT / "src"
for _p in (str(_ROOT), str(_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_CASES_DIR = _ROOT / "test" / "cases"
_REPORT_DIR = _ROOT / "test" / "reports"
_TEMP_DIR = tempfile.TemporaryDirectory(prefix="trpg-tests-")
_TEMP_PATH = Path(_TEMP_DIR.name)


def _py() -> str:
    return sys.executable


# ---------------------------------------------------------------------------
# 确定性检查实现（key -> 检查函数；函数返回 (passed, detail)）
# ---------------------------------------------------------------------------

def _load_rule_module(ruleset: str):
    """加载 rules/<ruleset>/validate_sheet.py（独立模块名，避免与 src 冲突）"""
    path = _ROOT / "rules" / ruleset / "validate_sheet.py"
    name = f"ruleset_validator_{ruleset.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_dice():
    path = _ROOT / "shared" / "dice.py"
    spec = importlib.util.spec_from_file_location("shared_dice_under_test", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(argv: list) -> subprocess.CompletedProcess:
    """Run a test command; updated 2026-12-01. Input: argument list; output: completed process."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([_py(), *[str(a) for a in argv]], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(_ROOT), timeout=180)
    return r


def _check_registry_has_four_rules(_case) -> tuple:
    from tools.authoritative import list_rulesets
    rs = list_rulesets()
    ids = [r["id"] for r in rs]
    ok = len(rs) == 4 and all(r.get("status") == "available" for r in rs)
    return ok, f"已接入规则: {ids}"


def _check_dg_extract_chain(_case) -> tuple:
    r = _run(["tools/extract/delta-green/extract_delta_green.py", "--compare"])
    ok = (r.returncode == 0) and ("差异 0 处" in r.stdout)
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-8:])
    return ok, tail


def _check_coc7_extract_chain(_case) -> tuple:
    """Check CoC extraction; updated 2026-12-01. Input: case dict; output: (bool, detail)."""
    out = _TEMP_PATH / "_recalc_coc7_check.json"
    raw = _ROOT / "raw" / "coc7" / "COC7空白卡CY23.2Plus.xlsx"
    r = _run(["tools/extract/coc7/extract_coc7.py", "--xlsx", raw, "--out", out,
              "--compare", "rules/coc7/options.json"])
    same = False
    if out.exists():
        with open(out, "rb") as f1, open(_ROOT / "rules" / "coc7" / "options.json", "rb") as f2:
            same = f1.read() == f2.read()
    stats = ""
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
        stats = (f"professions={len(data.get('professions', []))} "
                 f"skills={len(data.get('skills', []))} "
                 f"weapons={len(data.get('weapons', []))} "
                 f"armors={len(data.get('armors', []))} "
                 f"vehicles={len(data.get('vehicles', []))} "
                 f"age_rows={len(data.get('age_rows', []))} "
                 f"db_rows={len(data.get('db_rows', []))}")
    except Exception as e:  # noqa: BLE001
        stats = f"(统计解析失败: {e})"
    ok = (r.returncode == 0) and same
    return ok, f"rc={r.returncode} 逐字节一致={same} {stats}"


def _check_mothership_extract_chain(_case) -> tuple:
    """Check Mothership extraction; updated 2026-12-01. Input: case dict; output: (bool, detail)."""
    out = _TEMP_PATH / "_recalc_mothership_check.json"
    raw = _ROOT / "raw" / "mothership" / "母舰自动角色档案v1.2.xlsx"
    r = _run(["tools/extract/mothership/extract_mothership.py", "--xlsx", raw, "--out", out,
              "--compare", "rules/mothership/options.json"])
    same = False
    if out.exists():
        with open(out, "rb") as f1, open(_ROOT / "rules" / "mothership" / "options.json", "rb") as f2:
            same = f1.read() == f2.read()
    # --compare 分支可能不写 out，直接从仓库 options.json 统计
    stats = ""
    try:
        target = _ROOT / "rules" / "mothership" / "options.json"
        data = json.loads(target.read_text(encoding="utf-8"))
        stats = (f"classes={len(data.get('classes', []))} "
                 f"weapons={len(data.get('weapons', []))} "
                 f"armors={len(data.get('armors', []))} "
                 f"equipment={len(data.get('equipment', []))}")
    except Exception as e:  # noqa: BLE001
        stats = f"(统计解析失败: {e})"
    ok = (r.returncode == 0) and same
    return ok, f"rc={r.returncode} 逐字节一致={same} {stats}"


def _check_dnd5e_extract_chain(_case) -> tuple:
    """Check D&D extraction; updated 2026-12-01. Input: case dict; output: (bool, detail)."""
    out = _TEMP_PATH / "_recalc_dnd5e_check.json"
    raw = _ROOT / "raw" / "dnd5e" / "Dnd5E半自动人物卡1.0.2 -by 雲木蘇.xlsx"
    r = _run(["tools/extract/dnd5e/extract_dnd5e.py", "--xlsx", raw, "--out", out,
              "--compare", "rules/dnd5e/options.json"])
    same = False
    if out.exists():
        with open(out, "rb") as f1, open(_ROOT / "rules" / "dnd5e" / "options.json", "rb") as f2:
            same = f1.read() == f2.read()
    stats = ""
    try:
        target = _ROOT / "rules" / "dnd5e" / "options.json"
        data = json.loads(target.read_text(encoding="utf-8"))
        stats = (f"classes={len(data.get('classes', []))} "
                 f"races={len(data.get('races', []))} "
                 f"backgrounds={len(data.get('backgrounds', []))} "
                 f"spells={len(data.get('spells', []))}")
    except Exception as e:  # noqa: BLE001
        stats = f"(统计解析失败: {e})"
    ok = (r.returncode == 0) and same
    return ok, f"rc={r.returncode} 逐字节一致={same} {stats}"


def _check_gen_chain(script: str) -> tuple:
    r = _run([script, "--check"])
    ok = (r.returncode == 0) and ("差异 0 处" in r.stdout)
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-5:])
    return ok, tail


def _check_dg_gen_chain(_case) -> tuple:
    return _check_gen_chain("tools/gen/delta-green/gen_sheet.py")


def _check_coc7_gen_chain(_case) -> tuple:
    """Check CoC generation; updated 2026-12-01. Input: case dict; output: (bool, detail)."""
    target = _ROOT / "rules" / "coc7" / "character-sheet.html"
    backup = _TEMP_PATH / "_backup_coc7_sheet.html"
    import hashlib
    before = hashlib.md5(target.read_bytes()).hexdigest()
    backup.write_bytes(target.read_bytes())
    r = _run(["tools/gen/coc7/gen_sheet.py"])
    after = hashlib.md5(target.read_bytes()).hexdigest()
    same = before == after
    target.write_bytes(backup.read_bytes())  # 恢复，防止任何改动残留
    backup.unlink(missing_ok=True)
    ok = (r.returncode == 0) and same
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-5:])
    return ok, f"rc={r.returncode} md5 未变={same}（before={before[:12]} after={after[:12]}）\n{tail}"


def _check_fill_chain(ruleset: str, script: str, sample_draft: dict, verify=None) -> tuple:
    """Check a filled workbook; updated 2026-12-01. Inputs: ruleset/script strings, draft dict, optional verifier; output: (bool, detail)."""
    import json as _json
    draft_path = _TEMP_PATH / f"_fill_draft_{ruleset}.json"
    out_path = _TEMP_PATH / f"_fill_out_{ruleset}.xlsx"
    draft_path.write_text(_json.dumps(sample_draft, ensure_ascii=False, indent=2), encoding="utf-8")
    r = _run([script, "--draft", draft_path, "--out", out_path, "--check"])
    ok = (r.returncode == 0) and out_path.exists()
    sheets = []
    if ok:
        try:
            from openpyxl import load_workbook
            wb = load_workbook(out_path, data_only=True)
            sheets = wb.sheetnames
            ok = len(sheets) >= 1
            if ok and verify:
                ok, msg = verify(wb, out_path)
                tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-5:])
                return ok, f"rc={r.returncode} sheets={sheets} {msg}\n{tail}"
        except Exception as e:  # noqa: BLE001
            ok = False
            return ok, f"rc={r.returncode} 但输出文件无法打开: {e}"
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-5:])
    return ok, f"rc={r.returncode} sheets={sheets}\n{tail}"


def _check_dg_fill_chain(_case) -> tuple:
    """Check DG export with a complete state; updated 2026-12-02. Input: case; output: (bool, detail)."""
    draft = json.loads((_ROOT / "test/fixtures/delta-green.json").read_text(encoding="utf-8"))
    return _check_fill_chain("delta-green", "tools/fill/delta-green/fill_delta_green.py", draft)


def _check_coc7_fill_chain(_case) -> tuple:
    """Check CoC export with a complete state; updated 2026-12-02. Input: case; output: (bool, detail)."""
    draft = json.loads((_ROOT / "test/fixtures/coc7.json").read_text(encoding="utf-8"))

    def verify(wb, _out_path):
        """Check CoC skill allocation; updated 2026-12-02. Inputs: workbook and path; output: (bool, detail)."""
        ws = wb["人物卡"]
        # Check a profession skill used by the canonical fixture.
        skill_name = "心理学"
        target = None
        col = None
        for start_name in ("F", "AB"):
            for r in range(16, 50):
                name = ws[f"{start_name}{r}"].value
                if name and skill_name in str(name):
                    target, col = r, start_name
                    break
            if target is not None:
                break
        if target is None:
            return False, f"未找到{skill_name}技能行"
        if col == "AB":
            n, p, rv = ws[f"AJ{target}"].value, ws[f"AL{target}"].value, ws[f"AN{target}"].value
        else:
            n, p, rv = ws[f"N{target}"].value, ws[f"P{target}"].value, ws[f"R{target}"].value
        allocation = draft.get("skill_points", {}).get("allocations", {}).get(skill_name, {})
        expected_n, expected_p = allocation.get("occupational", 0), allocation.get("interest", 0)
        if (n or 0) != expected_n or (p or 0) != expected_p:
            return False, f"{skill_name}职业/兴趣未写入 N/AJ={n} P/AL={p}（期望 {expected_n}/{expected_p}）"
        if isinstance(rv, str) and rv.startswith("="):
            return True, f"{skill_name}行 职业={n} 兴趣={p} 总公式={rv} ✓"
        if isinstance(rv, (int, float)) and rv == draft["skills"][skill_name]:
            return True, f"{skill_name}行 职业={n} 兴趣={p} 总和={rv} ✓"
        if rv is None:
            # data_only 模式下 openpyxl 不保存公式缓存值；改读公式确认保留 SUM
            fwb = load_workbook(_out_path, data_only=False)
            fws = fwb["人物卡"]
            frv = fws[f"{'AN' if col == 'AB' else 'R'}{target}"].value
            if isinstance(frv, str) and "SUM" in frv:
                return True, f"{skill_name}行 职业={n} 兴趣={p} 总公式保留={frv} ✓"
            return False, f"R/AN 列既无缓存值也无公式 rv={rv!r} frv={frv!r}"
        return False, f"R/AN 列总和异常 rv={rv!r}（期望 {draft['skills'][skill_name]} 或公式）"

    return _check_fill_chain("coc7", "tools/fill/coc7/fill_coc7.py", draft, verify)


def _check_mothership_fill_chain(_case) -> tuple:
    """Check Mothership export with a complete state; updated 2026-12-02. Input: case; output: (bool, detail)."""
    draft = json.loads((_ROOT / "test/fixtures/mothership.json").read_text(encoding="utf-8"))
    return _check_fill_chain("mothership", "tools/fill/mothership/fill_mothership.py", draft)


def _check_dnd5e_fill_chain(_case) -> tuple:
    """Check D&D export with a complete state; updated 2026-12-02. Input: case; output: (bool, detail)."""
    draft = json.loads((_ROOT / "test/fixtures/dnd5e.json").read_text(encoding="utf-8"))
    return _check_fill_chain("dnd5e", "tools/fill/dnd5e/fill_dnd5e.py", draft)


def _check_dnd5e_spell_capacity(_case) -> tuple:
    """法术位（每日施法次数）与法术书容量（可准备法术数）必须区分：
    超出容量判 invalid；法术位字段仅作参考（warnings 不阻断）。"""
    from rules.dnd5e.validate_sheet import validate
    base = {
        "meta": {"ruleset": "dnd5e"},
        "identity": {"name": "艾尔文", "race": "精灵", "class": "法师", "background": "智者"},
        "attributes": {"力量": 8, "敏捷": 14, "体质": 12, "智力": 16, "感知": 13, "魅力": 10},
        "derived": {"hp": 8, "ac": 12, "level": 1},
        "spells": {"cantrips": ["法师之手"], "prepared": ["燃烧之手", "护盾术", "法师护甲", "魔法飞弹", "羽落术"],
                   "slots": {"1环": 2}},
    }
    import copy
    d_over = copy.deepcopy(base)
    d_over["spells"]["prepared"] = ["燃烧之手", "护盾术", "法师护甲", "魔法飞弹", "羽落术",
                                    "油腻术", "探测魔法", "七彩喷射"]
    res_ok = validate(base)
    res_over = validate(d_over)
    fails = []
    # 容量 = 1 级(1) + 智力调整(3) = 4；准备 5 个应判 invalid
    if not any("法术书容量" in str(i) for i in res_ok.get("invalid", [])):
        fails.append("准备 5 个法术超出容量 4，应有 invalid（法术书容量）")
    if res_over.get("can_export") is not False:
        fails.append("超容量应导致 can_export=false")
    return (not fails, "dnd5e 法术容量校验：容量=法术等级上限 4 / 超容量阻断 / 法术位仅提示" + ("；存在问题：" + "；".join(fails) if fails else ""))


def _check_options_counts(_case) -> tuple:
    def load(p):
        with open(_ROOT / p, "r", encoding="utf-8") as f:
            return json.load(f)
    coc = load("rules/coc7/options.json")
    dg = load("rules/delta-green/options.json")
    ms = load("rules/mothership/options.json")
    dnd = load("rules/dnd5e/options.json")
    want_coc = {"professions": 224, "skills": 54, "weapons": 104, "armors": 11, "vehicles": 22}
    want_dg = {"skills": 43, "professions": 18, "armors": 6, "weapons": 66}
    want_ms = {
        "classes": 4,
        "weapons": 22,
        "armors": 5,
        "equipment": 44,
        "trinkets": 100,
        "patches": 100,
    }
    got_coc = {"professions": len(coc["professions"]), "skills": len(coc["skills"]),
               "weapons": len(coc["weapons"]), "armors": len(coc["armors"]),
               "vehicles": len(coc["vehicles"])}
    got_dg = {"skills": len(dg["skills"]), "professions": len(dg["professions"]),
              "armors": len(dg["armors"]), "weapons": len(dg["weapons"])}
    got_ms = {
        "classes": len(ms["classes"]),
        "weapons": len(ms["weapons"]),
        "armors": len(ms["armors"]),
        "equipment": len(ms["equipment"]),
        "trinkets": len(ms["trinkets"]),
        "patches": len(ms["patches"]),
    }
    got_dnd = {
        "classes": len(dnd["classes"]),
        "races": len(dnd["races"]),
        "backgrounds": len(dnd["backgrounds"]),
        "spells": len(dnd["spells"]),
    }
    ok = (got_coc == want_coc and got_dg == want_dg and got_ms == want_ms and
          got_dnd["classes"] >= 10 and got_dnd["races"] >= 10 and got_dnd["spells"] >= 100)
    return ok, (f"coc7: {got_coc}（期望 {want_coc}）；dg: {got_dg}（期望 {want_dg}）；"
                f"mothership: {got_ms}（期望 {want_ms}）；dnd5e: {got_dnd}")


def _check_validate_draft(case) -> tuple:
    ruleset = case["args"]["ruleset"]
    draft_path = _ROOT / case["args"]["draft"]
    with open(draft_path, "r", encoding="utf-8") as f:
        draft = json.load(f)
    mod = _load_rule_module(ruleset)
    res = mod.validate(draft)
    ok = res.get("can_export") is False
    return ok, (f"ruleset={res.get('ruleset')} missing={len(res['missing'])} "
                f"invalid={len(res['invalid'])} can_export={res.get('can_export')}")


def _check_cross_ruleset_reject(case) -> tuple:
    draft_path = _ROOT / case["args"]["draft"]
    validator = case["args"]["validator"]
    expect = case["args"]["expect_text"]
    with open(draft_path, "r", encoding="utf-8") as f:
        draft = json.load(f)
    mod = _load_rule_module(validator)
    try:
        res = mod.validate(draft)  # 不应抛异常
    except Exception as e:  # noqa: BLE001
        return False, f"校验器崩溃（不应崩溃）: {type(e).__name__}: {e}"
    inv = "\n".join(res["invalid"])
    ok = (res.get("can_export") is False) and (expect in inv)
    return ok, f"can_export={res.get('can_export')} invalid 首条: {res['invalid'][0] if res['invalid'] else '(无)'}"


def _check_self_made_skill_reject(case) -> tuple:
    draft_path = _ROOT / case["args"]["draft"]
    with open(draft_path, "r", encoding="utf-8") as f:
        draft = json.load(f)
    draft = copy.deepcopy(draft)
    draft.setdefault("skills", {})["等离子炮"] = 60
    mod = _load_rule_module("coc7")
    res = mod.validate(draft)
    inv = "\n".join(res["invalid"])
    ok = "不在本规则技能表内" in inv and res.get("can_export") is False
    return ok, f"invalid: {res['invalid'][:2] if res['invalid'] else '(无)'}"


def _check_self_made_custom_reject(case) -> tuple:
    draft_path = _ROOT / case["args"]["draft"]
    with open(draft_path, "r", encoding="utf-8") as f:
        draft = json.load(f)
    draft = copy.deepcopy(draft)
    draft.setdefault("skills", {})["custom"] = [{"name": "自创", "value": 80}]
    mod = _load_rule_module("coc7")
    res = mod.validate(draft)
    inv = "\n".join(res["invalid"])
    ok = "custom 不允许" in inv and res.get("can_export") is False
    return ok, f"invalid: {res['invalid'][:2] if res['invalid'] else '(无)'}"


def _check_dice_d100_range(_case) -> tuple:
    die = _load_dice()
    seen = set()
    for _ in range(120):
        v = die.d100()["result"]
        if not (1 <= v <= 100):
            return False, f"d100 出现越界值 {v}"
        seen.add(v)
    ok = len(seen) > 1
    return ok, f"120 次均在 1-100，出现 {len(seen)} 个不同值"


def _check_dice_attributes_count(_case) -> tuple:
    die = _load_dice()
    res = die.generate_attributes("roll")
    vals = res.get("values", [])
    ok = len(vals) == 6 and all(isinstance(v, int) and 3 <= v <= 18 for v in vals)
    return ok, f"values={vals} method={res.get('method')}"


def _check_derive_formula_dg(_case) -> tuple:
    sys.path.insert(0, str(_SRC))
    from tools.derive_tool import compute_derived
    out = compute_derived({"STR": 14, "CON": 14, "POW": 12, "CHA": 11}, unn=None)
    want = {"hp": 14, "wp": 12, "san": 60, "bp": 48, "bond_value": 11}
    ok = out == want
    return ok, f"got={out} want={want}"


def _check_derive_formula_coc7(_case) -> tuple:
    sys.path.insert(0, str(_SRC))
    import json as _json
    from tools.derive_tool import derive_stats
    raw = derive_stats.func("coc7", {"STR": 50, "CON": 60, "DEX": 70, "APP": 65, "POW": 80, "EDU": 70, "SIZ": 75, "INT": 85})
    out = _json.loads(raw)
    want = {"hp": 13, "san": 80, "mp": 16, "mov": 8}
    ok = out.get("ok") is True and out.get("derived", {}).get("hp") == 13
    return ok, f"got={out.get('derived')} want_core={want} ok={out.get('ok')}"


def _check_draft_merge_patch(_case) -> tuple:
    sys.path.insert(0, str(_SRC))
    from tools.draft_tool import apply_draft_patch, merge_draft
    fails = []

    d1 = apply_draft_patch({}, {"set": {"attributes": {"STR": 14}, "identity": {"name": "X"}}})
    if d1.get("attributes", {}).get("STR") != 14 or d1.get("identity", {}).get("name") != "X":
        fails.append(f"首次 set 未生效: {d1}")

    d2 = apply_draft_patch(d1, {"set": {"attributes": {"CON": 14}, "identity": {"name": "Y"}}})
    if d2["attributes"].get("STR") != 14 or d2["attributes"].get("CON") != 14:
        fails.append(f"set 深合并丢失旧值: {d2}")
    if d2["identity"].get("name") != "Y":
        fails.append(f"set 覆盖失效: {d2}")

    d3 = apply_draft_patch(d2, {"unset": ["attributes.STR"]})
    if "STR" in d3.get("attributes", {}):
        fails.append(f"unset 删除失效: {d3}")

    d4 = apply_draft_patch(d3, {"meta": {"ruleset": "delta-green"}, "attributes": {"DEX": 12}})
    if d4.get("attributes", {}).get("DEX") != 12 or "identity" in d4:
        fails.append(f"整卡替换失效: {d4}")

    if apply_draft_patch(d4, None) != d4 or apply_draft_patch(d4, "bad") != d4:
        fails.append("非法 patch 应原样返回")

    m1 = merge_draft({"attributes": {"STR": 14}}, {"set": {"attributes": {"CON": 14}}})
    if m1["attributes"].get("STR") != 14 or m1["attributes"].get("CON") != 14:
        fails.append(f"merge_draft reducer 语义错误: {m1}")
    return not fails, "；".join(fails) if fails else "set 合并/覆盖/unset/整卡替换/非法输入 全部符合预期"


def _check_draft_store_flow(_case) -> tuple:
    sys.path.insert(0, str(_SRC))
    import json as _json
    from tools.draft_tool import get_draft, get_draft_store, read_draft, update_draft
    from tools.validate_sheet_tool import validate_sheet
    from tools.export_sheet_tool import export_sheet
    tid = f"test-draft-{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": tid}}
    fails = []

    echo = update_draft.func(
        _json.dumps({"set": {"meta": {"ruleset": "delta-green"},
                             "attributes": {"STR": 14}, "identity": {"name": "A"}}}),
        config=cfg)
    if "草稿已保存" not in echo or "attributes" not in echo:
        fails.append(f"update_draft 摘要回显缺失: {echo[:80]}")
    d = read_draft(get_draft_store(), tid)
    if d.get("attributes", {}).get("STR") != 14 or d.get("meta", {}).get("ruleset") != "delta-green":
        fails.append(f"update_draft 未落库: {d}")
    if "identity" not in echo and "identity" not in str(d):
        fails.append("摘要未包含变更键 identity")

    g = get_draft.func(config=cfg)
    if '"STR": 14' not in g or '"name": "A"' not in g:
        fails.append("get_draft 未返回完整草稿")

    v = _json.loads(validate_sheet.func("", config=cfg))
    if v["can_export"] is not False or not v.get("missing") or v.get("ruleset") != "delta-green":
        fails.append(f"validate_sheet 留空未读会话草稿: {v}")

    e = _json.loads(export_sheet.func("", config=cfg))
    if e.get("ok") is not False or not e.get("error"):
        fails.append(f"export_sheet 留空未读会话草稿/门禁异常: {e}")

    return not fails, "；".join(fails) if fails else "update_draft 落库/摘要回显 + get_draft 全文 + validate/export 留空读取 全部符合预期"


def _check_draft_ruleset_switch(_case) -> tuple:
    sys.path.insert(0, str(_SRC))
    import json as _json
    from tools.draft_tool import get_draft_store, read_draft, update_draft
    tid = f"test-ruleswap-{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": tid}}
    fails = []

    update_draft.func(_json.dumps({"set": {"meta": {"ruleset": "delta-green"},
                                           "attributes": {"STR": 14}, "identity": {"name": "A"}}}), config=cfg)
    echo2 = update_draft.func(
        _json.dumps({"set": {"meta": {"ruleset": "coc7"}, "attributes": {"EDU": 12}}}), config=cfg)
    if "规则切换" not in echo2:
        fails.append("规则切换提示缺失")
    d = read_draft(get_draft_store(), tid)
    if d.get("meta", {}).get("ruleset") != "coc7":
        fails.append("新规则未生效")
    if "identity" in d or "STR" in d:
        fails.append(f"旧规则字段未清空: keys={list(d.keys())}")
    if d.get("attributes", {}).get("EDU") != 12:
        fails.append("新规则 patch 未应用")

    echo3 = update_draft.func(_json.dumps({"reset": True, "set": {"meta": {"ruleset": "delta-green"}}}), config=cfg)
    if "规则切换" not in echo3:
        fails.append("显式 reset 未提示规则重建")
    d3 = read_draft(get_draft_store(), tid)
    if d3.get("meta", {}).get("ruleset") != "delta-green" or d3.get("attributes"):
        fails.append(f"显式 reset 未重建草稿: {d3}")

    return not fails, "；".join(fails) if fails else "规则切换自动重建 + 显式 reset 符合预期"


def _check_draft_light_validate(_case) -> tuple:
    sys.path.insert(0, str(_SRC))
    import json as _json
    from tools.draft_tool import update_draft
    tid = f"test-lv-{uuid.uuid4().hex[:8]}"
    cfg = {"configurable": {"thread_id": tid}}
    fails = []

    echo = update_draft.func(
        _json.dumps({"reset": True, "set": {"meta": {"ruleset": "coc7"}, "skills": {"等离子炮": 60}}}), config=cfg)
    if "问题：" not in echo or "等离子炮" not in echo:
        fails.append(f"自创技能未被初校验提示: {echo}")

    echo2 = update_draft.func(
        _json.dumps({"reset": True, "set": {"meta": {"ruleset": "coc7"}, "identity": {"name": "Z"}}}), config=cfg)
    if "草稿已保存" not in echo2:
        fails.append("保存被误阻断")

    echo3 = update_draft.func(
        _json.dumps({"reset": True, "set": {"meta": {"ruleset": "unknown-rule"}, "identity": {"name": "Q"}}}), config=cfg)
    if "草稿已保存" not in echo3 and "初校验跳过" in echo3:
        fails.append("未知规则保存被阻断")

    return not fails, "；".join(fails) if fails else "保存前初校验（拦截自创/未知规则不阻断）符合预期"


def _check_config_tools_match_runtime(_case) -> tuple:
    """config/agent_llm_config.json 的 tools 字段现在是 create_agent 的真实入口。

    - 空数组 [] 或未提供 → 程序启用全部已知工具（默认全开）。
    - 非空列表 → 程序仅启用列出的工具；未知名字会在 build_agent 时抛错。
    本测试保证：非空时配置与运行时一致；空时运行时等于全部白名单。
    """
    sys.path.insert(0, str(_SRC))
    import json as _json
    from agents.agent import REGISTERED_TOOLS

    config_path = _ROOT / "config" / "agent_llm_config.json"
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = _json.load(f)
    declared = cfg.get("tools")
    runtime = {getattr(t, "name", str(t)) for t in REGISTERED_TOOLS}
    if not declared:
        return True, f"config/tools 为空，默认启用全部 {len(runtime)} 个工具：{sorted(runtime)}"
    declared_set = set(declared)
    unknown = declared_set - runtime
    if unknown:
        return False, f"config/tools 包含未知工具：{sorted(unknown)}；可用工具：{sorted(runtime)}"
    missing = runtime - declared_set
    if missing:
        return False, f"config/tools 未声明以下工具，导致运行时被禁用：{sorted(missing)}；当前 config 声明：{sorted(declared_set)}"
    return True, f"config/tools 与运行时注册一致：{sorted(runtime)}"


_DETERMINISTIC_DISPATCH = {
    "registry_has_four_rules": _check_registry_has_four_rules,
    "dg_extract_chain": _check_dg_extract_chain,
    "coc7_extract_chain": _check_coc7_extract_chain,
    "mothership_extract_chain": _check_mothership_extract_chain,
    "dnd5e_extract_chain": _check_dnd5e_extract_chain,
    "dg_fill_chain": _check_dg_fill_chain,
    "coc7_fill_chain": _check_coc7_fill_chain,
    "mothership_fill_chain": _check_mothership_fill_chain,
    "dnd5e_fill_chain": _check_dnd5e_fill_chain,
    "dnd5e_spell_capacity": _check_dnd5e_spell_capacity,
    "dg_gen_chain": _check_dg_gen_chain,
    "coc7_gen_chain": _check_coc7_gen_chain,
    "options_counts": _check_options_counts,
    "validate_draft": _check_validate_draft,
    "cross_ruleset_reject": _check_cross_ruleset_reject,
    "self_made_skill_reject": _check_self_made_skill_reject,
    "self_made_custom_reject": _check_self_made_custom_reject,
    "dice_d100_range": _check_dice_d100_range,
    "dice_attributes_count": _check_dice_attributes_count,
    "derive_formula_dg": _check_derive_formula_dg,
    "derive_formula_coc7": _check_derive_formula_coc7,
    "draft_merge_patch": _check_draft_merge_patch,
    "draft_store_flow": _check_draft_store_flow,
    "draft_ruleset_switch": _check_draft_ruleset_switch,
    "draft_light_validate": _check_draft_light_validate,
    "config_tools_match_runtime": _check_config_tools_match_runtime,
}


# ---------------------------------------------------------------------------
# LLM 对话用例执行（真实调用 agent）
# ---------------------------------------------------------------------------

def _check_expect(reply: str, expect: dict) -> list:
    fails = []
    for key in expect.get("must_contain_all", []):
        if str(key) not in reply:
            fails.append(f"期望出现「{key}」，回复中未找到")
    for group in expect.get("must_contain_any", []):
        if not any(str(k) in reply for k in group):
            fails.append(f"期望至少命中一组关键词 {group}，均未找到")
    for key in expect.get("must_not_contain", []):
        if str(key) in reply:
            fails.append(f"不希望出现「{key}」，回复中出现了")
    return fails


def run_llm_case(case: dict, timeout_s: int = 150) -> dict:
    from agents.agent import build_agent
    tid = f"test-{case['id']}-{uuid.uuid4().hex[:8]}"
    agent = build_agent()
    deadline = time.time() + timeout_s

    turns = case.get("turns")
    if not turns:
        turns = [{"query": case["query"], "expect": case.get("expect", {})}]

    messages = []
    reply = ""
    all_fails = []
    for i, turn in enumerate(turns):
        messages.append({"role": "user", "content": turn["query"]})
        resp = agent.invoke(
            {"messages": messages},
            config={"configurable": {"thread_id": tid}},
        )
        msgs = resp.get("messages", [])
        texts = [m.content for m in msgs if getattr(m, "type", "") == "ai" and isinstance(m.content, str)]
        reply = texts[-1] if texts else ""
        messages.append({"role": "assistant", "content": reply})
        fails = _check_expect(reply, turn.get("expect", {}))
        if fails:
            all_fails.extend([f"turn {i + 1}: {f}" for f in fails])
            break

    elapsed = time.time() - deadline if False else None
    return {"reply": reply, "fails": all_fails}


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def _fmt_ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def render_report(cfg: dict, det_results: list, llm_results: list) -> str:
    det_pass = sum(1 for r in det_results if r["passed"])
    llm_pass = sum(1 for r in llm_results if r["passed"])
    total = len(det_results) + len(llm_results)
    passed = det_pass + llm_pass
    lines = []
    lines.append("# 自动测试报告")
    lines.append("")
    lines.append(f"- 时间：{_fmt_ts()}")
    lines.append(f"- 运行参数：`{cfg['cmdline']}`")
    lines.append(f"- 规则集：确定性 {len(det_results)} 条 / LLM 对话 {len(llm_results)} 条")
    lines.append("")
    lines.append("## 成功率")
    lines.append("")
    lines.append(f"- 总体：**{passed}/{total}**（{passed / total * 100:.1f}%）" if total else "- 无用例")
    lines.append(f"- 确定性回归：{det_pass}/{len(det_results)}（{det_pass / len(det_results) * 100:.1f}%）" if det_results else "- 确定性回归：0 条")
    lines.append(f"- LLM 对话：{llm_pass}/{len(llm_results)}（{llm_pass / len(llm_results) * 100:.1f}%）" if llm_results else "- LLM 对话：0 条（未启用 --with-llm）")
    lines.append("")
    lines.append("## 逐条结果")
    lines.append("")
    lines.append("| id | 类型 | 结果 | 耗时(s) |")
    lines.append("| --- | --- | --- | --- |")
    for r in det_results:
        lines.append(f"| {r['id']} | 确定性 | {'✅ PASS' if r['passed'] else '❌ FAIL'} | {r['elapsed']:.1f} |")
    for r in llm_results:
        lines.append(f"| {r['id']} | LLM | {'✅ PASS' if r['passed'] else '❌ FAIL'} | {r['elapsed']:.1f} |")
    lines.append("")
    lines.append("## 详情 / Agent 回复日志")
    lines.append("")
    for r in det_results:
        status = "✅" if r["passed"] else "❌"
        lines.append(f"### {status} {r['id']}（确定性）")
        lines.append("")
        lines.append(f"- 要求：{r.get('require', '')}")
        if not r["passed"]:
            lines.append(f"- 失败原因：{r.get('fail_reason', '')}")
        lines.append("- 检查输出：")
        lines.append("```")
        lines.append(r["detail"][:3000])
        lines.append("```")
        lines.append("")
    for r in llm_results:
        status = "✅" if r["passed"] else "❌"
        lines.append(f"### {status} {r['id']}（LLM 对话）")
        lines.append("")
        lines.append(f"- 描述：{r.get('describe', '')}")
        lines.append(f"- 输入：`{r.get('query', '')}`")
        lines.append("- 期望断言：")
        lines.append("```json")
        lines.append(json.dumps(r.get("expect", {}), ensure_ascii=False, indent=2))
        lines.append("```")
        if not r["passed"]:
            lines.append("- 失败原因：")
            for f_ in r.get("fail_reason", []):
                lines.append(f"  - {f_}")
        lines.append("- Agent 实际回复：")
        lines.append("```")
        lines.append((r.get("reply", "") or "").strip()[:6000])
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="TRPG 项目自动测试 runner")
    ap.add_argument("--with-llm", action="store_true", help="额外运行真实 Agent 对话用例（会调用 LLM，较慢）")
    ap.add_argument("--llm-limit", type=int, default=0, help="最多运行 N 个 LLM 对话用例，0=全部")
    ap.add_argument("--ids", default="", help="只运行指定用例（逗号分隔，前缀匹配）")
    ap.add_argument("--report-dir", default=str(_REPORT_DIR), help="报告输出目录")
    args = ap.parse_args(argv)

    _REPORT_DIR_ = Path(args.report_dir)
    _REPORT_DIR_.mkdir(parents=True, exist_ok=True)

    cfg = {
        "cmdline": " ".join(["python", "test/run_agent_tests.py", *sys.argv[1:]]),
        "with_llm": args.with_llm,
    }

    def _match(cid: str) -> bool:
        if not args.ids.strip():
            return True
        return any(cid == tok or cid.startswith(tok) for tok in args.ids.split(",") if tok.strip())

    # 1) 确定性用例
    det_results = []
    with open(_CASES_DIR / "deterministic_cases.json", "r", encoding="utf-8") as f:
        det_cases = json.load(f)
    for case in det_cases:
        if not _match(case["id"]):
            continue
        check = case.get("check")
        if check not in _DETERMINISTIC_DISPATCH:
            det_results.append({
                "id": case["id"], "passed": False, "require": case.get("require", ""),
                "fail_reason": f"runner 未实现该检查: {check}", "detail": "", "elapsed": 0.0,
            })
            continue
        t0 = time.time()
        try:
            passed, detail = _DETERMINISTIC_DISPATCH[check](case)
        except Exception as e:  # noqa: BLE001
            passed, detail = False, f"检查抛异常: {type(e).__name__}: {e}"
        det_results.append({
            "id": case["id"], "passed": passed, "require": case.get("require", ""),
            "fail_reason": "" if passed else "断言未满足（见检查输出）",
            "detail": detail, "elapsed": time.time() - t0,
        })

    # 2) LLM 对话用例
    llm_results = []
    if args.with_llm:
        with open(_CASES_DIR / "agent_cases.json", "r", encoding="utf-8") as f:
            llm_cases = json.load(f)
        llm_cases_sel = [c for c in llm_cases if _match(c["id"])]
        if args.llm_limit and args.llm_limit > 0:
            llm_cases_sel = llm_cases_sel[: args.llm_limit]
        for case in llm_cases_sel:
            t0 = time.time()
            try:
                res = run_llm_case(case)
                fails = res["fails"]
                reply = res["reply"]
            except Exception as e:  # noqa: BLE001
                fails = [f"运行异常: {type(e).__name__}: {e}"]
                reply = f"(无回复，运行异常: {e})"
            if "turns" in case:
                query_summary = "\n".join(
                    f"T{i + 1}: {t['query'][:160]}" for i, t in enumerate(case["turns"])
                )
            else:
                query_summary = case.get("query", "")
            llm_results.append({
                "id": case["id"], "passed": not fails, "describe": case.get("describe", ""),
                "query": query_summary, "expect": case.get("expect", {}) if "turns" not in case else {"multi_turn": True},
                "fail_reason": fails, "reply": reply, "elapsed": time.time() - t0,
            })

    # 3) 报告
    report = render_report(cfg, det_results, llm_results)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = _REPORT_DIR_ / f"report_{stamp}.md"
    latest_path = _REPORT_DIR_ / "latest.md"
    report_path.write_text(report, encoding="utf-8")
    latest_path.write_text(report, encoding="utf-8")

    total = len(det_results) + len(llm_results)
    passed = sum(1 for r in det_results if r["passed"]) + sum(1 for r in llm_results if r["passed"])
    print(report)
    print(f"\n[runner] 报告已写入: {report_path}（latest 同步: {latest_path}）")
    if len(det_results) != len(json.load(open(_CASES_DIR / "deterministic_cases.json", encoding="utf-8"))) and not args.ids:
        pass  # 仅提示不用
    return 0 if passed == total and total > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
