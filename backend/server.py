"""
NexusFlow Web Server — FastAPI + WebSocket backend.

Flat layout (start.bat runs `python backend/server.py` from ROOT):
  NexusFlow-WebUI/
  ├── backend/
  │   ├── server.py        <- this file
  │   └── bridge files moved to modes/
  ├── frontend/dist/       <- built React UI
  ├── main.py
  ├── tools/
  ├── skills/
  └── ...

FIX LOG:
  1. get_event_loop() → get_running_loop() (Python 3.10+ deprecation).
  2. json.loads(raw) wrapped in try/except — malformed message no longer
     closes the WebSocket connection.
  3. Absolute sys.path entries based on __file__ (not cwd-relative).
"""

import os, sys

# ── Force UTF-8 for this process AND all child processes it spawns ────────────
# os.environ changes ARE inherited by child subprocesses (unlike -X utf8 flag).
# The main server process itself is launched with `python -X utf8` in start.bat.
os.environ["PYTHONUTF8"]       = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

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
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ── Paths (absolute, independent of cwd) ─────────────────────────────────────
BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR    = BACKEND_DIR.parent                # .../NexusFlow-WebUI

if str(ROOT_DIR)    not in sys.path: sys.path.insert(0, str(ROOT_DIR))

from modes.agent.bridge import AgentBridge  # noqa: E402
from modes.chat.bridge  import ChatBridge   # noqa: E402
from modes.skill.bridge import SkillBridge  # noqa: E402
from modes.swarm.off_time_bridge import SwarmBridge  # noqa: E402
from modes.swarm.on_time_bridge import OnTimeBridge  # noqa: E402

# ── v13 additions ─────────────────────────────────────────────────────────────
# Project platform (Directive 6) and Toolset API (Directive 5)
# These are lazy-imported inside routes to avoid hard dependencies at startup

# ── Persistent conversation store ─────────────────────────────────────────────
CONV_STORE = ROOT_DIR / "WorkDatabase" / ".nexus_convs.json"

def _load_conv_store() -> Dict[str, dict]:
    try:
        if CONV_STORE.exists():
            return json.loads(CONV_STORE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}

def _save_conv_store():
    """
    Debounced synchronous conv-store writer.
    Skips the write if one happened within CONV_SAVE_DEBOUNCE seconds.
    Prunes conversations beyond MAX_CONVERSATIONS (keeps most-recently-updated).
    """
    global _conv_save_last, _conv_save_pending
    now = time.time()
    if now - _conv_save_last < CONV_SAVE_DEBOUNCE:
        _conv_save_pending = True
        return
    _conv_save_pending = False
    _conv_save_last    = now
    _flush_conv_store()

def _flush_conv_store():
    """Actually write conversations to disk, pruning if over the limit."""
    global conversations
    try:
        # Prune oldest conversations if over limit
        if len(conversations) > MAX_CONVERSATIONS:
            sorted_ids = sorted(
                conversations.keys(),
                key=lambda cid: conversations[cid].get("updated_at", 0),
                reverse=True,
            )
            to_delete = sorted_ids[MAX_CONVERSATIONS:]
            for cid in to_delete:
                conversations.pop(cid, None)
                delete_history(cid)
            print(f"[server] Pruned {len(to_delete)} old conversations")
        CONV_STORE.parent.mkdir(parents=True, exist_ok=True)
        CONV_STORE.write_text(
            json.dumps(conversations, ensure_ascii=False, indent=2),
            encoding="utf-8")
    except Exception as e:
        print(f"[server] conversation store save failed: {e}")

conversations: Dict[str, dict] = _load_conv_store()

# ── Persistent agent history store ────────────────────────────────────────────
# Each bridge type keeps per-conversation history (conv_id → list of pydantic_ai messages).
# Serialised to WorkDatabase/.nexus_history/<conv_id>/<mode>.pkl using pickle.
HIST_DIR = ROOT_DIR / "WorkDatabase" / ".nexus_history"

def _sanitize_id(id_str: str) -> str:
    """Strip any characters that could allow path traversal from a user-supplied ID."""
    import re
    return re.sub(r'[^a-zA-Z0-9_\-]', '', id_str)[:64]

def _hist_path(conv_id: str, mode: str) -> Path:
    safe_conv = _sanitize_id(conv_id)
    safe_mode = _sanitize_id(mode)
    return HIST_DIR / safe_conv / f"{safe_mode}.pkl"

def save_history(conv_id: str, mode: str, history: list):
    """Persist a pydantic_ai message history list for a conversation.
    Trims to MAX_HISTORY_MSGS before writing to prevent unbounded growth.
    """
    if not conv_id or not history:
        return
    try:
        import pickle
        # Keep only the most recent MAX_HISTORY_MSGS messages
        trimmed = history[-MAX_HISTORY_MSGS:] if len(history) > MAX_HISTORY_MSGS else history
        p = _hist_path(conv_id, mode)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(pickle.dumps(trimmed))
    except Exception as e:
        print(f"[server] save_history failed ({conv_id}/{mode}): {e}")

def load_history(conv_id: str, mode: str) -> list:
    """Load a persisted pydantic_ai message history list, or [] if none."""
    if not conv_id:
        return []
    try:
        import pickle
        p = _hist_path(conv_id, mode)
        if p.exists():
            return pickle.loads(p.read_bytes())
    except Exception as e:
        print(f"[server] load_history failed ({conv_id}/{mode}): {e}")
    return []

def delete_history(conv_id: str):
    """Delete all persisted history for a conversation."""
    import shutil
    try:
        safe_conv = _sanitize_id(conv_id)
        d = HIST_DIR / safe_conv
        if d.exists():
            shutil.rmtree(d)
    except Exception:
        pass

# ── Resource limits ───────────────────────────────────────────────────────────
MAX_CONVERSATIONS   = 300        # prune oldest when exceeded
MAX_HISTORY_MSGS    = 120        # max pydantic_ai messages kept per conv/mode
EVENT_QUEUE_MAXSIZE = 400        # bounded event queue — prevents unbounded growth
MODELS_CACHE_TTL    = 60         # seconds between live provider probes
CONV_SAVE_DEBOUNCE  = 2.0        # seconds — write conv store at most this often
SWARM_DIR_MAX_AGE   = 86400      # seconds (24 h) — clean up old swarm session dirs

