# TRPG 角色卡生成助手（多规则）

## 项目架构

```
COZE_WORKSPACE_PATH（项目根，本地即 /workspace/projects）
├── .coze                     项目元数据（平台侧运行配置）
├── .gitignore                版本库忽略规则（含 !raw/** 例外，保护唯一上游）
├── pyproject.toml            依赖声明（uv；dev 组含 pytest / pytest-asyncio）
├── uv.lock                   依赖锁定
├── README.md                 说明文档（本文档）
├── config/
│   └── agent_llm_config.json     模型参数配置 + sp 回退人设 + 工具注册入口
├── src/                      运行时程序（服务进程真正执行的代码）
│   ├── main.py               FastAPI 入口：/run /stream_run /async_run /node_run /v1/chat/completions
│   ├── agents/
│   │   └── agent.py          build_agent：create_agent 组装 LLM + 工具 + 短期记忆；人设主源 shared/system-prompt.md
│   ├── tools/
│   │   ├── authoritative.py      注册表驱动加载器（唯一入口：shared/rules-registry.json → rules/<id>/…）
│   │   ├── dice_tool.py          roll 通用骰子表达式；roll_attributes 按规则生成属性
│   │   ├── options_tool.py       list_options / resolve_choice / init_skills（通用化，按规则注册表键名读取）
│   │   ├── derive_tool.py        derive_stats 读取规则 derived 公式并计算衍生属性
│   │   ├── validate_sheet_tool.py  validate_sheet：按草稿 meta.ruleset 复用对应规则校验器
│   │   ├── export_sheet_tool.py    export_sheet：调用 tools/fill/<id>/ 填充 raw 中的 xlsx/ods 模板 → 对象存储 URL
│   │   ├── draft_tool.py         update_draft / get_draft / apply_draft_patch：LangGraph BaseStore 草稿硬状态
│   │   └── avatar_tool.py        set_avatar：头像生成/裁切/上传
│   └── storage/              memory_saver（短期记忆 checkpointer）/ database / s3（对象存储）
├── scripts/                  运维脚本：setup / pack / http_run / local_run / load_env
├── raw/                      唯一上游原始资源（只读，不进程序逻辑）
│   ├── coc7/ ...             CoC 7e 空白卡 xlsx、调查员手册 pdf
│   ├── delta-green/ ...      DG 空白卡 pdf、规则 md、半自动人物卡 xlsx
│   ├── mothership/ ...       Mothership 角色档案 xlsx
│   ├── dnd5e/ ...            D&D 5e 半自动人物卡 xlsx
│   └── toc/ ...              TOC 人物卡 xlsx、玩家手册 pdf
├── shared/                   跨规则共用件
│   ├── dice.py               唯一一份骰子工具（所有规则共用）
│   ├── xlsx_fix.py           XLSX 修复读取器（处理 data validation XML 异常）
│   ├── rules-registry.json   规则注册表（多规则唯一入口，登记目录/文件名/模板/filler/能力）
│   └── system-prompt.md      智能体人设主源（全文，agent 优先读它）
├── rules/                    规则专属目录（每套 6 个同构文件，互不引用、互不覆盖）
│   ├── delta-green/          rules.md / options.json / fields.md / draft-template.json / validate_sheet.py / character-sheet.html
│   ├── coc7/                 同上
│   ├── mothership/           同上
│   └── dnd5e/                同上
├── tools/                    数据可复算脚本（只读上游 → 产物，保证数据可溯源）
│   ├── extract/<规则>/       从 raw/ 复算 rules/<规则>/options.json（--compare 逐字节校验）
│   ├── fill/<规则>/          读取 raw/<规则>/ 的 xlsx/ods 模板 + draft → 填充后的 output 文件
│   └── gen/<规则>/           从 options.json 复算 character-sheet.html（可选 HTML 预览）
└── test/                     自动测试与自检
    ├── cases/*.json          结构化用例（确定性回归 + 真实 Agent 对话）
    ├── run_agent_tests.py    runner：执行用例并生成报告
    └── reports/              报告输出（report_<时间戳>.md + latest.md）
```
              b'b'b'b'b'b'b
