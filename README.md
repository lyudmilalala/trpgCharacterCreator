# TRPG 角色卡生成助手

本项目是运行在 Coze 环境中的多规则角色创建 Agent。玩家通过对话选择规则、掷骰、确认属性和背景，Agent 调用规则数据与工具保存角色草稿、校验并导出人物卡。当前接入 CoC 7e、Delta Green、Mothership 和 D&D 5e；各规则的校验覆盖范围和待办见 [TODO.md](TODO.md)。

## 迭代记录

| 版本 | 说明 |
| --- | --- |
| 0.1.0 | 当前 `pyproject.toml` 声明的项目版本；提供多规则建卡、校验、头像与表格导出。 |

## 项目结构

```text
.
├── .coze                  Coze 构建及运行入口
├── pyproject.toml         Python 版本和依赖声明
├── uv.lock                Coze 环境依赖锁定
├── config/                模型参数和工具配置
├── src/                   HTTP 服务、Agent、运行时工具及存储适配
├── shared/                规则注册表、系统提示词、共用骰子及 XLSX 修复
├── rules/<规则>/          规则数据、字段、草稿模板、校验器和配置说明
├── raw/<规则>/            规则来源资料及导出所用的原始人物卡模板
├── tools/extract/         从原始资料提取选项数据
├── tools/fill/            将角色草稿填入对应规则的表格模板
├── tools/gen/             部分规则的 HTML 卡面生成脚本
├── scripts/               Coze 构建、启动及环境加载脚本
└── test/                  规则测试、集成测试、示例草稿和测试工具
```

各规则的 `options.json` 由对应提取脚本生成；`character-rules.json` 等规则约束与提取数据分开维护。调整规则前请阅读相应目录的 `configuration.md`，并运行提取一致性检查及相关测试。`raw/` 是原始资料和模板的来源，导出实际读取这里的模板；已填好的角色卡不是模板的替代品。生成的 HTML 卡面由对应脚本维护。

### 调用链：从玩家消息到人物卡

```text
玩家消息 / HTTP 请求
  └─ src/main.py: POST /run 或 POST /stream_run
      └─ GraphService.run / stream_sse
          └─ graph_helper 加载 src/agents/agent.py 的 build_agent()
              ├─ 读取 shared/system-prompt.md 与 config/agent_llm_config.json
              ├─ 创建 ChatOpenAI 模型并注册 Agent 工具
              └─ LangChain create_agent 创建 LangGraph Agent 图
                  └─ 模型节点 ⇄ 工具节点，直到生成回复
                      ├─ 规则选项 / 骰子 / 衍生属性
                      ├─ 角色草稿 / 校验 / 头像
                      └─ 表格填充 / 对象存储上传
```

例如，Agent 可根据对话调用 `list_options` 查询规则、`roll_attributes` 掷骰，在玩家确认后用 `update_draft` 保存信息，再调用 `validate_sheet` 和 `export_sheet`。模型负责理解意图和选择工具，规则计算与实际操作由工具执行。工具调用由模型决定，实际顺序取决于对话和系统提示。

规则数据通过 `src/tools/authoritative.py` 和 `shared/rules-registry.json` 定位：

```text
ruleset_id
  └─ load_registry() / _registry_entry() → 对应规则目录和资源
      ├─ load_options() / load_character_rules() → 选项和规则约束
      ├─ load_dice() → shared/dice.py 共用骰子
      ├─ load_validator() → rules/<规则>/validate_sheet.py
      ├─ load_filler() / get_template_path() → 填卡脚本及 raw 模板
      ├─ list_option_keys() / read_fields() → 选项与字段说明
      └─ read_system_prompt() → shared/system-prompt.md
```

草稿的 `meta.ruleset` 决定使用哪套规则。导出前调用对应校验器；模板或填充脚本缺失时，结果会明确标记通用表格回退及警告，填充异常则返回错误。部分 D&D 字段写入“角色补充信息”表，具体剩余问题见 [TODO.md](TODO.md)。

