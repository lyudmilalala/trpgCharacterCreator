# D&D 5e 字段说明

## 身份（identity）
| 字段 | 类型 | 说明 |
|---|---|---|
| name | string | 角色名 |
| player | string | 玩家名 |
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

## 属性（attributes）
六项属性：力量、敏捷、体质、智力、感知、魅力。值为 1-30 的整数。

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
