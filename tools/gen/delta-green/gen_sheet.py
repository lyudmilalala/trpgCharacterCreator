#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Delta Green 角色卡 HTML 生成器 —— options.json → character-sheet.html 可复算链路

设计原则
--------
Delta Green 的 character-sheet.html 是**手写**的（41766 B），数据硬编码在 281–381 行
六个 JS 常量里：ATTRS / ATTR_EN / BASE_SKILLS / PROFESSIONS / ARMOR / WEAPONS。
手写导致两个问题：
  1. options.json 改了，HTML 不会跟着变（本次外语/人源情报两处基础值就是这样漏同步的）；
  2. HTML 里的武器表比 options.json 少 12 条，且与规则书原文的合并写法不一致。

本脚本不重写整个 HTML，而是**保留 HTML 的骨架（CSS / 布局 / 交互 JS 全部人工维护）**，
只把六个数据常量块替换为从 options.json 生成的内容。这样：
  - 改数据只需要改 options.json（或改 extract 脚本重跑），再跑本脚本；
  - 布局和交互仍然可以人工调，不会被脚本覆盖掉。

用法
----
    python3 tools/gen/delta-green/gen_sheet.py            # 生成并写入
    python3 tools/gen/delta-green/gen_sheet.py --check    # 只比对不写入，有差异退出码 2
    python3 tools/gen/delta-green/gen_sheet.py --out /tmp/x.html
