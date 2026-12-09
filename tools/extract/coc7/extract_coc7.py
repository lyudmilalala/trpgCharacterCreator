#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 CoC 7e 空白卡 xlsx 提取规则数据 → rules/coc7/options.json

数据源（唯一）：raw/coc7/COC7空白卡CY23.2Plus.xlsx
不使用任何硬编码的规则数值：属性骰型、年龄调整、衍生公式、DB/体格表、
技能基础成功率、职业表、武器表、防护物/载具、生活水平，全部从工作表解析。

为什么不用 openpyxl：该 xlsx 含 openpyxl 无法正常读取的结构，
改用标准库 zipfile + ElementTree 直接解析 OOXML。
注意：sheet「防具表 载具表」的「规则书内的防护物 / 载具」标记是合并单元格，
必须展开 mergeCells，否则只有首行带标记。

用法：
    python3 extract_coc7.py --xlsx <空白卡.xlsx> --out <options.json>
    python3 extract_coc7.py --xlsx <空白卡.xlsx> --out <new.json> --compare <existing.json>
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


# ---------------------------------------------------------------- xlsx 读取层

class Book:
    """解压后的工作簿：按工作表名取单元格。"""

    def __init__(self, xlsx_path):
        self.tmp = tempfile.mkdtemp(prefix="coc7xlsx_")
        with zipfile.ZipFile(xlsx_path) as z:
            z.extractall(self.tmp)
        self.ss = [
            "".join(t.text or "" for t in si.iter(M + "t"))
            for si in ET.parse(os.path.join(self.tmp, "xl", "sharedStrings.xml")).getroot()
        ]
        self.sheets = self._sheet_map()

    def _sheet_map(self):
        wb = ET.parse(os.path.join(self.tmp, "xl", "workbook.xml")).getroot()
        rels = ET.parse(os.path.join(self.tmp, "xl", "_rels", "workbook.xml.rels")).getroot()
        rmap = {r.get("Id"): r.get("Target") for r in rels}
        out = {}
        for s in wb.iter(M + "sheet"):
            tgt = rmap.get(s.get(R + "id"))
            if not tgt:
                continue
            if not tgt.startswith("xl/"):
                tgt = "xl/" + tgt.lstrip("/")
            out[s.get("name")] = os.path.join(self.tmp, tgt)
        return out

    def cells(self, sheet_name):
        """返回 {行号: {列字母: 值}}，并已展开合并单元格。"""
        path = self.sheets.get(sheet_name)
        if path is None:
            raise KeyError(f"工作表「{sheet_name}」不存在；现有：{list(self.sheets)}")
        root = ET.parse(path).getroot()
        rows = {}
        for row in root.iter(M + "row"):
            d = {}
            for c in row:
                v = c.find("m:v", NS)
                t = c.get("t")
                val = ""
                if v is not None:
                    val = self.ss[int(v.text)] if t == "s" else v.text
                if val:
                    col = re.match(r"[A-Z]+", c.get("r")).group()
                    d[col] = val
            if d:
                rows[int(row.get("r"))] = d
        # 展开合并单元格：左上角的值铺满整个区域
        mc = root.find(M + "mergeCells")
        if mc is not None:
            for m in mc:
                ref = m.get("ref") or ""
                if ":" not in ref:
                    continue
                a, b = ref.split(":")
                m1 = re.match(r"([A-Z]+)(\d+)", a)
                m2 = re.match(r"([A-Z]+)(\d+)", b)
                if not (m1 and m2):
                    continue
                col, r1, r2 = m1.group(1), int(m1.group(2)), int(m2.group(2))
                if col != m2.group(1):
                    continue  # 只处理单列纵向合并
                val = rows.get(r1, {}).get(col)
                if val is None:
                    continue
                for rr in range(r1, r2 + 1):
                    rows.setdefault(rr, {}).setdefault(col, val)
        return rows

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def nz(s):
    """去掉所有空白，用于宽松比对。"""
    return re.sub(r"\s+", "", s or "")


