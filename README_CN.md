# Personal Memory Engine

[English](README.md)

[![CI](https://github.com/gaoziyang111/personal-memory-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/gaoziyang111/personal-memory-engine/actions/workflows/ci.yml)

**A model-agnostic, local-first long-term memory engine for AI agents, powered by MCP.**

**Give Your AI Agents a Persistent Memory.**

> **项目状态：** 已发布的 `0.1.0` 基线主要覆盖 Memory Engine。当前开发工作树还包含实验性的 Evolution Engine；它尚未完成 PME V1.0 验收，不能描述为生产就绪。

本地优先、可跨 Codex 会话使用的个人长期记忆系统。它通过 **MCP stdio Server** 向 Codex 暴露记忆工具，以 **SQLite + FTS5** 为结构化事实源，并维护可读的 **Markdown 镜像**。DeepSeek 或其他 OpenAI 兼容模型只用于记忆提取等语言理解任务，核心存取、冲突判断、安全过滤和检索均由本地程序完成。

## 目录

- [项目定位](#项目定位)
- [项目解决的问题](#项目解决的问题)
- [核心功能与当前状态](#核心功能与当前状态)
- [Evolution Engine（实验性）](#evolution-engine实验性)
- [核心 MCP 场景](#核心-mcp-场景)
- [实际运行演示](#实际运行演示)
- [一、快速开始](#一快速开始)
- [二、注册到 Codex MCP](#二注册到-codex-mcp)
- [五、记忆分类与规则](#五记忆分类与规则)
- [六、数据与安全](#六数据与安全)
- [七、备份与恢复](#七备份与恢复)
- [八、开发与测试](#八开发与测试)
- [十、已知限制与下一步](#十已知限制与下一步)
- [License](#license)

## 项目定位

- **Codex**：MCP stdio 集成已实际测试。
- **DeepSeek API**：通过通用 OpenAI 兼容接口接入；当前仓库不包含真实 API Key。
- **MCP-compatible Agent architecture**：使用标准 MCP stdio 工具，但除 Codex 外的客户端尚未完成完整验证。

## 项目解决的问题

AI Agent 在不同会话之间会丢失有价值的上下文，导致用户反复说明背景、偏好、目标、项目决策和学习进度，并产生不一致的回答。Personal Memory Engine 提供本地、可审计的记忆层，只检索与当前任务相关的信息，并将不确定的提取结果保留为待确认候选。

## 核心功能与当前状态

当前版本：**0.1.0**

- Phase 1 MVP：已完成并通过测试。
- Phase 2 自动记忆：已完成候选提取、分类、去重、冲突保护、待确认审核。
- Phase 3 智能检索：已实现 FTS5 关键词检索、可选 Embedding 语义检索、混合检索、重要性和时间衰减、上下文预算。
- Phase 4 工程完善：已实现审计历史、备份/恢复、JSON 导出、MCP 冒烟测试和评测脚本。

社区文档：[贡献指南](CONTRIBUTING.md)、[行为准则](CODE_OF_CONDUCT.md)、[变更日志](CHANGELOG.md)、[发布流程](docs/development/release-process.md)。

## 核心 MCP 场景

1. 会话 A 中，Codex 调用 `save_memory` 保存用户明确表达的长期信息。
2. MCP Server 校验并写入本地 SQLite。
3. 新会话 B 中，Codex 根据当前任务调用 `build_memory_context` 或 `search_memories`。
4. 检索器只返回相关的 top-K 记忆，并附带来源、置信度和稳定性。
5. 自动提取的不确定信息保持 pending，直到用户明确确认。

## 实际运行演示

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
```

该演示通过一个 MCP Server 进程保存合成记忆，重启进程后从新会话检索该记忆，并验证候选仍处于 pending 状态。

- [终端演示记录](docs/demo/terminal-demo.txt)
- [演示与 GIF 录制说明](docs/demo/README.md)

仓库不包含伪造截图或不存在的 GIF。完成真实录制后，可将 `demo.gif` 放入 `docs/demo/` 并在 README 中展示。

当前开发工作树共收集 **185 项测试**，Windows 全量测试在审计环境中通过。WSL 当前环境存在 Python 3.12.3，但 pytest、mcp 和 ruff 不可用，因此 WSL 状态为 **NOT VERIFIED**。此前 `0.1.0` Memory 基线报告的是 36 项测试。真实 DeepSeek 网络调用仍未执行，因为仓库不包含 API Key。代码要求 Python 3.12+。

## Evolution Engine（实验性）

当前开发工作树还提供独立的 Evolution Engine，用于从任务中积累经验并生成受人工约束的改进：

```text
task -> Experience -> Evaluation -> Improvement Proposal -> local human approval -> optional controlled execution
```

关键边界：

- Evolution 使用独立的 `evolution.db`，不修改 `memory.db`。
- Evolution MCP Server 暴露 9 个 Agent-safe 工具，不暴露审批或 Patch 应用工具。
- 审批只能通过本地 CLI，且绑定 Proposal 和 Patch hash。
- Migration 必须显式执行 `personal-memory evolution migrate`。
- Experience 生命周期、运维健康度和真实世界效果仍在开发中。

参见 [Evolution Engine 用户指南](docs/evolution-user-guide.md)、[Evolution 架构](docs/architecture/evolution.md) 和 [Evolution 测试](docs/evolution-testing.md)。

> 目前没有可用的 DeepSeek API Key，因此真实模型远程调用未执行；LLM 路径使用严格模拟响应测试，API 不可用时会自动降级到本地规则提取，且不影响记忆读取与检索。

## 一、快速开始

### Windows PowerShell

```powershell
cd <PROJECT_ROOT>
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple setuptools wheel
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -e ".[dev]"

$env:PME_DATA_DIR="$env:LOCALAPPDATA\personal-memory-engine"
.\.venv\Scripts\personal-memory.exe init
.\.venv\Scripts\python.exe -m pytest
```

也可以直接运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
```

### Ubuntu / WSL2

```bash
cd personal-memory-engine
python3.12 -m venv .venv
.venv/bin/pip install --index-url https://pypi.org/simple -e '.[dev]'
export PME_DATA_DIR="$HOME/.local/share/personal-memory-engine"
.venv/bin/personal-memory init
.venv/bin/python -m pytest
```

## 二、注册到 Codex MCP

Evolution 使用独立的 MCP Server，不会向 Memory Server 添加审批或执行工具。其安全边界见 [Evolution 用户指南](docs/evolution-user-guide.md)。

Codex 当前版本已确认为 stdio MCP Server 提供 `command`/`args`/`env` 配置。服务启动命令是：

```text
<项目目录>\.venv\Scripts\personal-memory-mcp.exe
```

推荐使用脚本自动注册；脚本在修改 `~/.codex/config.toml` 前会创建带时间戳的备份：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-codex-mcp.ps1
codex mcp list
codex mcp get personal_memory
```

等价的手工配置示例见 [`codex/config.toml.example`](codex/config.toml.example)。注册后需要**重启或新建 Codex 会话**，使 MCP 工具重新加载。安装脚本还会为本机受信任的 `personal_memory` Server 设置 `default_tools_approval_mode = "approve"`；否则当 Codex 全局审批策略为 `never` 时，即使 Server 可启动，实际工具调用仍会被拒绝。该审批范围仅限此本地 Server，应用内部仍保留敏感信息过滤、软删除和硬删除确认。

下一步建议把 [`codex/AGENTS.md.example`](codex/AGENTS.md.example) 中的规则加入 Codex 全局或项目级 `AGENTS.md`。MCP 协议本身不会自动拦截所有对话；要让 Agent 在新任务开始时主动检索、任务结束时提取候选，必须有明确的 Agent 使用规则。

### DeepSeek / OpenAI 兼容 API 配置

项目不写死 DeepSeek。任意 OpenAI 兼容 Chat Completions 服务均可：

```powershell
$env:DEEPSEEK_API_KEY="<你的本地环境变量>"
$env:PME_LLM_BASE_URL="https://api.deepseek.com"
$env:PME_LLM_MODEL="deepseek-flash"
$env:PME_LLM_JSON_MODE="true"
```

DeepSeek 官方文档确认 OpenAI 兼容地址为 `https://api.deepseek.com`，接口为 `/chat/completions`，JSON 模式使用 `response_format={"type":"json_object"}`。详见 [DeepSeek API Docs](https://api-docs.deepseek.com/) 与 [JSON Mode](https://api-docs.deepseek.com/guides/json_mode/)。

也可以把变量写入 Codex 的 MCP `env` 配置。**不要把真实 Key 写入源码、README、Git 或导出文件。** 未配置 Key 时，服务仍可完成 CRUD、检索、备份和本地规则提取。

DeepSeek Chat 当前不提供本项目所需的 Embedding 接口；语义检索应另行配置任意 OpenAI 兼容 `/embeddings` 服务，或保持关闭。关闭时 Hybrid Retriever 自动使用关键词检索。

## 三、MCP 工具

| 工具 | 作用 |
|---|---|
| `search_memories(query, category, top_k)` | 混合检索相关记忆 |
| `build_memory_context(query, ...)` | 返回有字符预算的上下文块 |
| `get_user_profile()` | 获取稳定画像 |
| `get_project_context(project_name)` | 获取项目背景、进度、决策 |
| `get_learning_progress(subject)` | 查询学习进度 |
| `save_memory(...)` | 显式保存用户已陈述的长期信息 |
| `update_memory(memory_id, content, expected_version)` | 更新并防止陈旧覆盖 |
| `delete_memory(memory_id, hard, confirmation)` | 默认软删除；硬删除需精确 ID 确认 |
| `get_memory_history(memory_id)` | 查看不可变历史快照 |
| `list_memories(...)` | 按类别、状态、标签筛选 |
| `extract_memories(conversation, source_ref, observed_at)` | 经质量门控提取候选，不直接写入正式记忆 |
| `review_pending_memories()` | 查看待确认候选 |
| `accept_candidate(candidate_id, user_confirmed)` | 用户确认后接受候选 |
| `reject_candidate(candidate_id)` | 拒绝候选并保留审计 |
| `get_memory_stats()` | 查看分类、状态、候选、历史、完整性 |

Evolution MCP Server 另外暴露 9 个工具：

| 工具 | 作用 |
|---|---|
| `record_experience` | 记录任务结果和证据 |
| `list_experiences` | 查询 Experience 历史 |
| `get_experience` | 获取单个 Experience |
| `evaluate_experience` | 创建 Evaluation |
| `list_evaluations` | 查询 Evaluation 历史 |
| `create_proposal` | 创建 draft Proposal |
| `get_proposal` | 查询 Proposal、hash 和状态 |
| `list_proposals` | 查询 Proposal 列表 |
| `list_pending_approvals` | 查询待人工审批的 Proposal |

Evolution MCP 不暴露审批或 Patch 应用工具。

## 四、跨会话验收流程

1. 在 Codex 新会话中明确说：“请记住：我长期偏好本地优先、可审计的 AI 工具。使用 memory 保存。”
2. Agent 应调用 `save_memory`，返回中应包含 `memory_id`。
3. 完全关闭该会话，新建另一个 Codex 会话。
4. 询问：“根据我的长期偏好，推荐一个项目架构。”
5. Agent 应调用 `build_memory_context` 或 `search_memories`，检索到上述记忆后再回答。

命令行也可独立验证持久化：

```powershell
$env:PME_DATA_DIR="$env:LOCALAPPDATA\personal-memory-engine"
.\.venv\Scripts\personal-memory.exe create "我长期偏好本地优先工具" profile --tag preference --subject tooling
.\.venv\Scripts\personal-memory.exe search "本地优先" --json
```

## 五、记忆分类与规则

- `profile`：稳定背景、能力、长期兴趣、稳定偏好。
- `goal`：职业/科研/学习目标及时间节点。
- `state`：当前学习进度、项目进度、环境、待解决问题。
- `episodic`：重要讨论、项目决策、实验结论、经验。

本地 Consolidation 规则：

1. 相同类别、相同规范化内容直接合并，不重复存储。
2. 高相似且无明确主题的信息合并标签与置信度。
3. 同类别、同 `subject` 的新信息替换旧状态/目标；旧记录转为 `superseded`，历史保留。
4. 不同类别绝不互相覆盖。
5. 新信息置信度显著低于当前记录时拒绝直接覆盖，要求审核。
6. 事件记忆不被自动覆盖。

自动提取的候选始终进入 `pending` 区，只有用户明确确认后才可进入正式记忆。模型返回必须有可校验 JSON、来源、理由、置信度，并且 `evidence_quote` 必须能在原对话中严格找到；否则丢弃。

自动记忆质量门控还会区分 `user_fact`、`user_preference`、`user_plan`、`user_state`、`episodic_event` 与 `model_inference`，区分 `long_term`、`current`、`transient`，拒绝助手推测、问题、一次性活动和假设句。短期学习进度固定进入 `state/current`，不会污染 `profile`。每条候选与正式记忆保留 `source_ref`、`observed_at`、对话哈希、证据引用、提取器和质量分。详细说明见 [`docs/memory-quality.md`](docs/memory-quality.md)。

## 六、数据与安全

默认数据位置：

- Windows：`%LOCALAPPDATA%\personal-memory-engine`
- Linux/WSL：`$XDG_DATA_HOME/personal-memory-engine` 或 `~/.local/share/personal-memory-engine`

主要文件：

```text
memory.db       SQLite 主库（WAL 模式）
markdown/       自动生成的 Markdown 只读镜像
backups/        SQLite 在线备份 + Markdown 快照 + SHA-256 manifest
exports/        JSON 导出
```

安全机制包括：

- API Key、密码、Token、私钥、Bearer Token、高熵凭据形态内容拒绝入库。
- SQLite 写入使用事务；更新支持 `expected_version` 乐观锁。
- 软删除默认保护；硬删除必须传入精确 `memory_id`。
- 恢复必须传入字面值 `RESTORE`，且恢复前自动再备份当前数据库。
- 每个创建/更新/替换/删除/候选审核都写历史与审计日志。
- LLM 失败不会影响既有记忆读取。
- 自动提取不直接写正式记忆。
- FTS 索引由数据库触发器同步，删除后不再被检索。

## 七、备份与恢复

手动备份：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
```

或：

```powershell
$env:PME_DATA_DIR="$env:LOCALAPPDATA\personal-memory-engine"
.\.venv\Scripts\personal-memory.exe backup
```

恢复：

```powershell
.\.venv\Scripts\personal-memory.exe restore "C:\...\backup-YYYYMMDDTHHMMSSffffffZ" --confirmation RESTORE
```

每日自动备份（可选，不默认注册）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\register-backup-task.ps1 -Time 03:00
```

JSON 导出：

```powershell
.\.venv\Scripts\personal-memory.exe export
```

## 八、开发与测试

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts\evaluate.py
.\.venv\Scripts\python.exe scripts\evaluate_memory_quality.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\smoke-mcp.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-codex-e2e.ps1
```

当前工作树共收集 185 项测试。Memory 测试覆盖 CRUD、持久化、重复写入、目标更新、类别隔离、低置信冲突、FTS 同步、无关检索、上下文预算、候选提取、伪造事实拦截、敏感信息过滤、备份恢复、恢复保护、Markdown 非检索源、API 故障可用性、Episodic 共存、Superseded 防复活、合并前后历史快照，以及基于 13 组模拟对话的长期价值、类型、稳定性、来源、同义表达、目标变化和学习进度质量测试。Evolution 测试覆盖迁移、隔离、备份恢复、评价、提案、审批、受控执行和 MCP contract。

本次审计只验证了 Windows 结果；WSL 当前缺少 pytest、mcp 和 ruff，状态为 **NOT VERIFIED**。测试不会调用真实 LLM API。

检索评测见 [`docs/evaluation-report.md`](docs/evaluation-report.md)，自动记忆质量评测见 [`docs/memory-quality-report.md`](docs/memory-quality-report.md)。当前全量测试见 [`docs/test-report-current.md`](docs/test-report-current.md)，历史 0.1.0 基线见 [`docs/test-report.md`](docs/test-report.md)。常见问题见 [`docs/faq.md`](docs/faq.md)。评测使用的是可重复的本地数据集和模拟模型响应，不代表真实 DeepSeek 推理质量。

## 九、项目结构

```text
personal-memory-engine/
├── src/memory_engine/
│   ├── core/              CRUD、上下文、备份
│   ├── evolution/         实验性 Evolution Engine
│   ├── extraction/        LLM/规则候选提取
│   ├── consolidation/     确定性的去重与冲突决策
│   ├── retrieval/         FTS5、Embedding、Hybrid
│   ├── storage/           SQLite schema/repository、Markdown
│   ├── llm/               OpenAI 兼容客户端
│   └── mcp_server/        MCP stdio tools
├── tests/
├── scripts/
├── docs/
├── codex/
├── .env.example
└── pyproject.toml
```

## 十、已知限制与下一步

- Codex 不会自动拦截所有对话；需 MCP 工具调用规则。自动提取仍由 Agent 主动调用。
- SQLite 是唯一事实源，Markdown 是投影；手工编辑 Markdown 会被下一次同步覆盖。
- 语义检索只有在配置了外部或本地 OpenAI 兼容 Embedding 服务时启用。
- 当前是单用户、单数据集设计；数据库 schema 已为未来空间隔离预留扩展点。
- Evolution 仍是实验性功能，尚未完成 PME V1.0 验收。
- Experience 归档、弃用、合并和保留期流程尚未完整实现。
- Evolution 健康报告还需要更严格的数据库、备份和质量语义。
- 真实任务效果和长期运行效果尚未建立。
- Evolution 和 Memory 使用独立 SQLite 数据库。
- 尚未执行真实 DeepSeek 网络调用；拿到 Key 后应运行集成测试并观察提取质量。
- 下一步计划见 [`docs/roadmap.md`](docs/roadmap.md)。







## License

本项目采用 **Apache License 2.0** 开源许可证。

- [LICENSE](LICENSE)
- [NOTICE](NOTICE)
- [第三方依赖声明](THIRD_PARTY_NOTICES.md)

Copyright 2026 Personal Memory Engine contributors.
