# Mothership 角色卡生成步骤

## 0. 规则确认
询问玩家想使用 Mothership（母舰）规则，并简述其与 DG/CoC 的核心差异：
- 属性只有 4 项：力量、速度、智力、战斗；
- 技能分「受训(+10)/专家(+15)/大师(+20)」三级，专家需先受训，大师需先专家；
- 存在压力（Stress）、惊恐（Panic）、损伤（Wounds）机制；
- 角色创建从「选择职类」开始，职类决定属性调整、豁免调整与起始行装。

## 1. 身份信息
收集并写入草稿：
- `identity.name`：角色姓名
- `identity.player`：玩家姓名
- `identity.pronouns`：代词（可选）
- `identity.age`：年龄
- `identity.class`：职类（陆战队员 / 仿生人 / 科学家 / 技工）
- `identity.rank_title`：军阶/职务（可选）

## 2. 选择职类
调用 `list_options(mothership, classes)` 展示 4 个职类。玩家选定后：
- 记录职类名；
- 根据职类写入属性调整（如战斗 +10、损伤上限 +1 等）；
- 根据职类写入豁免调整（理智/恐惧/身体/护甲）；
- 告知创伤反应。

## 3. 掷属性
调用 `roll_attributes(mothership, roll)`，为力量/速度/智力/战斗各掷一次 `2d10+20`（或守秘人允许的其他方式）。
- 应用职类属性调整；
- 属性范围通常为 5-35，最终不得超过合理上限（与守秘人确认）。

## 4. 计算豁免与衍生属性
根据最终属性与职类调整：
- 理智/恐惧/身体/护甲 = 基础 0 + 职类调整；
- HP、压力、损伤上限、信用点等按规则书/守秘人给定。
调用 `derive_stats(mothership, attributes)` 获取建议值。

## 5. 选择技能
调用 `list_options(mothership, skills)` 展示技能列表，再查询 `character_rules` 和 `skill_tree`。前置列表满足任意一项即可。按职类配置获得初始技能，再由玩家分配奖励：
- 陆战队员：军事训练、运动；奖励 1 专家 或 2 受训。
- 仿生人：语言学、计算机、数学；奖励 1 专家 或 2 受训。
- 科学家：1 大师 + 对应 1 专家 + 1 受训；奖励 1 受训。
- 技工：工业装备、零重力；奖励 1 受训 + 1 专家。

写入 `skills.trained` / `skills.expert` / `skills.master`，遵守前置约束。

## 6. 选择起始行装
职类决定起始行装表。调用 `roll("d10")` 或让玩家直接选择 0-9 中的一项，写入 `equipment.starting_roll` 与对应装备。

## 7. 选择额外武器/护甲/装备
调用 `list_options(mothership, weapons/armors/equipment)` 让玩家补充装备，写入 `equipment.weapons` / `equipment.armor` / `equipment.gear`。

## 8. 保存与校验
调用 `update_draft` 固化全部事实，再调用 `validate_sheet` 检查是否满足导出条件。

## 9. 导出角色卡
`validate_sheet` 返回 `can_export=true` 后，调用 `export_sheet` 生成填充后的 `母舰自动角色档案v1.2.xlsx`。