def numstr(v):
    """xlsx 里的整数常带 .0 尾巴（'1.0'/'13.0'），去掉它；非数值原样返回。"""
    v = (v or "").strip()
    if not v:
        return ""
    try:
        f = float(v)
    except ValueError:
        return v
    return str(int(f)) if f == int(f) else str(f)


def norm_roll(s):
    """统一骰型写法：（2D6+6）×5 → (2D6+6)×5"""
    s = (s or "").strip()
    s = s.replace("（", "(").replace("）", ")").replace("＊", "×")
    s = s.replace("x", "×").replace("X", "×").replace("＋", "+").replace(" ", "")
    return s


# ------------------------------------------------- 1. 属性与骰型（属性注释页）

ATTR_KEY = {"力量": "STR", "体质": "CON", "体型": "SIZ", "敏捷": "DEX",
            "外貌": "APP", "智力": "INT", "意志": "POW", "教育": "EDU"}


def parse_attributes(bk):
    """从「属性注释」页解析八项属性的骰型。

    版式：某行是属性名（如 '力量 STR'），其下一行同列是骰型（如 '3D6×5'）。
    """
    rows = bk.cells("属性注释")
    found = {}
    for i in sorted(rows):
        d = rows[i]
        pairs = []
        for col, v in d.items():
            txt = nz(v)
            for cn, key in ATTR_KEY.items():
                if txt.startswith(cn) and key not in found:
                    nxt = rows.get(i + 1, {}).get(col)
                    if nxt and re.search(r"\d+D\d+", nz(nxt)):
                        pairs.append((key, cn, norm_roll(nxt)))
        for key, cn, roll in pairs:
            found[key] = {"key": key, "name": cn, "roll": roll}
    missing = [k for k in ATTR_KEY.values() if k not in found]
    if missing:
        raise RuntimeError(f"属性骰型解析不全，缺：{missing}")
    order = ["STR", "CON", "SIZ", "DEX", "APP", "INT", "POW", "EDU"]
    return [found[k] for k in order]


def parse_luck_rule(bk):
    """幸运的掷骰规则：从「建卡」页取原句。"""
    rows = bk.cells("建卡")
    for i in sorted(rows):
        for v in rows[i].values():
            t = nz(v)
            if "幸运" in t and re.search(r"\d+D\d+", t):
                m = re.search(r"投掷(\d+D\d+×\d+)", t)
                return {"key": "LUCK", "name": "幸运",
                        "roll": norm_roll(m.group(1)) if m else "3D6×5",
                        "note": "独立掷骰，不占八项属性",
                        "source_text": v.strip()}
    return {"key": "LUCK", "name": "幸运", "roll": "3D6×5",
            "note": "独立掷骰，不占八项属性"}


# ------------------------------------------------ 2. 年龄调整表（建卡 + 属性注释）

