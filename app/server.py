"""
app/server.py — NexusFlow FastAPI server.

Architecture changes from v15:
  • Config:       config/provider.py, config/app_settings.py
  • Mode configs: modes/{mode}/config.py (each mode is self-contained)
  • Tool layer:   tools/worker_tools.py (shared atomic tools)
  • Task layer:   task/task_manager.py + task/worker.py
  • Subsystems:   skills/, mcp/, toolset/ (each with own settings/)
  • Routes:       app/routes/ (modular)
  • Persistence:  app/store.py
  • Settings API: /api/settings/* (new unified settings endpoint)
"""

import os
import sys

os.environ["PYTHONUTF8"]       = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    # Python 3.8+ on Windows defaults to ProactorEventLoop which breaks uvicorn.
    # Force SelectorEventLoop so uvicorn works correctly on Windows.
    import asyncio as _asyncio
    _asyncio.set_event_loop_policy(_asyncio.WindowsSelectorEventLoopPolicy())

import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware


def _get_cors_origins() -> list:
    """Return CORS allowed origins.

    Reads NEXUS_CORS_ORIGINS (comma-separated) from the environment.
    Defaults to the three common local dev origins so the bundled frontend
    works out of the box without requiring any configuration.
    The wildcard "*" alone is allowed (no credentials), but
    allow_origins=["*"] + allow_credentials=True is rejected by browsers —
    so we always use explicit origins when credentials are needed.
    """
    import os as _os
    env = _os.environ.get("NEXUS_CORS_ORIGINS", "").strip()
    if env:
        return [o.strip() for o in env.split(",") if o.strip()]
    return [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8000",
    ]
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ── Paths ─────────────────────────────────────────────────────────────────────
APP_DIR  = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# ── Imports ───────────────────────────────────────────────────────────────────
from config.app_settings import (
    MAX_CONVERSATIONS, MAX_HISTORY_MSGS, EVENT_QUEUE_MAXSIZE,
    MODELS_CACHE_TTL, SWARM_DIR_MAX_AGE, WORK_DATABASE_DIR,
)
from app.store import (
    load_conversations, get_conversations, save_conversations,
    flush_conversations, save_history, load_history, delete_history,
    load_history_any,   # M5: cross-mode history fallback
)
from modes.agent.bridge import AgentBridge
from modes.chat.bridge  import ChatBridge
from modes.skill.bridge import SkillBridge
from modes.swarm.off_time_bridge import SwarmBridge
from modes.swarm.on_time_bridge  import OnTimeBridge

WORK_DB    = ROOT_DIR / WORK_DATABASE_DIR
UPLOADS_DIR = WORK_DB / "uploads"

# ── Session registries ────────────────────────────────────────────────────────
active_websockets: Dict[str, WebSocket] = {}
sessions:       Dict[str, AgentBridge]  = {}
chat_sessions:  Dict[str, ChatBridge]   = {}
skill_sessions: Dict[str, SkillBridge]  = {}

# ── Models cache ──────────────────────────────────────────────────────────────
_models_cache:    dict  = {}
_models_cache_ts: float = 0.0

# ── Pending conv-store flush ──────────────────────────────────────────────────
_conv_save_pending: bool = False


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Observability (OpenLIT) — must run before any LLM call ───────────────
    # Auto-instruments all LiteLLM requests: traces, token metrics, cost.
    # No-op if openlit package is not installed or OPENLIT_DISABLED=1.
    try:
        import os as _os
        # Skip if disabled OR if openlit is installed but incompatible (async-generator bug)
        if _os.environ.get("OPENLIT_DISABLED", "").strip() not in ("1", "true", "yes"):
            from core.openlit_client import init as _openlit_init
            _openlit_init()
    except Exception as _e:
        pass  # OpenLIT is optional — never crash the server

    load_conversations()
    # Recover projects stuck in "running" status from prior crash
    try:
        from runtime.project_store import get_project_store
        recovered = get_project_store().recover_stuck_runs()
        if recovered:
            print(f"[server] Recovered {len(recovered)} interrupted project(s): {recovered}")
    except Exception as e:
        print(f"[server] Startup recovery failed: {e}")
    # Start project scheduler
    try:
        from runtime.scheduler import Scheduler as ProjectScheduler
        scheduler = ProjectScheduler()
        asyncio.create_task(scheduler.run_forever())
    except Exception as e:
        print(f"[server] Scheduler start failed: {e}")
    # Validate provider configuration at startup — warn only about real misconfigs
    try:
        from config.provider import validate_provider_config, load_api_config
        issues = validate_provider_config()
        cfg = load_api_config()
        configured = [n for n, p in cfg.get("providers", {}).items() if p.get("api_key")]
        if issues:
            for issue in issues:
                print(f"[NexusFlow] CONFIG WARNING: {issue}")
        else:
            if configured:
                print(f"[NexusFlow] Providers ready: {', '.join(configured)}")
            else:
                print("[NexusFlow] No API keys configured yet — add one in Settings -> API Providers.")
    except Exception as e:
        print(f"[NexusFlow] Provider config validation failed: {e}")
    # Start folder watcher (monitors mounted local folders)
    try:
        from tools.folder_watcher import start_folder_watcher
        start_folder_watcher()
    except Exception as e:
        print(f"[server] FolderWatcher start failed: {e}")
    # Clean old swarm dirs
    try:
        import shutil, time as _t
        swarm_root = WORK_DB / "swarm"
        if swarm_root.exists():
            cutoff = _t.time() - SWARM_DIR_MAX_AGE
            for d in swarm_root.iterdir():
                if d.is_dir() and d.stat().st_mtime < cutoff:
                    shutil.rmtree(d, ignore_errors=True)
    except Exception:
        pass
    yield
    flush_conversations()


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(title="NexusFlow", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    # allow_origins=["*"] combined with allow_credentials=True is rejected by all
    # compliant browsers (CORS spec forbids wildcard + credentials).
    # Use explicit localhost origins for the default dev setup.
    # Operators deploying to a domain should override via NEXUS_CORS_ORIGINS env var.
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)

# ── Register route modules ────────────────────────────────────────────────────
from app.routes.settings_api import router as settings_router
from app.routes.search_api    import router as search_router
from app.routes.mcp_api      import router as mcp_router
from app.routes.skills_api   import router as skills_router
from app.routes.toolset_api  import router as toolset_router

app.include_router(settings_router)
app.include_router(search_router)
app.include_router(mcp_router)
app.include_router(skills_router)
app.include_router(toolset_router)


# ── Conversation management ───────────────────────────────────────────────────

class CreateConvRequest(BaseModel):
    title: str = "新对话"
    id:    str = ""

class UpdateConvRequest(BaseModel):
    title: str


@app.get("/api/conversations")
async def list_convs():
    convs = get_conversations()
    return {"conversations": sorted(convs.values(),
            key=lambda c: c.get("updated_at", 0), reverse=True)}


@app.post("/api/conversations")
async def create_conv(req: CreateConvRequest):
    convs = get_conversations()
    cid = req.id or str(uuid.uuid4())
    now = time.time()
    convs[cid] = {"id": cid, "title": req.title,
                  "created_at": now, "updated_at": now, "message_count": 0}
    save_conversations()
    return convs[cid]


@app.patch("/api/conversations/{cid}")
async def update_conv(cid: str, req: UpdateConvRequest):
    convs = get_conversations()
    if cid not in convs:
        raise HTTPException(404, "Conversation not found")
    convs[cid]["title"] = req.title
    convs[cid]["updated_at"] = time.time()
    save_conversations()
    return convs[cid]


@app.delete("/api/conversations/{cid}")
async def delete_conv(cid: str):
    convs = get_conversations()
    convs.pop(cid, None)
    delete_history(cid)
    save_conversations(force=True)
    return {"ok": True}


# ── Models list ───────────────────────────────────────────────────────────────


