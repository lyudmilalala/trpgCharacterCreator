# 克苏鲁的呼唤 第七版 · 角色卡字段清单（要填内容 + 类型 + 限制）

> 本文件只服务 `coc7` 规则，与其他规则完全隔离。
> - **共用骰子**：`shared/dice.py`（3D6×5、(2D6+6)×5、1D100、1D10、D100 等）。
> - **规则数据**：本目录 `rules.md`（数据字典与来源说明）。
> - **可选项清单**：本目录 `options.json`（职业 224、技能 54、武器 104、防护物 11、载具 22、生活水平表；结构化合法取值，禁止绕开它自创）。
> - **本文件**：要填哪些字段、类型、限制、必填性、导出门禁。
> - **校验器**：本目录 `validate_sheet.py`（只处理 coc7）。

---

## 0. 类型与必填性约定

| 记号 | 含义 |
|---|---|
| 必填 | 缺失或非法则不允许导出（硬门禁） |
| 建议 | 导出前提示，不阻断（软门禁） |
| 选填 | 可留空 |
| 自动 | 由其它字段计算，须已有确定值 |

字段类型：`text`、`integer`、`number`、`enum`、`list`、`derived`。

---

## 0.1 元信息（meta）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| ruleset | 规则系统标识 | enum | 必填 | 固定 `coc7`；未指定或写成其他规则则不可导出 |

---

## A. 身份信息（identity）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| name | 姓名 | text | 必填 | 非空，≤100 字 |
| avatar | 已确认头像 | text | 选填 | PNG/JPEG data URI；可在初始输入中提供 |
| age | 年龄 | integer | 必填 | 15–89（决定年龄调整档位） |
| gender | 性别 | text | 选填 | — |
| occupation | 职业 | enum | 必填 | ∈ `options.json` → `professions` 224 项职业名 |
| residence | 居住地 | text | 选填 | — |
| birthplace | 出生地 | text | 选填 | — |
| era | 时代 | enum | 选填 | 如 1920s、现代、维多利亚时代 |
| player | 玩家昵称 | text | 必填 | 非空字符串，不得以角色名代替 |

---

## B. 基础属性（attributes，八项 + 幸运）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| method | 生成方式 | enum | 必填 | 固定 `roll`（本规则包无购点法） |
| STR | 力量 | integer | 必填 | 3D6×5 → 15–90，5 的倍数 |
| CON | 体质 | integer | 必填 | 3D6×5 → 15–90，5 的倍数 |
| SIZ | 体型 | integer | 必填 | (2D6+6)×5 → 40–90，5 的倍数 |
| DEX | 敏捷 | integer | 必填 | 3D6×5 → 15–90，5 的倍数 |
| APP | 外貌 | integer | 必填 | 3D6×5 → 15–90，5 的倍数 |
| INT | 智力 | integer | 必填 | (2D6+6)×5 → 40–90，5 的倍数 |
| POW | 意志 | integer | 必填 | 3D6×5 → 15–90，5 的倍数 |
| EDU | 教育 | integer | 必填 | (2D6+6)×5 → 40–90，5 的倍数 |
| LUCK | 幸运 | integer | 必填 | 3D6×5 → 15–90，5 的倍数 |

**分配规则**：掷出的数值由**玩家**决定分配到哪一项属性；同一骰型内可互换。Agent 不得代分配。

---

## C. 年龄调整（age_adjustment）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| applied | 是否已应用 | boolean | 必填 | 年龄档需要调整时须为 true |
| edu_checks | EDU 增强检定记录 | list | 建议 | 次数须达到年龄档要求（15-19:0、20-39:1、40-49:2、50-59:3、60-69/70-79/80-89:4） |
| edu_gain | EDU 总增益 | integer | 选填 | 每次检定成功 +1D10，EDU 上限 99 |
| str_siz_total | STR+SIZ 合计减值 | integer | 必填 | 等于年龄档规定值（15-19 为 −5，其余为 0） |
| str_con_dex_total | STR+CON+DEX 合计减值 | integer | 必填 | 等于年龄档规定值（0 / −5 / −10 / −20 / −40 / −80） |
| str_con_dex_split | 三项减值分配 | object | 必填 | 由**玩家**决定分配，三项之和须等于 str_con_dex_total |
| app_penalty | APP 减值 | integer | 必填 | 0 / −5 / −10 / −15 / −20 / −25 |
| mov_penalty | MOV 减值 | integer | 必填 | 0 / −1 / −2 / −3 / −4 / −5 |

---

## D. 衍生属性（derived，自动计算）

