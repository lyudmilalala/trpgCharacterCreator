"""权威可选项读取与模糊匹配工具。

- list_options : 以《可选项清单.json》为唯一事实来源，向智能体暴露精确可选项。
    - 组合职业（如「飞行员或水手」）会拆分为 飞行员 / 水手 两个分项展示，
      二者共享同一组技能点 / 重要关系数（canonical 仍指向原组合名）。
    - 武器携带精确统计（skill/range/damage/lethality/radius/ammo/AP/cost 等）。
- resolve_choice: 把玩家不精确的描述 / 俗名 / 昵称，模糊匹配回归到权威清单中的精确名称，
   并返回该精确项的完整参数（职业含其专业技能点分配规则），供智能体据此推荐与落卡。
"""
from __future__ import annotations

import json
import re
import difflib

from langchain.tools import tool
from tools.authoritative import load_options, load_validator

_DEFAULT = "delta-green"


def _derive(options) -> dict:
    return load_validator().derive(options)


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").strip())


def _split_combo(name: str):
    return [x.strip() for x in name.split("或") if x.strip()]


def _prof_groups(options) -> dict:
    """canonical 组合名 -> 该职业的技能点/参数集合"""
    groups = {}
    for p in options.get("professions", []):
        occ = []
        for f in p.get("occupational_fixed", []):
            occ.append(f"{f.get('skill', '')} {f.get('value', '')}".strip())
        for c in p.get("occupational_choices", []):
            for op in c.get("options", []):
                occ.append(f"{op.get('skill', '')} {op.get('value', '')}".strip())
        groups[p["name"]] = {
            "bonds": p.get("bonds"),
            "occupational_skills": sorted(set(occ)),
            "optional_skills": [o.get("skill", "") for o in p.get("optional_skills", [])],
            "recommended_attrs": p.get("recommended_attrs") or [],
        }
    return groups


def _split_index(options) -> dict:
    """分项(飞行员) -> 组合名(飞行员或水手)"""
    idx = {}
    for p in options.get("professions", []):
        for part in _split_combo(p["name"]):
            idx[part] = p["name"]
    return idx


def _weapon_rows(options) -> list:
    from tools.authoritative import _DEFAULT_RULESET  # 仅为兼容占位，不使用
    rows = []
    for w in options.get("weapons", []):
        rows.append({
            "name": w["name"],
            "skill": w.get("skill"),
            "range": w.get("range"),
            "damage": w.get("damage"),
            "lethality": w.get("lethality"),
            "radius": w.get("radius"),
            "ammo": w.get("ammo"),
            "armor_piercing": w.get("armor_piercing"),
            "cost": w.get("cost"),
            "restricted": bool(w.get("restricted")),
            "special_training": bool(w.get("special_training")),
            "aliases": w.get("aliases") or [],
        })
    return rows


def _guard_dg(ruleset_id: str):
    """DG 专属辅助工具守卫：仅对 delta-green 结构生效，防跨规则误用。"""
    if ruleset_id != "delta-green":
        return json.dumps({
            "ok": False,
            "error": f"该辅助能力基于 delta-green 数据结构；规则「{ruleset_id}」请按 shared/rules-registry.json 的 coc7 步骤引导。",
        }, ensure_ascii=False)
    return None


@tool
def list_options(ruleset_id: str = _DEFAULT) -> str:
    """读取当前规则下权威可选项：职业（含组合拆分）、技能、护甲、武器（含统计）、创伤、属性生成方式等。

    所有职业/技能/护甲/武器/创伤必须严格取自本工具返回结果中的精确名称；组合职业已拆分展示，
    例如「飞行员或水手」会同时给出 飞行员、水手 两个分项，二者使用同一套技能点与重要关系数。
    """
    guard = _guard_dg(ruleset_id)
    if guard:
        return guard
    opt = load_options(ruleset_id)
    O = _derive(opt)
    groups = _prof_groups(opt)
    split_idx = _split_index(opt)

    profs, seen = [], set()
    for canonical in O["PROFESSIONS"]:
        parts = _split_combo(canonical)
        g = groups.get(canonical, {})
        display = parts if len(parts) > 1 else [canonical]
        for part in display:
            if part in seen:
                continue
            seen.add(part)
            profs.append({
                "name": part,                       # 给玩家看到/选择的分项名
                "canonical": canonical,             # 规则书精确定名（组）
                "is_split": len(parts) > 1,
                "bonds": g.get("bonds"),
                "occupational_skills": g.get("occupational_skills") or [],
                "optional_skills": g.get("optional_skills") or [],
            })

    attr_methods = []
    for m in opt["attributes"]["generation_methods"]:
        attr_methods.append({k: m.get(k) for k in ("key", "name", "total")})

    payload = {
        "ok": True,
        "ruleset_id": ruleset_id,
        "attribute_min": opt["attributes"].get("min"),
        "attribute_max": opt["attributes"].get("max"),
        "attribute_generation_methods": attr_methods,
        "professions": profs,
        "skills": O["SKILLS"],
        "extra_skill_points": opt.get("extra_skill_points"),
        "armors": O["ARMORS"],
        "weapons": _weapon_rows(opt),
        "traumas": O["TRAUMAS"],
        "note": "职业分项(飞行员/水手等)与组合名(飞行员或水手)共享同一套技能点/重要关系；写入卡中可用分项名或精确组合名。",
    }
    return json.dumps(payload, ensure_ascii=False)