# ── Known model catalog per provider ─────────────────────────────────────────
# When a provider has an API key configured, these models are surfaced in
# the /api/models endpoint so users can pick them in 模型分配 without having
# to remember (or type) the exact API model names.
_PROVIDER_MODEL_CATALOG: dict = {
    # ── OpenAI ────────────────────────────────────────────────────────────
    # Updated March 2026: GPT-5.x is the current flagship family.
    # GPT-4.1 family (April 2025) replaces GPT-4-turbo for coding/long-context.
    # o4-mini / o3 are the current reasoning models; o3-pro for extended compute.
    "openai": [
        # GPT-5 family (2025-2026) — current flagship
        "gpt-5.4",
        "gpt-5.2",
        "gpt-5",
        "gpt-5-mini",
        # GPT-4.1 family (April 2025) — 1M token context, best for coding
        "gpt-4.1",
        "gpt-4.1-mini",
        "gpt-4.1-nano",
        # GPT-4o family — multimodal, still widely supported
        "gpt-4o",
        "gpt-4o-mini",
        "chatgpt-4o-latest",          # auto-updated alias → latest 4o snapshot
        # o-series reasoning (current)
        "o4-mini",
        "o3",
        "o3-pro",
        # o1 (previous gen reasoning — still available)
        "o1",
        "o1-mini",
        # Legacy (still callable but superseded)
        "gpt-4-turbo",
        "gpt-4",
        "gpt-3.5-turbo",
    ],
    # ── Anthropic ─────────────────────────────────────────────────────────
    # Updated March 2026: Claude 4.6 family is current. Claude 3 Opus retired Jan 2026.
    # claude-3-7-sonnet has extended thinking and is still widely used.
    "anthropic": [
        # Claude 4.6 (Feb 2026) — current latest
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        # Claude 4.5 (Nov 2025) — previous gen, still strong
        "claude-opus-4-5-20251101",
        "claude-sonnet-4-5-20251022",
        "claude-haiku-4-5-20251001",
        # Claude 3.7 (Feb 2025) — extended thinking model
        "claude-3-7-sonnet-20250219",
        # Claude 3.5 (2024) — still usable
        "claude-3-5-sonnet-20241022",
        "claude-3-5-haiku-20241022",
        # Claude 3 Haiku — lowest cost option still alive
        "claude-3-haiku-20240307",
    ],
    # ── DeepSeek ──────────────────────────────────────────────────────────
    # Official API only has TWO model IDs.  All other names (v3, R1, coder…)
    # are retired and return HTTP 410 Gone.
    "deepseek": [
        "deepseek-chat",       # DeepSeek-V3 — fast, cheap, general use
        "deepseek-reasoner",   # DeepSeek-R1 — chain-of-thought, 64K output
    ],
    # ── Moonshot / Kimi (Z.ai) ────────────────────────────────────────────
    # Kimi K2 series is the current flagship. moonshot-v1-* are still active.
    "moonshot": [
        "kimi-k2-0711-preview",    # Kimi-K2 — top-tier (June 2025+)
        "kimi-k1.5-32k",           # Extended thinking
        "moonshot-v1-8k",
        "moonshot-v1-32k",
        "moonshot-v1-128k",
    ],
    # ── GLM / Z.ai (Zhipu AI) ─────────────────────────────────────────────
    # Company rebranded from Zhipu AI → Z.ai in 2025.
    # API endpoint: https://open.bigmodel.cn/api/paas/v4
    # GLM-4.x series uses dot-notation IDs on the new API.
    # glm-z1-* = reasoning models (no temperature).
    "glm": [
        # Current flagship (2025-2026)
        "glm-5",               # Latest flagship (early 2026)
        "glm-4.7",             # Coding & agent focused (Jan 2026)
        "glm-4.6",             # 355B MoE, MIT license (Sep 2025)
        "glm-4.5",             # GLM-4.5 (Jul 2025)
        "glm-4.5-air",         # Lightweight 4.5
        # GLM-4 classic series (still supported, well-tested)
        "glm-4-plus",          # Latest GLM-4 Plus
        "glm-4",               # Standard GLM-4
        "glm-4-air",           # Fast/cheap GLM-4
        "glm-4-flash",         # Ultra-fast, free tier
        "glm-4-long",          # 1M token context
        # GLM-Z1 reasoning models (no temperature param)
        "glm-z1-air",
        "glm-z1-flash",
        "glm-z1-rumination",   # Deep reasoning
    ],
    # ── Google Gemini ─────────────────────────────────────────────────────
    # Updated March 2026:
    #   - gemini-3-pro-preview SHUT DOWN March 9, 2026 → use gemini-3.1-pro-preview
    #   - gemini-2.0-flash retiring June 1, 2026
    #   - Gemini 1.5 and 1.0 fully retired (404 errors)
    "google": [
        # Gemini 3.x (2026) — latest
        "gemini-3.1-pro-preview",          # Replaces gemini-3-pro-preview (shut down)
        "gemini-3.1-flash-lite-preview",   # Cost-efficient Gemini 3.1
        "gemini-3-flash-preview",          # Fast Gemini 3 (still active)
        # Gemini 2.5 (stable, 2025)
        "gemini-2.5-pro",                  # Stable, adaptive thinking, 1M ctx
        "gemini-2.5-flash",                # Fast + capable, 1M ctx
        "gemini-2.5-flash-lite",           # High-volume, cost-efficient
        # Gemini 2.0 (retiring June 2026 — warn users)
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
    ],
    # ── Groq (fast open-source inference) ────────────────────────────────
    "groq": [
        "llama-3.3-70b-versatile",
        "llama-3.1-70b-versatile",
        "llama-3.1-8b-instant",
        "mixtral-8x7b-32768",
        "gemma2-9b-it",
        "deepseek-r1-distill-llama-70b",
    ],
    # ── Mistral ───────────────────────────────────────────────────────────
    "mistral": [
        "mistral-large-latest",
        "mistral-medium-latest",
        "mistral-small-latest",
        "codestral-latest",
        "open-mistral-nemo",
    ],
    # ── Together AI ───────────────────────────────────────────────────────
    "together": [
        "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "meta-llama/Llama-3.1-8B-Instruct-Turbo",
        "Qwen/Qwen2.5-72B-Instruct-Turbo",
        "deepseek-ai/DeepSeek-V3",
        "mistralai/Mixtral-8x22B-Instruct-v0.1",
    ],
    # ── OpenRouter (aggregator) ───────────────────────────────────────────
    "openrouter": [
        "openai/gpt-4.1",
        "openai/gpt-4o",
        "anthropic/claude-opus-4-6",
        "anthropic/claude-sonnet-4-6",
        "deepseek/deepseek-chat",
        "google/gemini-2.5-pro",
        "google/gemini-3.1-pro-preview",
        "meta-llama/llama-3.3-70b-instruct",
        "qwen/qwen-2.5-72b-instruct",
    ],
    # ── Proxy / custom endpoint ───────────────────────────────────────────
    "proxy": [
        "gpt-4o",
        "gpt-4.1",
        "deepseek-chat",
        "deepseek-reasoner",
        "claude-opus-4-6",
        "claude-sonnet-4-6",
        "gemini-2.5-pro",
        "glm-4.7",
    ],
}
@app.get("/api/models")
async def get_models(refresh: bool = False):
    """
    Return full model list for the current api_config.json.

    Strategy (merged, de-duplicated):
      1. Static catalog  — hardcoded official names per provider (instant, always shown)
      2. Live /models probe — calls base_url/models for each provider with an api_key
         (OpenAI-compatible endpoint, timeout 4s per provider, runs in parallel)
         Providers that don't support /models (Anthropic, Google) are skipped gracefully.

    Pass ?refresh=true to bust the 60-second cache.
    """
    global _models_cache, _models_cache_ts
    now = time.time()
    if not refresh and _models_cache and now - _models_cache_ts < MODELS_CACHE_TTL:
        return {**_models_cache, "cached": True}

    from config.provider import load_api_config
    cfg       = load_api_config()
    routing   = cfg.get("model_routing", {})
    providers = cfg.get("providers", {})

    all_models: set = set(routing.keys())
    by_provider: dict = {}

    active_providers = {n for n, p in providers.items() if p.get("api_key")}

    # ── Step 1: static catalog for every active provider ─────────────────
    for pname in active_providers:
        cat = _PROVIDER_MODEL_CATALOG.get(pname, [])
        if cat:
            by_provider.setdefault(pname, [])
            existing = set(by_provider[pname])
            by_provider[pname] = list(by_provider[pname]) + [m for m in cat if m not in existing]
            all_models.update(cat)

    # ── Step 2: live /models probe (parallel, non-blocking) ───────────────
    async def _probe(pname: str, p: dict):
        """Call provider's /models endpoint; return (pname, [model_ids])."""
        key = (p.get("api_key") or "").strip()
        url = (p.get("base_url") or "").rstrip("/")
        if not key or not url:
            return pname, []
        # Anthropic and Google use incompatible /models auth — skip live probe
        if any(h in url for h in ("anthropic.com", "googleapis.com", "generativelanguage")):
            return pname, []
        # Build models URL — same regex logic as the test endpoint so GLM,
        # Moonshot, and any other non-standard base URLs are handled correctly.
        import re as _re
        _vm = _re.search(r"(/v\d+[a-z]*(?:/[^/]+)*)$", url)
        if _vm:
            models_url = url + "/models"
        elif _re.search(r"/v\d+[a-z]*/", url):
            _m2 = _re.search(r"(/v\d+[a-z]*)/", url)
            models_url = url[:_m2.end(1)] + "/models"
        else:
            models_url = url + "/v1/models"
        headers = {"Authorization": f"Bearer {key}"}
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.get(models_url, headers=headers)
            if r.status_code == 200:
                data = r.json()
                ids = []
                if isinstance(data.get("data"), list):
                    ids = [m["id"] for m in data["data"] if isinstance(m.get("id"), str)]
                elif isinstance(data.get("models"), list):
                    ids = [m if isinstance(m, str) else m.get("id", "")
                           for m in data["models"] if m]
                return pname, [i for i in ids if i]
        except Exception:
            pass
        return pname, []

    probe_tasks = [_probe(n, p) for n, p in providers.items() if p.get("api_key")]
    live_results = await asyncio.gather(*probe_tasks)

    routing_dirty = False
    for pname, ids in live_results:
        if ids:
            by_provider.setdefault(pname, [])
            existing = set(by_provider[pname])
            # Live models go first (more authoritative), then static catalog
            new_ids = [m for m in ids if m not in existing]
            by_provider[pname] = new_ids + by_provider[pname]
            all_models.update(ids)
            # Write live IDs into routing so sidebar picks them up on next save
            for mid in ids:
                if mid not in routing:
                    routing[mid] = pname
                    routing_dirty = True

    # Persist any newly discovered model→provider mappings
    if routing_dirty:
        try:
            from config.provider import save_api_config
            cfg["model_routing"] = routing
            save_api_config(cfg)
        except Exception:
            pass

    # ── Step 3: add routing keys to each provider group ───────────────────
    for model, pname in routing.items():
        if pname in active_providers:
            by_provider.setdefault(pname, [])
            if model not in by_provider[pname]:
                by_provider[pname].append(model)

    # ── Step 4: unrouted = live/catalog models with no routing entry ───────
    unrouted = sorted(m for m in all_models if m not in routing)

    # ── Step 5: emergency fallback ─────────────────────────────────────────
    if not all_models:
        fallback = {
            "deepseek-chat", "deepseek-reasoner",
            "gpt-4o", "gpt-4o-mini",
            "claude-sonnet-4-6", "gemini-2.0-flash",
        }
        all_models = fallback
        unrouted   = sorted(fallback)

    result = {
        "models":      sorted(all_models),
        "routing":     routing,
        "by_provider": by_provider,
        "unrouted":    unrouted,
        "catalog":     {p: _PROVIDER_MODEL_CATALOG.get(p, []) for p in active_providers},
    }
    _models_cache    = result
    _models_cache_ts = now
    return {**result, "cached": False}


