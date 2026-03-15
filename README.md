<div align="center">

# ⚡ NexusFlow

**A production-grade multi-agent AI task execution platform**  
Five execution modes · Parallel planning · Real-time swarm collaboration · Skill library system

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react)](https://react.dev)
[![LiteLLM](https://img.shields.io/badge/LiteLLM-100%2B%20providers-7C3AED)](https://litellm.ai)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

</div>

---

## What is NexusFlow?

NexusFlow is an open-source platform that turns any LLM into a **collaborative multi-agent system**. Where traditional chatbots give you a single response, NexusFlow deploys a structured team of specialised agents — Coordinator, Planner, Manager, and Workers — that plan, execute, verify, and synthesise results in parallel.

It is not a thin wrapper around an LLM API. NexusFlow implements:

- A **parallel triple-planner** that runs three independent plans concurrently and uses a Critic to select the best
- A **five-mode execution engine** from simple chat to full DAG-parallel swarm orchestration
- A **skill library system** where domain expertise is encoded into SKILL.md files and injected at runtime
- A **real-time WebSocket interface** where every agent decision, tool call, and result streams to the browser live
- A **quality gate swarm** with supervisor rescue logic, worker exclusion, and structured inter-worker communication via HandoffEnvelopes

---

## System Architecture

```mermaid
graph TB
    subgraph Browser["🌐 Browser — React + Vite"]
        UI[Chat UI / Skill Picker / Agent Monitor]
        WS_CLIENT[WebSocket Client]
        PLAN_EDITOR[Plan Editor]
    end

    subgraph Server["⚡ FastAPI Server"]
        WS_SERVER[WebSocket Handler<br/>/ws/session_id]
        EQ[Event Queue<br/>bounded async]
        DRAIN[drain_with_stop]
    end

    subgraph Bridges["🔀 Mode Bridges"]
        CHAT[ChatBridge<br/>single LLM + tools]
        AGENT[AgentBridge<br/>3-tier pipeline]
        SKILL[SkillBridge<br/>SKILL.md injection]
        SWARM_OFF[Off-time SwarmBridge<br/>DAG executor]
        SWARM_ON[On-time SwarmBridge<br/>live supervisor]
    end

    subgraph Planning["🧠 Planning System"]
        PLAN_A[Planner A]
        PLAN_B[Planner B]
        PLAN_C[Planner C]
        CRITIC[Critic Agent<br/>selects best plan]
    end

    subgraph AgentPipeline["🤖 Agent Pipeline"]
        COORD[Coordinator<br/>routes & synthesises]
        MGR[Manager<br/>TodoList orchestrator]
        W1[Worker 1]
        W2[Worker 2]
        W3[Worker N]
    end

    subgraph SwarmEngine["🌐 Swarm Engine"]
        INBOX[Atomic Task Inbox<br/>disk-backed queue]
        SUPERVISOR[Supervisor Loop<br/>quality gate + rescue]
        SW1[Swarm Worker 1]
        SW2[Swarm Worker 2]
        SW3[Swarm Worker N]
        ENVELOPE[HandoffEnvelope<br/>compressed summaries]
    end

    subgraph SkillLib["⚡ Skill Library"]
        BOOSTER[nexus-agent-booster<br/>meta-skill]
        SKILLS[report-compiler<br/>code-reviewer<br/>data-analyst<br/>skill-builder<br/>+ more]
    end

    subgraph Tools["🔧 Agent Tools"]
        FILES[File I/O<br/>read · write · list]
        WEB[Web<br/>search · fetch]
        EXEC[Execution<br/>run_command · python]
        MEDIA[Media<br/>generate_image]
        MCP[MCP Servers<br/>custom integrations]
    end

    subgraph LLM["🤖 LLM Gateway — LiteLLM"]
        OPENAI[OpenAI]
        CLAUDE[Anthropic]
        DEEPSEEK[DeepSeek]
        KIMI[Kimi / Moonshot]
        GEMINI[Gemini]
        OTHER[Groq · Mistral<br/>Ollama · any OpenAI-compat]
    end

    WS_CLIENT <-->|bidirectional events| WS_SERVER
    WS_SERVER --> EQ
    EQ --> DRAIN
    DRAIN --> WS_CLIENT

    WS_SERVER --> CHAT & AGENT & SKILL & SWARM_OFF & SWARM_ON

    AGENT --> PLAN_A & PLAN_B & PLAN_C
    PLAN_A & PLAN_B & PLAN_C --> CRITIC
    CRITIC --> PLAN_EDITOR
    PLAN_EDITOR -->|confirmed plan| COORD

    COORD --> MGR
    MGR --> W1 & W2 & W3

    SWARM_OFF & SWARM_ON --> INBOX
    INBOX --> SW1 & SW2 & SW3
    SUPERVISOR --> INBOX
    SW1 & SW2 & SW3 --> ENVELOPE
    ENVELOPE --> INBOX

    SKILL --> SkillLib
    BOOSTER -.->|system context| AGENT & SWARM_OFF & SWARM_ON

    W1 & W2 & W3 & SW1 & SW2 & SW3 --> Tools
    Tools --> MCP
    CHAT & COORD & W1 --> LLM

    style Planning fill:#4c1d95,color:#fff
    style SwarmEngine fill:#1e3a5f,color:#fff
    style SkillLib fill:#92400e,color:#fff
    style Tools fill:#064e3b,color:#fff
    style LLM fill:#1f2937,color:#fff
```

---

## Five Execution Modes

### 💬 Chat — Direct Conversation
The fastest path. A single LLM call with full tool access, file reading, image analysis, and Skill context injection. No planning overhead — results in seconds.

### 🤖 Agent — 3-Tier Pipeline
```
User Request
    ↓
Coordinator  ─── routes, enriches context, synthesises final response
    ↓
┌─────────────────────────────────────────────┐
│  Planning System  (runs in parallel)         │
│  Planner A  →  ─────────────────────────────┤
│  Planner B  →  ───────────► Critic          │
│  Planner C  →  ─────────────────────────────┤
│                    selects best plan         │
└─────────────────────────────────────────────┘
    ↓  User confirms / edits / approves
Manager  ─── structured TodoList, dispatches tasks
    ↓
Worker(s)  ─── execute with full tool suite
```
Best for: multi-step tasks requiring sequential logic, debugging loops, iterative refinement.

### ⚡ Skill — Workflow-Injected Execution
Select one or more SKILL.md files from the library. Their workflow instructions, decision trees, quality gates, and tool patterns are injected into the Agent's context before execution. The LLM doesn't guess how to do the task — it follows a proven playbook.

Enable **⚡ Boost** to silently inject `nexus-agent-booster` — a system meta-skill that adds environment awareness, parallelism heuristics, rescue protocols, and HandoffEnvelope quality standards to every agent in every mode.

### 🌐 Swarm·DAG — Off-Time Parallel Execution
```
              Task Graph (DAG)
                    ┌─────────┐
                    │ Root    │
                    └────┬────┘
           ┌─────────────┼─────────────┐
      ┌────▼────┐   ┌────▼────┐   ┌───▼─────┐
      │Worker A │   │Worker B │   │Worker C │  ← Layer 2 (parallel)
      └────┬────┘   └────┬────┘   └───┬─────┘
           │  HandoffEnvelope  │       │
           └─────────────┼─────────────┘
                    ┌────▼────┐
                    │Synthesis│  ← Layer 3
                    └─────────┘
```
Workers communicate via **HandoffEnvelopes** — compressed 300-token summaries that give downstream workers exactly the context they need without bloating the prompt. Workers never see each other's full outputs; they see structured summaries.

Best for: parallel research, batch file processing, multi-source aggregation.

### ⚡ Swarm·Live — On-Time Real-Time Collaboration
```
Supervisor Loop (runs continuously)
  ├── Monitors task inbox (disk-backed, atomic)
  ├── Quality gate: validates every worker output
  │     └── Fails gate → release + exclude worker → reassign to fresh worker
  ├── Stall detection: 180s silence → rescue prompt injected
  │     └── Still stalled → Rescue Agent takes over with richer context
  ├── Max 4 reopens per task, then permanently failed
  └── Peer broadcast: every completion shared to all active workers

Dynamic worker pool: spawns/reclaims workers based on pending task count
```
Workers receive peer results in real time via inbox messages, challenge each other's assumptions, and escalate blocked tasks to the supervisor automatically. This is the most powerful mode for complex, interdependent tasks.

---

## Key Innovations

### 1. Parallel Triple-Planner + Critic
Most agent systems run a single planner and hope for the best. NexusFlow runs **three independent planners concurrently** on every task, then a dedicated Critic evaluates all three against six dimensions (completeness, feasibility, DAG validity, granularity, accuracy, time-budget realism) and either selects the best or synthesises a merged plan. The user sees the final plan in an interactive editor before a single tool call is made.

### 2. HandoffEnvelope Inter-Worker Communication
In Swarm·DAG mode, workers don't pass raw outputs to downstream agents — they write a structured `<handoff>` block containing a compressed summary, artifact list, confidence score, and notes for downstream workers. This prevents context-window explosion in large swarms while preserving the information that actually matters for subsequent steps.

### 3. Quality-Gate Swarm with Worker Exclusion
In Swarm·Live mode, the supervisor validates every worker output before marking a task complete. If the output fails the quality gate, the task is released back to the inbox with the failing worker added to an **exclusion list** — that worker cannot claim the same task again. A fresh worker (or the Rescue Agent) takes over. This prevents infinite retry loops where the same failing worker keeps producing the same bad output.

### 4. Rescue Agent Hierarchy
When a worker stalls (180s silence) or fails repeatedly, NexusFlow escalates through a structured rescue tree:
1. **Rescue prompt injected** into the stalled worker (Level 1)
2. **Rescue Agent spawned** with richer context and a simplified strategy (Level 2)
3. **Task permanently failed** after 4 reopens + exclusion of all attempted workers (Level 3)

The Rescue Agent runs outside the LLM semaphore (to avoid holding a concurrency slot during a 360s rescue timeout) and commits results directly to the inbox board on success.

### 5. Skill Library + Skill Builder
Domain expertise is encoded in SKILL.md files that follow a strict schema: multi-phase workflow, concrete tool calls, decision tables, quality gate checklists, and edge case handling. Skills are not just prompts — they are structured playbooks that tell the agent exactly which tools to call, in what order, with what validation criteria.

The **Skill Builder** generates production-quality SKILL.md files from any source: upload a PDF/DOCX/TXT, paste text, or provide a URL. The generation prompt enforces depth (150–600 lines), phase structure, concrete tool references, and quality gates — not shallow 20-line summaries.

The **`skill-builder` agent skill** lets you describe your workflow in natural language and the agent builds, registers, and activates the new skill in a single session.

### 6. Per-Role Model Assignment
Every tier of every mode uses an independently-configurable model:
- `Coordinator` — routing decisions, final synthesis
- `Planner` — structured JSON plan generation (3× parallel)
- `Critic` — plan evaluation (can use a different, cheaper model)
- `Manager` — task dispatch and progress tracking
- `Worker` — tool execution (can use the fastest available model)

Use your most capable model where it matters (Planner, Coordinator) and your fastest model for high-volume tool-using workers.

### 7. Separation of Planning and Execution Context
When using Skills in Agent mode, the planning phase receives the clean user request (not the full 28KB booster skill content). The skill context is injected only at execution time — after the plan is confirmed. This prevents the Planner from misinterpreting environment-check code snippets as task steps, and cuts planning time by 60–70% when Boost is active.

---

## Skill Library

| Skill | What it does |
|-------|-------------|
| `nexus-agent-booster` | System meta-skill: environment awareness, parallelism heuristics, rescue protocols, HandoffEnvelope standards |
| `report-compiler` | Synthesises raw notes, data files, and drafts into polished structured reports in multiple formats |
| `code-reviewer` | Runs linters, security audits (bandit, semgrep patterns), logic analysis, and produces severity-rated review reports |
| `data-analyst` | Statistical analysis, outlier detection, visualisation with matplotlib/seaborn, insight narrative |
| `data-cleaner` | Null handling, type coercion, deduplication, normalisation, quality reports |
| `bash-automation` | Writes and executes shell automation scripts with safety checks and rollback |
| `latex-formatter` | Formats academic LaTeX documents to target journal styles |
| `meeting-notes` | Converts transcripts into structured minutes with decisions, action items, and owners |
| `test-suite-writer` | Generates comprehensive test suites with unit, integration, and edge case coverage |
| `workspace-organizer` | Categorises, deduplicates, and reorganises file collections with manifests |
| `dependency-auditor` | Audits Python/Node dependency trees for vulnerabilities, updates, and conflicts |
| `skill-builder` | Builds new SKILL.md files from uploaded files, URLs, or verbal descriptions |

---

## Quick Start

### Requirements
- Python 3.10+
- Node.js 18+ (first-run frontend build only)
- At least one LLM provider API key

### Run

```bash
git clone https://github.com/your-username/nexusflow.git
cd nexusflow

cp .env.example .env
# Add at least one API key to .env

./start.sh        # Linux / macOS
# start.bat       # Windows
```

Open **http://localhost:8000**. The startup script handles everything: installs Python deps, builds the React frontend if needed, and starts the server.

### Manual Setup

```bash
pip install -r requirements.txt
cd frontend && npm install --legacy-peer-deps && npm run build && cd ..
python -m uvicorn app.server:app --host 0.0.0.0 --port 8000
```

---

## Configuration

### API Keys

```env
# .env — copy from .env.example
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
DEEPSEEK_API_KEY=sk-...
MOONSHOT_API_KEY=sk-...
GOOGLE_API_KEY=AI...
```

Or configure in **Settings → API Providers** in the UI. Environment-variable keys are merged in-memory — never written to disk.

### Model Assignment

In **Settings → Model Config**, assign different models to each role:

```
Mode      │ Coordinator │ Planner (×3) │ Critic │ Manager │ Worker
──────────┼─────────────┼──────────────┼────────┼─────────┼────────
Agent     │ claude-3-5  │ deepseek-r1  │  gpt-4 │ kimi-k2 │ kimi-k2
Skill     │ gpt-4o      │ gpt-4o       │ gpt-4o │ gpt-4o  │ gpt-4o
Swarm     │     —       │ deepseek-v3  │   —    │ kimi-k2 │ kimi-k2
```

Use powerful reasoning models for planning, fast models for workers.

### Runtime Tuning

```env
NEXUS_ASK_USER_TIMEOUT=300        # wait for user input (s)
NEXUS_PLAN_CONFIRM_TIMEOUT=120    # auto-confirm plan after (s)
NEXUS_CORS_ORIGINS=https://...    # production CORS origins
LITELLM_LOG=ERROR                 # DEBUG for full request/response traces
```

---

## Creating Custom Skills

Drop a `SKILL.md` in `skills/your-skill-name/SKILL.md`:

```markdown
---
name: your-skill-name
description: One sentence describing what this skill does (≤200 chars).
---

# Your Skill Name

## When to use
- "Sample user request that triggers this skill"
- When the user needs to do X and produce Y

## Workflow

### Phase 1 — Gather Input
1. `list_uploaded_files()` — check for user-provided files
2. `read_file("input.csv", max_lines=500)` — read primary input

### Phase 2 — Process
1. `run_command("python analyse.py", timeout=60)` — run analysis
2. Parse output; if empty → `ask_user("No output — did the script run correctly?")`

### Phase 3 — Deliver Output
1. `write_file("report.md", content)` — save the final report
2. Report file location and key findings to the user

## Quality Gate
- [ ] Output file exists and is non-empty
- [ ] All user requirements addressed
- [ ] No placeholder text remaining

## Key rules
- Always verify output exists before declaring success
- Use `ask_user()` rather than guessing when inputs are ambiguous

## Edge Cases to Handle
- Missing input file → `ask_user()` for the correct filename
- File > 100 MB → sample first 5 000 rows, note in report

## Example invocations
- "Analyse my sales data and produce a summary"
- "Process all CSV files in the uploads folder"
```

### Build a Skill from Any Document

**Via UI:** Skill Picker → Build new Skill → drop a PDF/DOCX/TXT → review → Add to Project

**Via Agent:** select `skill-builder`, describe your workflow:
```
"Build a skill from the SOP document I uploaded"
"Create a skill for our invoice processing pipeline"
"Turn this URL into a skill: https://example.com/our-guide"
```

---

## Project Structure

```
nexusflow/
├── app/
│   ├── server.py              # FastAPI + WebSocket session handler
│   ├── store.py               # Conversation & history persistence (JSON)
│   └── routes/
│       ├── settings_api.py    # Provider, model, runtime configuration
│       ├── skills_api.py      # Skill CRUD + LLM-based generation
│       ├── search_api.py      # Search engine configuration
│       ├── mcp_api.py         # MCP server management
│       └── toolset_api.py     # Dynamic tool registry
├── core/
│   ├── planner.py             # Triple parallel Planner + Critic
│   ├── litellm_client.py      # Unified LLM gateway
│   ├── i18n.py                # Bilingual string routing (zh/en)
│   └── logger.py              # Per-session structured logging
├── modes/
│   ├── base.py                # BaseAgentBridge (shared lifecycle, _fmt_err)
│   ├── chat/bridge.py         # Chat mode — single LLM
│   ├── agent/bridge.py        # Agent mode — 3-tier pipeline
│   ├── skill/bridge.py        # Skill mode — SKILL.md injection
│   └── swarm/
│       ├── off_time_bridge.py # Swarm·DAG — GraphExecutor + HandoffEnvelopes
│       ├── on_time_bridge.py  # Swarm·Live — supervisor + quality gate
│       └── inbox.py           # Atomic disk-backed task inbox
├── tools/
│   ├── worker_tools.py        # 36 agent tools (file, web, exec, media)
│   ├── memory_manager.py      # Project goal & artifact tracking
│   └── extract.py             # File content extraction (PDF, DOCX, XLSX…)
├── config/
│   ├── provider.py            # LLM provider resolution, validation, security notices
│   └── app_settings.py        # Centralised constants with env-var overrides
├── skills/                    # Skill library
│   ├── nexus-agent-booster/   # ⚡ Boost meta-skill
│   ├── skill-builder/         # Agent skill for creating new skills
│   ├── report-compiler/
│   ├── code-reviewer/
│   ├── data-analyst/
│   ├── data-cleaner/
│   ├── bash-automation/
│   ├── latex-formatter/
│   ├── meeting-notes/
│   ├── test-suite-writer/
│   ├── workspace-organizer/
│   └── dependency-auditor/
├── mcp/                       # MCP client + built-in news server
├── runtime/                   # Project runner & task auto-save
├── frontend/                  # React 18 + Vite
│   └── src/
│       ├── App.jsx
│       ├── components/        # UI: InputBar, SkillPicker, AgentMonitor, SwarmGraph…
│       ├── hooks/             # WebSocket state management
│       └── i18n.js            # Bilingual UI strings + mode starters
└── requirements.txt
```

---

## Supported LLM Providers

Via [LiteLLM](https://litellm.ai) — assign any model to any role:

| Provider | Example Models |
|----------|---------------|
| **OpenAI** | `gpt-4o`, `o1`, `o3-mini`, `gpt-4.1` |
| **Anthropic** | `claude-3-5-sonnet-20241022`, `claude-3-opus-20240229` |
| **DeepSeek** | `deepseek-chat` (V3), `deepseek-reasoner` (R1) |
| **Moonshot / Kimi** | `moonshot-v1-8k`, `kimi-k2-0711-preview` |
| **Google / Gemini** | `gemini-2.0-flash`, `gemini-1.5-pro` |
| **GLM / Z.ai** | `glm-4-plus`, `glm-z1-rumination` |
| **Groq** | `llama-3.3-70b-versatile`, `mixtral-8x7b` |
| **Mistral** | `mistral-large-latest`, `codestral-latest` |
| **Ollama** | Any locally-running model |
| **Custom** | Any OpenAI-compatible endpoint |

---

## Security

NexusFlow is designed for **local or trusted-network use**.

- **API keys**: stored as plaintext in `api_config.json`. For production, set via environment variables and leave JSON empty — merged in-memory at startup, never written back.
- **No authentication**: bind to `127.0.0.1` or add a reverse proxy with auth before exposing to any network.
- **`run_command()`**: sandboxed by `_is_command_safe()` (path traversal blocks, shell injection patterns, API config read blocks) but not a full container sandbox. Run inside Docker with restricted egress for production.
- **CORS**: set `NEXUS_CORS_ORIGINS` to your domain when deploying behind a reverse proxy.

---

## Development

```bash
# Backend — hot reload
uvicorn app.server:app --reload --port 8000

# Frontend — HMR dev server (proxies API/WS to localhost:8000)
cd frontend && npm run dev
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Python 3.10+ · FastAPI · uvicorn · pydantic-ai |
| **LLM routing** | LiteLLM (100+ providers, unified interface) |
| **Frontend** | React 18 · Vite · WebSocket (no Redux, no router) |
| **File extraction** | PyMuPDF · python-docx · openpyxl · csv |
| **Observability** | OpenLIT (OpenTelemetry), per-session structured logging |
| **Persistence** | JSON (conversations, history) · disk inbox (swarm tasks) |

---

## License

MIT — use it, modify it, build on it.
