# 角色卡字段清单（Delta Green 2.0.1）

> 本清单定义草稿 JSON 中每个字段的**数据类型、限制/合法取值、必填性、导出门禁**。
> 校验工具 validate_sheet 依据本清单 + 可选项清单（assets/options-delta-green.json）判定 missing / invalid / warnings / can_export。
> 【请复核】本文件为脚手架，细节请以你的权威规则文档最终校对。

## 顶层结构

```json
{
  "meta": { ... },
  "profile": { ... },
  "attributes": { ... },
  "derived": { ... },
  "skills": { ... },
  "weapons": [],
  "armor": [],
  "equipment": [],
  "bonds": [],
  "traumas": [],
  "motivations": []
}
```

## 字段明细

| 字段 | 数据类型 | 限制 / 合法取值 | 必填 | 导出门禁 |
|---|---|---|---|---|
| meta.ruleset | string | 必须为已注册规则 id（当前仅 `delta-green`）；由规则注册表判定 | ✓ | 未选定或非法 → 禁止导出 |
| meta.agent_name | string | 自由文本，非空 | ✓ | 空 → 禁止导出 |
| meta.player | string | 自由文本，可为空 | ✗ | - |
| profile.occupation | string | 必须为可选项清单 occupations[].id | ✓ | 缺失或自创 → 禁止导出 |
| profile.agency | string | 自由文本（雇主/机构，可留空） | ✗ | - |
| profile.assignment | string | 自由文本（任务/代号，可留空） | ✗ | - |
| profile.personal.name | string | 角色名，非空 | ✓ | 空 → 禁止导出 |
| profile.personal.age | integer | 18–120 | ✓ | 缺失/越界 → 禁止导出 |
| profile.personal.sex | string | 自由文本 | ✗ | - |
| profile.personal.residence | string | 自由文本 | ✗ | - |
| profile.personal.birthplace | string | 自由文本 | ✗ | - |
| attributes.STR | integer | 3–18（4D6 去最低掷出） | ✓ | 缺失/越界 → 禁止导出 |
| attributes.CON | integer | 3–18 | ✓ | 同上 |
| attributes.DEX | integer | 3–18 | ✓ | 同上 |
| attributes.INT | integer | 3–18 | ✓ | 同上 |
| attributes.POW | integer | 3–18 | ✓ | 同上 |
| attributes.CHA | integer | 3–18 | ✓ | 同上 |
| derived.HP | integer | = round((STR+CON)/2)；与公式不符 → invalid | ✓ | 缺失/不符 → 禁止导出 |
| derived.WP | integer | = POW；不符 → invalid | ✓ | 同上 |
| derived.SAN | integer | = POW*5；不符 → invalid | ✓ | 同上 |
| derived.BreakingPoint | integer | = SAN - POW；不符 → invalid | ✓ | 同上 |
| derived.Luck | integer | 1–100（D100 掷出） | ✓ | 缺失/越界 → 禁止导出 |
| skills | object | 键必须为可选项清单 skills 的合法 id；值为整数，base ≤ 值 ≤ 99 | ✓（至少一个技能） | 非法键/越界 → 禁止导出 |
| weapons | array | 每项 name 必须为可选项清单 weapons[].name_zh；空数组允许 | ✗ | 若含自创项 → 禁止导出 |
| armor | array | 每项 name 必须为可选项清单 armor[].name_zh；空数组允许 | ✗ | 若含自创项 → 禁止导出 |
| equipment | array | 自由文本条目 | ✗ | - |
| bonds | array | 每项 {name:string, relation:string, score:integer 1–18}；至少 1 段；初始分数合计 ≥ 10（见 options.bond_rules） | ✓ | 缺失/少于1段 → 禁止导出 |
| traumas | array | 每项 id 必须为可选项清单 traumas[].id；可为空数组 | ✗ | 若含自创项 → 禁止导出 |
| motivations | array | 每项 id 必须为可选项清单 motivations[].id；可为空数组 | ✗ | 若含自创项 → 禁止导出 |

## 判定规则（validate_sheet 输出）

- **missing**：必填字段缺失或为空（阻塞导出）。
- **invalid**：字段取值不合法（越界、非法 id、派生值与公式不符、含清单外自创项）（阻塞导出）。
- **warnings**：不阻塞导出但建议修正（如可选项留空、潜在点数列、某字段建议补充）。
- **can_export**：`missing` 为空 且 `invalid` 为空 → `true`；否则 `false`。
- **铁律**：`can_export=false` 时**绝不允许**调用 export_sheet。