# ── Agent registry — live view of all agents across all sessions ──────────────

@app.get("/api/agents/status")
async def agents_status():
    """
    Returns a live snapshot of all agent sessions and their tasks.
    Polled by the frontend AgentMonitor panel every 2 seconds.
    """
    try:
        from task.registry import get_registry
        return get_registry().snapshot()
    except Exception as e:
        return {"agents": [], "active_tasks": [], "recent_tasks": [],
                "counts": {"sessions": 0, "active_tasks": 0, "idle_sessions": 0},
                "error": str(e), "ts": time.time()}


@app.get("/api/agents/task/{task_id}")
async def get_agent_task(task_id: str):
    """Fetch detail for a single task by ID."""
    try:
        from task.registry import get_registry
        task = get_registry().get_task(task_id)
        if not task:
            raise HTTPException(404, "Task not found")
        return task
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/skills/booster-meta")
async def booster_skill_meta():
    """
    Returns metadata about the nexus-agent-booster skill.
    Used by the frontend Boost toggle to confirm the skill exists and show its description.
    """
    try:
        from skills.manager import get_skills_manager
        mgr  = get_skills_manager()
        skill = mgr.get_skill("nexus-agent-booster")
        if skill:
            return {
                "available": True,
                "name": skill.name,
                "description": skill.description,
            }
        return {"available": False}
    except Exception:
        return {"available": False}


@app.get("/api/agents/config")
async def agents_config():
    """
    Return all agent system prompts and model assignments.
    Used by the Settings → Agents tab in the frontend.
    """
    import modes.agent.config as _ac
    import modes.swarm.config as _sc
    try:
        from modes.agent.prompts import workers_system_prompt_code, workers_system_prompt_skill
        worker_prompt = workers_system_prompt_code
    except Exception:
        worker_prompt = ""
    try:
        from core.planner import _PLANNER_SYSTEM, _CRITIC_SYSTEM
        planner_prompt = _PLANNER_SYSTEM
        critic_prompt  = _CRITIC_SYSTEM
    except Exception:
        planner_prompt = critic_prompt = ""
    try:
        from core.prompts import manager_system_prompt
        mgr_prompt = manager_system_prompt
    except Exception:
        mgr_prompt = ""
    # Coordinator prompt lives in executor
    try:
        from modes.agent.executor import run_agent_system
        import inspect
        src = inspect.getsource(run_agent_system)
        import re as _re
        m = _re.search(r'system_prompt = f"""(.*?)"""', src, _re.DOTALL)
        coord_prompt = m.group(1).strip() if m else "(see modes/agent/executor.py)"
    except Exception:
        coord_prompt = "(see modes/agent/executor.py)"

    return {
        "models": {
            "coordinator": _ac.COORDINATOR_MODEL,
            "manager":     _ac.MANAGER_MODEL,
            "worker":      _ac.WORKER_MODEL,
            "planner":     _ac.PLANNER_MODEL,
            "critic":      getattr(_ac, "CRITIC_MODEL", _ac.PLANNER_MODEL),
            "swarm_planner": _sc.PLANNER_MODEL,
            "swarm_worker":  _sc.WORKER_MODEL,
        },
        "agents": {
            "coordinator": {
                "name":        "Coordinator Agent",
                "icon":        "🧭",
                "role":        "Top-level task router. Decides whether to answer directly, delegate to a single Worker, or orchestrate via a Manager. Receives the user message plus full conversation history.",
                "workflow":    ["Receive user message + history", "Route: direct reply / Worker / Manager", "Aggregate result", "Emit final response"],
                "system_prompt": coord_prompt,
                "model_key":   "coordinator",
            },
            "manager": {
                "name":        "Manager Agent",
                "icon":        "📋",
                "role":        "Orchestrates multi-step tasks via a structured Todo List. Creates subtasks, dispatches Workers, handles retries, and generates a final summary.",
                "workflow":    ["create_todo_list() — plan all sub-tasks", "get_next_pending_task() — pick next task", "execute_task_with_worker() — delegate", "mark_task_complete / mark_task_failed", "Loop until done → get_final_summary()"],
                "system_prompt": mgr_prompt,
                "model_key":   "manager",
            },
            "worker": {
                "name":        "Worker Agent",
                "icon":        "⚙️",
                "role":        "Executes a single atomic task. Has access to 16+ tools (files, code execution, web search, MCP). Searches the toolset library before writing new code.",
                "workflow":    ["Receive task + context", "search_toolset() — find reusable code", "Execute: run_command / write_file / fetch_webpage / …", "save_to_toolset() — persist new tools", "Return result"],
                "system_prompt": worker_prompt,
                "model_key":   "worker",
            },
            "planner": {
                "name":        "Planner Agent",
                "icon":        "🧠",
                "role":        "Analyzes user requests and produces a structured DAG execution plan (JSON). Works with the Critic to iteratively refine the plan until confidence ≥ 0.70.",
                "workflow":    ["Analyze user request", "Generate DAG plan (JSON)", "Send to Critic for review", "If score < 0.70: replan with feedback (max 2×)", "Emit plan_ready event"],
                "system_prompt": planner_prompt,
                "model_key":   "planner",
            },
            "critic": {
                "name":        "Critic Agent",
                "icon":        "🔍",
                "role":        "Reviews the Planner's output for completeness, feasibility, and DAG validity. Scores 0–1 and provides structured feedback for replanning.",
                "workflow":    ["Receive plan from Planner", "Evaluate: completeness / feasibility / DAG validity", "Score 0.0–1.0", "Provide feedback JSON", "If score ≥ 0.70: approve; else → replan"],
                "system_prompt": critic_prompt,
                "model_key":   "critic",
            },
        }
    }


# ── System status + GC ────────────────────────────────────────────────────────

@app.get("/api/system/status")
async def system_status():
    from app.store import HIST_DIR
    hist_files = sum(1 for _ in HIST_DIR.rglob("*.pkl")) if HIST_DIR.exists() else 0
    hist_bytes = sum(f.stat().st_size for f in HIST_DIR.rglob("*.pkl")) if HIST_DIR.exists() else 0
    swarm_dirs = sum(1 for d in (WORK_DB/"swarm").iterdir() if d.is_dir()) \
                 if (WORK_DB/"swarm").exists() else 0
    convs = get_conversations()
    models_age = round(time.time() - _models_cache_ts, 1) if _models_cache_ts else None
    return {
        "active_ws_sessions": len(active_websockets),
        "running_agents":     len(sessions),
        "running_chats":      len(chat_sessions),
        "running_skills":     len(skill_sessions),
        "conversations":      len(convs),
        "history_files":      hist_files,
        "history_bytes":      hist_bytes,
        "swarm_session_dirs": swarm_dirs,
        "models_cache_age_s": models_age,
        "limits": {
            "max_conversations":   MAX_CONVERSATIONS,
            "max_history_msgs":    MAX_HISTORY_MSGS,
            "event_queue_maxsize": EVENT_QUEUE_MAXSIZE,
        },
    }