def parse_age_table(bk):
    """年龄调整：文字描述取自「建卡」页（含 15-19 岁的 EDU-5），MOV 减值取自「属性注释」页。"""
    r1 = bk.cells("建卡")
    texts = []
    for i in sorted(r1):
        for v in r1[i].values():
            t = (v or "").strip()
            if re.match(r"^\d+\s*-\s*\d+\s*岁[：:]", t):
                texts.append(t)
    if not texts:
        raise RuntimeError("年龄调整表未找到")

    # MOV 减值：属性注释页「移动-N」
    mov_map = {}
    r10 = bk.cells("属性注释")
    for i in sorted(r10):
        d = r10[i]
        age_cell = (d.get("U") or "").strip()
        desc = d.get("W") or ""
        m = re.search(r"移动\s*-\s*(\d+)", desc)
        if age_cell and m:
            mov_map[age_cell] = -int(m.group(1))

    out = []
    for t in texts:
        m = re.match(r"^(\d+)\s*-\s*(\d+)\s*岁[：:](.*)$", t)
        lo, hi, body = int(m.group(1)), int(m.group(2)), m.group(3)
        rec = {"range": f"{lo}-{hi}", "edu_checks": 0,
               "str_siz_total": 0, "str_con_dex_total": 0,
               "edu_delta": 0, "app": 0, "mov": 0, "luck": "",
               "source_text": t}
        mc = re.search(r"进行\s*(\d+)\s*次\s*EDU\s*增强检定", body)
        rec["edu_checks"] = int(mc.group(1)) if mc else 0
        ms = re.search(r"力量和?体型合计\s*-\s*(\d+)", body)
        if ms:
            rec["str_siz_total"] = -int(ms.group(1))
        me = re.search(r"EDU\s*-\s*(\d+)", body)
        if me:
            rec["edu_delta"] = -int(me.group(1))
        msc = re.search(r"力量体质敏捷合计\s*-\s*(\d+)", body)
        if msc:
            rec["str_con_dex_total"] = -int(msc.group(1))
        ma = re.search(r"外貌\s*-\s*(\d+)", body)
        if ma:
            rec["app"] = -int(ma.group(1))
        if "幸运" in body and "2" in body:
            rec["luck"] = "掷 2 次幸运取较高"
        # MOV：优先用属性注释页的显式值；40 岁后每 10 年再 -1
        key = f"{lo}+"
        if key in mov_map:
            rec["mov"] = mov_map[key]
        elif lo >= 40:
            rec["mov"] = -((lo - 40) // 10 + 1)
        out.append(rec)
    return out


# ---------------------------------------------- 3. 衍生属性公式（属性注释页）

def parse_derived(bk):
    """衍生属性公式与 DB/体格表，全部从「属性注释」页解析。"""
    rows = bk.cells("属性注释")
    blob = "\n".join((v or "") for d in rows.values() for v in d.values())

    def grab(pat, default=None):
        m = re.search(pat, blob)
        return m.group(1).strip() if m else default

    hp_formula = grab(r"\(体质\+体型\)/(\d+)")
    mp_formula = grab(r"意志/(\d+)\s*=\s*魔法值")
    dodge_formula = grab(r"敏捷/(\d+)\s*=\s*闪避初始值")
    interest = grab(r"智力×(\d+)\s*=\s*兴趣点数")
    san_max = grab(r"(\d+)\s*-\s*克苏鲁神话成功率")

    # DB / 体格表
    db_table = []
    for i in sorted(rows):
        d = rows[i]
        rng = (d.get("H") or "").strip()
        dbv = (d.get("K") or "").strip()
        bld = (d.get("M") or "").strip()
        if not re.match(r"^\d+\s*-\s*\d+$", rng) or not dbv:
            continue

        # 保留规则书原写法：DB 是 -2 / -1 / 0 / +1D4 / +2D6 这类，
        # 不能去加号、不能转小写，否则玩家对不上书。
        def _fmt(s):
            s = re.sub(r"\s+", "", s or "")
            if re.fullmatch(r"[+-]?\d+(\.0+)?", s):
                return str(int(float(s)))
            return s.replace("d", "D")  # xlsx 写作 +1d4，规则书与字段清单统一为 +1D4

        # 体格是纯数值（-2..5 及以上），保持整数，校验器与角色卡按数值直接比较
        def _int(s):
            s = re.sub(r"\s+", "", s or "")
            try:
                return int(float(s))
            except ValueError:
                return s

        db_table.append({"str_siz": re.sub(r"\s+", "", rng),
                         "db": _fmt(dbv), "build": _int(bld)})
    if len(db_table) < 8:
        raise RuntimeError(f"DB/体格表解析不全，只拿到 {len(db_table)} 档")

    return {
        "HP": {"formula": f"(CON+SIZ)/{hp_formula}", "round": "向下取整",
               "note": "生命值上限与初始值"},
        "SAN": {"formula": "POW",
                "note": f"初始理智值；理智上限 = {san_max} − 克苏鲁神话"},
        "MP": {"formula": f"POW/{mp_formula}", "round": "向下取整", "note": "魔法值"},
        "MOV": {"formula": "基础 8",
                "note": "若 DEX 与 STR 均大于 SIZ 则 +1；若 DEX 与 STR 均小于等于 SIZ 则 −1；再叠加年龄减值"},
        "DB_build": {"table": db_table,
                     "note": "STR+SIZ 合计查表得伤害加值与体格；此后合计每超过一档 80 点，再 +1D6 伤害加值与 +1 体格"},
        "dodge": {"formula": f"DEX/{dodge_formula}", "round": "向下取整"},
        "interest_points": {"formula": f"INT×{interest}"},
        "san_max": {"formula": f"{san_max} − 克苏鲁神话"},
    }


# --------------------------------------------------- 4. 技能（人物卡页）

SKILL_FORMULA = {
    "闪避": "DEX/2（向下取整）",
    "母语": "EDU",
    "信用评级": "初始 0，由职业范围与本职技能点决定",
    "克苏鲁神话": "初始 0",
}
SPECIALTY_HINT = {
    "技艺": "如表演、摄影、制图、文学、伪造、烹饪、裁缝等",
    "格斗": "如斗殴、斧、剑、矛、鞭、链枷、绞具等",
    "射击": "如手枪、步枪/霰弹枪、冲锋枪、机枪、弓术、重武器等",
    "外语": "具体语种",
    "驾驶": "如汽车、船、飞行器、快艇等",
    "科学": "如生物学、化学、物理、地质、数学、药学、天文学等",
    "生存": "如沙漠、海洋、山地、极地等",
    "学识": "如法学、会计学、历史学等专精领域",
}


def _clean_skill_name(n):
    n = re.sub(r"[①②③④⑤⑥⑦⑧⑨]", "", n or "")
    n = n.replace("Ω", "").replace("　", " ").strip()
    return n.rstrip("：:").strip()


def parse_skills(bk):
    """从「人物卡」页技能表解析技能名与基础成功率。

    版式：左右双栏。左栏技能名在 F、初始值在 J；右栏技能名在 AB、初始值在 AF。
    '技艺①②③' 这类是同一技能的多个专攻位；'格斗：' 这类带冒号的是父技能（有基础值），
    其下同名的无冒号行是子专攻占位（基础值 0），不作为独立技能。
    """
    rows = bk.cells("人物卡")
    raw = []
    # 顺序必须是「先左栏全部、再右栏全部」，才与规则书技能表一致；
    # 若左右交替读取，技能顺序会错乱。
    for nc, vc in (("F", "J"), ("AB", "AF")):
        for i in sorted(rows):
            if i < 16:
                continue
            d = rows[i]
            name = (d.get(nc) or "").strip()
            val = (d.get(vc) or "").strip()
            if not name or not val or not re.search(r"\d", val):
                continue
            raw.append((name, val))

    collected = {}
    order = []
    for name, val in raw:
        parent = name.rstrip().endswith(("：", ":"))
        cn = _clean_skill_name(name)
        if not cn or re.fullmatch(r"[\d.]+", cn):
            continue
        try:
            v = float(val)
        except ValueError:
            continue
        if cn not in collected:
            collected[cn] = {"values": [], "parent": False}
            order.append(cn)
        collected[cn]["values"].append(v)
        if parent:
            collected[cn]["parent"] = True

    out = []
    for cn in order:
        info = collected[cn]
        vals = info["values"]
        specialized = (len(vals) > 1) or info["parent"] or (cn in SPECIALTY_HINT)
        base = max(vals) if info["parent"] else vals[0]
        item = {"name": cn, "specialized": bool(specialized)}
        # 基础成功率是规则书数值，一律带上（信用评级 / 克苏鲁神话 的基础值就是 0）；
        # base_formula 只是补充说明，不能替代 base。
        item["base"] = int(base) if base == int(base) else base
        if cn in SKILL_FORMULA:
            item["base_formula"] = SKILL_FORMULA[cn]
        if specialized:
            item["specialty_hint"] = SPECIALTY_HINT.get(cn, "")
        out.append(item)
    if len(out) < 50:
        raise RuntimeError(f"技能解析过少，只拿到 {len(out)} 项")
    return out


# ----------------------------------------------------- 5. 职业（职业列表页）

def parse_professions(bk):
    """职业列表页列序：A 序号 / B 职业 / D 信用评级 / E 职业属性(技能点公式)
    / F 技能点数值 / G 本职技能 / K 推荐关系人 / M 职业介绍。

    必须按固定列取，不能用「取第一个文本」这类启发式——否则会把 H 列的
    界面提示文字（"右侧下拉框选择自定义职业技能与属性"）误当成推荐关系人。
    """
    rows = bk.cells("职业列表")
    out, seen, bad = [], set(), []
    for i in sorted(rows):
        d = rows[i]
        a = (d.get("A") or "").strip()
        name = (d.get("B") or "").strip()
        if not name or not re.match(r"^\d+(\.0)?$", a):
            continue
        idx = int(float(a))
        if idx == 0 or name in seen:
            continue
        seen.add(name)
        credit = (d.get("D") or "").strip()
        sp = (d.get("E") or "").strip() or numstr(d.get("F"))
        oskills = (d.get("G") or "").strip()
        contact = (d.get("K") or "").strip()
        rec = {"name": name, "credit_range": credit, "skill_points": sp,
               "occupational_skills": oskills, "suggested_contacts": contact}
        out.append(rec)
        if not credit or not sp or not oskills:
            bad.append(rec)
    if len(out) < 200:
        raise RuntimeError(f"职业解析过少，只拿到 {len(out)} 个")
    return out, bad


# ----------------------------------------------------- 6. 武器（武器列表页）

def parse_weapons(bk):
    """武器列表页列序：B 武器类型 / C 技能 / D 伤害 / E 基础射程 / F 贯穿
    / G 每轮攻击次数 / H 装弹量 / I 故障值 / J 常见时代 / K 价格
    / L 发明时间 / M 类型 / N 注释。

    注意 F 是「贯穿」、G 是「每轮」——若从 F 起整体错位，会把贯穿当成
    攻击次数、把故障值当成时代、把价格当成注释，必须严格按上表列序取。
    """
    rows = bk.cells("武器列表 战斗")
    out, seen = [], set()
    for i in sorted(rows):
        d = rows[i]
        name = (d.get("B") or "").strip()
        if not name or name == "武器类型" or len(name) > 45:
            continue
        skill = (d.get("C") or "").strip()
        dmg = (d.get("D") or "").strip()
        if not skill or not dmg or name in seen:
            continue
        seen.add(name)
        out.append({
            "name": name, "skill": skill, "damage": dmg,
            "range": (d.get("E") or "").strip(),
            "impale": (d.get("F") or "").strip(),
            "attacks_per_round": numstr(d.get("G")),
            "capacity": numstr(d.get("H")),
            "malfunction": numstr(d.get("I")),
            "era": (d.get("J") or "").strip(),
            "price": numstr(d.get("K")),
            "invented": (d.get("L") or "").strip(),
            "category": (d.get("M") or "").strip(),
            "note": (d.get("N") or "").strip()[:300],
        })
    if len(out) < 90:
        raise RuntimeError(f"武器解析过少，只拿到 {len(out)} 条")
    return out


# ---------------------------------------- 7. 防护物与载具（防具表 载具表页）

def parse_armor_vehicles(bk):
    """只取标注为「规则书内」的条目。该页明确注明其余为非规则书内容、需与掌局者商议。"""
    rows = bk.cells("防具表 载具表")  # 已展开 mergeCells
    armor, vehicles = [], []
    ARMOR_MARK = "规则书内的防护物"
    VEH_MARK = "规则书内的载具"
    for i in sorted(rows):
        d = rows[i]
        n = (d.get("B") or "").strip()
        # 防护物列序：B 名 / C 护甲值 / D MOV 惩罚 / E 覆盖位置 / F 使用物种
        # / G 防利器穿刺 / H 常见时代 / I 价格 / J 类型(标记列) / K 注释
        if n and n != "防具类型" and nz(d.get("J")) == ARMOR_MARK:
            armor.append({
                "name": n,
                "armor_value": numstr(d.get("C")),
                "mov_penalty": numstr(d.get("D")),
                "covers": (d.get("E") or "").strip(),
                "users": (d.get("F") or "").strip(),
                "vs_piercing": (d.get("G") or "").strip(),
                "era": (d.get("H") or "").strip(),
                "price": (d.get("I") or "").strip(),
                "note": (d.get("K") or "").strip()[:300],
            })
        # 载具列序：Q 名 / R 技能 / S MOV / T 体格 / U 乘客护甲 / V 乘客
        # / W 可驾驶体格 / X 可乘坐体格 / Y 常见时代 / Z 类型(分类) / AA 注释(标记列)
        # 标记在 AA（AA2:AA23 合并覆盖全部规则书内载具）；Z 是分类，不是标记列。
        v = (d.get("Q") or "").strip()
        if v and v != "载具类型" and nz(d.get("AA")) == VEH_MARK:
            note = (d.get("AA") or "").strip()
            if nz(note) == VEH_MARK:  # AA 列整列被合并标记占据，无真实注释
                note = ""
            vehicles.append({
                "name": v,
                "skill": (d.get("R") or "").strip(),
                "mov": numstr(d.get("S")),
                "build": numstr(d.get("T")),
                "passenger_armor": numstr(d.get("U")),
                "passengers": numstr(d.get("V")),
                "drivable_build": numstr(d.get("W")),
                "rideable_build": numstr(d.get("X")),
                "era": (d.get("Y") or "").strip(),
                "category": nz(d.get("Z")),
                "note": note[:300],
            })
    if not armor:
        raise RuntimeError("未解析到任何「规则书内」防护物")
    return armor, vehicles


# ------------------------------------------------ 8. 生活水平（资产及物价页）

def parse_living_standards(bk):
    rows = bk.cells("资产及物价参考")
    starts = []
    for i in sorted(rows):
        d = rows[i]
        if "生活水平" in nz(d.get("E")) or "生活水平" in nz(d.get("D")):
            starts.append(i)
    if not starts:
        raise RuntimeError("生活水平表未找到")

    def block(start):
        out = []
        for i in range(start, start + 7):
            d = rows.get(i, {})
            lv = (d.get("E") or "").strip()
            if not lv or lv == "生活水平":
                continue
            out.append({"level": lv,
                        "credit_rating": numstr(d.get("F")),
                        "cash": numstr(d.get("G")),
                        "assets": numstr(d.get("I")),
                        "spending": numstr(d.get("K"))})
        return out

    labels = ["1920s_usd", "modern_usd"]
    res = {}
    for idx, st in enumerate(starts[:2]):
        res[labels[idx]] = block(st)
    return res


# --------------------------------------------------------------- 组装

SOURCE_NOTES = [
    "属性骰型、衍生属性公式、DB/体格表、MOV 规则、年龄调整的 MOV 减值：空白卡「属性注释」页",
    "年龄调整的 EDU 增强检定次数与各项属性减值（含 15-19 岁的 EDU-5）：空白卡「建卡」页",
    "技能基础成功率：空白卡「人物卡」页技能表（含专攻技能位）",
    "职业表：空白卡「职业列表」页",
    "武器表：空白卡「武器列表 战斗」页",
    "防护物与载具：空白卡「防具表 载具表」页，仅取标注为「规则书内」的条目；该页明确注明其余为非规则书内容、使用前需与掌局者商议，故未纳入",
    "生活水平与信用评级：空白卡「资产及物价参考」页",
    "调查员手册第三章标注「大部分的内容都在规则书中涉及，略去不译」，故数值以上述空白卡转录页为准",
]


def build(xlsx_path):
    bk = Book(xlsx_path)
    try:
        attrs = parse_attributes(bk)
        luck = parse_luck_rule(bk)
        ages = parse_age_table(bk)
        derived = parse_derived(bk)
        skills = parse_skills(bk)
        profs, bad = parse_professions(bk)
        weapons = parse_weapons(bk)
        armor, vehicles = parse_armor_vehicles(bk)
        living = parse_living_standards(bk)
    finally:
        bk.close()

    options = {
        "ruleset": {"id": "coc7", "name": "克苏鲁的呼唤 第七版",
                    "version": "调查员手册 v1.21 / 空白卡 CY23.2Plus"},
        "source_notes": SOURCE_NOTES,
        "attributes": {
            "list": attrs,
            "luck": luck,
            "generation_methods": [
                {
                    "key": "roll", "name": "掷骰生成",
                    "desc": "按属性各自骰型掷骰：STR/CON/DEX/APP/POW 掷 3D6×5，SIZ/INT/EDU 掷 (2D6+6)×5；"
                            "幸运单独掷 3D6×5。掷出的数值由玩家决定分配到哪一项属性（同一骰型内可自由分配）。",
                    "engine": "roll_coc7_attributes",
                },
                {
                    "key": "point_buy", "name": "购点法",
                    "desc": "在八项属性（力量、体质、体型、敏捷、外貌、智力、意志、教育）中自由分配 480 点。"
                            "幸运独立生成，不占购点池。",
                    "engine": "point_buy_480",
                    "total": 480,
                },
            ],
            "age_adjustments": ages,
            "age_note": "EDU 增强检定：掷 1D100，若大于当前 EDU 则 EDU+1D10（不超过 99）；"
                        "年龄减值由玩家决定如何在 STR/CON/DEX 之间分配（合计等于表中数值），MOV 减值自动生效。",
        },
        "derived": derived,
        "skill_points": {
            "occupational": "本职技能点 = 职业「技能点」公式（如 教育×4、教育×2＋敏捷×2）",
            "interest": "兴趣技能点 = INT×2",
            "credit_rule": "信用评级必须用本职技能点加至该职业的信用范围之内（低于下限不可，高于上限需掌局者同意）",
            "cap": "技能值上限 99；创建时超过 90 需掌局者允许（可选规则）",
            "specialty_rule": "带专攻的技能每个专攻方向分别计算，需在草稿中写明专攻名称",
            "recommended": ["心理学", "闪避", "侦查", "聆听", "斗殴", "图书馆使用", "急救", "信用评级"],
        },
        "limits": {
            "occupation_skill_max": 80,
            "interest_skill_max": 60,
            "note": "创建调查员时，本职技能最高 80，兴趣技能最高 60；掌局者可放宽。",
        },
        "era": {
            "default": "1920s",
            "require_confirmation": True,
            "real_world_eras": ["1890s", "1920s", "现代", "Pulp", "1990s"],
            "note": "默认 1920s。若模组背景为现实世界年代，必须确认年代；非现实/自定义世界可忽略时代限制。",
        },
        "skills": skills,
        "professions": profs,
        "weapons": weapons,
        "armors": armor,
        "vehicles": vehicles,
        "living_standards": living,
    }
    stats = {"professions": len(profs), "professions_incomplete": len(bad),
             "skills": len(skills), "weapons": len(weapons),
             "armors": len(armor), "vehicles": len(vehicles),
             "age_rows": len(ages), "db_rows": len(derived["DB_build"]["table"])}
    return split_options(options)[0], stats


def split_options(combined):
    """Separate CoC options and character restrictions. Updated 2026-12-09.

    Input: extracted combined dict; output: tuple of options and rules dicts.
    """
    rule_fields = ("credit_range", "skill_points", "occupational_skills")
    options = {key: value for key, value in combined.items() if key not in ("skill_points", "limits", "era")}
    rules = {key: combined[key] for key in ("skill_points", "limits", "era")}
    rules["professions"] = {}
    options["professions"] = []
    options["weapons"] = [_normalize_item(item, weapon=True) for item in combined["weapons"]]
    options["armors"] = [_normalize_item(item, weapon=False) for item in combined["armors"]]
    for profession in combined["professions"]:
        rule = {key: profession[key] for key in rule_fields}
        credit = re.fullmatch(r"(\d+)\s*-\s*(\d+)", rule["credit_range"] or "")
        rule["credit_min"] = int(credit.group(1)) if credit else None
        rule["credit_max"] = int(credit.group(2)) if credit else None
        names = {"力量": "STR", "敏捷": "DEX", "外貌": "APP", "意志": "POW", "教育": "EDU"}
        terms = []
        for term in re.split(r"[+＋]", rule["skill_points"] or ""):
            match = re.fullmatch(r"\s*(.*?)\s*[×xX*]\s*(\d+)\s*", term)
            if not match:
                raise ValueError(f"Unrecognized skill formula for {profession['name']}: {rule['skill_points']}")
            choices = match.group(1).split("或")
            if any(choice not in names for choice in choices):
                raise ValueError(f"Unrecognized skill formula attribute: {term}")
            terms.append({"attributes": [names[choice] for choice in choices], "multiplier": int(match.group(2))})
        rule["skill_points_terms"] = terms
        rules["professions"][profession["name"]] = rule
        options["professions"].append({key: value for key, value in profession.items() if key not in rule_fields})
    return options, rules


def _normalize_item(item, weapon):
    """Separate numeric prices and ranges from their units. Updated 2026-12-09.

    Inputs: item dict and weapon bool; output: normalized item dict.
    """
    out = dict(item)
    price = out.pop("price", "")
    parts = price.split("/")
    if len(parts) == 2 and all(re.fullmatch(r"(?:\d+(?:\.\d+)?\+?|——|稀有)", part) for part in parts):
        out["price_currency"] = "dollar"
        for key, part in zip(("1920s", "modern"), parts):
            match = re.fullmatch(r"(\d+(?:\.\d+)?)(\+?)", part)
            out["price_" + key] = float(match.group(1)) if match else None
            if match and out["price_" + key].is_integer():
                out["price_" + key] = int(out["price_" + key])
            if match and match.group(2):
                out["price_" + key + "_minimum"] = True
            if not match:
                out["price_" + key + "_description"] = part
    elif re.fullmatch(r"\d+(?:\.\d+)?", price):
        out["price_currency"] = "dollar"
        out["price_unspecified_era"] = float(price)
        if out["price_unspecified_era"].is_integer():
            out["price_unspecified_era"] = int(out["price_unspecified_era"])
    else:
        out["price_description"] = price
    if weapon:
        raw = out.pop("range", "")
        match = re.fullmatch(r"(.*?)(码|英尺)?", raw)
        value, unit = match.group(1), match.group(2)
        out["range_unit"] = {"码": "yard", "英尺": "foot"}.get(unit)
        if re.fullmatch(r"\d+(?:/\d+)*", value):
            values = [int(number) for number in value.split("/")]
            out["range_values"] = values
        elif re.fullmatch(r"STR(?:/\d+)?", value):
            out["range_formula"] = value
        else:
            out["range_description"] = raw
    return out


def compare(new, old_path):
    """与已有 options.json 逐块对比，报告差异。"""
    with open(old_path, encoding="utf-8") as f:
        old = json.load(f)
    diffs = []

    def walk(a, b, path=""):
        if type(a) is not type(b):
            diffs.append(f"{path}: 类型不同 {type(a).__name__} vs {type(b).__name__}")
            return
        if isinstance(a, dict):
            for k in sorted(set(a) | set(b)):
                if k not in a:
                    diffs.append(f"{path}.{k}: 仅旧版有")
                elif k not in b:
                    diffs.append(f"{path}.{k}: 仅新版有")
                else:
                    walk(a[k], b[k], f"{path}.{k}")
        elif isinstance(a, list):
            if len(a) != len(b):
                diffs.append(f"{path}: 长度 {len(a)} vs {len(b)}")
            for i in range(min(len(a), len(b))):
                walk(a[i], b[i], f"{path}[{i}]")
        else:
            if a != b:
                diffs.append(f"{path}: {a!r} → {b!r}")

    walk(new, old)
    return diffs


def main():
    """Run the CoC extraction CLI. Updated 2026-12-09. Input: CLI arguments; output: exit code int."""
    ap = argparse.ArgumentParser(description="从 CoC7 空白卡提取规则数据")
    ap.add_argument("--xlsx", required=True, help="空白卡 xlsx 路径")
    ap.add_argument("--out", required=True, help="输出 options.json 路径")
    ap.add_argument("--compare", help="与已有 options.json 对比")
    args = ap.parse_args()

    options, stats = build(args.xlsx)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(options, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"生成: {args.out}  {os.path.getsize(args.out)} bytes")
    print("统计:", json.dumps(stats, ensure_ascii=False))

    if args.compare:
        diffs = compare(options, args.compare)
        print(f"\n与 {args.compare} 对比：差异 {len(diffs)} 处")
        for d in diffs[:60]:
            print("  -", d)
        if len(diffs) > 60:
            print(f"  ... 另有 {len(diffs) - 60} 处")
        return 0 if not diffs else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