"""

import argparse
import json
import os
import re
import sys
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OPTIONS = os.path.join(ROOT, "rules", "delta-green", "options.json")
SHEET = os.path.join(ROOT, "rules", "delta-green", "character-sheet.html")

DASH = "—"

# 规则书 12 章把武器分成 5 类；options.json 的 category 是紧凑写法，
# HTML 下拉里用的是带空格的展示写法。
CAT_DISPLAY = {
    "徒手/近战": "徒手 / 近战武器",
    "枪械": "枪械",
    "重型武器": "重型武器",
    "爆炸物/火炮": "爆炸物 / 火炮",
    "特殊/非致命": "特殊 / 非致命",
}

MELEE_CATS = {"徒手/近战"}


def js_str(s):
    """转成 JS 双引号字符串字面量。"""
    if s is None:
        return DASH
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


def render_attrs(opt):
    names = [a["name"] for a in opt["attributes"]["list"]]
    return "[" + ", ".join(f'"{js_str(n)}"' for n in names) + "]"


def render_attr_en(opt):
    pairs = [f'"{js_str(a["name"])}": "{js_str(a["key"])}"' for a in opt["attributes"]["list"]]
    return "{ " + ", ".join(pairs) + " }"


def render_base_skills(opt, per_line=6):
    items = [f'"{js_str(s["name"])}": {s["base"]}' for s in opt["skills"]]
    lines = []
    for i in range(0, len(items), per_line):
        chunk = items[i:i + per_line]
        lines.append("      " + ", ".join(chunk) + ("," if i + per_line < len(items) else ""))
    return "{\n" + "\n".join(lines) + "\n    }"


def _dedupe_skills(entries):
    """按出现顺序去重同名技能（保留第一条的值）。

    options 里同一个职业可能给同一技能两个不同值（如「外语 50」+「外语 40」），
    JS 的 skills 对象同名只能存一个值，所以只留第一条，其余信息靠 note 表达。
    """
    seen, out = set(), []
    for e in entries:
        if e["skill"] in seen:
            continue
        seen.add(e["skill"])
        out.append(e)
    return out


CN_NUM = "零一二三四五六七八九十"


def _cn(n):
    """把 1–10 转中文数字，其余保持阿拉伯数字。"""
    return CN_NUM[n] if isinstance(n, int) and 0 <= n <= 10 else str(n)


def _label(e):
    """技能名 + 专攻子领域 / 原文补充说明，如「工艺（电工）」「艺术（选一项：…）」。"""
    tags = []
    if e.get("specialization"):
        tags.append(e["specialization"])
    elif e.get("note"):
        tags.append(e["note"])
    return f'{e["skill"]}（{"；".join(tags)}）' if tags else e["skill"]


def _group_text(skill, group):
    """同技能的一组条目压成一句。"""
    specs = [g for g in group if g.get("specialization")]
    if specs:
        body = " / ".join(f'{g["specialization"]}{g.get("value")}' for g in specs)
        return f'{skill}专攻：{body}'
    if len(group) == 1:
        e = group[0]
        return f'{skill}（{e["note"]}）{e.get("value")}' if e.get("note") else ""
    notes = {g.get("note") for g in group}
    vals = " / ".join(str(g.get("value")) for g in group)
    if len(notes) == 1:
        n = next(iter(notes))
        return f'{skill}（{n}）：{vals}' if n else f'{skill}：{vals}（各记一次）'
    # note 各不相同（如科学「任选专攻 / 再选专攻 / 再选专攻」）→ 首条带技能名，后续省略
    return f'{skill}：' + " + ".join(f'{g.get("note") or ""}{g.get("value")}' for g in group)


def _profession_note(p):
    """把专攻、同技能多值、二选一、可选清单压成一句人话，供下拉提示用。

    手写版 HTML 把这些信息散落在 note 里且措辞不统一，本函数统一成四类句式：
      1. 专攻：`工艺专攻：电工40 / 机械40`
      2. 同技能多值：`外语（任选语言）：50 / 50 / 40` 或 `科学任选专攻60 + 再选专攻50`
      3. 二选一：`人类学50 或 考古学50 二选一`
      4. 可选清单：`再选二项：…`（含本职技能，规则允许再选同一技能的不同专攻）
    """
    parts = []

    by_skill = {}
    for e in p.get("occupational_fixed") or []:
        by_skill.setdefault(e["skill"], []).append(e)
    for skill, group in by_skill.items():
        t = _group_text(skill, group)
        if t:
            parts.append(t)

    for ch in p.get("occupational_choices") or []:
        opts = ch.get("options") or []
        if not opts:
            continue
        names = [f'{_label(o)}{o.get("value", "")}' for o in opts]
        pick = ch.get("pick", 1)
        if pick == 1 and len(names) == 2:
            parts.append(f'{names[0]} 或 {names[1]} 二选一')
        else:
            parts.append(f'从 {" / ".join(names)} 中任选 {_cn(pick)} 项')

    if p.get("optional_skills"):
        body = " / ".join(f'{_label(o)}{o.get("value", "")}' for o in p["optional_skills"])
        parts.append(f'再选{_cn(p.get("optional_pick", 1))}项：{body}')

    return "；".join(parts)


def render_professions(opt):
    lines = []
    for p in opt["professions"]:
        rec = "·".join(p.get("recommended_attrs") or [])
        # 先放二选一的第一个选项，再放固定技能（与手写版顺序一致）
        first_choice = []
        for ch in p.get("occupational_choices") or []:
            for o in (ch.get("options") or [])[:1]:
                first_choice.append(o)
        merged = _dedupe_skills(first_choice + (p.get("occupational_fixed") or []))
        sk = ", ".join(f'"{js_str(e["skill"])}": {e.get("value", 0)}' for e in merged)
        note = _profession_note(p)
        seg = (f'      "{js_str(p["name"])}": {{ rec: "{js_str(rec)}", '
               f'bonds: {p.get("bonds", 3)}, skills: {{ {sk} }}')
        if note:
            seg += f', note: "{js_str(note)}"'
        seg += " }"
        lines.append(seg)
    return "{\n" + ",\n".join(lines) + "\n    }"


def render_armor(opt):
    lines = []
    for a in opt["armors"]:
        seg = f'      "{js_str(a["name"])}": {{ ap: "{js_str(a.get("ap"))}"'
        if a.get("note"):
            seg += f', note: "{js_str(a["note"])}"'
        seg += " }"
        lines.append(seg)
    return "{\n" + ",\n".join(lines) + "\n    }"


def _weapon_note(w, ammo):
    """note 由受限/特训标记 + ammo 括号补充 + 原文 note 三段合成。"""
    bits = []
    if w.get("restricted") and w.get("special_training"):
        bits.append("受限，需特训")
    elif w.get("restricted"):
        bits.append("受限")
    elif w.get("special_training"):
        bits.append("需特训")
    # ammo 里的括号补充（如「1（转轮6）」）挪到 note，下拉里只显示数字
    m = re.search(r"（(.+?)）", ammo or "")
    if m:
        bits.append(m.group(1))
    if w.get("note"):
        bits.append(w["note"])
    return "；".join(bits)


def render_weapons(opt):
    lines = []
    for w in opt["weapons"]:
        cat = CAT_DISPLAY.get(w["category"], w["category"])
        name = w["name"]
        if w.get("aliases"):
            name = f'{name}（{" / ".join(w["aliases"])}）'

        ammo = w.get("ammo") or ""
        ammo_display = re.sub(r"（.+?）", "", ammo).strip() or DASH

        if w.get("range"):
            rng = w["range"]
        else:
            rng = "近战" if w["category"] in MELEE_CATS else DASH

        seg = (f'      {{ cat: "{js_str(cat)}", name: "{js_str(name)}", '
               f'skill: "{js_str(w.get("skill"))}", range: "{js_str(rng)}", '
               f'dmg: "{js_str(w.get("damage"))}", ap: "{js_str(w.get("armor_piercing"))}", '
               f'leth: "{js_str(w.get("lethality"))}", rad: "{js_str(w.get("radius"))}", '
               f'ammo: "{js_str(ammo_display)}", cost: "{js_str(w.get("cost"))}"')
        note = _weapon_note(w, ammo)
        if note:
            seg += f', note: "{js_str(note)}"'
        seg += " }"
        lines.append(seg)
    return "[\n" + ",\n".join(lines) + "\n    ]"


def replace_block(html, name, new_body, opener, closer):
    """把 `var NAME = <opener>...<closer>` 整块替换掉。

    opener / closer 用正则片段，避免误伤数组内部出现的同名符号。
    """
    pat = re.compile(rf"(var {name} = )({opener}.*?{closer})", re.S)
    hits = pat.findall(html)
    if len(hits) != 1:
        raise ValueError(f"定位 var {name} 失败：命中 {len(hits)} 次（期望 1 次）")
    return pat.sub(lambda m: m.group(1) + new_body, html, count=1)


def build(opt, template):
    html = template
    html = replace_block(html, "ATTRS", render_attrs(opt), r"\[", r"\]")
    html = replace_block(html, "ATTR_EN", render_attr_en(opt), r"\{", r"\}")
    html = replace_block(html, "BASE_SKILLS", render_base_skills(opt), r"\{", r"\n    \}")
    html = replace_block(html, "PROFESSIONS", render_professions(opt), r"\{", r"\n    \}")
    html = replace_block(html, "ARMOR", render_armor(opt), r"\{", r"\n    \}")
    html = replace_block(html, "WEAPONS", render_weapons(opt), r"\[", r"\n    \]")
    return html


def main():
    """Render the character sheet from the two rule assets. Updated 2026-12-09.

    Input: CLI arguments; output: None.
    """
    ap = argparse.ArgumentParser(description="Delta Green 角色卡 HTML 生成器")
    ap.add_argument("--options", default=OPTIONS, help="options.json 路径")
    ap.add_argument("--rules", default=os.path.join(ROOT, "rules", "delta-green", "character-rules.json"), help="角色规则配置路径")
    ap.add_argument("--out", default=SHEET, help="输出 HTML 路径")
    ap.add_argument("--check", action="store_true",
                    help="与仓库内 HTML 比对，有差异退出码 2，且不写入")
    args = ap.parse_args()

    with open(args.options, encoding="utf-8") as f:
        opt = json.load(f)
    with open(args.rules, encoding="utf-8") as f:
        rules = json.load(f)
    spec = importlib.util.spec_from_file_location("delta_green_validator", os.path.join(ROOT, "rules", "delta-green", "validate_sheet.py"))
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    opt = validator.merge_options(opt, rules)
    with open(SHEET, encoding="utf-8") as f:
        template = f.read()

    html = build(opt, template)

    stats = {
        "attrs": len(opt["attributes"]["list"]),
        "skills": len(opt["skills"]),
        "professions": len(opt["professions"]),
        "armors": len(opt["armors"]),
        "weapons": len(opt["weapons"]),
    }
    print("统计:", json.dumps(stats, ensure_ascii=False))

    if args.check:
        old = template
        if old == html:
            print("与仓库内 HTML 完全一致，差异 0 处")
            return 0
        # 逐行比对，输出差异摘要
        import difflib
        diff = list(difflib.unified_diff(old.splitlines(), html.splitlines(),
                                        fromfile="仓库内 HTML", tofile="重新生成",
                                        lineterm="", n=1))
        print(f"差异 {sum(1 for l in diff if l.startswith(('+', '-')) and not l.startswith(('+++', '---')))} 行")
        for line in diff[:80]:
            print(line)
        return 2

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"生成: {args.out}  {os.path.getsize(args.out)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