@app.post("/api/system/gc")
async def system_gc():
    global _models_cache_ts
    import shutil
    convs = get_conversations()

    # Prune conversations
    before = len(convs)
    if before > MAX_CONVERSATIONS:
        ids = sorted(convs, key=lambda c: convs[c].get("updated_at", 0), reverse=True)
        for cid in ids[MAX_CONVERSATIONS:]:
            convs.pop(cid, None); delete_history(cid)

    # Orphaned history dirs
    from app.store import HIST_DIR
    orphaned = 0
    if HIST_DIR.exists():
        for d in HIST_DIR.iterdir():
            if d.is_dir() and d.name not in convs:
                shutil.rmtree(d, ignore_errors=True); orphaned += 1

    # Old swarm dirs
    swarm_root = WORK_DB / "swarm"
    old_swarm  = 0
    if swarm_root.exists():
        cutoff = time.time() - SWARM_DIR_MAX_AGE
        for d in swarm_root.iterdir():
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True); old_swarm += 1

    flush_conversations()
    _models_cache_ts = 0.0
    return {"ok": True, "pruned_convs": max(0, before - len(convs)),
            "orphaned_hist": orphaned, "old_swarm": old_swarm}


@app.post("/api/config/reload")
async def reload_config():
    """Reload api_config.json and broadcast config_reloaded to all sessions."""
    global _models_cache_ts
    _models_cache_ts = 0.0
    from config.provider import load_api_config
    cfg = load_api_config()
    configured = [n for n, p in cfg.get("providers", {}).items() if p.get("api_key")]
    payload = {"event": "config_reloaded", "configured": configured,
               "provider_count": len(cfg.get("providers", {}))}
    sent = 0
    for ws in list(active_websockets.values()):
        try:
            await ws.send_json(payload); sent += 1
        except Exception:
            pass
    return {"ok": True, "sessions_notified": sent, "configured": configured}


# ── Tools List (aggregated for ToolsPanel) ────────────────────────────────────

@app.get("/api/tools/list")
async def list_all_tools():
    """
    Aggregated tool list for the ToolsPanel drawer.
    Returns tools grouped by source: built_in, mcp, skills, toolset.
    Expected by frontend ToolsPanel.jsx at /api/tools/list.
    """
    built_in_tools = []
    mcp_tools      = []
    skill_tools    = []
    toolset_tools  = []

    # ── Built-in worker tools ────────────────────────────────────────────────
    try:
        import inspect
        from tools import worker_tools as _wt
        _BUILTIN_NAMES = {
            "list_files", "read_file", "write_file", "append_to_file",
            "delete_file", "create_directory", "delete_directory",
            "search_in_files", "search_web", "fetch_webpage", "run_command",
            "execute_file", "generate_image", "read_uploaded_file",
            "list_uploaded_files", "ask_user",
        }
        for name in _BUILTIN_NAMES:
            fn = getattr(_wt, name, None)
            if fn is None or not callable(fn):
                continue
            doc  = inspect.getdoc(fn) or ""
            sig  = inspect.signature(fn)
            params = []
            for pname, p in sig.parameters.items():
                if pname in ("self",):
                    continue
                params.append({
                    "name": pname,
                    "type": str(p.annotation) if p.annotation != inspect.Parameter.empty else "any",
                    "required": p.default is inspect.Parameter.empty,
                    "default": None if p.default is inspect.Parameter.empty else repr(p.default),
                })
            built_in_tools.append({
                "id": f"builtin_{name}", "name": name,
                "description": doc.split("\n")[0][:120] if doc else "",
                "full_doc": doc[:600] if doc else "",
                "params": params, "source": "built_in",
                "tags": [], "use_count": 0, "language": "python", "quality": None,
            })
    except Exception as e:
        built_in_tools = [{"id": "builtin_error", "name": f"加载失败: {e}",
                           "description": str(e), "source": "built_in",
                           "params": [], "tags": [], "use_count": 0}]

    # ── MCP tools ────────────────────────────────────────────────────────────
    try:
        from mcp.client import load_mcp_tools
        for fn in (load_mcp_tools() or []):
            import inspect as _ins
            name = getattr(fn, "__name__", str(fn))
            doc  = _ins.getdoc(fn) or getattr(fn, "__doc__", "") or ""
            mcp_tools.append({
                "id": f"mcp_{name}", "name": name,
                "description": doc.split("\n")[0][:120] if doc else "",
                "full_doc": doc[:400] if doc else "",
                "params": [], "source": "mcp",
                "tags": [], "use_count": 0, "language": "python", "quality": None,
            })
    except Exception:
        pass

    # ── Skills ───────────────────────────────────────────────────────────────
    try:
        from skills.manager import get_skills_manager
        mgr = get_skills_manager()
        for skill in mgr.get_all_metadata():
            skill_tools.append({
                "id": f"skill_{skill.name}", "name": skill.name,
                "description": skill.description[:120] if skill.description else "",
                "full_doc": skill.description[:600] if skill.description else "",
                "params": [], "source": "skill",
                "tags": list(getattr(skill, "tags", [])),
                "use_count": 0, "language": "markdown", "quality": None,
            })
    except Exception:
        pass

    # ── Toolset (user-accumulated code tools) ─────────────────────────────────
    try:
        from toolset.manager import get_toolset_manager
        tm = get_toolset_manager()
        for t in tm.get_all_tools():
            d = t.to_dict() if hasattr(t, "to_dict") else {}
            toolset_tools.append({
                "id": d.get("id", f"ts_{d.get('name','')}"),
                "name": d.get("name", ""),
                "description": d.get("description", "")[:120],
                "full_doc": d.get("code", "")[:600],
                "params": d.get("params", []),
                "source": "toolset",
                "tags": d.get("tags", []),
                "use_count": d.get("use_count", 0),
                "language": d.get("language", "python"),
                "quality": d.get("quality_score"),
            })
    except Exception:
        pass

    total = len(built_in_tools) + len(mcp_tools) + len(skill_tools) + len(toolset_tools)
    return {
        "built_in": built_in_tools,
        "mcp":      mcp_tools,
        "skills":   skill_tools,
        "toolset":  toolset_tools,
        "counts": {
            "total":    total,
            "built_in": len(built_in_tools),
            "mcp":      len(mcp_tools),
            "skills":   len(skill_tools),
            "toolset":  len(toolset_tools),
        },
    }



