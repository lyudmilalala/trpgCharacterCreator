# 项目遗留 Bug / 待办清单（TODO）

> 维护人：TRPG 角色卡生成 Agent 项目
> 说明：本清单记录**已确认但不一定已修复**的问题，按优先级排序。
> 标记：[✔ 已实测确认] / [代码确认] / [建议]

## 2026-12-02 补充进度

- 已按模板子职业列表和已开放来源校验；模板未标明版本或与网站名称不一致的条目仍需逐项核实。专长和赠礼仅部分完成来源匹配，其余保留「未知」。
- 已增加 27 点购点基础值、后续加值及最终属性的一致性检查；非购点或旧草稿保持兼容。
- 已保留普通 XLSX 数据验证并修复 CoC 职业序号及外链；Excel 实际交互、扩展数据验证及 D&D 的 WMF 图像仍需复核。

## 2026-12-01 修复进度

- #1–3、#5、#9：已补充导出填充、头像门禁和显式回退处理，并增加内容级测试。D&D 专长、子职业、装备详情和法术位等部分数据写入新增的「角色补充信息」表；模板 WMF 图像仍会被 openpyxl 丢弃。
- #4：已增强属性、生命值及可选项检查，但装备、熟练度等规则仍未完整验证；部分未知选项仅发出警告。
- #6–7：已支持掷骰、标准数组及购点成本提示；购点分配由玩家完成，尚无分配校验接口。
- #8：来源无法从模板可靠确定，专长和赠礼标为「未知」，按来源筛选时不会被误认为 PHB；仍需可靠来源数据完成分类。
- #10：工具集目前通用，保留现有配置；按场景收窄需另行设计。
- #11–12：D&D 写入时保留公式，新增内容级测试；仍需根据实际 Excel 联动效果验证。
- #13：历史问题需通过新增回归检查持续复核，头像上传和真实云服务仍需在 Coze 环境验证。

---

## P0 —— 导出产物内容缺失/错误（直接影响用户拿到的 xlsx）

### 1. [✔ 已实测确认] DND5e 法术完全不写入导出卡
- **现象**：无论草稿里选了多少戏法/已准备法术/法术位，导出的 xlsx「法术书」sheet 全部留空（该 sheet 有 111 个可写输入单元格 V8/AB8/AH8…，模板本身是好的）。
- **根因**：`tools/fill/dnd5e/fill_dnd5e.py` 中**完全没有对 `spells`/`slots` 的任何写入逻辑**（grep 无命中）。
- **影响**：用户按「法术书容量」精心挑选的法术在角色卡上完全看不到；校验器虽验证了容量，但导出卡却是空法术书。这是用户反馈”法术书没填满/看不到法术”的直接原因之一。
- **修复方向**：在 `fill_sheet` 中按 `spells.cantrips` / `spells.prepared` 写入「法术书」sheet 输入区（V/AB/AH 三列，参考模板第 8 行起的 VLOOKUP 结构），`slots` 写入每日法术位提示区；法术名需与「法术数据」sheet B 列完全一致（已确认 options 与模板交集 517/517，名称匹配 OK）。

### 2. [✔ 已实测确认] DND5e 背景、装备详情、专长均未写入导出卡
- **现象**：导出后「背景」sheet、「背包」sheet 无任何用户数据；武器/工具/物品/专长 feats 全部丢失。
- **根因**：`fill_dnd5e.py` 只写了 identity/attributes/saves/derived/skills 勾选/护甲(L39)/盾牌(O28)；**没有**写背景 sheet、背包 sheet、武器/工具/物品、feats、子职业。
- **影响**：用户设定的海上背景、望远镜、针线等装备只存在于草稿，导出卡中缺失。
- **修复方向**：背景 sheet 有 B3-起 结构、背包 sheet 有 B5:H14 等输入区，需调研模板结构后补齐；feats 写入「专长」sheet 或主要 sheet 对应位置。

### 3. [✔ 已实测确认] Mothership 头像永远不会嵌入（sheet 名写错）
- **现象**：`export_sheet_tool.py` 中 `_MAIN_SHEET_NAME["mothership"] = "SHEET0"`，但模板实际 sheet 名是 `角色档案`。
- **根因**：`_embed_avatar` 里 `if sheet not in wb.sheetnames: return` 静默跳过。
- **影响**：Mothership 规则所有角色的头像都无法出现在导出卡中（coc7/delta-green/dnd5e 实测可嵌入，仅 mothership 失败）。
- **修复方向**：把 `_MAIN_SHEET_NAME["mothership"]` 改为 `"角色档案"`（并确认 O3 锚点）。

### 4. [代码确认] DND5e 校验器过轻，导出前门禁漏检
- **现状**：`rules/dnd5e/validate_sheet.py` 只校验 种族/职业/背景 名称、属性范围、hp>0、AC≥0、法术名与法术书容量。
- **缺失**：不校验 子职业、专长、熟练项、装备、年龄/身高/体重、技能点数分配是否合规。
- **影响**：dnd5e 角色即使缺了大量字段（如没选专长、没配装备）仍可能 can_export=true，导出优势缺失。
- **修复方向**：参考 coc7/delta-green 校验器深度：补齐 必填字段、枚举合法性（subclass/feats/gifts）、技能点总量校验。