| key | 名称 | 类型 | 必填 | 计算 |
|---|---|---|---|---|
| hp | 生命值 | derived | 必填 | (CON+SIZ)/10 向下取整 |
| hp_max | 生命值上限 | derived | 选填 | 同 hp |
| san | 理智初始值 | derived | 必填 | POW；且不得大于 san_max |
| san_max | 理智上限 | derived | 必填 | 99 − 克苏鲁神话 |
| mp | 魔法值 | derived | 必填 | POW/5 向下取整 |
| mov | 移动力 | derived | 必填 | 基础 8；STR、DEX 均 > SIZ 则 +1，均 ≤ SIZ 则 −1；再叠加年龄减值 |
| db | 伤害加值 | derived | 必填 | STR+SIZ 查表（−2 / −1 / 0 / +1D4 / +1D6 / +2D6 / +3D6 / +4D6，每超 80 再 +1D6） |
| build | 体格 | derived | 必填 | 同表（−2 ~ 5） |
| dodge | 闪避基础值 | derived | 选填 | DEX/2 向下取整 |

---

## E. 职业（profession）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| name | 职业名 | enum | 必填 | ∈ 224 项职业表 |
| credit_range | 信用评级范围 | text | 自动 | 从职业表带入，如 `30-70` |
| skill_points_formula | 技能点公式 | text | 自动 | 从职业表带入，如 `教育×4` |
| occupational_skills | 本职技能 | text | 自动 | 从职业表带入 |
| credit_rating | 信用评级 | integer | 必填 | 必须落在 credit_range 内；用本职技能点加到此值 |
| suggested_contacts | 推荐关系人 | text | 选填 | 从职业表带入 |

---

## F. 技能点（skill_points）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| occupational_total | 本职技能点总额 | derived | 必填 | 按 skill_points_formula 用属性算出（如 教育×4） |
| occupational_spent | 本职技能点已用 | integer | 必填 | ≤ occupational_total；信用评级的加点计入此项 |
| interest_total | 兴趣技能点总额 | derived | 必填 | INT×2 |
| interest_spent | 兴趣技能点已用 | integer | 必填 | ≤ interest_total |

---

## G. 技能（skills）

54 项技能，键名为中文技能名。每项 `integer`，限制：≥ 该技能基础成功率、≤ 99、创建阶段 > 90 需掌局者允许。

基础值为公式的技能：闪避 = DEX/2、母语 = EDU、信用评级 = 由职业范围决定、克苏鲁神话 = 0。

专攻技能（技艺 / 格斗 / 射击 / 外语 / 驾驶 / 科学 / 生存 / 学识）：值写在主键，专攻方向写在 `specializations`，例如 `{"格斗": "斗殴", "射击": "手枪"}`。已填值未写专攻名会给警告。

| key | 说明 |
|---|---|
| specializations | object，专攻方向映射 |
| custom | list，自定义技能（须掌局者同意，不得替代已有技能） |

---

## H. 装备（equipment）

| key | 名称 | 类型 | 必填 | 限制 |
|---|---|---|---|---|
| weapons | 武器 | list | 选填 | 名称必须精确匹配武器表 104 项之一，伤害/射程不得改写 |
| armors | 防护物 | list | 选填 | 名称必须匹配规则书内防护物 11 项之一 |
| vehicles | 载具 | list | 选填 | 名称必须匹配规则书内载具 22 项之一 |
| gear_other | 其他随身物品 | text | 选填 | — |
| cash | 现金 | text | 选填 | 由信用评级查生活水平表得出 |
| assets | 其他资产 | text | 选填 | 同上 |
| spending_level | 消费水平 | text | 选填 | 同上 |
| living_standard | 生活水平 | enum | 选填 | 身无分文 / 拮据 / 标准 / 小康 / 富裕 / 富豪 |

---

## I. 背景（background，软门禁）

| key | 名称 | 类型 | 必填 |
|---|---|---|---|
| personal_description | 个人描述 | text | 建议 |
| ideology_beliefs | 思想与信念 | text | 建议 |
| significant_people | 重要之人 | text | 建议 |
| meaningful_locations | 意义非凡之地 | text | 建议 |
| treasured_possessions | 宝贵之物 | text | 建议 |
| traits | 特质 | text | 建议 |
| wounds_scars | 伤口与疤痕 | text | 选填 |
| phobias_manias | 恐惧症与狂躁症 | text | 选填 |

---

## J. 动态状态（dynamic，游戏中使用）

| key | 名称 | 类型 |
|---|---|---|
| wounds | 当前伤势 | text |
| insanity | 当前疯狂状态 | text |
| mythos_tomes | 神话典籍 | text |
| encounters | 神话遭遇 | text |

---

## K. 导出门禁

`can_export = true` 的条件：`missing` 与 `invalid` 均为空。

**硬门禁（missing / invalid）**
- 规则系统不是 `coc7`
- 姓名、年龄、职业、属性生成方式缺失
- 八项属性或幸运缺失、非整数、超出骰型可能范围
- 年龄调整未应用或减值与年龄档不符、三项分配合计不符
- HP / SAN / MP / MOV / DB / 体格计算错误
- 职业不在 224 项表内
- 信用评级超出职业范围
- 技能点超支、兴趣点总额不等于 INT×2
- 技能值低于基础成功率或超过 99
- 使用非规则书武器、防护物、载具

**软门禁（warnings，不阻断）**
- 技能值 > 90
- 本职/兴趣技能点未用完
- 专攻技能未写专攻名
- EDU 增强检定次数不足
- 背景六项未填写