# ── Session stores ────────────────────────────────────────────────────────────
sessions:      Dict[str, AgentBridge] = {}
chat_sessions: Dict[str, ChatBridge]  = {}
skill_sessions: Dict[str, SkillBridge] = {}
# Registry of all open WebSocket connections — used to broadcast config_reloaded
active_websockets: Dict[str, "WebSocket"] = {}

# ── Models cache (avoid live provider probes on every UI render) ──────────────
_models_cache: dict     = {}
_models_cache_ts: float = 0.0

# ── Conv-store debounce (avoid blocking I/O on every message) ─────────────────
_conv_save_pending: bool  = False
_conv_save_last:    float = 0.0


# ── Pydantic models ───────────────────────────────────────────────────────────
class CreateConvRequest(BaseModel):
    title: str = "新对话"
    id:    str = ""         # optional: client-generated UUID (from localStorage optimistic create)

class UpdateConvRequest(BaseModel):
    title: str


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup: validate and protect API configuration ───────────────────────
    try:
        from config.provider import load_api_config, _API_CONFIG_PATH, _BACKUP_PATH
        cfg = load_api_config()          # this already does backup-restore + env merge
        providers  = cfg.get("providers", {})
        configured = [n for n, p in providers.items() if p.get("api_key")]
        if configured:
            print(f"[server] ✅ API config: {len(configured)} provider(s) configured: "
                  f"{', '.join(configured)}")
        else:
            print("[server] ⚠️  No API keys found in api_config.json or environment variables.")
            print("[server]    → Copy .env.example to .env and fill in at least one API key, OR")
            print("[server]    → Use the Settings panel in the UI to enter keys directly.")
            print(f"[server]    → Backup file: {_BACKUP_PATH} "
                  f"({'exists' if _BACKUP_PATH.exists() else 'not found'})")
    except Exception as e:
        print(f"[server] Config check failed: {e}")

    # ── Startup: clean up orphaned swarm session directories ─────────────────
    swarm_root = ROOT_DIR / "WorkDatabase" / "swarm"
    if swarm_root.exists():
        cutoff = time.time() - SWARM_DIR_MAX_AGE
        cleaned = 0
        for d in swarm_root.iterdir():
            if d.is_dir():
                try:
                    cfg = d / "config.json"
                    mtime = cfg.stat().st_mtime if cfg.exists() else d.stat().st_mtime
                    if mtime < cutoff:
                        import shutil
                        shutil.rmtree(d, ignore_errors=True)
                        cleaned += 1
                except Exception:
                    pass
        if cleaned:
            print(f"[server] Cleaned {cleaned} orphaned swarm session dirs")

    # Start background scheduler for automated project runs
    try:
        from runtime.scheduler import get_scheduler
        scheduler = get_scheduler()
        scheduler_task = asyncio.create_task(scheduler.run_forever())
        print("[server] Project scheduler started")
    except Exception as e:
        scheduler_task = None
        print(f"[server] Scheduler not started: {e}")

    yield

    # ── Shutdown: stop all active bridges ─────────────────────────────────────
    for bridge in list(sessions.values()):
        bridge.stop()
    for bridge in list(chat_sessions.values()):
        bridge.stop()
    for bridge in list(skill_sessions.values()):
        bridge.stop()
    # Flush any pending conv-store write
    if _conv_save_pending:
        _flush_conv_store()
    if scheduler_task:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


# ── App ───────────────────────────────────────────────────────────────────────
_CORS_ORIGINS_ENV = os.environ.get("SWUFE_CORS_ORIGINS", "")
_CORS_ORIGINS: list = (
    [o.strip() for o in _CORS_ORIGINS_ENV.split(",") if o.strip()]
    if _CORS_ORIGINS_ENV
    else [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
)

app = FastAPI(title="NexusFlow API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Requested-With"],
)

# ── Mount sub-routers ─────────────────────────────────────────────────────────
# All API namespaces are defined in app/routes/ and mounted here.
# This is the SINGLE place to register routes — do not duplicate in server.py.
for _mod, _rname in [
    ("app.routes.settings_api", "settings_api"),
    ("app.routes.skills_api",   "skills_api"),
    ("app.routes.mcp_api",      "mcp_api"),
    ("app.routes.toolset_api",  "toolset_api"),
]:
    try:
        import importlib as _il
        _router = getattr(_il.import_module(_mod), "router")
        app.include_router(_router)
        print(f"[server] Mounted router: {_rname}")
    except Exception as _e:
        print(f"[server] WARNING: Could not mount {_rname}: {_e}")


# ── REST endpoints ────────────────────────────────────────────────────────────
@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}

@app.get("/api/conversations")
async def list_conversations():
    return {"conversations": sorted(
        conversations.values(), key=lambda c: c.get("updated_at", 0), reverse=True)}

@app.post("/api/conversations")
async def create_conversation(req: CreateConvRequest):
    cid  = req.id.strip() or str(uuid.uuid4())
    now  = time.time()
    conv = {
        "id": cid, "title": req.title,
        "created_at": conversations.get(cid, {}).get("created_at", now),
        "updated_at": now, "message_count": 0,
    }
    conversations[cid] = conv
    _save_conv_store()
    return conv

@app.patch("/api/conversations/{cid}")
async def update_conversation(cid: str, req: UpdateConvRequest):
    if cid not in conversations:
        # Auto-create if frontend sends a rename for a conv the server doesn't know
        conversations[cid] = {
            "id": cid, "title": req.title,
            "created_at": time.time(), "updated_at": time.time(), "message_count": 0,
        }
    else:
        conversations[cid].update(title=req.title, updated_at=time.time())
    _save_conv_store()
    return conversations[cid]

@app.delete("/api/conversations/{cid}")
async def delete_conversation(cid: str):
    conversations.pop(cid, None)
    delete_history(cid)
    _save_conv_store()
    return {"ok": True}


