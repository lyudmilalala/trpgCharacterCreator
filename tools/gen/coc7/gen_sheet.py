# -*- coding: utf-8 -*-
import argparse, json, html, os, runpy, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))

OPT = json.load(open(os.path.join(ROOT, "rules", "coc7", "options.json"), encoding="utf-8"))
RULES = json.load(open(os.path.join(ROOT, "rules", "coc7", "character-rules.json"), encoding="utf-8"))
OPT = runpy.run_path(os.path.join(ROOT, "rules", "coc7", "validate_sheet.py"))["merge_options"](OPT, RULES)

def esc(s):
    return html.escape(str(s or ''), quote=True)

# ---------- 技能表行 ----------
FORMULA_BASE = {'闪避': 'DEX/2', '母语': 'EDU', '信用评级': '0*', '克苏鲁神话': '0'}
rows = []
for s in OPT['skills']:
    name = s['name']
    base = FORMULA_BASE.get(name)
    if base is None:
        base = str(s.get('base', ''))
    spec = ' spec' if s.get('specialized') else ''
    spec_input = ('<input class="cell spec-input" data-spec="%s" type="text" placeholder="专攻" aria-label="%s的专攻方向">' % (esc(name), esc(name))) if s.get('specialized') else ''
    rows.append(
        '<tr data-skill-row="%s">'
        '<td class="c-occ"><input type="checkbox" data-occ="%s" aria-label="%s设为本职技能"></td>'
        '<td class="c-name%s">%s</td>'
        '<td class="c-base">%s</td>'
        '<td class="c-val"><input class="cell" type="number" min="0" max="99" data-skill="%s" aria-label="%s技能值"></td>'
        '<td class="c-spec">%s</td>'
        '</tr>' % (esc(name), esc(name), esc(name), spec, esc(name), base, esc(name), esc(name), spec_input)
    )
skill_rows = '\n'.join(rows)

# ---------- 职业下拉 ----------
prof_opts = '\n'.join(
    '<option value="%s">%s</option>' % (esc(p['name']), esc(p['name'])) for p in OPT['professions']
)
# 职业数据（供 JS 带出信用范围/公式/本职技能）
prof_data = {p['name']: {'credit_range': p['credit_range'], 'skill_points': p['skill_points'],
                         'occupational_skills': p['occupational_skills']} for p in OPT['professions']}
prof_json = json.dumps(prof_data, ensure_ascii=False)

# ---------- 武器/防护物/载具下拉 ----------
weapon_opts = '\n'.join('<option value="%s">%s</option>' % (esc(w['name']), esc(w['name'])) for w in OPT['weapons'])
armor_opts = '\n'.join('<option value="%s">%s</option>' % (esc(a['name']), esc(a['name'])) for a in OPT['armors'])
veh_opts = '\n'.join('<option value="%s">%s</option>' % (esc(v['name']), esc(v['name'])) for v in OPT['vehicles'])
weapon_fields = ('name', 'skill', 'damage', 'range', 'impale', 'attacks_per_round', 'capacity', 'malfunction', 'era', 'price', 'invented', 'category', 'note')
armor_fields = ('name', 'armor_value', 'mov_penalty', 'covers', 'users', 'vs_piercing', 'era', 'price', 'note')
weapon_json = json.dumps({w['name']: {key: w[key] for key in weapon_fields} for w in OPT['weapons']}, ensure_ascii=False)
armor_json = json.dumps({a['name']: {key: a[key] for key in armor_fields} for a in OPT['armors']}, ensure_ascii=False)
veh_json = json.dumps({v['name']: v for v in OPT['vehicles']}, ensure_ascii=False)

# ---------- 年龄档 ----------
age_rows = '\n'.join(
    '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        a['range'], a['edu_checks'], a['str_siz_total'], a['str_con_dex_total'], a['app'], a['mov'])
    for a in OPT['attributes']['age_adjustments'])
age_json = json.dumps(OPT['attributes']['age_adjustments'], ensure_ascii=False)

# ---------- DB 表 ----------
db_rows = '\n'.join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % (r['str_siz'], r['db'], r['build'])
                    for r in OPT['derived']['DB_build']['table'])
db_json = json.dumps(OPT['derived']['DB_build']['table'], ensure_ascii=False)

# ---------- 生活水平 ----------
def living_table(key, label):
    body = '\n'.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        esc(r['level']), esc(r['credit_rating']), esc(r['cash']), esc(r['assets']), esc(r['spending']))
        for r in OPT['living_standards'][key])
    return body
living_1920 = living_table('1920s_usd', '1920s')
living_modern = living_table('modern_usd', '现代')