### 5. [代码确认] 导出回退机制过度宽松，掩盖 fill 失败
- **现象**：`export_sheet_tool.py` 中 `except Exception:` 一律回退“通用键值对展平 XLSX”并返回 ok=true。
- **根因**：fill 脚本一旦因单元格不匹配/合并区写坏抛异常，会静默生成一张非正式版式的“人物卡”表格，用户难以察觉。
- **影响**：fill bug 被吞掉 → 用户拿到通用表格还以为是正常导出（历史上 CoC/DND 都出现“导出的卡是空白/没有信息”的反馈，与回退机制直接相关）。
- **修复方向**：回退时必须在返回 JSON 中显式附 `fallback=true` 与 `warning`，并只对“模板缺失/filler 缺失”回退，fill 运行异常应返回错误而非静默降级；同时增加测试断言 fill 后关键单元格有值。

---

## P1 —— 功能未完成 / 规则接入中

### 6. [代码确认] `roll_attributes` 对 mothership / dnd5e 仍是“接入中”，无法自动掷属性
- **现象**：`src/tools/dice_tool.py` 中通用 engine 解析（4d6dl / point_buy / standard_array）为 TODO；dnd5e/mothership 调用 `roll_attributes` 直接报“暂不支持自动掷骰”。
- **影响**：DND 5e 无法一键 4D6 去最低/27 购点/标准阵列；用户只能手动 roll 再填。
- **修复方向**：实现 `engine` 解析（在 options.json `generation_methods[].engine` 中声明），或在 method 缺 engine 时返回清晰指引。

### 7. [代码确认] DND5e 属性生成方法声明了但未实现
- **现象**：`rules/dnd5e/options.json` 的 `generation_methods` 声明了 `4d6dl`、`point_buy_27`、`standard_array` 三种 engine，但代码中无任何实现。
- **修复方向**：随 #6 一并实现；至少支持 `standard_array`（固定 15/14/13/12/10/8）与 `point_buy_27`。

### 8. [✔ 已实测确认] feats / gifts 无 source 标记，与“规则书范围确认”冲突
- **现象**：重建后 `options.json` 中 classes/races/backgrounds/spells 都有 `PHB 2024/扩展/SAS` 标记，但 `feats`（121 条）、`gifts`（20 条）的 source 分布显示 **0 条**被标记（全为 `?`）。
- **影响**：规则书范围过滤对 feats/gifts 失效——用户明确“只开放 PHB”，Agent 仍可能给出缺口不明的专长/赠礼。
- **修复方向**：在 `extract_dnd5e.py` 中为 feats/gifts 也读取/标注来源（模板「专长数据」「赠礼数据」sheet 若有来源列则读取，否则人工维护 PHB2024 白名单）。

---

## P2 —— 工程/体验改进

### 9. [建议] 头像确认流程依赖模型自觉，缺少强制门禁
- **现状**：`set_avatar` 已实现 pending → confirm 两步，system-prompt 也写了“未确认不得导出”。
- **风险**：若模型忽略流程直接 confirm=True，或跳过展示直接导出，仍无法拦截（校验器不检查 `pending_avatar` 状态）。
- **建议**：给 dnd5e/coc7 等校验器增加 `identity.avatar_confirmed` 或 `identity.pending_avatar` 残留检查；导出前若存在 pending 且无 avatar 则 can_export=false。

### 10. [代码确认] `config/agent_llm_config.json` 的 `tools` 为空数组，默认启用全部工具
- **现象**：当前 `tools: []` 表示“全部可用”，未按场景收窄。
- **建议**：用户仅需某套规则时可在 config 中显式声明所需工具，减少模型误用（如 dnd5e 会话无需 coc7 专属工具——当前工具集已通用化，此项优先级可下调）。

### 11. [建议] fill 脚本直接写值可能覆盖模板公式
- **现象**：`fill_dnd5e.py` 等把派生值（如 AC/hp/spell_save_dc）`_set` 到可能含公式的单元格（例：主要 sheet 的 F26/P23 等 region），模板公式（如 `=IF(...)`）会被硬编码值覆盖，打开 Excel 后自动联动失效。
- **建议**：改为只写“初始值/引用列”，让模板公式自行计算，或写值前检查目标是否为公式并保留/重建公式。

### 12. [建议] 回归测试只验证“文件能打开”，未验证内容完整性
- **现象**：`test/run_agent_tests.py` 的 fill_chain 系列只断言输出文件存在且可打开；内容级断言仅有 coc7 的医学行列检查。
- **建议**：为 dnd5e 增加“法术书写入”“背景 sheet 写入”内容断言；为 mothership 增加“头像嵌入锚点 sheet 名”断言（防止 #3 再次回归）；对导出回退增加“不允许静默 fallback”测试。

### 13. [建议] CoC/DG 测试记录中的历史导出问题需要回归复核
- **现象**：`test/Coc测试记录.md` 记录过“导出的卡里没有技能点/职业/背景/头像”“需要填充职业/兴趣加点”等历史问题（多数已在后续提交修复）。
- **建议**：把该记录对应的关键断言（背景故事 sheet 非空、技能带明细、头像嵌入）纳入去确定性测试，防止复发。

---

## 已完成的 DND 修复（供对照，不在待办范围）
- `list_options` 分页 + source 过滤（options_tool.py）
- DND 2024 PHB 数据重建：12 职业 / 10 种族 / 16 背景 / 517 法术环阶修正（extract_dnd5e.py → options.json）
- 头像两步确认（avatar_tool.py pending→confirm）
- 对话开始确认规则书范围 + 步骤门禁（system-prompt.md）
- 法术位 vs 法术书容量校验（rules/dnd5e/validate_sheet.py）
- 回归测试 32/32 通过（含 dnd5e_spell_capacity）
