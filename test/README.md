# test/ — 自动测试与自检

存放「结构化、可自动调用」的测试用例与 runner。每次运行都会生成一份独立报告：
`test/reports/report_<时间戳>.md`，并同步覆盖 `test/reports/latest.md`。

## 结构

```
test/
├── cases/
│   ├── agent_cases.json          真实 Agent 对话用例（会调 LLM，慢）
│   └── deterministic_cases.json  确定性回归用例（快，不调 LLM）
├── reports/                      自动生成的报告（勿手改）
└── run_agent_tests.py            runner
```

## 怎么运行

```bash
# 快速回归：只跑确定性用例（校验器/提取链/生成链/骰子/注册表/衍生公式）
python test/run_agent_tests.py

# 完整回归：确定性 + 真实 Agent 对话（需要 LLM 环境变量，较慢）
python test/run_agent_tests.py --with-llm

# 只跑前 N 个 LLM 用例（控制时长）
python test/run_agent_tests.py --with-llm --llm-limit 3

# 只跑指定用例（前缀匹配）
python test/run_agent_tests.py --ids enter_no_ruleset,validate_dg_empty
```

退出码：全部通过 = 0，任一失败 = 1（可接 CI）。

## 执行策略（流量控制，必须遵守）

- **默认只跑确定性回归**：`python test/run_agent_tests.py`。确定性用例不调用 LLM、不消耗 token，可随意执行。
- `--with-llm` 会真实调用大模型并消耗流量，**仅在以下情况才运行**：
  - 改动涉及对话行为 / 人设 / 工具编排（例如：改了 system-prompt、新增/变更了工具、新增了 Agent 用例）；
  - 用户明确要求做完整回归。
- **小修改禁止自动跑 LLM 测试**：只改数据、修校验器逻辑、调整确定性测试等不涉及模型行为的改动，一律只跑确定性回归；不得自动执行 `--with-llm`。

## 报告内容

- 成功率统计：总体 / 确定性 / LLM 对话 三行。
- 逐条结果表：id、类型、PASS/FAIL、耗时。
- 详情 + 日志：每个用例的期望、检查输出；LLM 用例还会记录「Agent 实际回复全文」。
  每个 LLM 用例使用独立 thread_id，互不影响。

## 如何添加用例

### 1) 加一个「确定性回归」用例（推荐，稳定、快）

1. 在 `test/cases/deterministic_cases.json` 里加一条：

```json
{
  "id": "my_new_check",
  "check": "my_new_check_fn",
  "require": "一句话说明这条用例在守什么"
}
```

2. 在 `test/run_agent_tests.py` 的 `_DETERMINISTIC_DISPATCH` 里注册实现函数：

```python
def _check_my_new_check_fn(case) -> tuple:
    try:
        ... # 校验逻辑
    except Exception as e:
        return False, f"{e}"
    return passed, detail_text   # (bool, str)
```

新的检查放在 `test/run_agent_tests.py` 里即可；JSON 里的 `check` 值对应 dispatch 的 key。

### 2) 加一个「Agent 对话」用例（覆盖用户交互预期）

在 `test/cases/agent_cases.json` 里加一条：

```json
{
  "id": "coc7_credit_check",
  "describe": "coc7 信用评级必须落入职业范围",
  "query": "克苏鲁第七版，考古学家的信用评级范围是多少？",
  "expect": {
    "must_contain_any": [["9-90", "9–90", "信用"]],
    "must_contain_all": ["考古学家"],
    "must_not_contain": ["8-80"]
  }
}
```

断言字段：
- `must_contain_all`：回复必须包含这些文本（全部都要出现）。
- `must_contain_any`：二维数组，每个子组“至少命中其中一个”；子组之间是 AND 关系。
- `must_not_contain`：回复不得出现这些文本。

> 提示：LLM 回复是概率性的，关键词要写「规则必然涉及、模型几乎一定输出」的稳定词；
> 不要断言精确数字/格式。确定性数值类检查请放 deterministic_cases.json。

## 复现失败用例

报告里的「详情」给出了完整输入、期望与机器输出；LLM 用例可直接把 `输入` 复制给对话
助手复现；确定性用例可把「检查输出」里的命令原样执行复现。