@app.get("/api/toolspace")
async def list_toolspace():
    """
    Returns a structured file tree for the WorkDatabase.
    Each folder gets display metadata (label, date, stats).
    Files carry type classification for the UI filter tabs.
    """
    import re as _re
    import datetime as _dt

    SKIP_DIRS  = {"projects", "uploads", ".git", "__pycache__"}
    SKIP_FILES = {".DS_Store", "task_intro.json", "__init__.py"}

    # File type classifier
    TYPE_MAP = {
        "code":  {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css",
                   ".sh", ".bat", ".c", ".cpp", ".java", ".go", ".rs"},
        "data":  {".csv", ".xlsx", ".xls", ".json", ".jsonl", ".parquet", ".db", ".sqlite"},
        "doc":   {".pdf", ".docx", ".doc", ".md", ".txt", ".rst", ".rtf"},
        "image": {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico"},
        "archive": {".zip", ".tar", ".gz", ".bz2", ".7z"},
    }
    def classify(ext):
        for t, exts in TYPE_MAP.items():
            if ext in exts: return t
        return "other"

    # Parse folder names like  task_name__MMDD_HHmmss__sid  or  task_name__timestamp
    _TS_PATTERN = _re.compile(r"__(\d{4}_\d{6}|\d{10,13})(__[a-z0-9]{1,8})?.*$")

    def folder_display_name(raw):
        """Strip timestamp/session suffix; title-case the rest."""
        clean = _TS_PATTERN.sub("", raw).rstrip("_- ")
        return clean.replace("_", " ").strip() or raw

    def folder_date(raw, fallback_mtime):
        # Match pattern: __MMDD_HHmmss or __unix_ts
        _FD = _re.compile(r"__(\d{4}_\d{6}|\d{10,13})")
        m = _FD.search(raw)
        if m:
            ts_str = m.group(1)
            try:
                if len(ts_str) >= 10 and ts_str.isdigit():
                    return float(ts_str[:10])
                if "_" in ts_str:
                    # MMDD_HHmmss — use current year
                    year = _dt.datetime.now().year
                    return _dt.datetime.strptime(f"{year}{ts_str}", "%Y%m%d_%H%M%S").timestamp()
            except Exception:
                pass
        return fallback_mtime

    if not WORK_DB.exists():
        return {"folders": [], "uploads": [], "stats": {"total_files": 0, "total_size": 0}}

    folders = []
    total_files = 0
    total_size  = 0

    for d in sorted(WORK_DB.iterdir(), key=lambda x: -x.stat().st_mtime):
        if not d.is_dir() or d.name in SKIP_DIRS or d.name.startswith("."):
            continue
        folder_files = []
        for p in sorted(d.rglob("*"), key=lambda x: -x.stat().st_mtime if x.is_file() else 0):
            if not p.is_file(): continue
            if p.name in SKIP_FILES or p.name.startswith("."): continue
            ext = p.suffix.lower()
            try:
                rel = str(p.relative_to(WORK_DB))
                folder_files.append({
                    "id":       rel,
                    "name":     p.name,
                    "path":     rel,
                    "size":     p.stat().st_size,
                    "modified": p.stat().st_mtime,
                    "ext":      ext,
                    "type":     classify(ext),
                    "subfolder": str(p.relative_to(d).parent) if str(p.relative_to(d).parent) != "." else "",
                })
                total_files += 1
                total_size  += p.stat().st_size
            except Exception:
                pass

        if not folder_files:
            continue

        mtime = d.stat().st_mtime
        folders.append({
            "id":       d.name,
            "label":    folder_display_name(d.name),
            "raw_name": d.name,
            "date":     folder_date(d.name, mtime),
            "mtime":    mtime,
            "files":    folder_files,
            "file_count": len(folder_files),
            "total_size": sum(f["size"] for f in folder_files),
            "types":    list({f["type"] for f in folder_files}),
        })

    # Uploads
    uploads = []
    if UPLOADS_DIR.exists():
        for p in sorted(UPLOADS_DIR.iterdir(), key=lambda x: -x.stat().st_mtime):
            if p.is_file() and not p.name.startswith("."):
                ext = p.suffix.lower()
                uploads.append({
                    "id":       f"uploads/{p.name}",
                    "name":     p.name,
                    "path":     f"uploads/{p.name}",
                    "size":     p.stat().st_size,
                    "modified": p.stat().st_mtime,
                    "ext":      ext,
                    "type":     classify(ext),
                })

    return {
        "folders": folders,
        "uploads": uploads,
        "stats": {
            "total_files": total_files,
            "total_size":  total_size,
            "folder_count": len(folders),
        },
    }


@app.get("/api/toolspace/download")
async def download_toolspace_file(path: str):
    target = (WORK_DB / path).resolve()
    if not str(target).startswith(str(WORK_DB.resolve())):
        raise HTTPException(400, "Invalid path")
    if not target.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(str(target), filename=target.name)

@app.delete("/api/toolspace/file")
async def delete_toolspace_file(path: str):
    target = (WORK_DB / path).resolve()
    if not str(target).startswith(str(WORK_DB.resolve())):
        raise HTTPException(400, "Invalid path")
    if target.exists():
        target.unlink()
    return {"ok": True}


@app.delete("/api/toolspace/folder/{folder_name}")
async def delete_toolspace_folder(folder_name: str):
    import shutil as _shutil
    target = (WORK_DB / folder_name).resolve()
    if not str(target).startswith(str(WORK_DB.resolve())):
        raise HTTPException(400, "Invalid path")
    if target.exists() and target.is_dir():
        _shutil.rmtree(target)
    return {"ok": True}




# ── File Upload ───────────────────────────────────────────────────────────────

# ── Security constants ────────────────────────────────────────────────────────
MAX_UPLOAD_BYTES   = 200 * 1024 * 1024   # 200 MB per file hard limit
UPLOAD_RATE_TOKENS: dict = {}            # naive per-session upload tracking

# Blocked SSRF ranges (populated once at startup)
import ipaddress as _ipaddress
_SSRF_BLOCKED = [
    _ipaddress.ip_network("10.0.0.0/8"),
    _ipaddress.ip_network("172.16.0.0/12"),
    _ipaddress.ip_network("192.168.0.0/16"),
    _ipaddress.ip_network("127.0.0.0/8"),
    _ipaddress.ip_network("::1/128"),
    _ipaddress.ip_network("169.254.0.0/16"),  # link-local
]

def _is_safe_url(url: str) -> bool:
    """Block SSRF by rejecting internal/private IP targets."""
    try:
        import socket
        from urllib.parse import urlparse
        host = urlparse(url).hostname
        if not host:
            return False
        ip = _ipaddress.ip_address(socket.gethostbyname(host))
        return not any(ip in b for b in _SSRF_BLOCKED)
    except Exception:
        return True   # DNS failure ≠ blocked; let httpx handle it


@app.post("/api/upload")
async def upload_files(files: list[UploadFile] = File(...)):
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        # Enforce max file size
        content_peek = await f.read()
        if len(content_peek) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"文件 {f.filename!r} 超过 200MB 上传限制")
        await f.seek(0)
        safe = "".join(c if c.isalnum() or c in "._- " else "_"
                       for c in (Path(f.filename).name if f.filename else "unnamed"))
        target = UPLOADS_DIR / safe
        if target.exists():
            stem, suf = target.stem, target.suffix
            for i in range(1, 1000):
                target = UPLOADS_DIR / f"{stem}_{i}{suf}"
                if not target.exists():
                    break
        content = content_peek   # already read above
        target.write_bytes(content)
        saved.append({"name": target.name, "size": len(content),
                      "path": str(target.relative_to(WORK_DB))})
    return {"uploaded": saved}


@app.get("/api/uploads")
async def list_uploads():
    if not UPLOADS_DIR.exists():
        return {"files": []}
    files = [
        {"name": p.name, "size": p.stat().st_size,
         "modified": p.stat().st_mtime, "ext": p.suffix.lower()}
        for p in sorted(UPLOADS_DIR.iterdir(), key=lambda x: -x.stat().st_mtime)
        if p.is_file()
    ]
    return {"files": files}


@app.delete("/api/uploads/{filename}")
async def delete_upload(filename: str):
    target = (UPLOADS_DIR / filename).resolve()
    if not str(target).startswith(str(UPLOADS_DIR.resolve())):
        raise HTTPException(400, "Invalid path")
    if target.exists():
        target.unlink()
    return {"ok": True}


# ── Local folder mount ───────────────────────────────────────────────────────

class FolderMountRequest(BaseModel):
    folder_path: str
    alias: str = ""          # optional display name

