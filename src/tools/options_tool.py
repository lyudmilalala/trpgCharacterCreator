"""权威可选项读取与模糊匹配工具（多规则通用版）。

- list_options : 读取当前规则 options.json 中任意顶层键对应的可选项列表。
  传入具体 options_type（如 professions/weapons/classes/races/spells）时返回该列表；
  未传入时返回所有顶层选项的摘要。
- resolve_choice: 把玩家不精确的描述 / 俗名，模糊匹配回归到权威清单中的精确名称，
  并返回该精确项的完整参数。
- init_skills: 仅对支持「职业+固定/可选技能铺底」结构的规则（如 delta-green）生效，
  其它规则会返回提示。

Delta Green 历史专用逻辑（组合职业拆分、武器别名关键词等）保留在兼容路径中，
仅在 ruleset_id='delta-green' 且调用旧参数时触发。
"""
from __future__ import annotations

import difflib
import json
import re

from langchain.tools import tool
from tools.authoritative import get_option_key_info, list_option_keys, load_options, load_character_rules, load_skill_tree

_DEFAULT = "delta-green"


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").strip())


# ---------------------------------------------------------------------------
# 通用可选项查询
# ---------------------------------------------------------------------------

def _summarize_item(item):
    """把 options 列表项摘要成可展示对象（保留 name 字段，其它做节选）。"""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        out = {"name": item.get("name", "(未命名)")}
        # 保留少量常用字段供 LLM 参考
        for k in ("key", "value", "base", "cost", "cost_cr", "cost_per", "range", "range_band", "range_m", "range_unit", "range_values", "range_formula", "range_description", "radius_m", "radius_description", "price", "price_currency", "price_1920s", "price_modern", "price_unspecified_era", "price_description", "damage", "skill", "bonds",
                  "price_1920s_minimum", "price_modern_minimum", "price_1920s_description", "price_modern_description",
                  "credit_range", "skill_points", "occupational_skills", "optional_skills", "source",
                  "ring", "level", "school"):
            if k in item:
                v = item[k]
                if isinstance(v, (list, dict)) and len(v) > 5:
                    out[k] = f"<{type(v).__name__} len={len(v)}>"
                else:
                    out[k] = v
        return out
    return repr(item)


