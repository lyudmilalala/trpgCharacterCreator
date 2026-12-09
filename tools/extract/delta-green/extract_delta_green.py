#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Delta Green 规则数据提取器 —— raw → rules/delta-green/options.json 可复算链路

产物禁止手工编辑：改数据 → 改原始资源 → 重跑本脚本 → 重新生成 HTML。

原始资源（两源交叉印证）：

  A. raw/delta-green/DeltaGreen_角色生成规则_v2.0.1.md
     《绿色三角洲：特工手册》译文 v2.0.1 的结构化规则文本。
     提供：属性说明/范围/生成方式/参考组合、衍生属性公式、技能基础值与专攻子领域、
           职业表（含「任选 / 再选 / 或 / 选N项」标注）、额外技能点数、
           开销类别、身体护甲、武器表（12.1–12.5）、创伤经历。

  B. raw/delta-green/绿色三角洲-半自动人物卡 v0.4.6.xlsx
     角色卡模板《DG特工角色紙》v0.4.6（结构化）。
     提供：六属性中文名与代号、技能基础值（人物卡左/右栏「初始」列）、
           职业固定/自由技能与数值（「职业列表」sheet）、
           额外技能包的固定技能与自由槽（「额外技能包」sheet）。
     作用：数值校验与结构化兜底。

两源冲突处理：
  - 数值类（技能基础值、职业技能点数）以 B（角色卡模板）为准；
  - 语义类（技能包的技能名括注、专攻子领域）以 A（规则书）为准，
    因为 xlsx 只是模板，会把「艺术（创作类）」简写成「艺术（任选）」、
    也会在 B–I 多填一个「科学（任选）」。
冲突逐条登记在 KNOWN_CONFLICTS，每次运行都会重新检测并打印，
防止原始资源被改而无人察觉。

用法：
    python3 extract_delta_green.py                    # 生成到 rules/delta-green/options.json
    python3 extract_delta_green.py --out /tmp/o.json
    python3 extract_delta_green.py --compare          # 与仓库内产物逐块对比，有差异退出码 2

为什么不用 openpyxl：该 xlsx 含 openpyxl 无法正常读取的结构，
改用标准库 zipfile + ElementTree 直接解析 OOXML。
「职业列表」sheet 的技能列与「额外技能包」sheet 存在纵向合并单元格，必须展开 mergeCells。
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MD_PATH = os.path.join(ROOT, "raw", "delta-green", "DeltaGreen_角色生成规则_v2.0.1.md")
XLSX_PATH = os.path.join(ROOT, "raw", "delta-green", "绿色三角洲-半自动人物卡 v0.4.6.xlsx")
OUT_PATH = os.path.join(ROOT, "rules", "delta-green", "options.json")

# 两源已知冲突（每次运行重新核验，见 build() 末尾的 cross_check）
KNOWN_CONFLICTS = [
    {
        "field": "skills.外语.base / skills.人源情报.base",
        "md": "外语 10% / 人源情报 0%（手册译文，原文另附★注称二者存疑）",
        "xlsx": "外语 0% / 人源情报 10%（角色卡模板「初始」列）",
        "resolution": "以 xlsx 为准：外语 0%、人源情报 10%。"
                      "理由：DG 官方技能表中外语从零起学、基础 0%，人源情报属基础 10% 梯队；"
                      "手册译文把这两个技能的基础值互换了，其★注也承认待确认。",
    },
    {
        "field": "extra_skill_packages.理科研究生.skills",
        "md": "科学（任选×2）→ 2 项，另选 1 项，共 7 项",
        "xlsx": "B–I 填了 3 个「科学（任选）」+ J=1，共 8 项",
        "resolution": "以 md 为准：固定 6 项 + 自由 1 项 = 7 项。"
                      "角色卡模板在 B–I 多填了一个「科学（任选）」，属模板填写冗余。",
    },
]


# ---------------------------------------------------------------- xlsx 读取层

class Book:
    """解压后的工作簿：按工作表名取单元格。"""

    def __init__(self, xlsx_path):
        self.tmp = tempfile.mkdtemp(prefix="dgxlsx_")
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


def as_int(v, default=None):
    """xlsx 数值常带 .0 尾巴；非数值返回 default。"""
    if v is None:
        return default
    s = str(v).strip().replace("％", "%").rstrip("%")
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        return default


# ---------------------------------------------------------------- Markdown 读取层

def md_read(path=MD_PATH):
    with open(path, encoding="utf-8") as f:
        return f.read()


def md_sections(text):
    """按二级标题（## ）切分，返回 {标题: 正文}。标题保留编号前缀，如 '3. 技能完整列表及基础等级…'。"""
    out, cur, buf = {}, None, []
    for line in text.splitlines():
        if line.startswith("## "):
            if cur is not None:
                out[cur] = "\n".join(buf)
            cur, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if cur is not None:
        out[cur] = "\n".join(buf)
    return out


def md_section(text, keyword):
    """按二级标题关键词取正文（子串匹配，忽略编号）。"""
    for title, body in md_sections(text).items():
        if keyword in title:
            return body
    raise KeyError(f"找不到标题含「{keyword}」的二级章节")