@app.get("/api/models")
async def list_models(refresh: bool = False):
    """
    Return the full model list available for the current api_config.json.
    Results are cached for MODELS_CACHE_TTL seconds (default 60s).
    Pass ?refresh=true to force an immediate re-probe of all providers.

    Strategy (merged, prioritised):
      1. model_routing keys  — explicit user-configured models (always included)
      2. Live /models probe  — for every provider with an api_key, we call
         base_url/models (OpenAI-compatible) and collect the IDs.
         Providers that don't expose /models (e.g. Anthropic, Google) are
         skipped gracefully.  Timeout = 4 s per provider.

    Response:
      {
        "models":     ["model-a", ...],   # flat, sorted, deduplicated
        "routing":    {"model-a": "openai", ...},   # from model_routing
        "by_provider": {"openai": ["gpt-4o", ...], ...},  # grouped live models
        "unrouted":   ["model-x", ...],   # live models not yet in routing
        "cached":     bool,               # true = served from cache
      }
    """
    global _models_cache, _models_cache_ts
    import httpx

    now = time.time()
    if not refresh and _models_cache and (now - _models_cache_ts) < MODELS_CACHE_TTL:
        return {**_models_cache, "cached": True}

    cfg          = _read_api_cfg()
    providers    = cfg.get("providers", {})
    routing      = cfg.get("model_routing", {})

    # ── Step 1: start with explicit routing keys ───────────────────────────
    all_models: set = set(routing.keys())
    by_provider: dict = {}    # provider_name → list of model ids from live probe

    # ── Step 2: probe each provider's /models endpoint ────────────────────
    async def probe(name: str, p: dict):
        key = p.get("api_key", "")
        url = p.get("base_url", "").rstrip("/")
        if not key or not url:
            return name, []
        # Build the models URL — different providers use different paths
        if "anthropic.com" in url:
            models_url = url.rstrip("/v1").rstrip("/") + "/v1/models"
        elif url.endswith("/v1") or "/v1" in url:
            models_url = url + "/models"
        else:
            models_url = url + "/v1/models"
        headers = {"Authorization": f"Bearer {key}"}
        try:
            async with httpx.AsyncClient(timeout=4) as client:
                r = await client.get(models_url, headers=headers)
            if r.status_code == 200:
                data = r.json()
                ids = []
                if isinstance(data.get("data"), list):
                    ids = [m["id"] for m in data["data"] if isinstance(m.get("id"), str)]
                elif isinstance(data.get("models"), list):
                    ids = [m if isinstance(m, str) else m.get("id","") for m in data["models"]]
                return name, ids
        except Exception:
            pass
        return name, []

    results = await asyncio.gather(*[probe(n, p) for n, p in providers.items()])

    for pname, ids in results:
        if ids:
            by_provider[pname] = ids
            all_models.update(ids)

    # ── Step 3: compute unrouted models ────────────────────────────────────
    unrouted = sorted(m for m in all_models if m not in routing)

    # ── Step 4: fallback if still empty ────────────────────────────────────
    if not all_models:
        all_models = {
            "kimi-k2.5", "deepseek-chat", "deepseek-reasoner",
            "gpt-4o", "gpt-4o-mini",
            "claude-3-5-sonnet-20241022", "gemini-2.0-flash",
        }

    result = {
        "models":      sorted(all_models),
        "routing":     routing,
        "by_provider": by_provider,
        "unrouted":    unrouted,
    }
    # Store in cache
    _models_cache    = result
    _models_cache_ts = time.time()
    return {**result, "cached": False}


# ── MCP servers ────────────────────────────────────────────────────────────────
# ── API provider config (legacy endpoints — delegate to config.provider for backup safety) ─
# NOTE: The authoritative provider API is under /api/settings/providers (settings_api.py).
# These /api/providers/* endpoints are kept for backwards compatibility with older scripts.
# They now delegate to config.provider.save_api_config() so the backup is always updated.
API_CONFIG_PATH = ROOT_DIR / "api_config.json"

def _read_api_cfg() -> dict:
    """Read raw api_config.json (no env merge, no backup restore — for display only)."""
    import json
    if not API_CONFIG_PATH.exists():
        return {"providers": {}, "model_routing": {}}
    try:
        return json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"providers": {}, "model_routing": {}}

def _write_api_cfg(cfg: dict):
    """Write api_config.json AND update backup via save_api_config()."""
    from config.provider import save_api_config
    save_api_config(cfg)   # creates backup in ~/.nexusflow/ + project .bak

def _mask(key: str) -> str:
    """Show only first 8 and last 4 chars of an API key."""
    if not key or len(key) < 14:
        return key
    return key[:8] + "..." + key[-4:]

@app.get("/api/providers")
async def get_providers():
    """Return all provider configs with masked keys."""
    cfg = _read_api_cfg()
    masked = {}
    for name, p in cfg.get("providers", {}).items():
        masked[name] = {
            "base_url":    p.get("base_url", ""),
            "api_key":     _mask(p.get("api_key", "")),
            "api_key_set": bool(p.get("api_key", "")),
            "description": p.get("description", ""),
        }
    return {
        "providers":     masked,
        "model_routing": cfg.get("model_routing", {}),
    }

class ProviderUpdate(BaseModel):
    base_url:    str = ""
    api_key:     str = ""   # empty string = don't change existing key
    description: str = ""

@app.patch("/api/providers/{name}")
async def update_provider(name: str, req: ProviderUpdate):
    """Update base_url and/or api_key for a provider."""
    global _models_cache_ts
    cfg = _read_api_cfg()
    if "providers" not in cfg:
        cfg["providers"] = {}
    p = cfg["providers"].setdefault(name, {})
    if req.base_url:
        p["base_url"] = req.base_url
    if req.api_key:        # only overwrite if user actually typed something
        p["api_key"] = req.api_key
    if req.description:
        p["description"] = req.description
    _write_api_cfg(cfg)
    _models_cache_ts = 0.0   # invalidate model list cache
    return {"ok": True, "provider": name, "api_key_set": bool(p.get("api_key"))}

class ModelRoutingUpdate(BaseModel):
    model_name:    str
    provider_name: str

@app.patch("/api/providers/routing/update")
async def update_model_routing(req: ModelRoutingUpdate):
    """Assign a model to a provider."""
    global _models_cache_ts
    cfg = _read_api_cfg()
    cfg.setdefault("model_routing", {})[req.model_name] = req.provider_name
    _write_api_cfg(cfg)
    _models_cache_ts = 0.0   # invalidate model list cache
    return {"ok": True, "routing": cfg["model_routing"]}

