# Mothership 配置说明

- `options.json` 从原始工作簿生成，包含可选项。`cost_cr` 是信用点数值，`cost_per` 记录每枚或每份等计价对象；武器 `range_band` 使用英文标识，`range` 保留源文件中的文字；护甲 `oxygen_hours` 使用小时数。
- `skill-tree.json` 是可直接编辑的双向技能树。`prerequisites` 和 `postrequisites` 分别记录前一层与后一层技能；列出的前置满足任意一项即可。修改一条关系时，须同时更新其两端；校验器会拒绝不一致的配置。
- `character-rules.json` 包含职类技能配置、技能树文件名和射程参考值。距离为近似描述，不是程序自动判定的精确分界。
- `locales/zh-CN.json` 与 `locales/en.json` 保存显示名称；稳定标识不随显示语言改变。
- `skill-tree.schema.json` 描述技能树的结构；校验器和测试还会检查跨文件引用、技能等级唯一性及相邻等级前置关系。

原始工作簿变化后可重新运行提取器。技能树和职类规则直接在对应配置中维护，提取器不会覆盖它们。其他规则集迁移到类似结构时，应先保留其来源和现有行为，再按该规则自身的机制建立约束与测试；不要求其他规则使用 Mothership 技能树。