@app.post("/api/uploads/mount-folder")
async def mount_local_folder(req: FolderMountRequest):
    """
    Register a local folder so its files are visible to agents without copying.
    Creates symlinks (or copies on Windows) into WorkDatabase/uploads/<alias>/.
    Security: path must exist and not escape to sensitive system dirs.
    """
    import shutil, platform
    src = Path(req.folder_path).resolve()
    if not src.exists() or not src.is_dir():
        raise HTTPException(400, f"目录不存在或不是文件夹：{src}")
    # Block dangerous paths
    BLOCKED = [Path("/etc"), Path("/sys"), Path("/proc"), Path("/dev"),
               Path(str(Path.home()) + "/.ssh"), Path(str(Path.home()) + "/.aws")]
    for b in BLOCKED:
        try:
            if src == b or src.is_relative_to(b):
                raise HTTPException(403, f"禁止挂载系统目录：{b}")
        except AttributeError:
            if str(src).startswith(str(b)):
                raise HTTPException(403, f"禁止挂载系统目录：{b}")

    alias = req.alias.strip() or src.name
    safe_alias = "".join(c if c.isalnum() or c in "._-" else "_" for c in alias)[:40]
    mount_dir = UPLOADS_DIR / f"__folder__{safe_alias}"
    mount_dir.mkdir(parents=True, exist_ok=True)

    # Create symlinks for each file (non-recursive, one level)
    linked = []
    skipped = []
    for item in sorted(src.iterdir()):
        if item.is_file() and not item.name.startswith('.'):
            target = mount_dir / item.name
            if target.exists() or target.is_symlink():
                target.unlink()
            try:
                if platform.system() == "Windows":
                    shutil.copy2(item, target)
                else:
                    target.symlink_to(item)
                linked.append(item.name)
            except Exception as e:
                skipped.append({"name": item.name, "error": str(e)})

    # Write a manifest file so agents know this is a mounted folder
    manifest = mount_dir / "_FOLDER_MANIFEST.json"
    import json as _json
    manifest.write_text(_json.dumps({
        "source_path": str(src),
        "alias": alias,
        "file_count": len(linked),
        "mounted_at": __import__("time").time(),
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": True,
        "alias": safe_alias,
        "mount_path": str(mount_dir.relative_to(WORK_DB)),
        "files_linked": len(linked),
        "skipped": skipped,
        "folder_name": f"__folder__{safe_alias}",
    }


@app.get("/api/uploads/folders")
async def list_mounted_folders():
    """Return all mounted local folders."""
    import json as _json
    result = []
    if not UPLOADS_DIR.exists():
        return {"folders": []}
    for item in UPLOADS_DIR.iterdir():
        if item.is_dir() and item.name.startswith("__folder__"):
            manifest_f = item / "_FOLDER_MANIFEST.json"
            if manifest_f.exists():
                try:
                    m = _json.loads(manifest_f.read_text(encoding="utf-8"))
                    files = [f.name for f in item.iterdir() if f.is_file() and not f.name.startswith("_")]
                    result.append({**m, "folder_dir": item.name, "current_files": len(files)})
                except Exception:
                    pass
    return {"folders": result}


@app.delete("/api/uploads/folders/{folder_name}")
async def unmount_folder(folder_name: str):
    """Remove a mounted folder (deletes symlinks, not source files)."""
    import shutil
    if not folder_name.startswith("__folder__"):
        raise HTTPException(400, "非法文件夹名称")
    mount_dir = (UPLOADS_DIR / folder_name).resolve()
    if not str(mount_dir).startswith(str(UPLOADS_DIR.resolve())):
        raise HTTPException(400, "路径越界")
    if mount_dir.exists():
        shutil.rmtree(mount_dir)
    return {"ok": True}


# ── Projects ──────────────────────────────────────────────────────────────────

class ProjectCreateRequest(BaseModel):
    model_config = {"protected_namespaces": ()}   # silence "model_" namespace warning
    title: str
    goal: str = ""
    schedule: str = ""
    models_cfg: dict = {}   # renamed from model_config — reserved by Pydantic v2

class ProjectScheduleUpdate(BaseModel):
    schedule: str


@app.get("/api/tasks")
async def list_completed_tasks():
    """Return all auto-saved completed tasks for the Project Platform."""
    try:
        from runtime.project_store import get_project_store
        store = get_project_store()
        tasks = []
        for p in store.list_all():
            if p.status == "completed":
                runs = store.list_runs(p.id)
                tasks.append({**p.to_dict(), "runs": runs})
        return {"tasks": tasks}
    except Exception as e:
        return {"tasks": [], "error": str(e)}


@app.delete("/api/tasks/{pid}")
async def delete_task(pid: str):
    from runtime.project_store import get_project_store
    ok = get_project_store().delete(pid)
    return {"ok": ok}


@app.get("/api/projects")
async def list_projects():
    try:
        from runtime.project_store import get_project_store
        return {"projects": [p.to_dict() for p in get_project_store().list_all()]}
    except Exception as e:
        return {"projects": [], "error": str(e)}


@app.post("/api/projects")
async def create_project(req: ProjectCreateRequest):
    from runtime.project_store import get_project_store
    store = get_project_store()
    p = store.create(title=req.title, goal=req.goal, model_config=req.models_cfg)
    if req.schedule:
        store.update(p.id, schedule=req.schedule)
    return p.to_dict()


@app.get("/api/projects/{pid}")
async def get_project(pid: str):
    from runtime.project_store import get_project_store
    p = get_project_store().get(pid)
    if not p:
        raise HTTPException(404, "Not found")
    return p.to_dict()


@app.post("/api/projects/{pid}/publish")
async def publish_project(pid: str):
    from runtime.project_store import get_project_store
    p = get_project_store().publish(pid)
    if not p:
        raise HTTPException(404, "Not found")
    return p.to_dict()


@app.post("/api/projects/{pid}/pause")
async def pause_project(pid: str):
    from runtime.project_store import get_project_store
    p = get_project_store().pause(pid)
    if not p:
        raise HTTPException(404, "Not found")
    return p.to_dict()


@app.post("/api/projects/{pid}/run")
async def run_project_now(pid: str):
    from runtime.project_runner import ProjectRunner
    asyncio.create_task(ProjectRunner(pid).run())
    return {"ok": True}


@app.patch("/api/projects/{pid}/schedule")
async def update_schedule(pid: str, req: ProjectScheduleUpdate):
    from runtime.project_store import get_project_store
    p = get_project_store().update(pid, schedule=req.schedule)
    if not p:
        raise HTTPException(404, "Not found")
    return p.to_dict()


@app.delete("/api/projects/{pid}")
async def delete_project(pid: str):
    from runtime.project_store import get_project_store
    if not get_project_store().delete(pid):
        raise HTTPException(404, "Not found")
    return {"ok": True}


@app.patch("/api/projects/{pid}/settings")
async def update_project_settings(pid: str, body: dict):
    """Update project metadata: title, goal, schedule, reuse_last_outputs, etc."""
    from runtime.project_store import get_project_store
    allowed = {"title", "goal", "schedule", "model_config", "reuse_last_outputs"}
    kwargs = {k: v for k, v in body.items() if k in allowed}
    p = get_project_store().update(pid, **kwargs)
    if not p:
        raise HTTPException(404, "Not found")
    return p.to_dict()


# ── Run History ───────────────────────────────────────────────────────────────

@app.get("/api/projects/{pid}/runs")
async def list_project_runs(pid: str):
    """Return all past runs for a project with output file listings."""
    from runtime.project_store import get_project_store
    runs = get_project_store().list_runs(pid)
    return {"runs": runs, "total": len(runs)}


@app.get("/api/projects/{pid}/runs/latest-outputs")
async def get_latest_outputs(pid: str):
    """Return output files from the most recent successful run."""
    from runtime.project_store import get_project_store
    files = get_project_store().get_latest_run_outputs(pid)
    return {"files": files}


# ── File Reuse ────────────────────────────────────────────────────────────────

class ReuseRunRequest(BaseModel):
    source_run_id:  str
    file_names:     list = []


@app.post("/api/projects/{pid}/run-with-reuse")
async def run_project_with_reuse(pid: str, req: ReuseRunRequest):
    """Trigger a run that carries forward files from a specific previous run."""
    from runtime.project_runner import ProjectRunner
    runner = ProjectRunner(
        pid,
        reuse_run_id=req.source_run_id,
        reuse_file_names=req.file_names or None,
    )
    asyncio.create_task(runner.run())
    return {"ok": True, "reusing_from": req.source_run_id}


@app.get("/api/projects/{pid}/runs/{run_id}/files/{filepath:path}")
async def download_run_output(pid: str, run_id: str, filepath: str):
    """Download a specific output file from a past run."""
    from pathlib import Path as _P
    _PD = _P(__file__).resolve().parent.parent / "WorkDatabase" / "projects"
    target = (_PD / pid / filepath).resolve()
    if not str(target).startswith(str((_PD / pid).resolve())):
        raise HTTPException(400, "Invalid path")
    if not target.exists() or not target.is_file():
        raise HTTPException(404, "File not found")
    from fastapi.responses import FileResponse as _FR
    return _FR(str(target), filename=target.name)


# ── Build Input Attachments ───────────────────────────────────────────────────

@app.get("/api/projects/{pid}/build-inputs")
async def get_build_inputs(pid: str):
    from runtime.project_store import get_project_store
    return {"files": get_project_store().get_build_inputs(pid)}


@app.post("/api/projects/{pid}/build-inputs")
async def attach_build_input(pid: str, file: UploadFile = File(...)):
    """Attach a file to the project build (available to all future runs)."""
    from runtime.project_store import get_project_store
    import tempfile, os
    try:
        content = await file.read()
        with tempfile.NamedTemporaryFile(delete=False,
             suffix=Path(file.filename).suffix) as tmp:
            tmp.write(content); tmp_path = tmp.name
        rel = get_project_store().attach_build_input(pid, tmp_path, file.filename)
        os.unlink(tmp_path)
        return {"ok": True, "path": rel, "name": file.filename, "size": len(content)}
    except Exception as e:
        raise HTTPException(500, str(e))


@app.delete("/api/projects/{pid}/build-inputs/{filename}")
async def delete_build_input(pid: str, filename: str):
    from pathlib import Path as _P
    _PD = _P(__file__).resolve().parent.parent / "WorkDatabase" / "projects"
    target = (_PD / pid / "build" / "inputs" / filename).resolve()
    if not str(target).startswith(str((_PD / pid).resolve())):
        raise HTTPException(400, "Invalid path")
    if target.exists():
        target.unlink()
    return {"ok": True}


# ── WebSocket ─────────────────────────────────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def ws_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()

    eq   = asyncio.Queue(maxsize=EVENT_QUEUE_MAXSIZE)
    loop = asyncio.get_running_loop()

    agent_bridge  = AgentBridge(session_id,  eq, loop)
    chat_bridge   = ChatBridge(session_id,   eq, loop)
    skill_bridge  = SkillBridge(session_id,  eq, loop)
    swarm_bridge  = SwarmBridge(session_id,  eq, loop)
    ontime_bridge = OnTimeBridge(session_id, eq, loop)

    sessions[session_id]          = agent_bridge
    chat_sessions[session_id]     = chat_bridge
    skill_sessions[session_id]    = skill_bridge
    active_websockets[session_id] = websocket

    # Register with global agent registry + set event loop on bus
    try:
        from task.registry import get_registry
        get_registry().register_session(session_id)
    except Exception:
        pass
    try:
        from task.bus import get_bus
        get_bus().set_loop(loop)
    except Exception:
        pass

    await websocket.send_json({"event": "connected", "session_id": session_id})

    async def drain_with_stop(run_tok: int = 0):
        """Drain the event queue until the running bridge emits its sentinel.

        Each bridge.run() increments a per-bridge token and returns it.
        Sentinels are now {"__done__": token} instead of None.  drain_with_stop()
        only breaks on the token it was given — stale sentinels from a previous
        run (after a timed-out join) are silently discarded.  This is the fix
        for the "new task gets no response after stop" race condition.

        While draining, incoming WS messages are handled:
          - stop / answer / confirm_plan / skip_planning — acted on immediately
          - run / run_swarm / run_chat / run_skill — buffered and returned so
            the outer loop can process them AFTER the drain completes.
        """
        deferred = []

        # ── Persistent WS reader ────────────────────────────────────────────
        # Previous approach: create/cancel a new receive_text() future each loop
        # iteration.  Problem: if the future was cancelled mid-receive the
        # message could be silently dropped from the transport buffer, which
        # caused ask_user answers to go missing and stall the backend.
        # Fix: run one persistent reader coroutine that forwards messages into
        # an asyncio.Queue.  Cancelling a queue.get() never loses data.
        ws_inbox: asyncio.Queue = asyncio.Queue()

        async def _ws_reader():
            try:
                while True:
                    raw = await websocket.receive_text()
                    await ws_inbox.put(raw)
            except Exception:
                pass  # WebSocket closed — stop reading

        reader_task = asyncio.ensure_future(_ws_reader())

        try:
            while True:
                qt = asyncio.ensure_future(eq.get())
                bt = asyncio.ensure_future(ws_inbox.get())
                done, pending = await asyncio.wait([qt, bt],
                                                   return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
                    try:
                        await t
                    except (Exception, asyncio.CancelledError):
                        pass

                if qt in done:
                    try:
                        evt = qt.result()
                    except (Exception, asyncio.CancelledError):
                        break
                    # Generation-token sentinel: break only on OUR run's token.
                    # Discard sentinels from previous runs (join timeout race).
                    if isinstance(evt, dict) and "__done__" in evt:
                        if evt["__done__"] == run_tok:
                            break   # our run finished normally
                        else:
                            continue  # stale sentinel from old thread — discard
                    # Legacy None sentinel: always break (defensive)
                    if evt is None:
                        break
                    try:
                        await websocket.send_json(evt)
                    except Exception:
                        break

                if bt in done:
                    try:
                        raw = bt.result()
                        inc = json.loads(raw)
                    except (Exception, asyncio.CancelledError):
                        continue
                    mt = inc.get("type", "")
                    if mt == "stop":
                        agent_bridge.stop(); skill_bridge.stop()
                        chat_bridge.stop(); swarm_bridge.stop(); ontime_bridge.stop()
                        try:
                            await websocket.send_json({"event": "stopped"})
                        except Exception:
                            pass
                    elif mt == "answer":
                        # Route answers to ALL bridges — any may have a waiting ask_user
                        agent_bridge.provide_answer(inc.get("content", ""))
                        chat_bridge.provide_answer(inc.get("content", ""))
                        skill_bridge.provide_answer(inc.get("content", ""))
                        swarm_bridge.provide_answer(inc.get("content", ""))
                        ontime_bridge.provide_answer(inc.get("content", ""))
                    elif mt in ("confirm_plan", "skip_planning"):
                        if mt == "skip_planning":
                            val = "skip"
                        else:
                            _edited = inc.get("tasks")
                            if _edited:
                                import json as _j
                                val = "confirmed:" + _j.dumps(_edited)
                            else:
                                val = "confirmed"
                        for b in [agent_bridge, skill_bridge, swarm_bridge, ontime_bridge]:
                            b.provide_answer(val)
                    elif mt in ("run", "run_swarm", "run_chat", "run_skill"):
                        deferred.append(inc)
        finally:
            reader_task.cancel()
            try:
                await reader_task
            except (Exception, asyncio.CancelledError):
                pass

        return deferred

    async def _replay_msg(msg: dict) -> None:
        """Re-process a message that arrived while drain_with_stop() was running.

        This is the fix for the silent-drop race:
          1. User sends stop  → drain_with_stop captures it, calls bridge.stop()
          2. User immediately sends new run_swarm (or run / run_chat / run_skill)
          3. That message arrives inside drain_with_stop() — previously it fell
             through all if/elif branches and was silently discarded.
          4. Now drain_with_stop() buffers it and returns it.
          5. _replay_msg() processes it exactly like the outer loop would.
        """
        mt      = msg.get("type", "")
        cnt     = msg.get("content", "").strip()
        cid     = msg.get("conversation_id")
        mdl     = msg.get("models", {})
        imgs    = msg.get("images", [])
        sk_names= msg.get("skill_names", [])
        afiles  = msg.get("attached_files", [])
        _lang   = msg.get("lang", "zh")

        if cid and cnt:
            cv = convs.get(cid)
            if cv is None:
                convs[cid] = {"id": cid, "title": cnt[:28],
                               "created_at": time.time(), "updated_at": time.time(),
                               "message_count": 0}
                cv = convs[cid]
            cv["message_count"] += 1
            cv["updated_at"] = time.time()
            save_conversations()

        if mt == "run" and cnt:
            prior = load_history_any(cid, "agent") if cid else []
            _prev_task_dir = convs.get(cid, {}).get("task_dir") if cid else None
            await eq.put({"event": "start"})
            if prior and _prev_task_dir:
                await eq.put({"event": "continuation",
                              "message": f"继续上次任务上下文 · Continuing from previous context ({len(prior)} history messages)"})
            _tok2 = agent_bridge.run(cnt, mdl, prior_history=prior,
                             attached_files=afiles, mode="code",
                             skip_planning=msg.get("skip_planning", False),
                             lang=_lang,
                             continuation_dir=_prev_task_dir if prior else None,
                             skill_names=sk_names, mcp_names=msg.get("mcp_names", []))
            _deferred2 = await drain_with_stop(_tok2)
            await websocket.send_json({"event": "done"})
            if cid:
                save_history(cid, "agent", agent_bridge.get_history())
                _tdir = getattr(agent_bridge, "_last_task_dir", None)
                if _tdir and cid in convs:
                    convs[cid]["task_dir"] = _tdir
            await _auto_save_and_notify(cnt, "agent",
                lambda: _get_last_text(agent_bridge.get_history()),
                task_dir=getattr(agent_bridge, "_last_task_dir", None))
            for _dm in _deferred2:
                await _replay_msg(_dm)

        elif mt == "run_chat" and cnt:
            prior = load_history_any(cid, "chat") if cid else []
            await eq.put({"event": "start"})
            _tok2 = chat_bridge.run(cnt, mdl, imgs or None,
                            prior_history=prior, attached_files=afiles,
                            skill_names=sk_names, mcp_names=msg.get("mcp_names", []))
            _deferred2 = await drain_with_stop(_tok2)
            await websocket.send_json({"event": "done"})
            if cid:
                save_history(cid, "chat", chat_bridge.get_history())
            await _auto_save_and_notify(cnt, "chat",
                lambda: _get_last_text(chat_bridge.get_history()),
                task_dir=getattr(chat_bridge, "_last_task_dir", None))
            for _dm in _deferred2:
                await _replay_msg(_dm)

        elif mt == "run_skill" and cnt:
            prior = load_history_any(cid, "skill") if cid else []
            await eq.put({"event": "start"})
            _tok2 = skill_bridge.run(cnt, mdl, sk_names, prior_history=prior,
                             attached_files=afiles,
                             skip_planning=msg.get("skip_planning", False),
                             lang=_lang, mcp_names=msg.get("mcp_names", []))
            _deferred2 = await drain_with_stop(_tok2)
            await websocket.send_json({"event": "done"})
            if cid:
                save_history(cid, "agent", skill_bridge.get_history())
            await _auto_save_and_notify(cnt, "skill",
                lambda: _get_last_text(skill_bridge.get_history()),
                task_dir=getattr(skill_bridge, "_last_task_dir", None))
            for _dm in _deferred2:
                await _replay_msg(_dm)

        elif mt == "run_swarm" and cnt:
            comm = msg.get("comm_mode", "offtime")
            await eq.put({"event": "start"})
            prior_swarm2 = load_history(cid, "swarm") if cid else []
            if comm == "ontime":
                _tok2 = ontime_bridge.run(cnt, mdl, attached_files=afiles,
                                  skip_planning=msg.get("skip_planning", False),
                                  lang=_lang, prior_history=prior_swarm2,
                                  skill_names=sk_names, mcp_names=msg.get("mcp_names", []))
            else:
                _tok2 = swarm_bridge.run(cnt, mdl, attached_files=afiles,
                                 skip_planning=msg.get("skip_planning", False),
                                 lang=_lang, prior_history=prior_swarm2,
                                 skill_names=sk_names, mcp_names=msg.get("mcp_names", []))
            _deferred2 = await drain_with_stop(_tok2)
            await websocket.send_json({"event": "done"})
            if cid:
                hist = (ontime_bridge if comm == "ontime" else swarm_bridge).get_history()
                if hist:
                    save_history(cid, "swarm", hist)
            await _auto_save_and_notify(cnt, f"swarm_{comm}",
                task_dir=getattr(ontime_bridge if comm == "ontime" else swarm_bridge, "_last_task_dir", None))
            for _dm in _deferred2:
                await _replay_msg(_dm)

    convs = get_conversations()

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError as e:
                await websocket.send_json({"event": "error", "message": f"Invalid JSON: {e}"})
                continue

            mt             = msg.get("type", "run")
            content        = msg.get("content", "").strip()
            conv_id        = msg.get("conversation_id")
            models         = msg.get("models", {})
            images         = msg.get("images", [])
            skill_names    = msg.get("skill_names", [])   # only tools explicitly chosen by user
            mcp_names      = msg.get("mcp_names", [])     # only MCP servers chosen by user
            attached_files = msg.get("attached_files", [])
            _lang          = msg.get("lang", "zh")

            if conv_id and content:
                if conv_id not in convs:
                    convs[conv_id] = {"id": conv_id, "title": content[:28],
                                      "created_at": time.time(), "updated_at": time.time(),
                                      "message_count": 0}
                convs[conv_id]["message_count"] += 1
                convs[conv_id]["updated_at"] = time.time()
                save_conversations()

            # ── Auto-save helper (called after every agent run completes) ──────
            async def _auto_save_and_notify(task_content: str, bridge_mode: str,
                                             get_final_response_fn=None,
                                             task_dir=None):
                """
                Scan WorkDatabase for new files, write task_intro.json,
                register in ProjectStore, emit task_auto_saved to the client.
                Runs after drain_with_stop() returns — non-blocking best-effort.
                task_dir must be passed explicitly (bridge._last_task_dir) because
                _get_base_dir() is thread-local and not visible from the event-loop thread.
                """
                try:
                    from runtime.task_auto_save import auto_save_task

                    final_text = ""
                    if get_final_response_fn:
                        try:
                            final_text = get_final_response_fn() or ""
                        except Exception:
                            pass

                    result = await asyncio.to_thread(
                        auto_save_task,
                        title           = (task_content or "")[:60],
                        goal_text       = task_content or "",
                        final_response  = final_text,
                        task_dir        = task_dir,
                        session_id      = session_id,
                        mode            = bridge_mode,
                    )
                    if result:
                        await websocket.send_json({
                            "event": "task_auto_saved",
                            **result.to_dict(),
                        })
                except Exception as _ae:
                    import logging as _lg
                    _lg.getLogger(__name__).debug("[AutoSave] %s", _ae)

            def _get_last_text(history):
                """Extract last assistant text from pydantic_ai history."""
                try:
                    from pydantic_ai.messages import ModelResponse, TextPart
                    for msg in reversed(history or []):
                        if isinstance(msg, ModelResponse):
                            texts = [p.content for p in msg.parts
                                     if isinstance(p, TextPart) and p.content.strip()]
                            if texts:
                                return "\n".join(texts)
                except Exception:
                    pass
                return ""

            if mt == "run":
                if not content: continue
                prior = load_history_any(conv_id, "agent") if conv_id else []
                # Continuation: pass previous task's working dir so the agent can
                # access files it wrote in earlier turns of this conversation.
                _prev_task_dir = convs.get(conv_id, {}).get("task_dir") if conv_id else None
                _is_continuation = bool(prior and _prev_task_dir)
                await eq.put({"event": "start"})
                if _is_continuation:
                    # Tell the frontend that context is being carried over
                    await eq.put({"event": "continuation",
                                  "message": f"继续上次任务上下文 · Continuing from previous context ({len(prior)} history messages)"})
                _tok = agent_bridge.run(content, models, prior_history=prior,
                                 attached_files=attached_files, mode="code",
                                 skip_planning=msg.get("skip_planning", False),
                                 lang=_lang,
                                 continuation_dir=_prev_task_dir if prior else None,
                                 skill_names=skill_names, mcp_names=mcp_names)
                _deferred = await drain_with_stop(_tok)
                await websocket.send_json({"event": "done"})
                if conv_id:
                    save_history(conv_id, "agent", agent_bridge.get_history())
                    # Persist the working dir so the next turn can continue in it
                    _tdir = getattr(agent_bridge, "_last_task_dir", None)
                    if _tdir and conv_id in convs:
                        convs[conv_id]["task_dir"] = _tdir
                await _auto_save_and_notify(
                    content, "agent",
                    lambda: _get_last_text(agent_bridge.get_history()),
                    task_dir=getattr(agent_bridge, "_last_task_dir", None),
                )
                for _dm in _deferred:
                    await _replay_msg(_dm)

            elif mt == "run_chat":
                if not content: continue
                prior = load_history_any(conv_id, "chat") if conv_id else []
                await eq.put({"event": "start"})          # ← BUG-1 fix: consistent start/done
                _tok = chat_bridge.run(content, models, images or None,
                                prior_history=prior, attached_files=attached_files,
                                skill_names=skill_names, mcp_names=mcp_names)
                _deferred = await drain_with_stop(_tok)
                await websocket.send_json({"event": "done"})  # ← BUG-1 fix
                if conv_id:
                    save_history(conv_id, "chat", chat_bridge.get_history())
                await _auto_save_and_notify(
                    content, "chat",
                    lambda: _get_last_text(chat_bridge.get_history()),
                    task_dir=getattr(chat_bridge, "_last_task_dir", None),
                )
                for _dm in _deferred:
                    await _replay_msg(_dm)

            elif mt == "run_skill":
                if not content: continue
                prior = load_history(conv_id, "agent") if conv_id else []
                await eq.put({"event": "start"})
                _tok = skill_bridge.run(content, models, skill_names, prior_history=prior,
                                 attached_files=attached_files,
                                 skip_planning=msg.get("skip_planning", False),
                                 lang=_lang, mcp_names=mcp_names)
                _deferred = await drain_with_stop(_tok)
                await websocket.send_json({"event": "done"})
                if conv_id:
                    save_history(conv_id, "agent", skill_bridge.get_history())
                await _auto_save_and_notify(
                    content, "skill",
                    lambda: _get_last_text(skill_bridge.get_history()),
                    task_dir=getattr(skill_bridge, "_last_task_dir", None),
                )
                for _dm in _deferred:
                    await _replay_msg(_dm)

            elif mt == "reset_chat":
                chat_bridge.reset_history()
                if conv_id:
                    save_history(conv_id, "chat", [])

            elif mt in ("confirm_plan", "skip_planning"):
                if mt == "skip_planning":
                    val = "skip"
                else:
                    _edited = msg.get("tasks")
                    if _edited:
                        import json as _j
                        val = "confirmed:" + _j.dumps(_edited)
                    else:
                        val = "confirmed"
                for b in [agent_bridge, skill_bridge, swarm_bridge, ontime_bridge]:
                    b.provide_answer(val)

            elif mt == "answer":
                # Route answers to ALL bridges — any bridge may have a waiting ask_user
                agent_bridge.provide_answer(msg.get("content", ""))
                chat_bridge.provide_answer(msg.get("content", ""))
                skill_bridge.provide_answer(msg.get("content", ""))
                swarm_bridge.provide_answer(msg.get("content", ""))
                ontime_bridge.provide_answer(msg.get("content", ""))

            elif mt == "run_swarm":
                if not content: continue
                await eq.put({"event": "start"})
                comm = msg.get("comm_mode", "offtime")
                # M2 FIX: load conversation history so Swarm Planner has context
                # for follow-up requests ("do the same for Q2", "now compare with X").
                prior_swarm = load_history(conv_id, "swarm") if conv_id else []
                if comm == "ontime":
                    _tok = ontime_bridge.run(content, models, attached_files=attached_files,
                                      skip_planning=msg.get("skip_planning", False),
                                      lang=_lang, prior_history=prior_swarm,
                                      skill_names=skill_names, mcp_names=mcp_names)
                else:
                    _tok = swarm_bridge.run(content, models, attached_files=attached_files,
                                     skip_planning=msg.get("skip_planning", False),
                                     lang=_lang, prior_history=prior_swarm,
                                     skill_names=skill_names, mcp_names=mcp_names)
                _deferred = await drain_with_stop(_tok)
                await websocket.send_json({"event": "done"})
                # BUG-4 fix: persist swarm planner history (consistent with agent/chat/skill)
                if conv_id:
                    hist = (ontime_bridge if comm == "ontime" else swarm_bridge).get_history()
                    if hist:
                        save_history(conv_id, "swarm", hist)
                await _auto_save_and_notify(content, f"swarm_{comm}",
                    task_dir=getattr(ontime_bridge if comm == "ontime" else swarm_bridge, "_last_task_dir", None))
                for _dm in _deferred:
                    await _replay_msg(_dm)

            elif mt == "stop":
                agent_bridge.stop(); skill_bridge.stop()
                chat_bridge.stop(); swarm_bridge.stop(); ontime_bridge.stop()
                await websocket.send_json({"event": "stopped"})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"event": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        for b in [agent_bridge, skill_bridge, chat_bridge, swarm_bridge, ontime_bridge]:
            try:
                b.stop()
            except Exception:
                pass
        while not eq.empty():
            try:
                eq.get_nowait()
            except Exception:
                break
        sessions.pop(session_id, None)
        chat_sessions.pop(session_id, None)
        skill_sessions.pop(session_id, None)
        active_websockets.pop(session_id, None)
        # Unregister from global agent registry
        try:
            from task.registry import get_registry
            get_registry().unregister_session(session_id)
        except Exception:
            pass
        flush_conversations()


# ── Static frontend ───────────────────────────────────────────────────────────
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

def _setup_static():
    if not FRONTEND_DIST.exists():
        print(f"[server] WARNING: frontend dist not found at {FRONTEND_DIST}")
        return
    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(str(index))
        raise HTTPException(503, "Frontend not built")

_setup_static()


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"[server] ROOT : {ROOT_DIR}")
    uvicorn.run("app.server:app", host="0.0.0.0", port=8000, reload=False, log_level="info")