HTML = '''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>克苏鲁的呼唤 第七版 · 调查员角色卡</title>
<style>
:root{
  --paper:#f6efdd; --paper-2:#efe5cc; --ink:#2a241c; --ink-soft:#5b5142;
  --accent:#7d2b2b; --accent-2:#3d5a4a; --line:#c8b696; --line-strong:#9c8763;
  --focus:#7d2b2b; --radius:3px;
  --font-body:"Georgia","Times New Roman","Songti SC","SimSun",serif;
  --font-ui:"Helvetica Neue",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#4a423a;color:var(--ink);font-family:var(--font-body);line-height:1.5;padding:16px}
.sheet{max-width:980px;margin:0 auto;background:var(--paper);border:1px solid var(--line-strong);
  box-shadow:0 8px 28px rgba(0,0,0,.35);padding:26px 28px 30px;position:relative}
.sheet::before{content:"";position:absolute;inset:8px;border:1px solid var(--line);pointer-events:none}
header.masthead{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between;
  border-bottom:2px solid var(--accent);padding-bottom:10px;margin-bottom:18px}
h1{font-size:23px;margin:0;letter-spacing:.06em;font-weight:700}
.subtitle{font-family:var(--font-ui);font-size:11px;color:var(--ink-soft);letter-spacing:.14em;text-transform:uppercase;margin-top:3px}
.toolbar{display:flex;gap:8px;flex-wrap:wrap}
button{font-family:var(--font-ui);font-size:12px;padding:7px 13px;border:1px solid var(--line-strong);
  background:var(--paper-2);color:var(--ink);border-radius:var(--radius);cursor:pointer}
button:hover{background:#e6dabf}
button.primary{background:var(--accent);color:#fdf6e8;border-color:var(--accent)}
button.primary:hover{background:#8f3535}
button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{
  outline:2px solid var(--focus);outline-offset:1px}
section{margin-bottom:16px;break-inside:avoid}
h2{font-size:13px;font-family:var(--font-ui);letter-spacing:.12em;text-transform:uppercase;
  color:var(--accent);border-bottom:1px solid var(--line);padding-bottom:4px;margin:0 0 10px;font-weight:700}
h3{font-size:12px;font-family:var(--font-ui);margin:0 0 6px;color:var(--ink-soft);letter-spacing:.06em}
.grid{display:grid;gap:8px 14px}
.g2{grid-template-columns:repeat(2,minmax(0,1fr))}
.g3{grid-template-columns:repeat(3,minmax(0,1fr))}
.g4{grid-template-columns:repeat(4,minmax(0,1fr))}
.g5{grid-template-columns:repeat(5,minmax(0,1fr))}
.field{display:flex;flex-direction:column;gap:2px;min-width:0}
.field > label{font-family:var(--font-ui);font-size:10px;letter-spacing:.08em;color:var(--ink-soft);
  text-transform:uppercase;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
input,select,textarea{font-family:var(--font-body);font-size:13px;color:var(--ink);background:#fdf9ef;
  border:1px solid var(--line);border-radius:var(--radius);padding:5px 7px;width:100%;min-width:0}
input[type=number]{font-variant-numeric:tabular-nums}
textarea{resize:vertical;min-height:46px;line-height:1.45}
.derived{background:var(--paper-2);border:1px solid var(--line);padding:10px 12px;border-radius:var(--radius)}
.derived .val{font-family:var(--font-ui);font-size:20px;font-weight:700;color:var(--accent-2);
  font-variant-numeric:tabular-nums;line-height:1.2}
.derived .lbl{font-family:var(--font-ui);font-size:10px;letter-spacing:.08em;color:var(--ink-soft);text-transform:uppercase}
.derived .calc{font-size:10px;color:var(--ink-soft);margin-top:2px}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{border-bottom:1px solid var(--line);padding:4px 6px;text-align:left;vertical-align:middle}
th{font-family:var(--font-ui);font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-soft);
  border-bottom:1px solid var(--line-strong);background:rgba(200,182,150,.18)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.skill-table td{padding:2px 5px}
.skill-table .c-occ{width:30px;text-align:center}
.skill-table .c-name{font-size:12px;white-space:nowrap}
.skill-table .c-name.spec{font-style:italic}
.skill-table .c-base{width:52px;text-align:right;color:var(--ink-soft);font-variant-numeric:tabular-nums}
.skill-table .c-val{width:70px}
.skill-table .c-spec{width:96px}
.cell{padding:2px 4px;font-size:12px;border-color:transparent;background:transparent}
.cell:hover{border-color:var(--line)}
.cell:focus{border-color:var(--line-strong);background:#fffdf6}
.skill-cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 22px}
.hint{font-family:var(--font-ui);font-size:11px;color:var(--ink-soft);margin:6px 0 0}
.warnbox{font-family:var(--font-ui);font-size:11px;background:#f7e9d2;border-left:3px solid var(--accent);
  padding:8px 10px;margin:8px 0 0;color:var(--ink)}
.warnbox:empty{display:none}
details{border:1px solid var(--line);border-radius:var(--radius);padding:8px 10px;background:rgba(253,249,239,.6)}
summary{font-family:var(--font-ui);font-size:11px;letter-spacing:.08em;text-transform:uppercase;
  color:var(--accent);cursor:pointer}
details[open] summary{margin-bottom:8px}
.scroll{overflow-x:auto}
footer{margin-top:20px;border-top:1px solid var(--line);padding-top:10px;
  font-family:var(--font-ui);font-size:10px;color:var(--ink-soft);line-height:1.6}
@media (max-width:820px){
  body{padding:8px}
  .sheet{padding:18px 16px 22px}
  .g4,.g5{grid-template-columns:repeat(2,minmax(0,1fr))}
  .g3{grid-template-columns:repeat(2,minmax(0,1fr))}
  .skill-cols{grid-template-columns:1fr}
}
@media (max-width:520px){
  .g2,.g3,.g4,.g5{grid-template-columns:1fr}
  h1{font-size:19px}
}
@media print{
  @page{size:A4;margin:10mm}
  body{background:#fff;padding:0;color:#000}
  .sheet{box-shadow:none;border:none;max-width:none;padding:0;background:#fff}
  .sheet::before{display:none}
  .toolbar{display:none}
  section{break-inside:avoid}
  .skill-cols{grid-template-columns:repeat(2,minmax(0,1fr))}
  input,select,textarea{background:transparent;border:none;border-bottom:1px solid #999;border-radius:0;padding:0 2px}
  .derived{background:#f4f4f4}
  details{break-inside:avoid}
  a{color:#000;text-decoration:none}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
</style>
</head>
<body>
<main class="sheet">
<header class="masthead">
  <div>
    <h1>调查员角色卡</h1>
    <div class="subtitle">Call of Cthulhu 7th Edition · 克苏鲁的呼唤 第七版</div>
  </div>
  <div class="toolbar">
    <button type="button" id="btn-print" class="primary">打印 / 导出 PDF</button>
    <button type="button" id="btn-save">保存到本机</button>
    <button type="button" id="btn-clear">清空</button>
  </div>
</header>

<section>
  <h2>身份</h2>
  <div class="grid g4">
    <div class="field"><label for="f-name">姓名</label><input id="f-name" data-field="identity.name" type="text" autocomplete="off"></div>
    <div class="field"><label for="f-age">年龄</label><input id="f-age" data-field="identity.age" type="number" min="15" max="89"></div>
    <div class="field"><label for="f-gender">性别</label><input id="f-gender" data-field="identity.gender" type="text"></div>
    <div class="field"><label for="f-era">时代</label><input id="f-era" data-field="identity.era" type="text" placeholder="1920s / 现代"></div>
    <div class="field"><label for="f-residence">居住地</label><input id="f-residence" data-field="identity.residence" type="text"></div>
    <div class="field"><label for="f-birthplace">出生地</label><input id="f-birthplace" data-field="identity.birthplace" type="text"></div>
    <div class="field"><label for="f-player">玩家</label><input id="f-player" data-field="identity.player" type="text"></div>
    <div class="field"><label for="f-occupation">职业</label><select id="f-occupation" data-field="identity.occupation"><option value="">— 选择职业 —</option>
''' + prof_opts + '''
    </select></div>
  </div>
  <p class="hint" id="prof-hint">选择职业后自动带出信用评级范围与技能点公式。职业表共 ''' + str(len(OPT['professions'])) + ''' 项，均来自本规则数据包。</p>
</section>

<section>
  <h2>属性</h2>
  <div class="grid g5">
    <div class="field"><label for="a-STR">力量 STR</label><input id="a-STR" data-field="attributes.STR" type="number" step="5" min="15" max="90"></div>
    <div class="field"><label for="a-CON">体质 CON</label><input id="a-CON" data-field="attributes.CON" type="number" step="5" min="15" max="90"></div>
    <div class="field"><label for="a-SIZ">体型 SIZ</label><input id="a-SIZ" data-field="attributes.SIZ" type="number" step="5" min="40" max="90"></div>
    <div class="field"><label for="a-DEX">敏捷 DEX</label><input id="a-DEX" data-field="attributes.DEX" type="number" step="5" min="15" max="90"></div>
    <div class="field"><label for="a-APP">外貌 APP</label><input id="a-APP" data-field="attributes.APP" type="number" step="5" min="15" max="90"></div>
    <div class="field"><label for="a-INT">智力 INT</label><input id="a-INT" data-field="attributes.INT" type="number" step="5" min="40" max="90"></div>
    <div class="field"><label for="a-POW">意志 POW</label><input id="a-POW" data-field="attributes.POW" type="number" step="5" min="15" max="90"></div>
    <div class="field"><label for="a-EDU">教育 EDU</label><input id="a-EDU" data-field="attributes.EDU" type="number" step="5" min="40" max="90"></div>
    <div class="field"><label for="a-LUCK">幸运 LUCK</label><input id="a-LUCK" data-field="attributes.LUCK" type="number" step="5" min="15" max="90"></div>
  </div>
  <p class="hint">STR / CON / DEX / APP / POW 掷 3D6×5（15–90）；SIZ / INT / EDU 掷 (2D6+6)×5（40–90）；幸运单独掷 3D6×5。掷出的数值由玩家分配。</p>
</section>

<section>
  <h2>年龄调整</h2>
  <div class="grid g5">
    <div class="field"><label for="adj-edu-checks">EDU 增强检定次数</label><input id="adj-edu-checks" data-field="age_adjustment.edu_checks_count" type="number" min="0" max="4"></div>
    <div class="field"><label for="adj-edu-gain">EDU 总增益</label><input id="adj-edu-gain" data-field="age_adjustment.edu_gain" type="number" min="0" max="40"></div>
    <div class="field"><label for="adj-str-siz">STR+SIZ 合计减值</label><input id="adj-str-siz" data-field="age_adjustment.str_siz_total" type="number"></div>
    <div class="field"><label for="adj-str">减值分配 STR</label><input id="adj-str" data-field="age_adjustment.str_con_dex_split.STR" type="number"></div>
    <div class="field"><label for="adj-con">减值分配 CON</label><input id="adj-con" data-field="age_adjustment.str_con_dex_split.CON" type="number"></div>
    <div class="field"><label for="adj-dex">减值分配 DEX</label><input id="adj-dex" data-field="age_adjustment.str_con_dex_split.DEX" type="number"></div>
    <div class="field"><label for="adj-app">APP 减值</label><input id="adj-app" data-field="age_adjustment.app_penalty" type="number"></div>
    <div class="field"><label for="adj-mov">MOV 减值</label><input id="adj-mov" data-field="age_adjustment.mov_penalty" type="number"></div>
  </div>
  <div class="warnbox" id="age-warn"></div>
  <details>
    <summary>年龄调整表（来自规则数据）</summary>
    <div class="scroll"><table>
      <caption class="hint" style="text-align:left">年龄档对应的 EDU 增强检定次数与各项减值</caption>
      <thead><tr><th scope="col">年龄</th><th scope="col" class="num">EDU 检定</th><th scope="col" class="num">STR+SIZ</th><th scope="col" class="num">STR+CON+DEX</th><th scope="col" class="num">APP</th><th scope="col" class="num">MOV</th></tr></thead>
      <tbody>
''' + age_rows + '''
      </tbody>
    </table></div>
    <p class="hint">EDU 增强检定：掷 1D100，大于当前 EDU 则 EDU +1D10（上限 99）。属性减值由玩家决定如何在各项之间分配。</p>
  </details>
</section>

<section>
  <h2>衍生属性（自动计算）</h2>
  <div class="derived">
    <div class="grid g5">
      <div><div class="lbl">生命值 HP</div><div class="val" id="d-hp">—</div><div class="calc">(CON+SIZ)/10</div></div>
      <div><div class="lbl">理智 SAN</div><div class="val" id="d-san">—</div><div class="calc">= POW，上限 99−神话</div></div>
      <div><div class="lbl">魔法值 MP</div><div class="val" id="d-mp">—</div><div class="calc">POW/5</div></div>
      <div><div class="lbl">移动力 MOV</div><div class="val" id="d-mov">—</div><div class="calc">基础 8 ± 1 − 年龄</div></div>
      <div><div class="lbl">闪避</div><div class="val" id="d-dodge">—</div><div class="calc">DEX/2</div></div>
      <div><div class="lbl">伤害加值 DB</div><div class="val" id="d-db">—</div><div class="calc">STR+SIZ 查表</div></div>
      <div><div class="lbl">体格 Build</div><div class="val" id="d-build">—</div><div class="calc">STR+SIZ 查表</div></div>
      <div><div class="lbl">母语</div><div class="val" id="d-native">—</div><div class="calc">= EDU</div></div>
      <div><div class="lbl">兴趣技能点</div><div class="val" id="d-interest">—</div><div class="calc">INT×2</div></div>
      <div><div class="lbl">理智上限</div><div class="val" id="d-sanmax">—</div><div class="calc">99 − 克苏鲁神话</div></div>
    </div>
  </div>
  <details>
    <summary>伤害加值与体格表</summary>
    <div class="scroll"><table>
      <caption class="hint" style="text-align:left">STR+SIZ 合计 → 伤害加值 / 体格</caption>
      <thead><tr><th scope="col">STR+SIZ</th><th scope="col">伤害加值</th><th scope="col" class="num">体格</th></tr></thead>
      <tbody>
''' + db_rows + '''
      </tbody>
    </table></div>
  </details>
</section>

<section>
  <h2>职业与技能点</h2>
  <div class="grid g4">
    <div class="field"><label for="p-name">职业名</label><input id="p-name" data-field="profession.name" type="text" readonly></div>
    <div class="field"><label for="p-credit-range">信用评级范围</label><input id="p-credit-range" data-field="profession.credit_range" type="text" readonly></div>
    <div class="field"><label for="p-formula">技能点公式</label><input id="p-formula" data-field="profession.skill_points_formula" type="text" readonly></div>
    <div class="field"><label for="p-credit">信用评级（实际值）</label><input id="p-credit" data-field="profession.credit_rating" type="number" min="0" max="99"></div>
    <div class="field"><label for="sp-occ-total">本职技能点总额</label><input id="sp-occ-total" data-field="skill_points.occupational_total" type="number" readonly></div>
    <div class="field"><label for="sp-occ-spent">本职技能点已用</label><input id="sp-occ-spent" data-field="skill_points.occupational_spent" type="number" readonly></div>
    <div class="field"><label for="sp-int-total">兴趣技能点总额</label><input id="sp-int-total" data-field="skill_points.interest_total" type="number" readonly></div>
    <div class="field"><label for="sp-int-spent">兴趣技能点已用</label><input id="sp-int-spent" data-field="skill_points.interest_spent" type="number" readonly></div>
  </div>
  <div class="field" style="margin-top:8px"><label for="p-occ-skills">本职技能</label><textarea id="p-occ-skills" data-field="profession.occupational_skills" rows="2" readonly></textarea></div>
  <div class="warnbox" id="sp-warn"></div>
  <p class="hint">本职技能点 = 职业公式算出的总额，须先把信用评级加进职业范围；兴趣技能点 = INT×2。已用点数按技能表当前值自动累计。</p>
</section>

<section>
  <h2>技能</h2>
  <div class="skill-cols">
    <table class="skill-table">
      <caption class="hint" style="text-align:left">技能表（前半）· 勾选=本职 · 基础值来自规则数据</caption>
      <thead><tr><th scope="col">本职</th><th scope="col">技能</th><th scope="col" class="num">基础</th><th scope="col">值</th><th scope="col">专攻</th></tr></thead>
      <tbody>
''' + '\n'.join(rows[:27]) + '''
      </tbody>
    </table>
    <table class="skill-table">
      <caption class="hint" style="text-align:left">技能表（后半）</caption>
      <thead><tr><th scope="col">本职</th><th scope="col">技能</th><th scope="col" class="num">基础</th><th scope="col">值</th><th scope="col">专攻</th></tr></thead>
      <tbody>
''' + '\n'.join(rows[27:]) + '''
      </tbody>
    </table>
  </div>
  <p class="hint">闪避基础值 = DEX/2，母语 = EDU，信用评级由职业范围决定，克苏鲁神话初始 0。带专攻的技能请写明方向（如 格斗→斗殴、射击→手枪、科学→生物学）。</p>
</section>

<section>
  <h2>装备</h2>
  <div class="grid g3">
    <div class="field"><label for="e-weapon">武器</label><select id="e-weapon"><option value="">— 从武器表选择 —</option>
''' + weapon_opts + '''
    </select></div>
    <div class="field"><label for="e-armor">防护物</label><select id="e-armor"><option value="">— 从规则书内防护物选择 —</option>
''' + armor_opts + '''
    </select></div>
    <div class="field"><label for="e-vehicle">载具</label><select id="e-vehicle"><option value="">— 从规则书内载具选择 —</option>
''' + veh_opts + '''
    </select></div>
  </div>
  <div class="scroll" style="margin-top:8px"><table>
    <caption class="hint" style="text-align:left">已选武器（数据自动带出，不可改写）</caption>
    <thead><tr><th scope="col">武器</th><th scope="col">技能</th><th scope="col">伤害</th><th scope="col">射程</th><th scope="col">每轮</th><th scope="col">装弹</th><th scope="col">故障</th><th scope="col">价格</th></tr></thead>
    <tbody id="weapon-body"><tr><td colspan="8" class="hint">尚未选择武器</td></tr></tbody>
  </table></div>
  <div class="scroll" style="margin-top:8px"><table>
    <caption class="hint" style="text-align:left">已选防护物（数据自动带出，不可改写）</caption>
    <thead><tr><th scope="col">防护物</th><th scope="col">护甲值</th><th scope="col">MOV惩罚</th><th scope="col">覆盖位置</th><th scope="col">使用物种</th><th scope="col">防利器穿刺</th><th scope="col">时代</th><th scope="col">价格</th></tr></thead>
    <tbody id="armor-body"><tr><td colspan="8" class="hint">尚未选择防护物</td></tr></tbody>
  </table></div>
  <div class="scroll" style="margin-top:8px"><table>
    <caption class="hint" style="text-align:left">已选载具（数据自动带出，不可改写）</caption>
    <thead><tr><th scope="col">载具</th><th scope="col">驾驶技能</th><th scope="col">MOV</th><th scope="col">体格</th><th scope="col">乘客护甲</th><th scope="col">可载乘客</th><th scope="col">可驾驶者体格</th><th scope="col">可乘坐者体格</th><th scope="col">时代</th></tr></thead>
    <tbody id="vehicle-body"><tr><td colspan="9" class="hint">尚未选择载具</td></tr></tbody>
  </table></div>
  <div class="grid g4" style="margin-top:8px">
    <div class="field"><label for="e-living">生活水平</label><select id="e-living" data-field="equipment.living_standard">
      <option value="">—</option><option>身无分文</option><option>拮据</option><option>标准</option><option>小康</option><option>富裕</option><option>富豪</option></select></div>
    <div class="field"><label for="e-cash">现金</label><input id="e-cash" data-field="equipment.cash" type="text"></div>
    <div class="field"><label for="e-assets">其他资产</label><input id="e-assets" data-field="equipment.assets" type="text"></div>
    <div class="field"><label for="e-spending">消费水平</label><input id="e-spending" data-field="equipment.spending_level" type="text"></div>
  </div>
  <div class="field" style="margin-top:8px"><label for="e-gear">其他随身物品</label><textarea id="e-gear" data-field="equipment.gear_other" rows="2"></textarea></div>
  <details style="margin-top:8px">
    <summary>生活水平与信用评级对照（1920s 美元）</summary>
    <div class="scroll"><table>
      <thead><tr><th scope="col">生活水平</th><th scope="col">信用评级</th><th scope="col">现金</th><th scope="col">其他资产</th><th scope="col">消费水平</th></tr></thead>
      <tbody>
''' + living_1920 + '''
      </tbody>
    </table></div>
  </details>
  <details>
    <summary>生活水平与信用评级对照（现代美元）</summary>
    <div class="scroll"><table>
      <thead><tr><th scope="col">生活水平</th><th scope="col">信用评级</th><th scope="col">现金</th><th scope="col">其他资产</th><th scope="col">消费水平</th></tr></thead>
      <tbody>
''' + living_modern + '''
      </tbody>
    </table></div>
  </details>
</section>

<section>
  <h2>背景</h2>
  <div class="grid g2">
    <div class="field"><label for="b-desc">个人描述</label><textarea id="b-desc" data-field="background.personal_description" rows="2"></textarea></div>
    <div class="field"><label for="b-ideo">思想与信念</label><textarea id="b-ideo" data-field="background.ideology_beliefs" rows="2"></textarea></div>
    <div class="field"><label for="b-people">重要之人</label><textarea id="b-people" data-field="background.significant_people" rows="2"></textarea></div>
    <div class="field"><label for="b-places">意义非凡之地</label><textarea id="b-places" data-field="background.meaningful_locations" rows="2"></textarea></div>
    <div class="field"><label for="b-items">宝贵之物</label><textarea id="b-items" data-field="background.treasured_possessions" rows="2"></textarea></div>
    <div class="field"><label for="b-traits">特质</label><textarea id="b-traits" data-field="background.traits" rows="2"></textarea></div>
    <div class="field"><label for="b-wounds">伤口与疤痕</label><textarea id="b-wounds" data-field="background.wounds_scars" rows="2"></textarea></div>
    <div class="field"><label for="b-phobia">恐惧症与狂躁症</label><textarea id="b-phobia" data-field="background.phobias_manias" rows="2"></textarea></div>
  </div>
</section>

<section>
  <h2>动态状态</h2>
  <div class="grid g4">
    <div class="field"><label for="dy-wounds">当前伤势</label><textarea id="dy-wounds" data-field="dynamic.wounds" rows="2"></textarea></div>
    <div class="field"><label for="dy-insanity">疯狂状态</label><textarea id="dy-insanity" data-field="dynamic.insanity" rows="2"></textarea></div>
    <div class="field"><label for="dy-tomes">神话典籍</label><textarea id="dy-tomes" data-field="dynamic.mythos_tomes" rows="2"></textarea></div>
    <div class="field"><label for="dy-enc">神话遭遇</label><textarea id="dy-enc" data-field="dynamic.encounters" rows="2"></textarea></div>
  </div>
</section>

<footer>
  <div>规则：克苏鲁的呼唤 第七版（coc7）· 数据版本：调查员手册 v1.21 / 空白卡 CY23.2Plus</div>
  <div>职业、技能、武器、防护物、载具、生活水平均取自本规则数据包 options.json；武器伤害与射程等数值不可改写，非规则书装备须先与掌局者商议。</div>
  <div>属性生成、技能基础值来自空白卡转录数据（调查员手册第三章标注「大部分内容在规则书中涉及，略去不译」）。</div>
</footer>
</main>

<script>
(function(){
  "use strict";
  try{
    var PROF = ''' + prof_json + ''';
    var WEAPONS = ''' + weapon_json + ''';
    var ARMORS = ''' + armor_json + ''';
    var VEHICLES = ''' + veh_json + ''';
    var AGES = ''' + age_json + ''';
    var DB = ''' + db_json + ''';
    var STORE = 'coc7-sheet-v1';

    function $(s){ return document.querySelector(s); }
    function val(sel){ var e=$(sel); return e ? e.value.trim() : ''; }
    function num(sel){ var v=val(sel); if(v==='') return null; var n=parseInt(v,10); return isNaN(n)?null:n; }
    function setText(sel,t){ var e=$(sel); if(e) e.textContent = t; }

    function ageRow(age){
      if(age===null) return null;
      for(var i=0;i<AGES.length;i++){
        var m=/^(\\d+)-(\\d+)$/.exec(AGES[i].range);
        if(m && age>=+m[1] && age<=+m[2]) return AGES[i];
      }
      return null;
    }
    function dbLookup(total){
      if(total===null) return null;
      for(var i=0;i<DB.length;i++){
        var m=/^(\\d+)-(\\d+)$/.exec(DB[i].str_siz);
        if(m && total>=+m[1] && total<=+m[2]) return DB[i];
      }
      if(total>444){
        var extra=Math.floor((total-365)/80);
        return {db:'+'+ (4+extra) +'D6', build:5+extra};
      }
      return null;
    }

    function recalc(){
      var STR=num('#a-STR'), CON=num('#a-CON'), SIZ=num('#a-SIZ'), DEX=num('#a-DEX'),
          APP=num('#a-APP'), INT=num('#a-INT'), POW=num('#a-POW'), EDU=num('#a-EDU');
      var movPen=num('#adj-mov') || 0;
      var mythos=num('[data-skill="克苏鲁神话"]') || 0;

      setText('#d-hp', (CON!==null&&SIZ!==null)?Math.floor((CON+SIZ)/10):'—');
      setText('#d-mp', (POW!==null)?Math.floor(POW/5):'—');
      setText('#d-san', (POW!==null)?POW:'—');
      setText('#d-sanmax', 99-mythos);
      setText('#d-dodge', (DEX!==null)?Math.floor(DEX/2):'—');
      setText('#d-native', (EDU!==null)?EDU:'—');
      setText('#d-interest', (INT!==null)?INT*2:'—');

      var mov='—';
      if(STR!==null&&DEX!==null&&SIZ!==null){
        var m=8;
        if(STR>SIZ&&DEX>SIZ) m+=1;
        else if(STR<=SIZ&&DEX<=SIZ) m-=1;
        mov=m+movPen;
      }
      setText('#d-mov', mov);

      var row=dbLookup((STR!==null&&SIZ!==null)?STR+SIZ:null);
      setText('#d-db', row?row.db:'—');
      setText('#d-build', row?String(row.build):'—');

      var dodgeInput=$('[data-skill="闪避"]');
      if(dodgeInput && dodgeInput.value==='' && DEX!==null) dodgeInput.placeholder=String(Math.floor(DEX/2));
      var nativeInput=$('[data-skill="母语"]');
      if(nativeInput && nativeInput.value==='' && EDU!==null) nativeInput.placeholder=String(EDU);

      // 技能点累计
      var occSpent=0, intSpent=0;
      document.querySelectorAll('[data-skill]').forEach(function(inp){
        var v=parseInt(inp.value,10); if(isNaN(v)) return;
        var name=inp.getAttribute('data-skill');
        var baseEl=inp.closest('tr').querySelector('.c-base');
        var base=0;
        if(name==='闪避'&&DEX!==null) base=Math.floor(DEX/2);
        else if(name==='母语'&&EDU!==null) base=EDU;
        else base=parseInt(baseEl.textContent,10)||0;
        var gain=Math.max(0,v-base);
        var isOcc=inp.closest('tr').querySelector('[data-occ]').checked;
        if(isOcc) occSpent+=gain; else intSpent+=gain;
      });
      var occTotal=num('#sp-occ-total'), intTotal=num('#sp-int-total');
      var occEl=$('#sp-occ-spent'); if(occEl) occEl.value=occSpent;
      var intEl=$('#sp-int-spent'); if(intEl) intEl.value=intSpent;

      // 警告
      var w=[];
      if(occTotal!==null && occSpent>occTotal) w.push('本职技能点超支：已用 '+occSpent+' / 总额 '+occTotal);
      if(intTotal!==null && intSpent>intTotal) w.push('兴趣技能点超支：已用 '+intSpent+' / 总额 '+intTotal);
      var credit=num('#p-credit'), range=val('#p-credit-range');
      if(credit!==null && range){
        var m2=/^(\\d+)-(\\d+)$/.exec(range);
        if(m2 && (credit<+m2[1]||credit>+m2[2])) w.push('信用评级 '+credit+' 不在职业范围 '+range+' 内');
      }
      var box=$('#sp-warn'); if(box) box.textContent=w.join('；');

      // 年龄警告
      var age=num('#f-age'), aw=[];
      var ar=ageRow(age);
      if(ar){
        var need=ar.edu_checks||0;
        var got=num('#adj-edu-checks')||0;
        if(got<need) aw.push('年龄档 '+ar.range+' 需 '+need+' 次 EDU 增强检定，当前记录 '+got+' 次');
        var sum=(num('#adj-str')||0)+(num('#adj-con')||0)+(num('#adj-dex')||0);
        if(ar.str_con_dex_total!==0 && sum!==ar.str_con_dex_total)
          aw.push('STR/CON/DEX 减值分配合计应为 '+ar.str_con_dex_total+'，当前 '+sum);
        if((num('#adj-app')||0)!==ar.app) aw.push('APP 减值应为 '+ar.app);
        if((num('#adj-mov')||0)!==ar.mov) aw.push('MOV 减值应为 '+ar.mov);
      }
      var ab=$('#age-warn'); if(ab) ab.textContent=aw.join('；');
    }

    // 职业选择联动
    function onProf(){
      var name=val('#f-occupation');
      var p=PROF[name];
      $('#p-name').value = p?name:'';
      $('#p-credit-range').value = p?p.credit_range:'';
      $('#p-formula').value = p?p.skill_points:'';
      $('#p-occ-skills').value = p?p.occupational_skills:'';
      // 自动勾选本职技能
      document.querySelectorAll('[data-occ]').forEach(function(cb){
        var sk=cb.getAttribute('data-occ');
        cb.checked = !!(p && p.occupational_skills && p.occupational_skills.indexOf(sk)>-1);
      });
      // 计算本职技能点总额
      var total=null;
      if(p && p.skill_points){
        var f=p.skill_points.split(/[或\\/]/)[0];
        var map={力量:'#a-STR',体质:'#a-CON',体型:'#a-SIZ',敏捷:'#a-DEX',外貌:'#a-APP',智力:'#a-INT',意志:'#a-POW',教育:'#a-EDU',幸运:'#a-LUCK'};
        var re=/([\\u4e00-\\u9fa5]+)\\s*[×xX*]\\s*(\\d+)/g, m, sum=0, found=false;
        while((m=re.exec(f))!==null){
          var sel=map[m[1]];
          if(sel){ var v=num(sel); if(v!==null){ sum+=v*parseInt(m[2],10); found=true; } }
        }
        if(found) total=sum;
      }
      $('#sp-occ-total').value = total===null?'':total;
      var INT=num('#a-INT');
      $('#sp-int-total').value = INT!==null?INT*2:'';
      $('#prof-hint').textContent = p
        ? ('已选「'+name+'」：信用评级 '+p.credit_range+'，技能点 '+p.skill_points+'。本职技能已自动勾选，请核对。')
        : '选择职业后自动带出信用评级范围与技能点公式。';
      recalc();
    }

    // 武器
    function onWeapon(){
      var n=val('#e-weapon'), body=$('#weapon-body');
      if(!body) return;
      if(!n){ body.innerHTML='<tr><td colspan="8" class="hint">尚未选择武器</td></tr>'; return; }
      var w=WEAPONS[n]; if(!w) return;
      body.innerHTML='<tr><td>'+w.name+'</td><td>'+w.skill+'</td><td>'+w.damage+'</td><td>'+(w.range||'—')+
        '</td><td>'+(w.attacks_per_round||'—')+'</td><td>'+(w.capacity||'—')+'</td><td>'+
        (w.malfunction||'—')+'</td><td>'+(w.price||'—')+'</td></tr>';
    }

    // 防护物
    function onArmor(){
      var n=val('#e-armor'), body=$('#armor-body');
      if(!body) return;
      if(!n){ body.innerHTML='<tr><td colspan="8" class="hint">尚未选择防护物</td></tr>'; return; }
      var a=ARMORS[n]; if(!a) return;
      body.innerHTML='<tr><td>'+a.name+'</td><td>'+(a.armor_value||'—')+'</td><td>'+(a.mov_penalty||'—')+
        '</td><td>'+(a.covers||'—')+'</td><td>'+(a.users||'—')+'</td><td>'+(a.vs_piercing||'—')+
        '</td><td>'+(a.era||'—')+'</td><td>'+(a.price||'—')+'</td></tr>';
    }

    // 载具
    function onVehicle(){
      var n=val('#e-vehicle'), body=$('#vehicle-body');
      if(!body) return;
      if(!n){ body.innerHTML='<tr><td colspan="9" class="hint">尚未选择载具</td></tr>'; return; }
      var v=VEHICLES[n]; if(!v) return;
      body.innerHTML='<tr><td>'+v.name+'</td><td>'+(v.skill||'—')+'</td><td>'+(v.mov||'—')+
        '</td><td>'+(v.build||'—')+'</td><td>'+(v.passenger_armor||'—')+'</td><td>'+(v.passengers||'—')+
        '</td><td>'+(v.drivable_build||'—')+'</td><td>'+(v.rideable_build||'—')+'</td><td>'+(v.era||'—')+'</td></tr>';
    }

    // 保存/恢复
    function collect(){
      var o={};
      document.querySelectorAll('[data-field]').forEach(function(el){ o[el.getAttribute('data-field')]=el.value; });
      document.querySelectorAll('[data-skill]').forEach(function(el){ o['skill:'+el.getAttribute('data-skill')]=el.value; });
      document.querySelectorAll('[data-spec]').forEach(function(el){ o['spec:'+el.getAttribute('data-spec')]=el.value; });
      document.querySelectorAll('[data-occ]').forEach(function(el){ o['occ:'+el.getAttribute('data-occ')]=el.checked?'1':''; });
      return o;
    }
    function apply(o){
      document.querySelectorAll('[data-field]').forEach(function(el){ var v=o[el.getAttribute('data-field')]; if(v!==undefined) el.value=v; });
      document.querySelectorAll('[data-skill]').forEach(function(el){ var v=o['skill:'+el.getAttribute('data-skill')]; if(v!==undefined) el.value=v; });
      document.querySelectorAll('[data-spec]').forEach(function(el){ var v=o['spec:'+el.getAttribute('data-spec')]; if(v!==undefined) el.value=v; });
      document.querySelectorAll('[data-occ]').forEach(function(el){ var v=o['occ:'+el.getAttribute('data-occ')]; if(v!==undefined) el.checked=(v==='1'); });
    }
    function save(){
      try{ localStorage.setItem(STORE, JSON.stringify(collect())); alert('已保存到本机浏览器'); }
      catch(e){ alert('保存失败：浏览器禁用了本地存储'); }
    }
    function restore(){
      try{
        var s=localStorage.getItem(STORE);
        if(s){ apply(JSON.parse(s)); onProf(); onWeapon(); recalc(); }
      }catch(e){}
    }
    function clearAll(){
      if(!confirm('清空当前角色卡的所有输入？')) return;
      document.querySelectorAll('input,select,textarea').forEach(function(el){
        if(el.type==='checkbox'||el.type==='radio') el.checked=false;
        else if(el.tagName==='SELECT') el.selectedIndex=0;
        else el.value='';
      });
      try{ localStorage.removeItem(STORE); }catch(e){}
      onProf(); onWeapon(); recalc();
    }

    document.addEventListener('input', function(e){
      if(e.target.closest('#f-occupation')) return;
      recalc();
    });
    document.addEventListener('change', function(e){
      if(e.target.id==='f-occupation') onProf();
      if(e.target.id==='e-weapon') onWeapon();
      if(e.target.id==='e-armor') onArmor();
      if(e.target.id==='e-vehicle') onVehicle();
      if(e.target.id==='e-living'){
        var lv=e.target.value, map={'身无分文':'0','拮据':'1-9','标准':'10-49','小康':'50-89','富裕':'90-98','富豪':'99'};
        if(map[lv]){ var c=$('#p-credit'); if(c && !c.value) c.value=map[lv].split('-')[0]; }
        recalc();
      }
    });
    $('#btn-print').addEventListener('click', function(){ window.print(); });
    $('#btn-save').addEventListener('click', save);
    $('#btn-clear').addEventListener('click', clearAll);
    var ageEl=$('#f-age');
    if(ageEl) ageEl.addEventListener('change', function(){
      var ar=ageRow(num('#f-age'));
      if(ar){
        $('#adj-edu-checks').value=ar.edu_checks;
        $('#adj-str-siz').value=ar.str_siz_total;
        $('#adj-app').value=ar.app;
        $('#adj-mov').value=ar.mov;
        recalc();
      }
    });

    restore();
    recalc();
  }catch(err){
    if(window.console) console.error('角色卡脚本初始化失败', err);
  }
})();
</script>
</body>
</html>
'''

out = os.path.join(ROOT, "rules", "coc7", "character-sheet.html")
parser = argparse.ArgumentParser(description="Generate or check the CoC character sheet")
parser.add_argument("--check", action="store_true")
parser.add_argument("--out", default=out)
args = parser.parse_args()
if args.check:
    with open(args.out, encoding="utf-8") as source:
        same = source.read() == HTML
    print("与仓库内 HTML 完全一致，差异 0 处" if same else "HTML 有差异")
    sys.exit(0 if same else 1)
with open(args.out, 'w', encoding='utf-8') as target:
    target.write(HTML)
print('生成:', args.out, os.path.getsize(args.out), 'bytes')