### LangGraph、对话状态与角色草稿

`build_agent()` 用 LangChain 的 `create_agent()` 创建基于 LangGraph 的 Agent 图，组织模型与工具的循环；项目没有手写 `StateGraph` 节点。规则注册表、校验器和导出脚本是被图调用的领域能力，而不是 LangGraph 本身。

项目区分两类状态：

- **对话状态**：`AgentState` 继承 `MessagesState`，`_windowed_messages` 按配置保留最近的消息；当前 `config/agent_llm_config.json` 的 `memory_window` 为 100。它帮助模型理解最近对话。
- **角色草稿**：`update_draft` 和 `get_draft` 通过 LangGraph `BaseStore` 按 `thread_id` 读写结构化状态。`validate_sheet`、`export_sheet` 在未显式传入草稿时读取保存的草稿；草稿用于保存已确认的角色事实，不依赖早期消息仍留在窗口中。

`src/main.py` 的普通运行路径将 `ctx.run_id` 写入 `thread_id`；`/run` 和 `/stream_run` 接受上游 `x-run-id`。需要跨请求延续会话时，调用方或平台需保持正确的会话标识；不要假定每个独立请求自动共享状态。不同入口的上下文传递应结合对应代码和平台配置核对。

图的 checkpoint 由 `src/storage/memory/memory_saver.py` 管理：优先尝试 PostgreSQL 的 `AsyncPostgresSaver`，初始化失败或数据库不可用时回退 `MemorySaver`。角色草稿使用另一条存储路径：当前 `get_draft_store()` 返回进程内的 `InMemoryStore`，进程重启或切换实例后草稿不能保证保留，即使 checkpoint 使用 PostgreSQL 也是如此。若需要草稿跨重启或跨实例持久化，需要另行实现并验证外部 `BaseStore`。

## 构建

项目要求 Python 3.12 或更高版本，当前本地验证使用 Python 3.12。依赖由 [pyproject.toml](pyproject.toml) 声明，Coze 环境使用 `uv.lock`。Coze 的 `.coze` 配置调用 `scripts/setup.sh` 构建；该平台脚本会按其运行模式使用 `.venv` 或目标安装目录。

Windows 本地测试使用 Conda，而不需要执行 Coze 的构建脚本。已有项目环境时：

```powershell
cd D:\projects\trpgCharacterCreator
conda activate D:\projects\trpgCharacterCreator\.conda
python --version
$env:COZE_WORKSPACE_PATH = 'D:\projects\trpgCharacterCreator'
$env:PYTHONUTF8 = '1'
```

如果需要新建本地环境，可使用 `conda create --prefix D:\projects\trpgCharacterCreator\.conda python=3.12`；已有环境时不要重复创建。Windows 确定性测试可按下列方式安装测试所需的依赖子集，完整服务仍以 Coze 环境及 `pyproject.toml` 为准。项目依赖包含平台相关包，直接在 Windows 安装整份依赖可能需要额外系统组件。

```powershell
python -m pip install 'openpyxl>=3.1,<4' 'Pillow>=10.3,<11' pytest 'reportlab<5' 'langchain==1.0.3' 'langchain-openai==1.0.1' 'langgraph==1.0.2' 'langgraph-checkpoint==3.0.0' 'langgraph-prebuilt==1.0.2' 'langgraph-sdk==0.2.9' 'langsmith==0.4.39' 'coze-coding-utils>=0.2.8' 'coze-workload-identity>=0.1.4,<1' 'coze-coding-dev-sdk>=0.5.27' 'cozeloop>=0.1.25,<1' 'boto3>=1.40,<2' 'fastapi>=0.121,<1' 'python-dotenv>=1.2,<2' 'psycopg[binary]>=3.3,<4' 'psycopg-pool>=3.3,<4' 'langgraph-checkpoint-postgres>=3.0,<4'
```