class ProviderAdd(BaseModel):
    name:        str
    base_url:    str
    api_key:     str = ""
    description: str = ""

@app.post("/api/providers")
async def add_provider(req: ProviderAdd):
    """Add a new custom provider."""
    global _models_cache_ts
    cfg = _read_api_cfg()
    cfg.setdefault("providers", {})[req.name] = {
        "base_url":    req.base_url,
        "api_key":     req.api_key,
        "description": req.description,
    }
    _write_api_cfg(cfg)
    _models_cache_ts = 0.0
    return {"ok": True}

@app.delete("/api/providers/{name}")
async def delete_provider(name: str):
    """Remove a provider."""
    global _models_cache_ts
    cfg = _read_api_cfg()
    cfg.get("providers", {}).pop(name, None)
    # Remove any model routing that pointed to this provider
    cfg["model_routing"] = {
        m: p for m, p in cfg.get("model_routing", {}).items() if p != name
    }
    _write_api_cfg(cfg)
    _models_cache_ts = 0.0
    return {"ok": True}


class ProviderTestRequest(BaseModel):
    base_url:      str
    api_key:       str = ""
    provider_name: str = ""   # optional: look up real key from disk

@app.post("/api/providers/test")
async def test_provider_connection(req: ProviderTestRequest):
    """Test connectivity — delegates to settings_api.test_provider for consistent logic."""
    from app.routes.settings_api import test_provider as _test, ProviderTestRequest as _Req
    return await _test(_Req(base_url=req.base_url, api_key=req.api_key,
                             provider_name=req.provider_name))



@app.post("/api/config/reload")
async def reload_config():
    """
    Re-read api_config.json and broadcast a config_reloaded event to every
    active WebSocket session so all open browser tabs refresh their model
    lists and provider status instantly.
    """
    global _models_cache_ts
    _models_cache_ts = 0.0   # force fresh probe on next /api/models call
    cfg = _read_api_cfg()
    providers     = cfg.get("providers", {})
    model_routing = cfg.get("model_routing", {})

    configured   = [name for name, p in providers.items() if p.get("api_key")]
    unconfigured = [name for name, p in providers.items() if not p.get("api_key")]

    broadcast_payload = {
        "event":              "config_reloaded",
        "provider_count":     len(providers),
        "configured_count":   len(configured),
        "unconfigured_count": len(unconfigured),
        "model_count":        len(model_routing),
        "configured":         configured,
    }

    sent, failed = 0, 0
    for ws in list(active_websockets.values()):
        try:
            await ws.send_json(broadcast_payload)
            sent += 1
        except Exception:
            failed += 1

    return {
        "ok":                True,
        "provider_count":    len(providers),
        "configured":        configured,
        "unconfigured":      unconfigured,
        "model_count":       len(model_routing),
        "sessions_notified": sent,
        "sessions_failed":   failed,
    }


# ── System status + manual GC ─────────────────────────────────────────────────

@app.get("/api/system/status")
async def system_status():
    """
    Return real-time resource usage:
    - Active WebSocket sessions
    - Conversation count & history file count
    - Swarm session dirs on disk
    - Models cache status
    """
    import shutil

    hist_files = sum(1 for _ in HIST_DIR.rglob("*.pkl")) if HIST_DIR.exists() else 0
    hist_bytes = sum(f.stat().st_size for f in HIST_DIR.rglob("*.pkl")) if HIST_DIR.exists() else 0

    swarm_root  = ROOT_DIR / "WorkDatabase" / "swarm"
    swarm_dirs  = sum(1 for d in swarm_root.iterdir() if d.is_dir()) if swarm_root.exists() else 0

    models_age = round(time.time() - _models_cache_ts, 1) if _models_cache_ts else None

    return {
        "active_ws_sessions":  len(active_websockets),
        "running_agents":      len(sessions),
        "running_chats":       len(chat_sessions),
        "running_skills":      len(skill_sessions),
        "conversations":       len(conversations),
        "history_files":       hist_files,
        "history_bytes":       hist_bytes,
        "swarm_session_dirs":  swarm_dirs,
        "models_cache_age_s":  models_age,
        "models_cache_ttl_s":  MODELS_CACHE_TTL,
        "conv_save_pending":   _conv_save_pending,
        "limits": {
            "max_conversations":  MAX_CONVERSATIONS,
            "max_history_msgs":   MAX_HISTORY_MSGS,
            "event_queue_maxsize": EVENT_QUEUE_MAXSIZE,
            "swarm_dir_max_age_h": round(SWARM_DIR_MAX_AGE / 3600, 1),
        }
    }


@app.post("/api/system/gc")
async def system_gc():
    """
    Manual garbage collection:
    1. Prune conversations beyond MAX_CONVERSATIONS (keeping newest)
    2. Delete history files whose conversation no longer exists
    3. Delete swarm session dirs older than SWARM_DIR_MAX_AGE
    4. Flush pending conv-store write
    5. Bust the models cache

    Returns a summary of what was cleaned.
    """
    global _models_cache_ts, conversations
    import shutil

    report = {}

    # ── 1. Prune excess conversations ─────────────────────────────────────
    before = len(conversations)
    if before > MAX_CONVERSATIONS:
        sorted_ids = sorted(
            conversations.keys(),
            key=lambda cid: conversations[cid].get("updated_at", 0),
            reverse=True,
        )
        to_delete = sorted_ids[MAX_CONVERSATIONS:]
        for cid in to_delete:
            conversations.pop(cid, None)
            delete_history(cid)
        report["conversations_pruned"] = len(to_delete)
    else:
        report["conversations_pruned"] = 0

    # ── 2. Delete orphaned history files ──────────────────────────────────
    orphaned_hist = 0
    if HIST_DIR.exists():
        for d in list(HIST_DIR.iterdir()):
            if d.is_dir() and d.name not in conversations:
                try:
                    shutil.rmtree(d, ignore_errors=True)
                    orphaned_hist += 1
                except Exception:
                    pass
    report["orphaned_history_dirs_deleted"] = orphaned_hist

    # ── 3. Delete old swarm dirs ───────────────────────────────────────────
    swarm_root = ROOT_DIR / "WorkDatabase" / "swarm"
    old_swarm  = 0
    if swarm_root.exists():
        cutoff = time.time() - SWARM_DIR_MAX_AGE
        for d in list(swarm_root.iterdir()):
            if d.is_dir():
                try:
                    cfg_f = d / "config.json"
                    mtime = cfg_f.stat().st_mtime if cfg_f.exists() else d.stat().st_mtime
                    if mtime < cutoff:
                        shutil.rmtree(d, ignore_errors=True)
                        old_swarm += 1
                except Exception:
                    pass
    report["old_swarm_dirs_deleted"] = old_swarm

    # ── 4. Flush conv store ────────────────────────────────────────────────
    _flush_conv_store()
    report["conv_store_flushed"] = True

    # ── 5. Bust models cache ───────────────────────────────────────────────
    _models_cache_ts = 0.0
    report["models_cache_invalidated"] = True

    return {"ok": True, **report}