# 语义关键词 → 权威精确项（仅使用清单中真实存在的名称；用于把描述性/俗名请求映射回精确项）
OCCUPATION_KEYWORDS = {
    "天空": ["飞行员或水手"], "飞行": ["飞行员或水手"], "驾驶": ["飞行员或水手"],
    "航空": ["飞行员或水手"], "机师": ["飞行员或水手"],
    "船": ["飞行员或水手"], "航海": ["飞行员或水手"], "水手": ["飞行员或水手"],
    "考古": ["人类学家或历史学家"], "历史": ["人类学家或历史学家"], "遗迹": ["人类学家或历史学家"],
    "博物馆": ["人类学家或历史学家"],
    "计算机": ["计算机科学家或工程师"], "编程": ["计算机科学家或工程师"],
    "软件": ["计算机科学家或工程师"], "工程师": ["计算机科学家或工程师"],
    "医生": ["医生"], "大夫": ["医生"], "医疗": ["医生"], "医院": ["医生"],
    "护士": ["护士或护理人员"], "护理": ["护士或护理人员"],
    "科学家": ["科学家"], "研究": ["科学家"], "实验室": ["科学家"],
    "特种": ["特种作战员"], "突击": ["特种作战员"],
    "士兵": ["士兵或海军陆战队员"], "军队": ["士兵或海军陆战队员"], "军人": ["士兵或海军陆战队员"],
    "海军": ["士兵或海军陆战队员"],
    "罪犯": ["罪犯"], "犯罪": ["罪犯"], "黑帮": ["罪犯"], "骗子": ["罪犯"],
    "消防": ["消防队员"], "救火": ["消防队员"],
    "外交": ["外事官员"], "领事": ["外事官员"], "外事": ["外事官员"],
    "情报分析": ["情报分析员"], "分析师": ["情报分析员"],
    "情报": ["情报官员", "情报分析员"],
    "律师": ["律师或商务主管"], "法律": ["律师或商务主管"], "诉讼": ["律师或商务主管"],
    "商务": ["律师或商务主管", "项目群经理"], "主管": ["律师或商务主管", "项目群经理"],
    "商人": ["律师或商务主管"],
    "媒体": ["媒体专家"], "记者": ["媒体专家"], "新闻": ["媒体专家"],
    "警察": ["警察"], "警官": ["警察"], "刑警": ["警察"], "侦探": ["警察"],
    "项目管理": ["项目群经理"], "项目经理": ["项目群经理"],
    "联邦": ["联邦探员"], "探员": ["联邦探员"], "特工": ["联邦探员"],
}

WEAPON_KEYWORDS = {
    "双截棍": ["伸缩警棍", "警棍", "木棍", "高尔夫球棒"],
    "棍": ["伸缩警棍", "警棍", "木棍", "棒球棍", "高尔夫球棒"],
    "剑": ["剑", "长剑", "双手剑", "格斗短剑"],
    "刀": ["匕首", "大型匕首", "格斗短剑", "大砍刀"],
    "匕首": ["匕首", "大型匕首"],
    "手枪": ["轻型手枪", "中型手枪", "重型手枪"], "左轮": ["重型手枪"],
    "步枪": ["轻型步枪", "卡宾枪", "重型步枪", "超重型步枪"],
    "卡宾": ["卡宾枪"], "狙击": ["超重型步枪", "重型步枪"],
    "霰弹": ["霰弹枪（霰弹弹丸）", "霰弹枪（独头弹）"], "猎枪": ["霰弹枪（霰弹弹丸）"],
    "冲锋枪": ["冲锋枪"],
    "电击": ["电击枪", "电棍", "投射式电击枪"], "泰瑟": ["电击枪"],
    "机枪": ["通用机关枪", "重型机关枪", "轻型机关枪", "转轮机枪", "机炮"],
    "手榴弹": ["手榴弹", "投掷用闪光弹", "投掷用催泪瓦斯手雷"],
    "炸药": ["铵油炸药", "C4塑胶炸药包", "简易爆炸装置"],
    "斧": ["短柄斧", "伐木斧", "印第安战斧"],
    "矛": ["长矛"],
    "喷火器": ["手持式喷火器", "军用喷火器"],
    "胡椒": ["胡椒喷雾罐", "胡椒喷雾钥匙扣"],
}