## 目录职责速览

| 目录 | 职责 | 谁读/谁写 |
| --- | --- | --- |
| `config/` | 模型参数、sp 回退人设、运行时工具列表 | src 启动时读 |
| `src/` | 运行时程序：agent、工具、存储适配 | 服务进程加载 |
| `scripts/` | 运维/构建/运行脚本 | 开发者/CI |
| `raw/` | 唯一上游原始资源（xlsx/pdf/md），**只读** | tools/extract 与 tools/fill 读 |
| `shared/` | 跨规则共用：骰子、注册表、人设、XLSX 修复 | agent 与 loader 读 |
| `rules/<id>/` | 规则专属数据 + 校验器 + 卡面 | agent 按 meta.ruleset 动态加载 |
| `tools/` | 数据复算脚本（extract / fill / gen） | 开发者/CI 调用 |
| `test/` | 结构化自检用例 + runner + 报告 | CI/开发者 |

## 数据与代码边界（铁律）

1. **`raw/` 是唯一上游，只读**。`rules/<规则>/options.json` 不许手改；要改数据 → 改 `tools/extract/` 提取脚本 → 重跑 `--compare` 确认逐字节一致。
2. **已填充角色卡不许手改**。要改填充逻辑 → 改 `tools/fill/<规则>/fill_<规则>.py` → 重跑测试。
3. **HTML 卡面不许手改**（可选预览）。要改 → 改 `tools/gen/<规则>/gen_sheet.py` → 重跑 `--check`。
4. **`src/` 是适配层**，不硬编码任何规则枚举；规则一律经 `shared/rules-registry.json` 动态加载到 `rules/<id>/`。
5. 骰子只有一份 `shared/dice.py`；`find rules -name dice.py` 必须为空。

## 调用链（从玩家消息到规则数据）

```
玩家消息
  └─ HTTP 入口：POST /stream_run（src/main.py:455）或 POST /run（:367）；本地 CLI 等价 scripts/local_run.sh -m flow
       └─ GraphService.stream_sse / run（src/main.py:144 / :108）
            └─ graph_helper.get_agent_instance("agents.agent")（src/main.py:84）
                 └─ src/agents/agent.py::build_agent() 构建 create_agent 图（agent.py:47-76）
                      ├─ 人设：_load_persona() 主读 shared/system-prompt.md（agent.py:31-40）
                      ├─ 模型：config/agent_llm_config.json 参数 + 平台 LLM 网关
                      └─ 工具注册：roll / roll_attributes / list_options / resolve_choice / init_skills
                         / set_avatar / derive_stats / validate_sheet / export_sheet / update_draft / get_draft
            └─ graph.ainvoke(payload, config={thread_id: ctx.run_id})（src/main.py:123）
                 └─ langgraph 状态机循环：模型节点 →（要工具?）→ 工具节点 → 回到模型 → … → END
```

工具读规则数据只经过一个 loader（`src/tools/authoritative.py`，不硬编码路径）：

```
工具（validate_sheet / list_options / init_skills 等）传 ruleset_id
  ├─ load_registry()        → 读 shared/rules-registry.json（authoritative.py:32）
  ├─ _registry_entry(id)    → 定位 rules/<id>/ 目录与各文件名（:38-45）
  ├─ load_options()         → 打开 rules/<id>/options.json（:101-104）
  ├─ load_validator()       → importlib 动态加载 rules/<id>/validate_sheet.py（:81-88）
  ├─ load_filler()          → 动态加载 tools/fill/<id>/fill_<id>.py（新增）
  ├─ get_template_path()    → 返回 raw/<id>/ 的 xlsx/ods 模板路径（新增）
  ├─ list_option_keys()     → 返回该规则 options.json 的可用顶层键名（新增）
  ├─ load_dice()            → 加载唯一共用 shared/dice.py（:73-78）
  └─ read_system_prompt()   → 人设全文 shared/system-prompt.md（:134-138）
```