# ── Tool Space ─────────────────────────────────────────────────────────────────
WORK_DB = ROOT_DIR / "WorkDatabase"

def _file_entry(path: Path, root: Path) -> dict:
    rel   = path.relative_to(root)
    parts = rel.parts
    if len(parts) > 1:
        raw_folder = parts[0]
        # Issue 2 fix: new folder format is  "task_name__MMDD_HHmmss__sessionid"
        # Strip the timestamp+session suffix for display so ToolSpace shows
        # the clean human-readable task name as the group label.
        import re as _re
        display = _re.sub(r"__\d{4}_\d{6}(?:__[a-z0-9]+)?$", "", raw_folder)
        task = display or raw_folder
    else:
        task = "📂 WorkDatabase 根目录"
    return {
        "id":       str(rel),
        "name":     path.name,
        "task":     task,
        "path":     str(rel),
        "size":     path.stat().st_size,
        "modified": path.stat().st_mtime,
        "ext":      path.suffix.lower(),
    }

@app.get("/api/tools/list")
async def list_all_tools():
    """
    Issue 3A: Return all tools available to Agent/Worker agents, grouped by source.
    Used by the frontend Tools Panel to show what the agent can do.
    """
    import inspect

    def _describe(fn) -> dict:
        doc  = (inspect.getdoc(fn) or "").strip()
        sig  = inspect.signature(fn)
        params = []
        for pname, p in sig.parameters.items():
            if pname in ("self",):
                continue
            pinfo = {"name": pname}
            if p.annotation != inspect.Parameter.empty:
                try:
                    pinfo["type"] = p.annotation.__name__ if hasattr(p.annotation, "__name__") else str(p.annotation)
                except Exception:
                    pinfo["type"] = "any"
            if p.default != inspect.Parameter.empty:
                pinfo["default"] = repr(p.default)
                pinfo["required"] = False
            else:
                pinfo["required"] = True
            params.append(pinfo)
        # First line of docstring = short description
        short = doc.split("\n")[0].strip() if doc else ""
        return {
            "name":        fn.__name__,
            "description": short,
            "full_doc":    doc,
            "params":      params,
        }

    # ── Built-in worker tools ──────────────────────────────────────────────
    built_in = []
    try:
        from tools.worker_tools import workers_tools as _wt
        for fn in _wt:
            if callable(fn) and not getattr(fn, "_is_mcp", False):
                try:
                    d = _describe(fn)
                    d["source"] = "built_in"
                    built_in.append(d)
                except Exception:
                    pass
    except Exception as e:
        built_in = [{"name": "error", "description": str(e), "source": "built_in"}]

    # ── MCP tools ─────────────────────────────────────────────────────────
    mcp = []
    try:
        from mcp.client import load_mcp_tools
        for fn in load_mcp_tools():
            try:
                d = _describe(fn)
                d["source"] = "mcp"
                d["server"] = getattr(fn, "_mcp_server", "mcp")
                mcp.append(d)
            except Exception:
                pass
    except Exception:
        pass

    # ── Skill tools ───────────────────────────────────────────────────────
    skills = []
    try:
        from skills.manager import get_skills_manager
        mgr = get_skills_manager()
        for sk in mgr.list_skills():
            skills.append({
                "name":        sk.get("name", ""),
                "description": sk.get("description", ""),
                "source":      "skill",
            })
    except Exception:
        pass

    # ── Toolset (user-saved code tools) ──────────────────────────────────
    toolset = []
    try:
        from toolset.manager import get_toolset_manager
        tm  = get_toolset_manager()
        for rec in tm.list_tools():
            toolset.append({
                "name":        rec.name,
                "description": rec.description,
                "source":      "toolset",
                "category":    rec.category,
                "language":    rec.language,
                "quality":     rec.quality_score,
                "use_count":   rec.use_count,
                "tags":        rec.tags,
                "id":          rec.id,
            })
    except Exception:
        pass

    return {
        "built_in": built_in,
        "mcp":      mcp,
        "skills":   skills,
        "toolset":  toolset,
        "counts": {
            "built_in": len(built_in),
            "mcp":      len(mcp),
            "skills":   len(skills),
            "toolset":  len(toolset),
            "total":    len(built_in) + len(mcp) + len(skills) + len(toolset),
        },
    }


@app.get("/api/toolspace")
async def list_toolspace():
    """Return all output files stored in WorkDatabase/."""
    if not WORK_DB.exists():
        return {"files": [], "total": 0}
    files = []
    for p in sorted(WORK_DB.rglob("*"), key=lambda x: -x.stat().st_mtime if x.is_file() else 0):
        if p.is_file() and not p.name.startswith("."):
            try:
                files.append(_file_entry(p, WORK_DB))
            except Exception:
                pass
    return {"files": files, "total": len(files)}

@app.get("/api/toolspace/download")
async def download_toolspace_file(path: str):
    """Download a file from WorkDatabase by relative path."""
    target = (WORK_DB / path).resolve()
    if not str(target).startswith(str(WORK_DB.resolve())):
        raise HTTPException(400, "Invalid path")
    if not target.exists() or not target.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(str(target), filename=target.name)


# ── File Upload ────────────────────────────────────────────────────────────────
UPLOADS_DIR = WORK_DB / "uploads"

MAX_UPLOAD_BYTES = 50 * 1024 * 1024   # 50 MB per file

