# 龙与地下城 5e（D&D 5e）角色卡创建流程

## 1. 选择规则
- 询问用户是否制作 D&D 5e 人物卡。
- 若用户未指定规则，先确认规则为 **dnd5e**。

## 2. 获取核心身份
- 角色名（name）
- 玩家名（player）
- 种族（race）与子种族（subrace，如有）
- 职业（class）、子职业（subclass，3 级后选择可暂不填）、兼职（multiclass，可选）
- 背景（background）
- 赠礼（gift，可选，来自 options.gifts）
- 专长（feat，4/8/12 级可选，1 级变体人类可选）
- 性别、年龄、身高、体重、阵营、经验值

## 3. 生成属性
- 使用 `roll_attributes(ruleset_id="dnd5e", method_key="roll")` 或购点/标准阵列。
- 记录到 `draft.attributes`：力量、敏捷、体质、智力、感知、魅力。
- 根据种族调整属性。

## 4. 计算衍生数值
- 使用 `derive_stats(ruleset_id="dnd5e", attributes=...)`。
- 记录 HP、AC、先攻、熟练加值、移速、法术 DC/攻击加值、被动察觉。

## 5. 选择熟练与技能
- 职业熟练豁免、技能熟练（从职业技能列表中选择）。
- 背景额外技能。
- 记录到 `draft.proficiencies`。

## 6. 选择装备
- 护甲、盾牌、武器、普通装备、金币。
- 更新 AC、装备列表。

## 7. 选择法术（若为施法职业）
- 戏法、已知/准备法术。
- 记录到 `draft.spells`。

## 8. 记录特性
- 种族特性、职业特性、背景特性、专长效果。

## 9. 校验
- 调用 `validate_sheet(ruleset_id="dnd5e")`。
- 必须包含：name、race、class、attributes 六项。

## 10. 导出
- 调用 `export_sheet(ruleset_id="dnd5e")`。
- 产物为填充后的 D&D 5e xlsx 人物卡。

## 工具调用规范
- 属性生成：`roll_attributes`
- 查询选项：`list_options(ruleset_id="dnd5e", options_type="races|classes|backgrounds|feats|spells|equipment")`
- 确认选择：`resolve_choice(ruleset_id="dnd5e", options_type="...", candidate="...")`
- 草稿读写：`update_draft` / `get_draft`
- 校验：`validate_sheet`
- 导出：`export_sheet`