def _keyword_hits(query: str, kw_map: dict, max_n: int) -> list:
    """按关键词长度降序扫描 query，返回命中的权威精确名（去重、保序）。"""
    hits = []
    for kw in sorted(kw_map, key=len, reverse=True):
        if not kw:
            continue
        if kw in query:
            for cand in kw_map[kw]:
                if cand not in hits:
                    hits.append(cand)
    return hits[:max_n]


def _resolve_choice_impl(free_text: str, category: str, ruleset_id: str) -> str:
    guard = _guard_dg(ruleset_id)
    if guard:
        return guard
    opt = load_options(ruleset_id)
    O = _derive(opt)
    q = _norm(free_text)
    if not q:
        return json.dumps({"ok": False, "error": "匹配文本为空"}, ensure_ascii=False)

    choices = []

    if category in ("occupation", "职业", "profession"):
        split_idx = _split_index(opt)
        groups = _prof_groups(opt)
        hit_canon = _keyword_hits(q, OCCUPATION_KEYWORDS, 4)
        chosen = hit_canon
        # 关键词未命中时兜底：把 query 与「分项名+组合名」做 difflib
        if not chosen:
            cands = list(split_idx.keys()) + list(groups.keys())
            chosen = [split_idx.get(m, m) for m in difflib.get_close_matches(q, cands, n=4, cutoff=0.3)]
        for canonical in chosen:
            g = groups.get(canonical, {})
            choices.append({
                "matched_term": f"「{free_text}」→ {canonical}",
                "canonical": canonical,
                "is_split": canonical in split_idx.values() or any(canonical == v for v in split_idx.values()),
                "bonds": g.get("bonds"),
                "occupational_skills": g.get("occupational_skills"),
                "optional_skills": g.get("optional_skills"),
                "recommended_attrs": g.get("recommended_attrs"),
            })
    elif category in ("weapon", "武器"):
        rows = _weapon_rows(opt)
        hit_names = _keyword_hits(q, WEAPON_KEYWORDS, 6)
        chosen = hit_names
        if not chosen:
            cands, alias_of = [], {}
            for r in rows:
                cands.append(r["name"]); alias_of[r["name"]] = r
                for a in r["aliases"]:
                    cands.append(a); alias_of[a] = r
            for m in difflib.get_close_matches(q, cands, n=6, cutoff=0.3):
                r = alias_of.get(m)
                if r and r["name"] not in chosen:
                    chosen.append(r["name"])
        for name in chosen:
            r = next((w for w in rows if w["name"] == name), None)
            if not r:
                continue
            choices.append({
                "matched_term": f"「{free_text}」→ {name}",
                "canonical": r["name"],
                "skill": r["skill"], "range": r["range"], "damage": r["damage"],
                "lethality": r["lethality"], "radius": r["radius"], "ammo": r["ammo"],
                "armor_piercing": r["armor_piercing"], "cost": r["cost"],
                "restricted": r["restricted"], "special_training": r["special_training"],
            })
    elif category in ("armor", "护甲"):
        for n in difflib.get_close_matches(q, O["ARMORS"], n=3, cutoff=0.4):
            choices.append({"matched_term": n, "canonical": n})
    else:
        return json.dumps({"ok": False, "error": f"未知类别：{category}"}, ensure_ascii=False)

    if not choices:
        return json.dumps({"ok": False, "matched": [], "error":
                           f"未在权威清单中找到与「{free_text}」相近的「{category}」"}, ensure_ascii=False)
    return json.dumps({"ok": True, "category": category, "matched": choices}, ensure_ascii=False)