@tool
def list_options(ruleset_id: str = _DEFAULT, options_type: str = "", offset: int = 0,
                 source: str = "", locale: str = "zh-CN") -> str:
    """读取当前规则下的权威可选项清单。

    Args:
        ruleset_id: 规则标识（如 delta-green / coc7 / mothership / dnd5e）。
        options_type: 要查询的 options.json 顶层键名。
            为空时返回所有顶层键摘要；
            为具体键名（如 professions / weapons / classes / races / spells）时返回该列表。
        offset: 分页偏移量（默认 0）。当 count > returned 时请继续用 offset 取下一页。
        source: 规则书来源过滤（如 PHB / 扩展）。为空不过滤；非空时只返回 source 字段匹配的项。
        locale: Mothership 射程显示语言（zh-CN 或 en），不影响稳定标识。

    返回:
        JSON：ok=true 时含 options_type / count / returned / has_more / offset / items 或顶层键摘要。
        当列表超过一页时，返回 has_more=true 与提示，供继续用 offset 取下一页。
    """
    try:
        opt = load_options(ruleset_id)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"加载规则数据失败：{e}"}, ensure_ascii=False)

    # Expose independent Mothership rule assets to the agent on demand.
    if ((ruleset_id == "mothership" and options_type in ("skill_tree", "character_rules"))
            or (ruleset_id in ("delta-green", "coc7", "dnd5e") and options_type == "character_rules")):
        try:
            data = load_skill_tree(ruleset_id) if options_type == "skill_tree" else load_character_rules(ruleset_id)
            return json.dumps({"ok": True, "ruleset_id": ruleset_id, "options_type": options_type, "data": data}, ensure_ascii=False)
        except (OSError, ValueError, KeyError) as exc:
            return json.dumps({"ok": False, "error": f"加载规则数据失败：{exc}"}, ensure_ascii=False)

    if ruleset_id == "mothership" and options_type == "skills":
        return json.dumps({"ok": True, "ruleset_id": ruleset_id, "options_type": options_type, "data": opt.get("skills", {})}, ensure_ascii=False)

    if ruleset_id == "mothership" and options_type == "range_bands":
        try:
            from tools.authoritative import load_range_labels
            rules = load_character_rules(ruleset_id)
            labels = load_range_labels(ruleset_id, locale)
            data = {key: {**value, "label": labels.get(key, key)} for key, value in rules["range_bands"].items()}
            return json.dumps({"ok": True, "ruleset_id": ruleset_id, "options_type": options_type, "locale": locale, "data": data}, ensure_ascii=False)
        except (OSError, ValueError, KeyError) as exc:
            return json.dumps({"ok": False, "error": f"加载射程数据失败：{exc}"}, ensure_ascii=False)

    # 兼容旧行为：delta-green 未指定类型时返回格式化摘要
    if not options_type and ruleset_id == "delta-green":
        return _legacy_list_options_delta_green(opt)

    if not options_type:
        return json.dumps({
            "ok": True,
            "ruleset_id": ruleset_id,
            "options_type": None,
            "available_keys": list_option_keys(ruleset_id),
            "top_level_summary": get_option_key_info(ruleset_id),
            "hint": "使用 list_options(ruleset_id, options_type='具体键名') 查询某类可选项。",
        }, ensure_ascii=False)

    if options_type not in opt:
        return json.dumps({
            "ok": False, "ruleset_id": ruleset_id, "options_type": options_type,
            "error": f"options.json 中不存在键「{options_type}」。可用键：{list(opt.keys())}",
        }, ensure_ascii=False)

    data = opt[options_type]
    if isinstance(data, list):
        try:
            offset = max(0, int(offset or 0))
        except Exception:  # noqa: BLE001
            offset = 0
        src_q = (source or "").strip()
        pool = data
        if src_q:
            def _src(x):
                if isinstance(x, dict):
                    s = x.get("source")
                    return str(s) if s is not None else ""
                return ""
            pool = [x for x in data if _src(x) == src_q]
        page = pool[offset:offset + 50]
        items = [_summarize_item(x) for x in page]
        has_more = (offset + len(page)) < len(pool)
        return json.dumps({
            "ok": True, "ruleset_id": ruleset_id, "options_type": options_type,
            "count": len(pool), "returned": len(items), "offset": offset,
            "has_more": has_more, "items": items,
            "hint": (f"共 {len(pool)} 条，已显示第 {offset + 1}-{offset + len(page)} 条。"
                     if has_more else f"共 {len(pool)} 条，已全部显示。"),
        }, ensure_ascii=False)

    if isinstance(data, dict):
        return json.dumps({
            "ok": True, "ruleset_id": ruleset_id, "options_type": options_type,
            "type": "dict", "keys": list(data.keys())[:50], "count": len(data),
        }, ensure_ascii=False)

    return json.dumps({
        "ok": True, "ruleset_id": ruleset_id, "options_type": options_type,
        "type": type(data).__name__, "value": str(data)[:500],
    }, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 通用模糊匹配
# ---------------------------------------------------------------------------

def _item_name(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("name") or item.get("key") or ""
    return ""


@tool
def resolve_choice(free_text: str, category: str = "occupation",
                   ruleset_id: str = _DEFAULT) -> str:
    """根据玩家对某类可选项的非精确描述，返回权威清单中的最接近精确项。

    Args:
        free_text: 玩家描述，如“热爱天空”“我要一把剑”。
        category: 类别标识。对 delta-green 保留旧别名：
            occupation(职业) / weapon(武器) / armor(护甲)。
            对新规则直接传 options.json 顶层键名，如 classes / races / spells / equipment。
        ruleset_id: 规则标识。

    返回:
        JSON：ok=true 时含 matched 列表（最多 5 项，每项含完整数据）。
    """
    # 兼容旧行为：delta-green 的职业/武器/护甲匹配保持原逻辑
    legacy_categories = {
        "occupation", "职业", "profession",
        "weapon", "武器",
        "armor", "护甲",
    }
    if ruleset_id == "delta-green" and category in legacy_categories:
        return _legacy_resolve_choice_delta_green(free_text, category)

    try:
        opt = load_options(ruleset_id)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"ok": False, "error": f"加载规则数据失败：{e}"}, ensure_ascii=False)

    options_type = category
    if options_type not in opt:
        return json.dumps({
            "ok": False, "ruleset_id": ruleset_id, "category": category,
            "error": f"options.json 中不存在键「{options_type}」。可用键：{list(opt.keys())}",
        }, ensure_ascii=False)

    data = opt[options_type]
    if not isinstance(data, list):
        return json.dumps({
            "ok": False, "ruleset_id": ruleset_id, "category": category,
            "error": f"「{options_type}」不是列表，无法做模糊匹配。",
        }, ensure_ascii=False)

    q = _norm(free_text)
    if not q:
        return json.dumps({"ok": False, "error": "匹配文本为空"}, ensure_ascii=False)

    names = [_item_name(x) for x in data]
    matches = difflib.get_close_matches(q, [_norm(n) for n in names if n], n=5, cutoff=0.3)
    # 建立 规范化名 -> 原始下标 映射
    norm_to_idx = {}
    for i, n in enumerate(names):
        if n:
            norm_to_idx.setdefault(_norm(n), i)

    choices = []
    seen = set()
    for m in matches:
        idx = norm_to_idx.get(m)
        if idx is None:
            continue
        if idx in seen:
            continue
        seen.add(idx)
        item = data[idx]
        choices.append({
            "matched_term": f"「{free_text}」→ {_item_name(item)}",
            "item": item,
        })

    # 兜底关键词包含
    if not choices:
        for i, n in enumerate(names):
            if not n:
                continue
            if q in _norm(n) or _norm(n) in q:
                if i not in seen:
                    seen.add(i)
                    choices.append({
                        "matched_term": f"「{free_text}」→ {_item_name(data[i])}",
                        "item": data[i],
                    })
                    if len(choices) >= 5:
                        break

    if not choices:
        return json.dumps({
            "ok": False, "ruleset_id": ruleset_id, "category": category,
            "matched": [], "error": f"未在权威清单中找到与「{free_text}」相近的「{category}」",
        }, ensure_ascii=False)

    return json.dumps({
        "ok": True, "ruleset_id": ruleset_id, "category": category,
        "matched": choices,
    }, ensure_ascii=False)


