# Delta Green 角色生成规则 v2.0.1（数据字典）

> 本文件为 Delta Green 2.0.1 规则在角色卡生成场景下的**数据字典与派生值约定**，供判别合法取值与派生关系。
> 【请复核】本文件为脚手架整理，数值与规则细节请以你的权威规则原文最终校对。
> 所有"合法取值"以 `assets/options-delta-green.json`（可选项清单）为唯一事实来源。

## 1. 属性（Attributes）

六项基础属性，均以 4D6 去最低（取其中 3 个最大骰点之和）掷出，取值范围 **3–18**：

| 代号 | 名称 | 说明 |
|---|---|---|
| STR | 力量 | 体能力量 |
| CON | 体质 | 健康状况 |
| DEX | 敏捷 | 协调与速度 |
| INT | 智力 | 推理与知识 |
| POW | 意志 | 精神强度 |
| CHA | 魅力 | 社交影响力 |

## 2. 派生值与掷点值（Derived）

| 字段 | 公式 | 说明 |
|---|---|---|
| HP | round((STR+CON)/2) | 生命值 |
| WP | POW | 意志点 |
| SAN | POW × 5 | 理智 |
| BreakingPoint | SAN − POW | 崩溃阈值 |
| Luck | 1d100 | 运气（D100 真实掷出） |

> 只要属性确定，HP/WP/SAN/BreakingPoint 必须按公式重算并一致；Luck 由 roll 工具 D100 掷出。

## 3. 职业技能（Occupations）

- 职业（occupation）必须取自可选项清单 `occupations[]`。
- 每职业含 `professional_skill_pool`（可投入职业点的技能）。
- 玩家挑选职业后，从该职业的技能池中分配职业技能点。

## 4. 技能（Skills）

- 技能 id 必须取自可选项清单 `skills` 的键。
- 每技能有 `base`（基础值）。角色卡的技能目标值 = base + 分配点数，取值须为整数且介于 `[base, 99]`。
- 技能点分配：专业与个人分配见运行者/规则原文细则；本工具仅强制合法性校验（id 合法、整数值、范围合法）。

## 5. 武器 / 护甲

- 武器取自清单 `weapons[]`（含 id、中文名、伤害、射程、弹容、关联技能）。
- 护甲取自清单 `armor[]`（含 id、中文名、护甲值、耐久）。
- 清单外武器/护甲视为自创，禁止通过。

## 6. 重要关系 Bonds（铁律②约束）

- 调查员**必须**拥有至少一段重要关系；记录为 `{name, relation, score}`。
- 每段 score 为整数 1–18；全部关系的初始分数合计至少为 **10** 点（见 options.bond_rules）。
- 关系本身由玩家定义（人员姓名），但**结构字段必须合法**；不得凭空编造为清单项。

## 7. 创伤 / 动机

- 创伤（traumas）与动机（motivations）可取 0 项或多项，id 必须取自清单 `traumas[]` / `motivations[]`。

## 8. 导出门禁

- 仅当 validate_sheet 输出 `can_export=true`（missing 与 invalid 均为空）时，才允许 export_sheet 生成并下载角色卡。
- 任何未接入规则（rules-registry 之外）一律拒绝，不凭通用印象编造。