「草稿里的值」vs「规则数据里的值」的**比较发生在校验器** `rules/<id>/validate_sheet.py::validate()`：
`derive(options)` 先把 options.json 转成枚举（职业/技能/护甲/武器/创伤），再逐项核对草稿——
职业 `prof not in PROFESSIONS`、技能越界 `> SKILL_CAP`、反向校验 `sk not in SKILLS` 拦截自创技能、
护甲/武器 `not in ARMORS / WEAPON_NAMES`、衍生值 `int(dv) != expected` 等；`missing` 与 `invalid`
都为空 `can_export = true` 才放行导出。草稿的 `meta.ruleset` 是选择哪套规则的「钥匙」，
校验器据此拒绝跨规则混用。

**导出时** `export_sheet` 会优先调用 `tools/fill/<id>/fill_<id>.py`，把 `draft` 填入 `raw/<id>/` 中的空白 xlsx/ods 模板，生成 output 文件并上传对象存储，返回下载 URL。若某规则尚未实现 filler，则降级为通用键值对 XLSX。

## 自动测试

```bash
python test/run_agent_tests.py                 # 确定性回归（快，不调 LLM）
python test/run_agent_tests.py --with-llm      # 加跑真实 Agent 对话用例
```

详见 `test/README.md`。当前确定性回归覆盖 4 套规则（Delta Green / CoC 7e / Mothership / D&D 5e）的 extract/fill/validate/cross-ruleset 等用例。

## 本地运行

- 流式运行：`bash scripts/local_run.sh -m flow`
- 运行节点：`bash scripts/local_run.sh -m node -n node_name`
- 启动 HTTP 服务：`bash scripts/http_run.sh -m http -p 5000`

### Windows 本地确定性测试

本地测试不需要调用 Coze 模型，但完整 Agent 仍使用 Coze 的模型网关、对象存储和头像服务；以下步骤不是脱离 Coze 的部署方案。项目要求 Python 3.12 或更高版本。可用现有 Conda 环境创建隔离环境，例如：

```powershell
cd D:\projects\trpgCharacterCreator
& 'D:\tools\miniconda3\envs\ai\python.exe' -m venv .venv
.\.venv\Scripts\python.exe -m pip install 'openpyxl>=3.1,<4' 'Pillow>=10.3,<11' pytest 'reportlab<5' 'langchain==1.0.3' 'langchain-openai==1.0.1' 'langgraph==1.0.2' 'langgraph-checkpoint==3.0.0' 'langgraph-prebuilt==1.0.2' 'langgraph-sdk==0.2.9' 'langsmith==0.4.39' 'coze-coding-utils>=0.2.8' 'coze-workload-identity>=0.1.4,<1' 'coze-coding-dev-sdk>=0.5.27' 'cozeloop>=0.1.25,<1' 'boto3>=1.40,<2' 'fastapi>=0.121,<1' 'python-dotenv>=1.2,<2' 'psycopg[binary]>=3.3,<4' 'psycopg-pool>=3.3,<4' 'langgraph-checkpoint-postgres>=3.0,<4'
$env:COZE_WORKSPACE_PATH = 'D:\projects\trpgCharacterCreator'
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe test/run_agent_tests.py
.\.venv\Scripts\python.exe -m pytest -q test/test_attribute_generation.py test/test_dnd_export_content.py test/test_dnd_validation_additional.py test/test_export_safety.py test/test_legacy_export_content.py
```

请按实际项目路径调整命令。确定性测试会生成 `test/reports/` 报告并覆盖 `latest.md`；`--with-llm` 会调用真实模型，需要有效的 Coze 配置和凭据。这里仅安装测试所需依赖，完整服务仍以 Coze 项目环境和 `pyproject.toml` 为准。D&D 模板中的 WMF 图像目前会被 openpyxl 丢弃，导出后应检查卡面图像。