可按实际安装位置使用 `D:\tools\miniconda3\envs\ai` 中的 Conda/Python 工具，但应保持项目测试环境隔离。

## 测试

激活上述 Conda 环境并设置工作区路径后，运行本地完整确定性回归：

```powershell
python -m pytest -q test
python test/tools/run_agent_tests.py
```

第一条运行 pytest 规则和集成测试；第二条运行结构化确定性用例并在 `test/reports/` 生成报告。测试中的云端上传使用替身，不能证明 Coze 服务可用。[test/README.md](test/README.md) 说明用例分类、报告和生成本地示例卡的方法。

真实 Agent 对话测试需要可用的模型配置和凭据，并会产生模型调用：

```powershell
python test/tools/run_agent_tests.py --with-llm
```

按 `test/README.md` 的执行策略选择真实模型测试；未运行时应将其单独列为未验证。最新已确认结果及未覆盖的规则见 [TODO.md](TODO.md)。

## 部署

Coze 项目使用 `.coze` 配置的 `scripts/setup.sh` 构建及 `scripts/http_run.sh` 启动，运行资源包括 `src/`、`config/`、`shared/`、`rules/`、`tools/` 和 `raw/` 中所需模板。模型、对象存储和头像生成需要对应服务配置及凭据。HTTP 服务的启动过程会连接 PostgreSQL，并初始化异步任务运行时，因此需要可用数据库及 `PGDATABASE_URL` 或平台提供的等价配置；checkpoint 自身的内存回退不意味着整个 HTTP 服务能在无数据库时启动。仅完成本地确定性测试不等于云端链路可用。

环境变量应由平台或用户安全配置。Agent 使用 `COZE_WORKSPACE_PATH`、`COZE_INTEGRATION_MODEL_BASE_URL` 和 `COZE_WORKLOAD_IDENTITY_API_KEY`；存储及数据库按部署环境读取相应配置。不要将密钥写入仓库或测试报告。`scripts/load_env.sh` 通过 Coze workload identity 获取平台项目变量，不会自动读取任意 `local-*.env` 文件。

## 启动

Coze/Linux 环境下按 `.coze` 的入口运行；脚本默认端口为 5000：

```bash
bash scripts/http_run.sh -p 5000
```

已准备好服务依赖、可用 PostgreSQL 和所需环境变量时，可尝试在激活的 Conda 环境中从项目根目录启动。上面的依赖子集仅供确定性测试；当前本地 `.conda` 环境未安装 `uvicorn`，应按 `pyproject.toml` 补齐服务依赖后再运行。此处的本地完整服务启动流程尚未实测：

```powershell
python src/main.py -m http -p 5000
Invoke-RestMethod http://127.0.0.1:5000/health
```

`/health` 返回 `status: ok` 表示 HTTP 服务响应，不验证模型、数据库或对象存储是否可用。主要接口包括 `/run`、`/stream_run`、`/async_run`、`/node_run/{node_id}` 和 `/v1/chat/completions`。`scripts/local_run.sh -m flow` 可从命令行运行对话流程；该脚本会尝试加载 Coze 项目环境。

## 依赖关系

- **项目内部契约**：`shared/rules-registry.json` 将规则 ID 连接到 `rules/` 的数据和校验器、`raw/` 模板及 `tools/fill/`。草稿字段由各规则的 `fields.md` 和 `draft-template.json` 描述；调整字段时需同步 Agent 工具、校验器、填卡脚本和测试。
- **运行环境**：FastAPI、LangChain/LangGraph 和 Python 依赖见 `pyproject.toml`；Coze 模型网关、头像服务和对象存储用于真实对话及导出。HTTP 服务启动依赖数据库；checkpoint 初始化失败时自身可回退进程内存。
- **表格限制**：`openpyxl` 不支持部分数据验证扩展，并会丢弃 D&D 模板中的 WMF 图像。修改或导出受影响模板后，应在 Excel 中检查卡面和联动；已知问题见 [TODO.md](TODO.md)。