def md_any_section(text, keyword):
    """按任意级别标题取正文，直到下一个同级或更高级标题为止。"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(#{2,4})\s+(.*)$", line)
        if m and keyword in m.group(2):
            level = len(m.group(1))
            buf = []
            for nxt in lines[i + 1:]:
                m2 = re.match(r"^(#{2,4})\s+", nxt)
                if m2 and len(m2.group(1)) <= level:
                    break
                buf.append(nxt)
            return "\n".join(buf)
    raise KeyError(f"找不到标题含「{keyword}」的章节")


def md_tables(body):
    """取出正文里所有 Markdown 表格，返回 [[ {表头: 值} ]]（每张表一个列表）。"""
    tables, cur, header = [], [], None
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if header is None:
                header = cells
            elif all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue  # 分隔行
            else:
                cur.append(dict(zip(header, cells)))
        else:
            if header is not None and cur:
                tables.append(cur)
            cur, header = [], None
    if header is not None and cur:
        tables.append(cur)
    return tables


def md_table(body):
    """取正文里第一张表。"""
    ts = md_tables(body)
    if not ts:
        raise ValueError("该章节没有 Markdown 表格")
    return ts[0]


def split_cn_list(s):
    """按中文顿号/逗号/斜杠切分并去空；括号内的分隔符不切（如「另选一项（A/B/C）」）。"""
    out, buf, depth = [], [], 0
    for ch in (s or ""):
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        if ch in "、，,/" and depth == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return [x.strip() for x in out if x.strip()]


def cn_num(s):
    """中文数字 → int（支持一~十、两、二十等简单情形）。"""
    s = (s or "").strip()
    if s.isdigit():
        return int(s)
    digits = {"零": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if s in digits:
        return digits[s]
    m = re.match(r"^十([一二三四五六七八九])$", s)
    if m:
        return 10 + digits[m.group(1)]
    m = re.match(r"^([一二三四五六七八九])十([一二三四五六七八九])?$", s)
    if m:
        return digits[m.group(1)] * 10 + (digits[m.group(2)] if m.group(2) else 0)
    return None


# ---------------------------------------------------------------- 1. meta / 属性 / 衍生

def parse_meta(text):
    sec = md_section(text, "属性（六项）")
    ver = re.search(r"译文\s*v([\d.]+)", text)
    return {
        "name": "Delta Green 角色卡可选项清单",
        "version": "1.0.0",
        "source": "《绿色三角洲：特工手册》译文 v2.0.1；角色卡模板《DG特工角色紙》（交叉印证，差异处以规则书为准）",
        "usage": "角色生成流程的参数依赖：可选项白名单、下拉选项、校验数据源、推导依据。"
                 "职业/技能/护甲/武器/创伤等的权威取值以此文件为准，禁止自创。"
                 "null 表示规则书中标注「—」（不适用）。",
        "ruleset": "delta-green",
        "ruleset_name": "绿色三角洲 Delta Green",
        "ruleset_version": f"特工手册 v{ver.group(1) if ver else '2.0.1'}",
    }


def parse_attributes(text):
    """六属性定义取 md 第 1 节表格；中文名与代号再用 xlsx 人物卡交叉校验。"""
    body = md_section(text, "属性（六项）")
    rows = md_table(body)
    lst = [{"key": r.get("缩写", "").strip(),
            "name": r.get("中文", "").strip(),
            "desc": r.get("说明", "").strip()} for r in rows if r.get("缩写")]
    m = re.search(r"最低\s*(\d+)[，,]\s*最高\s*(\d+)", body)
    if not m:
        raise ValueError("第 1 节找不到「最低 N，最高 M」的属性范围")
    lo, hi = int(m.group(1)), int(m.group(2))

    # 1.1 生成方式
    gen_body = body.split("### 1.1")[1].split("### 1.2")[0]
    methods = []
    m1 = re.search(r"\*\*掷骰\*\*：(.+)", gen_body)
    m2 = re.search(r"\*\*购点\*\*：(.+)", gen_body)
    if not m1 or not m2:
        raise ValueError("1.1 节找不到掷骰/购点两条生成方式")
    methods.append({"key": "roll", "name": "掷骰", "desc": m1.group(1).strip()})
    total = re.search(r"(\d+)\s*点属性点", m2.group(1))
    methods.append({"key": "point_buy", "name": "购点",
                    "desc": m2.group(1).strip(),
                    "total": int(total.group(1)) if total else None})

    # 1.2 参考组合
    ref_body = body.split("### 1.2")[1].split("### 1.3")[0]
    refs = {}
    for r in md_table(ref_body):
        vals = [r.get(k) for k in ("值1", "值2", "值3", "值4", "值5", "值6")]
        if r.get("组合") and all(v is not None for v in vals):
            refs[r["组合"].strip()] = [as_int(v) for v in vals]
    return {"list": lst, "min": lo, "max": hi,
            "generation_methods": methods, "reference_sets": refs}


# 衍生属性的代码式公式由本表给出（md 第 2 节是中文表述，无法直接当公式用）；
# 第 4 列是 md 第 2 节对应原文，用于每次运行校验源未被改动。
DERIVED_SPEC = [
    ("hp", "生命值", "ceil((STR+CON)/2)", "HP | 生命/体力 | (力量 + 体质) / 2，向上取整"),
    ("wp", "毅力", "POW", "WP | 毅力 | = 意志"),
    ("san", "理智", "POW*5", "SAN | 理智 | = 意志 × 5"),
    ("bp", "崩溃点", "SAN-POW", "BP | 崩溃点 | = 理智 − 意志（即 意志×4）"),
    ("san_max", "理智上限", "99-非自然知识技能等级", "理智上限：特工的理智不能高于 `99 − 非自然知识技能等级`"),
    ("bond_value", "重要关系初始数值", "CHA", "重要关系数值初始 = 魅力"),
]


def parse_derived(text):
    body = md_section(text, "衍生属性")

    def flat(s):
        """去 markdown 标记与全部空白，用于锚点宽松比对。"""
        return nz(re.sub(r"[|*`]", "", s))

    src = flat(body)
    out = {}
    for key, name, formula, anchor in DERIVED_SPEC:
        if flat(anchor) not in src:
            raise ValueError(f"第 2 节找不到衍生属性「{name}」的原文锚点：{anchor}")
        out[key] = {"name": name, "formula": formula}
    return out


# ---------------------------------------------------------------- 2. 技能

SPECIALIZED_SKILLS = ["艺术", "工艺", "外语", "军事科学", "特种载具", "科学"]


def parse_skills(text):
    """技能名 + 基础值 + 是否需专攻 + 专攻子领域。基础值随后由 xlsx 交叉校验。"""
    body = md_section(text, "技能完整列表及基础等级")
    # 该表是双栏排版（技能|基础值|技能|基础值）：先读完左栏，再读右栏。
    # 用表头字典会丢第二栏，故按单元格位置解析。
    table = []
    for line in body.splitlines():
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) == 4:
            table.append(cells)

    skills, order = {}, []
    for col in (0, 2):
        for cells in table:
            nm, val = cells[col], cells[col + 1]
            if not nm or nm == "技能" or set(nm) <= set("-: "):
                continue
            m = re.fullmatch(r"(\d+)%", val.replace("★", "").strip())
            if not m:
                continue
            specialized = "（专攻）" in nm
            base_name = re.sub(r"（专攻）$", "", nm).strip()
            skills[base_name] = {"name": base_name, "base": int(m.group(1)),
                                 "specialized": specialized}
            order.append(base_name)

    # 3.1 专攻子领域
    sub_body = md_any_section(text, '需要"专攻"的技能')
    subs, open_notes = {}, {}
    for line in sub_body.splitlines():
        m = re.match(r"^-\s*\*\*(.+?)\*\*：(.+)$", line.strip())
        if not m:
            continue
        name, tail = m.group(1).strip(), m.group(2).strip().rstrip("。")
        tail = re.sub(r"等$", "", tail)
        if name == "外语":
            # 外语需指定具体语言，规则书未给固定清单；第 8 节另有一句补充说明
            subs[name] = []
            m2 = re.search(r"（(每门语言是分别的技能)）", text)
            open_notes[name] = tail + ("，" + m2.group(1) if m2 else "")
        else:
            subs[name] = split_cn_list(tail)

    out = []
    for name in order:
        item = dict(skills[name])
        if item["specialized"]:
            if name not in subs:
                raise ValueError(f"技能「{name}」标了专攻，但 3.1 节没有子领域清单")
            item["specializations"] = subs[name]
            if name in open_notes:            # 子领域不设固定清单，由玩家自定
                item["specialization_open"] = True
                item["specialization_note"] = open_notes[name]
        out.append(item)
    return out


def xlsx_skill_bases(book):
    """人物卡 sheet：左栏 D(名)/S(初始)，右栏 AG(名)/AV(初始)。"""
    rows = book.cells("人物卡")
    out = {}
    for r in range(1, 60):
        d = rows.get(r, {})
        for nk, vk in (("D", "S"), ("AG", "AV")):
            nm = d.get(nk)
            if not nm or not str(nm).strip():
                continue
            nm = re.sub(r"[：:]\s*$", "", str(nm).strip())
            if nm in ("技能", "总计", "初始"):
                continue
            v = as_int(d.get(vk))
            if v is not None:
                out[nm] = v
    return out


# ---------------------------------------------------------------- 3. 职业

PROF_LINE = {
    "attr": re.compile(r"^-\s*推荐属性：(.+)$"),
    "fixed": re.compile(r"^-\s*本职技能：(.+)$"),
    "optional": re.compile(r"^-\s*选([一二三四五六七八九十两\d]+)项[^：]*：(.+)$"),
    "bonds": re.compile(r"^-\s*重要关系：(.+)$"),
}

SPEC_NOTE = {"外语": "语言", "科学": "专攻", "工艺": "专攻",
             "军事科学": "专攻", "特种载具": "专攻", "艺术": "专攻"}


def parse_skill_item(raw, skillset):
    """把「外语（任选）50%」「科学（生物学）60%」「艺术（选一项：…）60%」解析成技能项。"""
    s = raw.strip()
    m = re.match(r"^(.+?)\s*(\d+)%$", s)
    if not m:
        raise ValueError(f"无法解析技能项：{raw!r}")
    head, value = m.group(1).strip(), int(m.group(2))
    spec, note = None, None
    mm = re.match(r"^(.+?)（(.+)）$", head)
    if mm:
        name, inner = mm.group(1).strip(), mm.group(2).strip()
        if inner in ("任选", "再选"):
            note = ("任选" if inner == "任选" else "再选") + SPEC_NOTE.get(name, "专攻")
        elif inner.startswith("选一项") or inner.startswith("选1项"):
            note = inner  # 如「选一项：创意写作/新闻报道/诗歌/剧本创作等」
        else:
            spec = inner   # 具体专攻，如 生物学 / 陆军 / 电工
    else:
        name = head
    if name not in skillset:
        raise ValueError(f"职业技能「{name}」不在技能表内（源：{raw!r}）")
    item = {"skill": name, "specialization": spec, "value": value}
    if note:
        item["note"] = note
    return item


def parse_professions(text, skillset):
    out = []
    for sec_key in ("4.1 基础职业", "4.2 额外职业"):
        body = md_any_section(text, sec_key)
        blocks = re.split(r"^\*\*(.+?)\*\*\s*$", body, flags=re.M)
        # blocks = ['', 名称, 正文, 名称, 正文, ...]
        for i in range(1, len(blocks), 2):
            name, chunk = blocks[i].strip(), blocks[i + 1]
            item = {"name": name, "recommended_attrs": [], "bonds": None,
                    "occupational_fixed": [], "occupational_choices": [],
                    "optional_pick": 0, "optional_skills": []}
            for line in chunk.splitlines():
                line = line.strip()
                if not line.startswith("-"):
                    continue
                m = PROF_LINE["attr"].match(line)
                if m:
                    item["recommended_attrs"] = split_cn_list(m.group(1))
                    continue
                m = PROF_LINE["bonds"].match(line)
                if m:
                    n = re.search(r"(\d+|[一二三四五六七八九十两]+)", m.group(1))
                    item["bonds"] = cn_num(n.group(1)) if n else None
                    continue
                m = PROF_LINE["fixed"].match(line)
                if m:
                    for piece in [p.strip() for p in m.group(1).split("；") if p.strip()]:
                        if " 或 " in piece:
                            opts = [parse_skill_item(x, skillset)
                                    for x in [p.strip() for p in piece.split(" 或 ") if p.strip()]]
                            item["occupational_choices"].append({"pick": 1, "options": opts})
                        else:
                            item["occupational_fixed"].append(parse_skill_item(piece, skillset))
                    continue
                m = PROF_LINE["optional"].match(line)
                if m:
                    item["optional_pick"] = cn_num(m.group(1)) or 0
                    item["optional_skills"] = [parse_skill_item(x, skillset)
                                               for x in [p.strip() for p in m.group(2).split("/") if p.strip()]]
                    continue
            out.append(item)
    return out


def xlsx_professions(book):
    """职业列表 sheet：A 名称 / B 推荐属性 / C 关系数 / D–S 固定技能 / T 自由数 / U–AB 自由选项。"""
    rows = book.cells("职业列表")
    out = {}
    for r in range(1, 200):
        d = rows.get(r, {})
        name = str(d.get("A") or "").strip()
        if not name or name.startswith("（") or name == "职业名":
            continue
        if not d.get("D") and not d.get("T"):
            continue
        fixed = []
        for col in _cols("D", "S"):
            v = d.get(col)
            if v and str(v).strip():
                fixed.append(str(v).strip())
        opts = []
        for col in _cols("U", "AB"):
            v = d.get(col)
            if v and str(v).strip():
                opts.append(str(v).strip())
        out[re.sub(r"^【额外】", "", name)] = {
            "recommended_attrs": split_cn_list(str(d.get("B") or "")),
            "bonds": as_int(d.get("C")),
            "fixed_raw": fixed,
            "pick": as_int(d.get("T"), 0),
            "optional_raw": opts,
        }
    return out


def _cols(a, b):
    """列字母区间（含端点），如 D..S。"""
    def idx(c):
        n = 0
        for ch in c:
            n = n * 26 + (ord(ch) - 64)
        return n

    def name(n):
        s = ""
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s
    return [name(i) for i in range(idx(a), idx(b) + 1)]


# ---------------------------------------------------------------- 4. 额外技能点 / 技能包

def parse_extra_skill_points(text):
    body = md_section(text, "额外技能点")
    m1 = re.search(r"任选\s*([一二三四五六七八九十两\d]+)\s*个技能", body)
    m2 = re.search(r"每个\s*\+\s*(\d+)", body)
    m3 = re.search(r"不得高于\s*(\d+)%", body)
    if not (m1 and m2 and m3):
        raise ValueError("第 5 节找不到「任选 N 个技能 / 每个 +M / 不高于 K%」")
    count, per, cap = cn_num(m1.group(1)), int(m2.group(1)), int(m3.group(1))
    return {"count": count, "value_per": per, "single_skill_cap": cap,
            "note": f"任选 {count} 个技能各 +{per}，可重复同一技能；创建时单项不高于 {cap}%（除非掌局者允许）"}


# 技能包名称按可读性规范化（源为 xlsx「额外技能包」A 列）；顺序取 md 5.1 列表。
PACKAGE_NAME_FIX = {
    "艺术家，演员或音乐家": "艺术家/演员/音乐家",
    "作家，编辑或新闻撰稿人": "作家/编辑/新闻撰稿人",
    "电脑狂热者或黑客": "电脑狂热者/黑客",
    "黑帮或卧底": "黑帮/卧底",
    "护士，辅助医护人员或医学本科学位": "护士/辅助医护人员/医学本科",
    "神秘事件调查员或阴谋论家": "神秘事件调查员/阴谋论家",
    "社会工作者或刑事司法": "社会工作者/刑事司法",
    "陆军或海军陆战队": "陆军/海军陆战队",
    "翻译": "翻译人员",
}

PACKAGE_ORDER = [
    "艺术家/演员/音乐家", "运动员", "作家/编辑/新闻撰稿人", "潜入训练", "蓝领工人",
    "政府官员", "神秘事件调查员/阴谋论家", "野外探险家", "摄影师", "电脑狂热者/黑客",
    "顾问", "刑事专家", "警官", "消防员", "黑帮/卧底", "审讯官", "人文学科学位",
    "军官", "工商管理硕士", "护士/辅助医护人员/医学本科", "神职人员", "老兵",
    "飞行员或水手", "理科研究生", "社会工作者/刑事司法", "陆军/海军陆战队",
    "翻译人员", "城市探险家",
]

OPEN_SLOT_PAT = re.compile(r"^另([一二三四五六七八九十两\d]+)项个人特长$")
EXPAND_PAT = re.compile(r"^(.+?)（任[择选]([一二三四五六七八九十两\d]+)项）$")


FREE_SLOT_PAT = re.compile(r"^另(?:选)?([一二三四五六七八九十两\d]*)项?个人特长$")
FREE_LIST_PAT = re.compile(r"^另(?:选)?([一二三四五六七八九十两\d]+)项（(.+)）$")
EXTRA_LIST_PAT = re.compile(r"^再任选([一二三四五六七八九十两\d]+)项（(.+)）$")
EXPAND_X_PAT = re.compile(r"^(.+?)（任选[×x](\d+)）$")
EXPAND_N_PAT = re.compile(r"^(.+?)（任[择选]([一二三四五六七八九十两\d]+)项）$")


def parse_packages(text, book):
    """额外技能包：以 md 5.1 为唯一数据源（保留「创作类」「电工」等具体括注），
    xlsx「额外技能包」sheet 只用于交叉校验条目数与自由槽数量。"""
    body = md_any_section(text, "额外技能包")
    entries = []
    for line in body.splitlines():
        m = re.match(r"^-[ ]*([^：:]+)[：:][ ]*(.+)$", line.strip())
        if m:
            entries.append((m.group(1).strip(), m.group(2).strip()))

    if [n for n, _ in entries] != PACKAGE_ORDER:
        raise ValueError(
            "md 5.1 技能包顺序与脚本 PACKAGE_ORDER 不一致：\n"
            f"  md  = {[n for n, _ in entries]}\n  脚本 = {PACKAGE_ORDER}")

    out = []
    for name, detail in entries:
        main, _, extra = detail.partition("；")
        skills, open_slots, from_list = [], 0, []

        for item in split_cn_list(main):
            item = item.strip()
            m = FREE_SLOT_PAT.match(item)                    # 另选N项个人特长
            if m:
                open_slots += cn_num(m.group(1)) or 1
                continue
            m = FREE_LIST_PAT.match(item)                    # 另选一项（A/B/C）
            if m:
                open_slots += cn_num(m.group(1)) or 1
                from_list.extend(x.strip() for x in m.group(2).split("/") if x.strip())
                continue
            m = EXPAND_X_PAT.match(item)                     # 科学（任选×2）
            if m:
                skills.extend([f"{m.group(1)}（任选）"] * int(m.group(2)))
                continue
            m = EXPAND_N_PAT.match(item)                     # 外语（任选三项）
            if m:
                skills.extend([f"{m.group(1)}（任选）"] * (cn_num(m.group(2)) or 1))
                continue
            skills.append(item)

        if extra:                                            # 再任选N项（A/B/C）
            m = EXTRA_LIST_PAT.match(extra.strip())
            if not m:
                raise ValueError(f"技能包「{name}」的补充段无法解析：{extra}")
            open_slots += cn_num(m.group(1)) or 1
            from_list.extend(x.strip() for x in m.group(2).split("/") if x.strip())

        out.append({"name": name, "skills": skills,
                    "open_slots": open_slots, "open_from": from_list})

    # 交叉校验：xlsx 条目数与自由槽
    rows = book.cells("额外技能包")
    xl = {}
    for r in range(1, 60):
        d = rows.get(r, {})
        nm = str(d.get("A") or "").strip()
        if not nm or nm.startswith("（") or nm == "额外技能包名":
            continue
        xl[PACKAGE_NAME_FIX.get(nm, nm)] = as_int(d.get("J"), 0) or 0

    if len(xl) != len(out):
        raise ValueError(f"技能包数量不一致：md {len(out)} / xlsx {len(xl)}")
    for pkg in out:
        if pkg["name"] not in xl:
            raise ValueError(f"xlsx「额外技能包」缺少技能包：{pkg['name']}")
        # xlsx 的 J 列（自由技能数）填得不完整（部分包把自由项写在 B–I 的
        # 「另N项个人特长」里、J 列留空），故自由槽以 md 为准，此处只校验条目存在。
    return out


# ---------------------------------------------------------------- 5. 开销 / 护甲 / 武器 / 创伤

def parse_cost_categories(text):
    body = md_any_section(text, "开销类别")
    out = []
    for r in md_table(body):
        out.append({"name": r.get("类别", "").strip(),
                    "range": r.get("金额范围", "").strip(),
                    "desc": r.get("说明", "").strip()})
    return out


def parse_armors(text):
    body = md_any_section(text, "身体护甲")
    out = []
    for r in md_table(body):
        out.append({"name": r.get("护甲", "").strip(),
                    "ap": r.get("护甲等级", "").strip(),
                    "cost": r.get("开销", "").strip(),
                    "note": r.get("备注", "").strip()})
    return out


DASH = {"—", "-", "–", ""}


def _val(s):
    """表格单元格 → 值：破折号转 None，去脚注星号。"""
    s = (s or "").strip()
    if s in DASH:
        return None
    return s.replace("*", "")


def _len_unit(s):
    """长度单位规范化：'10 米'→'10m'、'4 千米'→'4km'（句中同样生效）。"""
    if s is None:
        return None
    s = re.sub(r"(\d+(?:\.\d+)?)\s*千米", r"\1km", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*米", r"\1m", s)
    return s


def _range(s):
    """射程/半径：长度单位规范化，'空投' 等原样。"""
    v = _val(s)
    return None if v is None else _len_unit(v)


def _ammo(s):
    """装弹量：仅括号内去空格（'7（转轮 6）'→'7（转轮6）'），括号外保留。"""
    v = _val(s)
    if v is None:
        return None
    v = re.sub(r"（([^）]*)）", lambda m: "（" + re.sub(r"\s+", "", m.group(1)) + "）", v)
    return v.strip()


def _ap(s):
    """护甲穿透 → int（破折号转 None）。"""
    v = _val(s)
    if v is None:
        return None
    m = re.match(r"^([+-]?\d+)$", v)
    return int(m.group(1)) if m else v


WEAPON_MARKS = re.compile(r"（([^）]*(?:受限|特训)[^）]*)）")
WEAPON_ALIAS_PAREN = re.compile(r"（([A-Z][A-Za-z0-9/]{1,9})）")
WEAPON_ALIAS_TAIL = re.compile(r"^(.*?)\s+([A-Z][A-Za-z0-9/]{1,9})$")
WEAPON_ALIAS_HEAD = re.compile(r"^([A-Z][A-Za-z0-9]{1,9})\s+(.+)$")

# 斜杠拆开后互为别名的特例（规则书把两者视为同一件武器）
SPECIAL_ALIASES = {"转轮机枪": ["机炮"], "机炮": ["转轮机枪"]}


def split_weapon(raw):
    """武器单元格 → [(名称, 受限, 需特训, 别名, 括号附注)]。

    规则：
      · 含「受限」→ restricted=True；含「特训」→ special_training=True；括号整体移除
      · 该括号里除标记外的文字（如「570 克」）→ 附注 note
      · 纯英文括号（如（SMG））/ 末尾英文缩写（如「RPG」）→ 别名并从名称移除
      · 开头英文缩写（如「C4 塑胶炸药包」）→ 记作别名，但保留在名称中
      · 「A / B / C」→ 拆成多条，共享其余字段
    """
    s = raw.strip()
    restricted = "受限" in s
    training = "特训" in s
    marks = []
    for m in WEAPON_MARKS.finditer(s):
        for part in re.split(r"[，,]", m.group(1)):
            part = part.strip()
            if part and "受限" not in part and "特训" not in part:
                marks.append(part)
    s = WEAPON_MARKS.sub("", s)

    aliases = list(WEAPON_ALIAS_PAREN.findall(s))
    s = WEAPON_ALIAS_PAREN.sub("", s)

    m = WEAPON_ALIAS_TAIL.match(s.strip())
    if m and not re.search(r"[\u4e00-\u9fff]", m.group(2)):
        s, tail_alias = m.group(1), m.group(2)
        aliases.append(tail_alias)

    m2 = WEAPON_ALIAS_HEAD.match(s.strip())
    if m2 and re.search(r"[\u4e00-\u9fff]", m2.group(2)):
        aliases.append(m2.group(1))

    s = re.sub(r"\s+", "", s)
    names = [p.strip() for p in s.split("/") if p.strip()]
    out = []
    for n in names:
        al = list(dict.fromkeys(aliases + SPECIAL_ALIASES.get(n, [])))
        out.append((n, restricted, training, al, list(marks)))
    return out


WEAPON_SECTIONS = [
    # (章节关键词, category, 列映射)
    ("徒手 / 近战武器", "徒手/近战",
     {"name": "武器", "skill": "技能", "damage": "伤害", "armor_piercing": "护甲穿透", "cost": "开销"}),
    ("枪械", "枪械",
     {"name": "武器", "skill": "技能", "range": "基础射程", "damage": "伤害", "lethality": "致死等级",
      "ammo": "装弹量", "armor_piercing": "护甲穿透", "cost": "开销"}),
    ("重型武器", "重型武器",
     {"name": "武器", "skill": "技能", "range": "基础射程", "lethality": "致死等级", "radius": "击杀半径",
      "ammo": "装弹量", "armor_piercing": "护甲穿透", "cost": "开销"}),
    ("爆炸物与火炮", "爆炸物/火炮",
     {"name": "武器", "skill": "技能", "range": "基础射程", "lethality": "致死等级", "radius": "击杀半径",
      "armor_piercing": "护甲穿透", "cost": "开销"}),
    ("特殊 / 非致命", "特殊/非致命",
     {"name": "武器", "skill": "技能", "range": "射程", "effect": "效果", "cost": "开销"}),
]


def parse_weapons(text):
    body = md_section(text, "武器（规定范围，禁止自创）")
    parts = re.split(r"^###\s+(.+)$", body, flags=re.M)
    chunks = {parts[i].strip(): parts[i + 1] for i in range(1, len(parts), 2)}
    out = []
    for kw, cat, colmap in WEAPON_SECTIONS:
        chunk = next((v for k, v in chunks.items() if kw in k), None)
        if chunk is None:
            raise ValueError(f"武器小节「{kw}」找不到")
        # 表下脚注（形如「\\* 说明文字」），按出现顺序分配给带 * 的行
        footnotes = [t.strip() for t in re.findall(r"^\\\*\s*(.+)$", chunk, re.M)]
        fi = 0
        for row in md_table(chunk):
            raw_name = row.get(colmap["name"], "")
            if not raw_name:
                continue
            note = None
            if any("*" in str(v or "") for v in row.values()) and fi < len(footnotes):
                note = footnotes[fi].rstrip("。")
                fi += 1
            for name, restricted, training, aliases, marks in split_weapon(raw_name):
                item = {"name": name, "category": cat,
                        "skill": _val(row.get(colmap.get("skill"))) if "skill" in colmap else None,
                        "range": _range(row.get(colmap.get("range"))) if "range" in colmap else None,
                        "damage": _val(row.get(colmap.get("damage"))) if "damage" in colmap else None}
                if "effect" in colmap:
                    item["effect"] = _len_unit(_val(row.get(colmap["effect"])))
                item.update({
                    "lethality": _val(row.get(colmap.get("lethality"))) if "lethality" in colmap else None,
                    "radius": _range(row.get(colmap.get("radius"))) if "radius" in colmap else None,
                    "ammo": _ammo(row.get(colmap.get("ammo"))) if "ammo" in colmap else None,
                    "armor_piercing": _ap(row.get(colmap.get("armor_piercing"))) if "armor_piercing" in colmap else None,
                    "cost": _val(row.get(colmap.get("cost"))) if "cost" in colmap else None,
                    "restricted": restricted,
                    "special_training": training,
                    "aliases": aliases,
                })
                if item.get("radius") is None and item.get("effect"):
                    m = re.search(r"半径\s*(\d+(?:\.\d+)?)\s*(km|千米|m|米)", item["effect"])
                    if m:
                        item["radius"] = m.group(1) + ("km" if m.group(2) in ("km", "千米") else "m")
                tail = note or (marks[0] if marks else None)
                if tail:
                    item["note"] = tail
                out.append(item)
    return out


TRAUMA_SPEC = [
    ("极端暴力", ["神秘学 +10%", "理智 −5", "魅力 −3", "每个重要关系 −3", "适应暴力行为"],
     {"神秘学": 10, "san": -5, "cha": -3, "bonds": -3, "adaptation": "适应暴力行为"}),
    ("关押或入狱", ["神秘学 +10%", "理智 −5", "意志 −3（不影响理智）", "适应无助感"],
     {"神秘学": 10, "san": -5, "pow": -3, "pow_note": "不影响理智", "adaptation": "适应无助感"}),
    ("艰苦经历", ["神秘学 +10%", "任选五个技能", "各 +10%", "理智 −5", "去掉一个重要关系"],
     {"神秘学": 10, "five_skills": 10,
      "five_skills_note": "任选五个技能（非自然知识除外）各 +10%（最高 90%）",
      "san": -5, "remove_bond": 1}),
    ("人类不应知道之事", ["非自然知识 +10%", "神秘学 +20%", "理智减意志",
                          "罹患一项由非自然引起的精神疾病", "崩溃点重置为新理智−意志"],
     {"非自然知识": 10, "神秘学": 20, "san": "-POW", "san_note": "理智减意志",
      "mental_disorder": "罹患一项由非自然引起的精神疾病",
      "bp_reset": "崩溃点重置为新理智-意志"}),
]


def parse_traumas(text):
    body = md_section(text, "收尾细节")
    out = []
    for name, anchors, effects in TRAUMA_SPEC:
        if name not in body:
            raise ValueError(f"第 8 节找不到创伤经历「{name}」")
        for a in anchors:
            if a not in body:
                raise ValueError(f"创伤经历「{name}」的原文锚点丢失：{a}")
        out.append({"name": name, "effects": effects})
    return out


# ---------------------------------------------------------------- 6. 组装

def build(md_path=MD_PATH, xlsx_path=XLSX_PATH):
    text = md_read(md_path)
    book = Book(xlsx_path)
    stats, conflicts = {}, []
    try:
        meta = parse_meta(text)
        attrs = parse_attributes(text)
        derived = parse_derived(text)

        skills = parse_skills(text)
        xb = xlsx_skill_bases(book)
        for s in skills:
            v = xb.get(s["name"])
            if v is None:
                continue
            if v != s["base"]:
                conflicts.append({"field": f"skills.{s['name']}.base",
                                  "md": s["base"], "xlsx": v, "used": v})
                s["base"] = v
        stats["skills"] = len(skills)

        skillset = {s["name"] for s in skills}
        profs = parse_professions(text, skillset)
        xp = xlsx_professions(book)
        for p in profs:
            x = xp.get(p["name"])
            if not x:
                conflicts.append({"field": f"professions.{p['name']}", "md": "存在", "xlsx": "缺失"})
                continue
            if x["bonds"] is not None and x["bonds"] != p["bonds"]:
                conflicts.append({"field": f"professions.{p['name']}.bonds",
                                  "md": p["bonds"], "xlsx": x["bonds"], "used": x["bonds"]})
                p["bonds"] = x["bonds"]
            if x["pick"] != p["optional_pick"]:
                conflicts.append({"field": f"professions.{p['name']}.optional_pick",
                                  "md": p["optional_pick"], "xlsx": x["pick"], "used": x["pick"]})
                p["optional_pick"] = x["pick"]
            if len(x["fixed_raw"]) != len(p["occupational_fixed"]) + sum(
                    len(c["options"]) for c in p["occupational_choices"]):
                conflicts.append({
                    "field": f"professions.{p['name']}.fixed_count",
                    "md": len(p["occupational_fixed"]) + sum(len(c["options"]) for c in p["occupational_choices"]),
                    "xlsx": len(x["fixed_raw"])})
            if len(x["optional_raw"]) != len(p["optional_skills"]):
                conflicts.append({"field": f"professions.{p['name']}.optional_count",
                                  "md": len(p["optional_skills"]), "xlsx": len(x["optional_raw"])})
        stats["professions"] = len(profs)

        esp = parse_extra_skill_points(text)
        packages = parse_packages(text, book)
        stats["extra_skill_packages"] = len(packages)

        costs = parse_cost_categories(text)
        armors = parse_armors(text)
        weapons = parse_weapons(text)
        traumas = parse_traumas(text)
        stats.update({"cost_categories": len(costs), "armors": len(armors),
                      "weapons": len(weapons), "traumas": len(traumas)})
    finally:
        book.close()

    options = {
        "meta": meta,
        "attributes": attrs,
        "derived": derived,
        "skills": skills,
        "professions": profs,
        "extra_skill_points": esp,
        "extra_skill_packages": packages,
        "armors": armors,
        "weapons": weapons,
        "traumas": traumas,
        "cost_categories": costs,
        "era": {
            "default": "当代",
            "require_confirmation": True,
            "real_world_eras": ["当代", "1920s", "冷战", "1990s"],
            "note": "默认当代。若模组背景为现实世界年代，必须确认年代；非现实/自定义世界可忽略时代限制。",
        },
        "limits": {
            "occupational_skill_max": 80,
            "personal_interest_skill_max": 60,
            "note": "创建特工时，职业技能（含职业固定/任选）最高 80，个人兴趣/额外技能包等最高 60；掌局者可放宽。",
        },
        "recommended_skills": ["警觉", "搜寻", "潜藏", "闪避", "射击", "近战武器", "说服"],
    }
    # Character restrictions are maintained separately from the option catalog.
    return split_options(options)[0], stats, conflicts


def split_options(combined):
    """Separate extracted options and character restrictions. Updated 2026-12-09.

    Input: combined source dict; output: tuple of options and character rules dicts.
    """
    rule_fields = ("bonds", "occupational_fixed", "occupational_choices", "optional_pick", "optional_skills")
    options = {key: value for key, value in combined.items() if key not in ("extra_skill_points", "era", "limits")}
    rules = {key: combined[key] for key in ("extra_skill_points", "era", "limits")}
    rules["professions"] = {}
    options["professions"] = []
    for profession in combined["professions"]:
        rules["professions"][profession["name"]] = {key: profession[key] for key in rule_fields}
        options["professions"].append({key: value for key, value in profession.items() if key not in rule_fields})
    rules["extra_skill_packages"] = {}
    options["extra_skill_packages"] = []
    for package in combined["extra_skill_packages"]:
        rules["extra_skill_packages"][package["name"]] = {key: value for key, value in package.items() if key != "name"}
        options["extra_skill_packages"].append({"name": package["name"]})
    rules["attribute_limits"] = {key: combined["attributes"][key] for key in ("min", "max")}
    options["attributes"] = {key: value for key, value in combined["attributes"].items() if key not in ("min", "max")}
    options["weapons"] = []
    for weapon in combined["weapons"]:
        normalized = dict(weapon)
        for field in ("range", "radius"):
            raw = normalized.pop(field, None)
            match = re.fullmatch(r"(\d+(?:\.\d+)?)(km|m)(.*)", raw or "")
            normalized[field + "_m"] = (float(match.group(1)) * (1000 if match.group(2) == "km" else 1)) if match else None
            if normalized[field + "_m"] is not None and normalized[field + "_m"].is_integer():
                normalized[field + "_m"] = int(normalized[field + "_m"])
            normalized[field + "_description"] = (match.group(3) or None) if match else raw
        options["weapons"].append(normalized)
    return options, rules


# ---------------------------------------------------------------- 7. 对比

def compare(new, path):
    with open(path, encoding="utf-8") as f:
        old = json.load(f)
    diffs = []

    def walk(a, b, p=""):
        if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
            diffs.append(f"{p}: 类型 {type(b).__name__} → {type(a).__name__}")
            return
        if isinstance(a, dict):
            for k in a:
                if k not in b:
                    diffs.append(f"{p}.{k}: 新增")
                else:
                    walk(a[k], b[k], f"{p}.{k}")
            for k in b:
                if k not in a:
                    diffs.append(f"{p}.{k}: 丢失")
        elif isinstance(a, list):
            if len(a) != len(b):
                diffs.append(f"{p}: 长度 {len(b)} → {len(a)}")
            for i in range(min(len(a), len(b))):
                walk(a[i], b[i], f"{p}[{i}]")
        else:
            if a != b:
                diffs.append(f"{p}: {b!r} → {a!r}")

    walk(new, old)
    return diffs


def main():
    ap = argparse.ArgumentParser(description="从 Delta Green 原始资源提取规则数据")
    ap.add_argument("--md", default=MD_PATH, help="规则文本 md 路径")
    ap.add_argument("--xlsx", default=XLSX_PATH, help="角色卡模板 xlsx 路径")
    ap.add_argument("--out", default=OUT_PATH, help="输出 options.json 路径")
    ap.add_argument("--compare", nargs="?", const=OUT_PATH,
                    help="与已有 options.json 对比（默认比仓库内产物）")
    args = ap.parse_args()

    options, stats, conflicts = build(args.md, args.xlsx)

    # --compare 默认与仓库内产物对比；此时若没显式给 --out，绝不写产物，
    # 否则会先覆盖基线再和自己比，差异恒为 0。
    write_out = not (args.compare and args.out == OUT_PATH)
    if write_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(options, f, ensure_ascii=False, indent=2)
        print(f"生成: {args.out}  {os.path.getsize(args.out)} bytes")
    else:
        print("（--compare 模式，未写入产物，避免覆盖基线）")
    print("统计:", json.dumps(stats, ensure_ascii=False))

    print(f"\n两源交叉校验：发现 {len(conflicts)} 处不一致")
    for c in conflicts:
        print("  -", json.dumps(c, ensure_ascii=False))
    print(f"已登记冲突 {len(KNOWN_CONFLICTS)} 条（见脚本 KNOWN_CONFLICTS）：")
    for c in KNOWN_CONFLICTS:
        print("  ·", c["field"])

    if args.compare:
        diffs = compare(options, args.compare)
        print(f"\n与 {args.compare} 对比：差异 {len(diffs)} 处")
        for d in diffs[:80]:
            print("  -", d)
        if len(diffs) > 80:
            print(f"  ... 另有 {len(diffs) - 80} 处")
        return 0 if not diffs else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
