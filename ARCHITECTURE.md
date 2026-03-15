# NexusFlow v21 — 架构说明

## 整体架构概览

```
NexusFlow-v16/
├── config/              ★ 配置层 (API提供商解析 + 应用常量)
├── core/                ★ 核心层 (日志 + 规划器 + 共享提示词)
├── modes/               ★ 执行模态层 (四个自包含模态)
│   ├── agent/           Agent模态: Coordinator→Manager→Worker
│   ├── chat/            Chat模态: 直接单LLM对话
│   ├── skill/           Skill模态: Skill-First执行
│   └── swarm/           Swarm模态: DAG并行(off-time / on-time)
├── tools/               ★ 原子工具层 (文件/Web/系统/多模态)
├── task/                ★ 任务管理层 (TaskManager + Worker执行)
├── skills/              ★ Skills子系统 (独立)
│   └── settings/        Skills配置
├── mcp/                 ★ MCP子系统 (独立)
│   ├── settings/        MCP服务器配置
│   └── servers/         MCP服务器脚本
├── toolset/             ★ Toolset子系统 (代码记忆库)
│   └── settings/        Toolset配置
├── runtime/             ★ 运行时 (项目管理 + 调度器)
└── app/                 ★ 应用层 (FastAPI服务器 + 路由)
    └── routes/          各API路由模块
```

## 核心设计原则

### 1. 模态完全自包含
每个模态(`modes/{mode}/`)包含:
- `config.py` — **本地**模型变量 (无全局共享状态)
- `prompts.py` — 该模态专属提示词
- `bridge.py`  — WebSocket桥接
- `executor.py` — 执行引擎 (agent/swarm模态)

模型变量**不跨模态共享**，修改agent模态的配置不影响swarm模态。

### 2. 模型分配 (各模态独立)

| 模态   | 模型变量                                    |
|--------|---------------------------------------------|
| agent  | COORDINATOR_MODEL, MANAGER_MODEL, WORKER_MODEL, PLANNER_MODEL, CRITIC_MODEL |
| chat   | CHAT_MODEL                                  |
| skill  | COORDINATOR_MODEL, MANAGER_MODEL, WORKER_MODEL, PLANNER_MODEL, CRITIC_MODEL (与agent独立) |
| swarm  | PLANNER_MODEL, CRITIC_MODEL, WORKER_MODEL   |

### 3. 分层工具构建
工具列表**不是全局的**。每次session启动时，AgentBridge在`_build_worker_tools()`中
动态组装完整工具列表，注入patched版本(ask_user→WebSocket, skill→auto-approve, MCP→emit events)。

### 4. 子系统独立
- `skills/`  — 独立扫描、加载、API (`/api/skills/*`)
- `mcp/`     — 独立客户端、配置、API (`/api/mcp/*`)
- `toolset/` — 独立SQLite库、API (`/api/toolset/*`)

每个子系统有自己的 `settings/config.py`。

### 5. 统一设置API
新增 `/api/settings/*` 路由:
- `GET/PUT /api/settings/models`    — 各模态模型分配
- `GET/POST/PATCH/DELETE /api/settings/providers` — API Provider配置
- `POST /api/settings/providers/test` — Provider连通性测试
- `PATCH /api/settings/routing`     — 模型路由配置
- `POST /api/settings/reload`       — 重载配置

### 6. 前端设置面板
新增设置按钮(⚙️)，点击打开`SettingsPanel`，包含:
- **API Providers** — Provider增删改查 + 连通性测试
- **模型分配**      — 各模态独立配置模型名称
- **MCP服务器**     — 服务器管理 + 启用/禁用
- **Skills**         — 已安装Skills列表 + 指令预览

## 新旧对比

| 方面 | v15 (旧) | v16 (新) |
|------|----------|----------|
| 模型配置 | `core/ModelConfig.py` 全局变量 | 各模态 `config.py` 本地变量 |
| 工具列表 | `tools/BasicTools.py` 全局 `workers_tools` | AgentBridge动态构建，session隔离 |
| 服务器入口 | `backend/server.py` 单文件1297行 | `app/server.py` + `app/routes/` 模块化 |
| Settings API | 分散在server.py中 | `app/routes/settings_api.py` 统一管理 |
| MCP配置 | `tools/MCPClient.py` 直接读根目录 | `mcp/settings/config.py` → `mcp/client.py` |
| Skills | `skills/SkillsManager.py` | `skills/manager.py` (独立子系统) |
| Toolset | `tools/ToolsetManager.py` | `toolset/manager.py` (独立子系统) |
| 前端设置 | 无 | ⚙️ SettingsPanel (4个子面板) |
