# 项目遗留问题与待办

更新时间：2026-12-10。本文保留原问题编号；“已完成”表示列出的修复及相应回归已实现，并不代表相关规则或 Excel 联动已被完整覆盖。

## 待处理与持续验证

### #4 D&D 角色校验 — 部分完成

- 已校验玩家昵称、基本身份、属性范围、子职业及其开放来源，并对购点草稿检查基础值、加值和最终属性的一致性。
- 装备、熟练项和其他角色构建规则仍未完整校验；未收录的专长、赠礼目前只给出警告。补齐规则数据和对应门禁后，再确认哪些字段应为必填。
- 各职业的已知／准备法术数量、职业法术列表和法术位上限尚未配置，当前仅提示人工核对，不应视为已完成法术容量校验。
- 位置：`rules/dnd5e/validate_sheet.py`、`rules/dnd5e/character-rules.json`、`rules/dnd5e/point_buy.py`。

### #8 D&D 专长、赠礼和子职业来源 — 部分完成

- 以 `rules/dnd5e/fields.md` 列出的 5E 不全书作为规则索引，继续核对模板条目及其规则书来源。当前 121 项专长中 95 项、20 项赠礼中 14 项仍标为“未知”。
- 子职业以空白表中对应职业允许的值为列表；已选择的子职业必须有来源且来源已开放。模板基础条目未注明版本，部分不同名称的新版别名仍需核实。
- 现有专长和赠礼来源数据及来源过滤不等于导出校验已对它们完成来源门禁，需结合 #4 补齐。
- 位置：`tools/extract/dnd5e/extract_dnd5e.py`、`rules/dnd5e/options.json`、`rules/dnd5e/character-rules.json`。

### #9 头像确认门禁 — 部分完成

- 导出会拦截尚有待确认头像的草稿；用户在初始状态提供的头像可以保留。
- `confirm=True` 可直接写入新生成或上传的头像，程序仍依赖 Agent 正确判断玩家是否确认。需明确生成头像、新上传头像和初始状态已有头像各自的确认规则，再完善门禁。
- 位置：`src/tools/avatar_tool.py`、`src/tools/export_sheet_tool.py`、`test/unit/test_avatar_state.py`、`test/integration/test_export_safety.py`。

### #10 按场景配置工具 — 待评估

- 当前 `config/agent_llm_config.json` 已显式列出全部通用工具，运行时读取该列表；空列表仍表示启用全部工具。原先“当前配置为空”的描述已过时。
- 目前没有按规则场景自动收窄工具；是否需要该能力，以及如何与现有配置和测试兼容，需要另行设计。

### #11 Excel 公式与模板兼容性 — 部分完成

- D&D 对关键单元格保留或重建公式，并有内容级断言；仍需按模板核对其他公式及 Excel 中的实际联动，不能据此认定所有规则模板均完整保留。
- `openpyxl` 会移除不支持的数据验证扩展，并丢弃 D&D 模板中的 WMF 图像。普通数据验证已有保留处理；受影响的卡面与联动仍需在 Excel 中复核。
- 位置：`tools/fill/dnd5e/fill_dnd5e.py`、`shared/xlsx_fix.py`、`test/dnd5e/test_dnd_export_content.py`。

### #13 CoC/DG 历史问题及真实云端复核 — 部分完成

- 回归已检查 CoC/DG 背景、技能加点明细和武器；四套规则均有经过草稿、校验和导出的头像嵌入测试。历史对话记录位于 `test/uat_history/`。
- 本地测试对云端上传使用替身；真实 Coze 环境中的头像生成、用户上传、对象存储和 Agent 对话仍需实测。现有测试不能证明全部规则或用户交互已覆盖。
- 位置：`test/integration/test_legacy_export_content.py`、`test/integration/test_state_export_e2e.py`。

### Excel 修复临时文件清理 — 待处理

- `shared/xlsx_fix.py` 使用 `xlsx_fix_` 临时目录保存修复后的模板；部分调用方没有清理返回的临时文件和目录，运行后可能留下残余。
- 明确临时文件的所有权，在工作簿使用完毕后清理，并保留调用方显式指定输出路径时的文件。

## 已完成的原问题

### #1 D&D 法术未写入导出卡 — 已修复

戏法和准备法术写入“法术书”；法术位作为补充信息写入。`test/dnd5e/test_dnd_export_content.py` 检查实际单元格。法术数量等规则校验的剩余工作见 #4。

### #2 D&D 背景、装备和专长未写入 — 已修复主要缺失

背景、背包和武器等写入模板输入区，子职业、专长及其他详情写入“角色补充信息”；已有内容级回归。模板的所有联动及所有可能字段仍需按 #11 持续复核。

### #3 Mothership 头像未嵌入 — 已修复

头像工作表名称使用“角色档案”，锚点为 `O3`；`test/integration/test_export_safety.py` 和端到端导出测试覆盖嵌入。

### #5 导出回退掩盖填充失败 — 已修复

缺少模板或填充脚本时，回退结果明确包含 `fallback` 和警告；填充运行异常返回错误。`test/integration/test_export_safety.py` 覆盖两种情况。

### #6–7 D&D 和 Mothership 属性生成 — 已实现

D&D 支持掷骰、标准数组及 27 点购点规则提示；Mothership 支持掷骰。购点由玩家分配，校验器检查提交的分配及最终值，并兼容非购点和旧草稿。测试见 `test/unit/test_attribute_generation.py` 和 `test/dnd5e/test_dnd_point_buy.py`。

### #12 内容级回归测试 — 已补充

已增加 D&D 法术、背景、装备与公式、Mothership 头像锚点、导出回退，以及 CoC/DG 背景和技能明细等断言；测试入口及分类见 `test/README.md`。

## 最近验证记录

- 2026-12-09：完整 pytest 回归 85 项测试、4 个子测试通过；项目测试运行器的 32 项确定性检查通过。
- 上述测试未启用真实 LLM 对话，也未验证真实 Coze 上传；Excel 模板兼容性限制见 #11。