@tool
def init_skills(ruleset_id: str = _DEFAULT, profession: str = "") -> str:
    """铺底全部技能的初始值（仅对 delta-green 等「职业+固定/可选技能」结构生效）。

    其它规则返回提示，由模型按该规则 options.json 的 skills/classes 等自行计算。
    """
    if ruleset_id != "delta-green":
        return json.dumps({
            "ok": False,
            "error": f"init_skills 当前仅支持 delta-green 的职业技能铺底；规则「{ruleset_id}」请直接用 list_options 查询 skills/classes 后按规则分配。",
        }, ensure_ascii=False)
    return _legacy_init_skills_delta_green(profession)


# ---------------------------------------------------------------------------
# Delta Green 兼容逻辑（保持原有行为，避免破坏现有测试与对话）
# ---------------------------------------------------------------------------


def _split_combo(name: str):
    return [x.strip() for x in name.split("或") if x.strip()]


def _prof_groups(opt) -> dict:
    """canonical 组合名 -> 该职业的技能点/参数集合"""
    groups = {}
    for p in opt.get("professions", []):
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


def _split_index(opt) -> dict:
    """分项(飞行员) -> 组合名(飞行员或水手)"""
    idx = {}
    for p in opt.get("professions", []):
        for part in _split_combo(p["name"]):
            idx[part] = p["name"]
    return idx


def _weapon_rows(options) -> list:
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


def _derive_for_dg(options) -> dict:
    """DG 校验器风格的派生枚举（保持与旧 list_options 一致）。"""
    return {
        "ATTRS": [a["key"] for a in options["attributes"]["list"]],
        "ATTR_CN": {a["key"]: a["name"] for a in options["attributes"]["list"]},
        "SKILLS": [s["name"] for s in options["skills"]],
        "ARMORS": [a["name"] for a in options["armors"]],
        "TRAUMAS": [t["name"] for t in options["traumas"]],
        "PROFESSIONS": [p["name"] for p in options["professions"]],
    }


def _legacy_list_options_delta_green(opt) -> str:
    O = _derive_for_dg(opt)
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
                "name": part,
                "canonical": canonical,
                "is_split": len(parts) > 1,
                "bonds": g.get("bonds"),
                "occupational_skills": g.get("occupational_skills") or [],
                "optional_skills": g.get("optional_skills") or [],
            })

    attr_methods = []
    for m in opt["attributes"].get("generation_methods", []):
        attr_methods.append({k: m.get(k) for k in ("key", "name", "total") if k in m})

    payload = {
        "ok": True,
        "ruleset_id": "delta-green",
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


def _legacy_resolve_choice_delta_green(free_text: str, category: str) -> str:
    opt = load_options("delta-green")
    O = _derive_for_dg(opt)
    q = _norm(free_text)
    if not q:
        return json.dumps({"ok": False, "error": "匹配文本为空"}, ensure_ascii=False)

    choices = []

    if category in ("occupation", "职业", "profession"):
        split_idx = _split_index(opt)
        groups = _prof_groups(opt)
        hit_canon = _keyword_hits(q, OCCUPATION_KEYWORDS, 4)
        chosen = hit_canon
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
                cands.append(r["name"])
                alias_of[r["name"]] = r
                for a in r.get("aliases", []):
                    cands.append(a)
                    alias_of[a] = r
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


def _legacy_init_skills_delta_green(profession: str) -> str:
    opt = load_options("delta-green")
    if not isinstance(opt, dict) or "skills" not in opt:
        return json.dumps({"ok": False, "error": "可选项清单缺少 skills 数据"}, ensure_ascii=False)

    base_map = {}
    for s in opt["skills"]:
        base_map[s["name"]] = s.get("base", 0)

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
    for f in combo.get("occupational_fixed", []):
        sk = f.get("skill", "")
        val = f.get("value") or 0
        if sk in initial and initial[sk] < val:
            initial[sk] = val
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
