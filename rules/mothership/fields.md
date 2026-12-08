# Mothership 角色卡字段清单

## meta
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| ruleset | string | 固定为 "mothership" |
| game | string | 固定为 "Mothership" |

## identity
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| name | string | 角色姓名 |
| avatar | string/null | 已确认的 PNG/JPEG data URI；可在初始输入中提供 |
| player | string | 玩家昵称，必填且不可只含空白，与角色名分别记录 |
| pronouns | string | 代词（可选） |
| age | int/string | 年龄 |
| class | string | 职类：陆战队员/仿生人/科学家/技工 |
| rank_title | string | 军阶/职务（可选） |

## attributes
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| method | string | 属性生成方式 |
| 力量 | int | 力量 |
| 速度 | int | 速度 |
| 智力 | int | 智力 |
| 战斗 | int | 战斗 |
| damage_limit_bonus | int | 损伤上限加值 |

## saves
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| 理智 | int | 理智豁免 |
| 恐惧 | int | 恐惧豁免 |
| 身体 | int | 身体豁免 |
| 护甲 | int | 护甲值 |

## derived
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| hp | int | 生命值 |
| stress | int | 压力 |
| wounds | int | 损伤 |
| credits | int | 信用点 |

## skills
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| trained | list[string] | 受训技能（+10） |
| expert | list[string] | 专家技能（+15），必须是 trained 子集 |
| master | list[string] | 大师技能（+20），必须是 expert 子集 |
| custom | list | 不允许写入；用于反向校验拦截 |

## equipment
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| armor | string | 护甲名 |
| weapons | list[string] | 武器名列表 |
| gear | list[string] | 装备名列表 |
| starting_roll | int | 起始行装 D10 结果 0-9 |

## background
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| appearance | string | 外貌 |
| personal_notes | string | 个人描述 |

## dynamic
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| panic | string | 当前惊恐状态 |
| injury | string | 当前损伤 |
