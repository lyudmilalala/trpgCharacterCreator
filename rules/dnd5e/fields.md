# D&D 5e 字段说明

## 身份（identity）
| 字段 | 类型 | 说明 |
|---|---|---|
| name | string | 角色名 |
| avatar | string/null | 已确认的 PNG/JPEG data URI；可在初始输入中提供 |
| player | string | 玩家昵称，必填且不可只含空白，与角色名分别记录 |
| race | string | 种族，必须在 options.races 中 |
| subrace | string | 子种族，必须在对应 race.subraces 中 |
| class | string | 主职业，必须在 options.classes 中 |
| subclass | string | 子职业，必须在对应 class.subclasses 中 |
| multiclass | string | 兼职，可选 |
| background | string | 背景，必须在 options.backgrounds 中 |
| feat | string | 专长，可选 |
| gift | string | 超自然赠礼，可选 |
| gender | string | 性别 |
| age | int/string | 年龄 |
| height | string | 身高 |
| weight | string | 体重 |
| alignment | string | 阵营 |
| xp | int | 经验值 |

规则索引使用 [5E 不全书目录](https://5echm.kagangtuya.top/webhelpcontents.htm)、[2024 专长列表](https://5echm.kagangtuya.top/topics/%E7%8E%A9%E5%AE%B6%E6%89%8B%E5%86%8C2024/%E4%B8%93%E9%95%BF/%E4%B8%93%E9%95%BF%E6%A6%82%E8%BF%B0.htm)、[塞洛斯赠礼](https://5echm.kagangtuya.top/topics/%E5%A1%9E%E6%B4%9B%E6%96%AF%E4%B9%8B%E7%A5%9E%E8%AF%9D%E5%A5%A5%E5%BE%B7%E8%B5%9B/%E8%A7%92%E8%89%B2%E9%80%89%E9%A1%B9/%E8%B6%85%E8%87%AA%E7%84%B6%E8%B5%A0%E7%A4%BC.html)。`meta.allowed_sources` 是已开放规则书名称的数组，未填写时默认为 `["PHB 2024"]`，例如 `["PHB 2024", "XGE", "TCE"]`。子职业必须出现在空白模板对应职业列表中，且来源须在开放列表中。模板中的来源开关使用其缩写（例如 XGE、TCE）；模板基础条目版本未注明，与网站 2024 条目精确同名的已另加 `PHB 2024`。名称不同的新版别名尚需核实，不自动视为等同。

## 属性（attributes）
六项属性：力量、敏捷、体质、智力、感知、魅力。值为 1-30 的整数。

`attribute_generation.method` 为 `point_buy` 时，`base` 须记录六项 8–15 的购点基础值，`adjustments` 须记录六项后续调整值（无调整填 0），`attributes` 为最终值。购点成本不得超过 27；未花完的点数会提示。基础值加调整值必须等于最终值。未使用购点的旧草稿无需填写此对象。

## 衍生（derived）
| 字段 | 说明 |
|---|---|
| hp / hp_max | 当前/最大生命值 |
| ac | 护甲等级 |
| initiative | 先攻加值 |
| proficiency | 熟练加值 |
| speed | 移速（尺） |
| hd | 生命骰 |
| spell_save_dc | 法术豁免 DC |
| spell_attack | 法术攻击加值 |
| passive_perception | 被动察觉 |

## 熟练（proficiencies）
- 豁免熟练：六项之一项或多项
- 技能熟练：数组，元素为技能名

## 装备（equipment）
- armor：护甲名
- shield：是否持盾
- weapons：武器数组
- gear：普通装备数组
- currency：铜/银/金/白金币数量

## 法术（spells）
- spellcasting_class：施法职业
- spellcasting_ability：施法关键属性
- cantrips：戏法数组
- prepared：已知/准备法术数组

## 特性（features）
- racial / class / background / feats：文本数组