@tool
def resolve_choice(free_text: str, category: str = "occupation",
                   ruleset_id: str = _DEFAULT) -> str:
    """根据玩家对职业/武器的非精确描述或俗名，返回权威清单中的最接近精确项及其完整参数。
    category 取值：occupation(职业) / weapon(武器) / armor(护甲)。
    例：描述“热爱天空”→ 职业返回 飞行员（canonical=飞行员或水手，含其专业技能点分配）；
        说“我要一根双截棍”→ 武器返回 伸缩警棍 等最接近精确定名，并把玩家称谓记为匹配词。
    """
    return _resolve_choice_impl(free_text, category, ruleset_id)


@tool
def init_skills(ruleset_id: str = _DEFAULT, profession: str = "") -> str:
    """铺底全部技能的初始值（含非职业技能的基础值），供后续分配额外技能点。

    Delta Green 规则：无论技能是否本职，每个技能都有其**基础值**（base，如闪避=30、
    会计学=10、警觉=20）；本职技能再被职业覆盖为指定等级。返回：
    - base_map：所有 43 项技能的基础值（来自权威可选项清单）；
    - default_initial：已计入本职固定技能的初始铺底表（direct 取值优先，重复技能记为 highest；
      待玩家在「二选一/多选一」中选定后才定格的用 pending 标注）；
    - pending_choices：需要玩家选定的本职「或」选项；
    - optional_session：可选技能池（玩家再从中挑选若干项加值）。

    Args:
        ruleset_id: 规则标识（默认 delta-green）。
        profession: 玩家选定/拆分出的职业（如“飞行员”“人类学家或历史学家”）。

    Returns:
        JSON：每技能的 基础值/初始铺底值 与待定选择；无该职业时返回清晰错误。
    """
    guard = _guard_dg(ruleset_id)
    if guard:
        return guard
    try:
        opt = load_options(ruleset_id)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"加载可选项清单失败：{e}"}, ensure_ascii=False)
    if not isinstance(opt, dict) or "skills" not in opt:
        return json.dumps({"ok": False, "error": "可选项清单缺少 skills 数据"}, ensure_ascii=False)

    # 1) 基础值（所有规则技能，非本职也保有）
    base_map = {}
    for s in opt["skills"]:
        base_map[s["name"]] = s.get("base", 0)

    # 2) 找职业（支持组合名拆分出的分项）
    prof = (profession or "").strip()
    combo = None
    for p in opt.get("professions", []):
        if p["name"] == prof:
            combo = p
            break
    if combo is None:
        for p in opt.get("professions", []):
            if prof in _split_combo(p["name"]):
                combo = p
                break
    if combo is None:
        return json.dumps({"ok": False, "error": f"职业「{prof}」不在权威职业清单内，无法铺底初始技能值"},
                          ensure_ascii=False)

    initial = dict(base_map)
    pending = []
    # fixed：固定本职技能直接覆盖为指定等级；同一技能多项时记最高，供玩家再定
    for f in combo.get("occupational_fixed", []):
        sk = f.get("skill", "")
        val = f.get("value") or 0
        if sk in initial and initial[sk] < val:
            initial[sk] = val
    # choices：二选一/多选一，先标 pending，由玩家选定后定格
    for c in combo.get("occupational_choices", []):
        opts = [{**o, "desc": f"{o.get('skill')} {o.get('value')}"} for o in c.get("options", [])]
        pending.append({"pick": c.get("pick", 1), "options": opts})

    optional = [{"skill": o.get("skill", ""), "value": o.get("value") or 0,
                 "desc": f"{o.get('skill')} {o.get('value')}"}
                for o in combo.get("optional_skills", [])]
    return json.dumps({
        "ok": True,
        "profession": combo["name"],
        "base_map": base_map,
        "default_initial": initial,
        "pending_choices": pending,
        "optional_pick": combo.get("optional_pick", 0),
        "optional_session": optional,
        "final_formula": {
            "非本职技能": "终值 = 基础值(base) + 额外技能点分配值",
            "本职技能": "终值 = 职业指定等级 + 额外技能点分配值",
            "本职或选项(经玩家选定定格后)": "终值 = 所选等级 + 额外技能点分配值",
        },
        "hint": "以 default_initial 为各技能起点；非本职技能保留其基础值（如闪避=30），"
                "本职‘或’选项经玩家选定后再定格对应技能；最后在上面分配额外技能点(8×20)，"
                "终值一律按 final_formula 计算：非本职=基础值+额外，本职=职业等级+额外。",
    }, ensure_ascii=False)