@app.post("/api/upload")
async def upload_files(files: list[UploadFile] = File(...)):
    """Upload user files to WorkDatabase/uploads/."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        content = await f.read()
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"File '{f.filename}' exceeds 50 MB limit")
        # Sanitise filename
        safe_name = Path(f.filename).name if f.filename else "unnamed"
        safe_name = "".join(c if c.isalnum() or c in "._- " else "_" for c in safe_name)
        if not safe_name:
            safe_name = "unnamed"
        target = UPLOADS_DIR / safe_name
        # Avoid overwrite — append counter if needed
        if target.exists():
            stem = target.stem
            suffix = target.suffix
            for i in range(1, 1000):
                target = UPLOADS_DIR / f"{stem}_{i}{suffix}"
                if not target.exists():
                    break
        target.write_bytes(content)
        saved.append({
            "name": target.name,
            "size": len(content),
            "path": str(target.relative_to(WORK_DB)),
        })
    return {"uploaded": saved}

@app.get("/api/uploads")
async def list_uploads():
    """List files in the uploads folder."""
    if not UPLOADS_DIR.exists():
        return {"files": []}
    files = []
    for p in sorted(UPLOADS_DIR.iterdir(), key=lambda x: -x.stat().st_mtime if x.is_file() else 0):
        if p.is_file():
            files.append({
                "name": p.name,
                "size": p.stat().st_size,
                "modified": p.stat().st_mtime,
                "path": str(p.relative_to(WORK_DB)),
                "ext": p.suffix.lower(),
            })
    return {"files": files}

@app.delete("/api/uploads/{filename}")
async def delete_upload(filename: str):
    """Delete a file from uploads folder."""
    target = (UPLOADS_DIR / filename).resolve()
    if not str(target).startswith(str(UPLOADS_DIR.resolve())):
        raise HTTPException(400, "Invalid path")
    if target.exists():
        target.unlink()
    return {"ok": True}


# ── WebSocket ─────────────────────────────────────────────────────────────────
@app.websocket("/ws/{session_id}")
async def ws_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()

    event_queue: asyncio.Queue = asyncio.Queue(maxsize=EVENT_QUEUE_MAXSIZE)
    loop = asyncio.get_running_loop()

    # Create all bridge types; activate lazily per message type
    agent_bridge = AgentBridge(session_id, event_queue, loop)
    chat_bridge  = ChatBridge(session_id,  event_queue, loop)
    skill_bridge = SkillBridge(session_id, event_queue, loop)
    swarm_bridge    = SwarmBridge(session_id, event_queue, loop)
    ontime_bridge   = OnTimeBridge(session_id, event_queue, loop)

    sessions[session_id]          = agent_bridge
    chat_sessions[session_id]     = chat_bridge
    skill_sessions[session_id]    = skill_bridge
    active_websockets[session_id] = websocket          # register for config broadcasts

    await websocket.send_json({"event": "connected", "session_id": session_id})

    async def drain_with_stop_support():
        """
        Drain the event queue while simultaneously listening for stop/answer
        messages from the WebSocket. This fixes the bug where stop commands
        were ignored during a running task (drain() blocked everything else).
        """
        while True:
            # Wait for either a queue event OR an incoming WS message
            queue_task = asyncio.ensure_future(event_queue.get())
            recv_task  = asyncio.ensure_future(websocket.receive_text())

            done, pending = await asyncio.wait(
                [queue_task, recv_task],
                return_when=asyncio.FIRST_COMPLETED,
            )

            # Cancel whichever didn't complete
            for t in pending:
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):
                    pass

            if queue_task in done:
                try:
                    evt = queue_task.result()
                except Exception:
                    break
                if evt is None:
                    break  # sentinel — agent finished
                try:
                    await websocket.send_json(evt)
                except Exception:
                    break

            if recv_task in done:
                try:
                    raw = recv_task.result()
                    incoming = json.loads(raw)
                except Exception:
                    continue
                msg_type = incoming.get("type", "")
                if msg_type == "stop":
                    agent_bridge.stop()
                    skill_bridge.stop()
                    chat_bridge.stop()
                    swarm_bridge.stop()
                    ontime_bridge.stop()
                    try:
                        await websocket.send_json({"event": "stopped"})
                    except Exception:
                        pass
                elif msg_type == "answer":
                    answer_text = incoming.get("content", "")
                    agent_bridge.provide_answer(answer_text)
                    chat_bridge.provide_answer(answer_text)
                    skill_bridge.provide_answer(answer_text)   # Bug fix: was missing
                elif msg_type == "confirm_plan":
                    # Plan confirmation received while drain loop is active
                    # (Agent / Skill / Swarm modes all wait on _answer_q)
                    agent_bridge.provide_answer("confirmed")
                    skill_bridge.provide_answer("confirmed")
                    swarm_bridge.provide_answer("confirmed")
                    ontime_bridge.provide_answer("confirmed")
                elif msg_type == "skip_planning":
                    agent_bridge.provide_answer("skip")
                    skill_bridge.provide_answer("skip")
                    swarm_bridge.provide_answer("skip")
                    ontime_bridge.provide_answer("skip")

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError as e:
                await websocket.send_json({"event": "error",
                                           "message": f"Invalid JSON: {e}"})
                continue

            msg_type       = msg.get("type", "run")
            content        = msg.get("content", "").strip()
            conv_id        = msg.get("conversation_id")
            models         = msg.get("models", {})
            images         = msg.get("images", [])         # [{data, mime}] for chat multimodal
            skill_names    = msg.get("skill_names", [])    # pre-selected skills for skill mode
            attached_files = msg.get("attached_files", []) # filenames attached to this message

            # ── update conversation metadata ───────────────────────────────
            if conv_id and content:
                if conv_id not in conversations:
                    conversations[conv_id] = {
                        "id": conv_id, "title": content[:28],
                        "created_at": time.time(), "updated_at": time.time(),
                        "message_count": 0,
                    }
                conversations[conv_id]["message_count"] += 1
                conversations[conv_id]["updated_at"] = time.time()
                _save_conv_store()

            # ── AGENT mode ─────────────────────────────────────────────────
            if msg_type == "run":
                if not content:
                    continue
                # Restore prior history for this conversation
                prior        = load_history(conv_id, "agent") if conv_id else []
                skip_plan    = msg.get("skip_planning", False)
                await event_queue.put({"event": "start"})
                agent_bridge.run(content, models, prior_history=prior,
                                 attached_files=attached_files, mode="code",
                                 skip_planning=skip_plan)
                await drain_with_stop_support()
                await websocket.send_json({"event": "done"})
                # Persist updated history
                if conv_id:
                    save_history(conv_id, "agent", agent_bridge.get_history())

            # ── CHAT mode (supports images + file attachments) ─────────────
            elif msg_type == "run_chat":
                if not content:
                    continue
                # Restore chat history for this conversation
                prior = load_history(conv_id, "chat") if conv_id else []
                chat_bridge.run(content, models, images or None,
                                prior_history=prior, attached_files=attached_files)
                await drain_with_stop_support()
                await websocket.send_json({"event": "done"})  # Bug B fix: cleans up frontend refs
                # Persist updated history
                if conv_id:
                    save_history(conv_id, "chat", chat_bridge.get_history())

            # ── SKILL mode (skill-injected agent) ─────────────────────────
            elif msg_type == "run_skill":
                if not content:
                    continue
                prior     = load_history(conv_id, "agent") if conv_id else []
                skip_plan = msg.get("skip_planning", False)
                await event_queue.put({"event": "start"})
                skill_bridge.run(content, models, skill_names, prior_history=prior,
                                 attached_files=attached_files,
                                 skip_planning=skip_plan)
                await drain_with_stop_support()
                await websocket.send_json({"event": "done"})
                if conv_id:
                    save_history(conv_id, "agent", skill_bridge.get_history())

            # ── CHAT history reset ─────────────────────────────────────────
            elif msg_type == "reset_chat":
                chat_bridge.reset_history()
                if conv_id:
                    save_history(conv_id, "chat", [])

            # ── Plan confirmation / skip (planning agent flow) ─────────────
            elif msg_type == "confirm_plan":
                agent_bridge.provide_answer("confirmed")
                skill_bridge.provide_answer("confirmed")
                swarm_bridge.provide_answer("confirmed")
                ontime_bridge.provide_answer("confirmed")

            elif msg_type == "skip_planning":
                agent_bridge.provide_answer("skip")
                skill_bridge.provide_answer("skip")
                swarm_bridge.provide_answer("skip")
                ontime_bridge.provide_answer("skip")

            # ── Interactive answer (agent/skill/chat modes) ────────────────
            elif msg_type == "answer":
                answer_text = msg.get("content", "")
                agent_bridge.provide_answer(answer_text)
                chat_bridge.provide_answer(answer_text)
                skill_bridge.provide_answer(answer_text)    # Bug fix: was missing

            # ── SWARM mode: routes to on-time or off-time bridge ──────────
            elif msg_type == "run_swarm":
                if not content:
                    continue
                skip_plan = msg.get("skip_planning", False)
                comm_mode = msg.get("comm_mode", "offtime")
                await event_queue.put({"event": "start"})
                if comm_mode == "ontime":
                    ontime_bridge.run(content, models,
                                      attached_files=attached_files,
                                      skip_planning=skip_plan)
                else:
                    swarm_bridge.run(content, models,
                                     attached_files=attached_files,
                                     skip_planning=skip_plan)
                await drain_with_stop_support()
                await websocket.send_json({"event": "done"})
                # Bug C fix: persist swarm history (was never saved)
                if conv_id:
                    active_bridge = ontime_bridge if comm_mode == "ontime" else swarm_bridge
                    hist = active_bridge.get_history() if hasattr(active_bridge, "get_history") else []
                    if hist:
                        save_history(conv_id, "swarm", hist)

            # ── Stop any active run ────────────────────────────────────────
            elif msg_type == "stop":
                agent_bridge.stop()
                skill_bridge.stop()
                chat_bridge.stop()
                swarm_bridge.stop()
                ontime_bridge.stop()
                await websocket.send_json({"event": "stopped"})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"event": "error", "message": str(e)})
        except Exception:
            pass
    finally:
        # Stop all active bridges to cancel any running threads/tasks
        agent_bridge.stop()
        skill_bridge.stop()
        chat_bridge.stop()
        swarm_bridge.stop()
        ontime_bridge.stop()
        # Drain residual events from the bounded queue so it doesn't block
        while not event_queue.empty():
            try:
                event_queue.get_nowait()
            except Exception:
                break
        # Remove from all session registries
        sessions.pop(session_id, None)
        chat_sessions.pop(session_id, None)
        skill_sessions.pop(session_id, None)
        active_websockets.pop(session_id, None)
        # Flush any pending conv-store write triggered during this session
        if _conv_save_pending:
            _flush_conv_store()


# ── Project Platform API (Directive 6 & 7) ────────────────────────────────────

class ProjectCreateRequest(BaseModel):
    title:        str
    goal:         str  = ""
    schedule:     str  = ""
    model_config: dict = {}

class ProjectScheduleUpdate(BaseModel):
    schedule: str

@app.get("/api/projects")
async def list_projects():
    """List all projects."""
    try:
        from runtime.project_store import get_project_store
        projects = get_project_store().list_all()
        return {"projects": [p.to_dict() for p in projects]}
    except Exception as e:
        return {"projects": [], "error": str(e)}

@app.post("/api/projects")
async def create_project(req: ProjectCreateRequest):
    """Create a new project in draft state."""
    try:
        from runtime.project_store import get_project_store
        p = get_project_store().create(
            title=req.title, goal=req.goal,
            model_config=req.model_config,
        )
        if req.schedule:
            get_project_store().update(p.id, schedule=req.schedule)
        return p.to_dict()
    except Exception as e:
        raise HTTPException(500, str(e))

@app.get("/api/projects/{project_id}")
async def get_project(project_id: str):
    from runtime.project_store import get_project_store
    p = get_project_store().get(project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    return p.to_dict()

@app.post("/api/projects/{project_id}/publish")
async def publish_project(project_id: str):
    """Publish a project — locks build/ and sets status to active."""
    try:
        from runtime.project_store import get_project_store
        p = get_project_store().publish(project_id)
        if not p:
            raise HTTPException(404, "Project not found")
        return p.to_dict()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

@app.post("/api/projects/{project_id}/pause")
async def pause_project(project_id: str):
    from runtime.project_store import get_project_store
    p = get_project_store().pause(project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    return p.to_dict()

@app.post("/api/projects/{project_id}/run")
async def run_project_now(project_id: str):
    """Trigger an immediate manual run for a project."""
    try:
        from runtime.project_runner import ProjectRunner
        runner = ProjectRunner(project_id)
        # Start in background task — don't block HTTP response
        asyncio.create_task(runner.run())
        return {"ok": True, "message": f"Run triggered for project {project_id}"}
    except Exception as e:
        raise HTTPException(500, str(e))

@app.patch("/api/projects/{project_id}/schedule")
async def update_project_schedule(project_id: str, req: ProjectScheduleUpdate):
    from runtime.project_store import get_project_store
    p = get_project_store().update(project_id, schedule=req.schedule)
    if not p:
        raise HTTPException(404, "Project not found")
    return p.to_dict()

@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: str):
    from runtime.project_store import get_project_store
    ok = get_project_store().delete(project_id)
    if not ok:
        raise HTTPException(404, "Project not found")
    return {"ok": True}

@app.get("/api/projects/{project_id}/runs")
async def list_project_runs(project_id: str):
    """List all run history for a project, newest first."""
    try:
        from runtime.project_store import get_project_store
        store = get_project_store()
        if not store.get(project_id):
            raise HTTPException(404, "Project not found")
        runs = store.list_runs(project_id)
        return {"runs": runs}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))

@app.get("/api/projects/{project_id}/runs/{run_id}/files/{file_path:path}")
async def download_run_file(project_id: str, run_id: str, file_path: str):
    """Download a file produced by a specific run."""
    from runtime.project_store import get_project_store
    output_dir = get_project_store().get_run_output_dir(project_id, run_id)
    target = (output_dir / file_path).resolve()
    if not str(target).startswith(str(output_dir.resolve())):
        raise HTTPException(403, "Access denied")
    if not target.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(str(target), filename=target.name)

class RunWithReuseRequest(BaseModel):
    source_run_id: str
    file_names: list = []

@app.post("/api/projects/{project_id}/run-with-reuse")
async def run_project_with_reuse(project_id: str, req: RunWithReuseRequest):
    """Trigger a run that reuses selected files from a previous run."""
    try:
        from runtime.project_runner import ProjectRunner
        runner = ProjectRunner(
            project_id,
            reuse_run_id=req.source_run_id,
            reuse_file_names=req.file_names or None,
        )
        asyncio.create_task(runner.run())
        return {"ok": True, "message": f"Run with reuse triggered for {project_id}"}
    except Exception as e:
        raise HTTPException(500, str(e))

@app.get("/api/projects/{project_id}/build-inputs")
async def list_build_inputs(project_id: str):
    """List files bound to the project's build layer."""
    from runtime.project_store import get_project_store
    store = get_project_store()
    p = store.get(project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    inputs_dir = ROOT_DIR / "WorkDatabase" / "projects" / project_id / "build" / "inputs"
    if not inputs_dir.exists():
        return {"files": []}
    files = [
        {"name": f.name, "size": f.stat().st_size, "path": f.name}
        for f in sorted(inputs_dir.iterdir()) if f.is_file()
    ]
    return {"files": files}

@app.post("/api/projects/{project_id}/build-inputs")
async def upload_build_input(project_id: str, file: UploadFile = File(...)):
    """Attach a file to the project's build layer."""
    from runtime.project_store import get_project_store
    if not get_project_store().get(project_id):
        raise HTTPException(404, "Project not found")
    inputs_dir = ROOT_DIR / "WorkDatabase" / "projects" / project_id / "build" / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    # Sanitise filename to prevent path traversal
    raw_name = file.filename or "upload"
    safe_name = Path(raw_name).name          # strip any directory component
    safe_name = "".join(c if c.isalnum() or c in "._- " else "_" for c in safe_name)
    if not safe_name:
        safe_name = "upload"
    dest = (inputs_dir / safe_name).resolve()
    if not str(dest).startswith(str(inputs_dir.resolve())):
        raise HTTPException(400, "Invalid filename")
    content = await file.read()
    dest.write_bytes(content)
    return {"ok": True, "name": safe_name, "size": len(content)}

@app.delete("/api/projects/{project_id}/build-inputs/{filename}")
async def delete_build_input(project_id: str, filename: str):
    """Remove a file from the project's build layer."""
    inputs_dir = ROOT_DIR / "WorkDatabase" / "projects" / project_id / "build" / "inputs"
    target = (inputs_dir / filename).resolve()
    if not str(target).startswith(str(inputs_dir.resolve())):
        raise HTTPException(403, "Access denied")
    if not target.exists():
        raise HTTPException(404, "File not found")
    target.unlink()
    return {"ok": True}

class ProjectSettingsUpdate(BaseModel):
    reuse_last_outputs: bool = None

@app.patch("/api/projects/{project_id}/settings")
async def update_project_settings(project_id: str, req: ProjectSettingsUpdate):
    """Update project-level settings (e.g. auto-reuse toggle)."""
    from runtime.project_store import get_project_store
    kwargs = {}
    if req.reuse_last_outputs is not None:
        kwargs["reuse_last_outputs"] = req.reuse_last_outputs
    p = get_project_store().update(project_id, **kwargs)
    if not p:
        raise HTTPException(404, "Project not found")
    return p.to_dict()


# ── Toolset API (Directive 5) ──────────────────────────────────────────────────

# ── Serve built frontend ──────────────────────────────────────────────────────
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

def _setup_static():
    if not FRONTEND_DIST.exists():
        print(f"[server] WARNING: frontend dist not found at {FRONTEND_DIST}")
        print("[server] Run 'npm run build' inside frontend/ first.")
        return

    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        index = FRONTEND_DIST / "index.html"
        if index.exists():
            return FileResponse(str(index))
        raise HTTPException(503, "Frontend not built")

_setup_static()


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"[server] ROOT    : {ROOT_DIR}")
    print(f"[server] BACKEND : {BACKEND_DIR}")
    print(f"[server] DIST    : {FRONTEND_DIST}")
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False, log_level="info")
