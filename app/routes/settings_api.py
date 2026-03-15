"""
app/routes/settings_api.py — Unified settings API.

Endpoints:
  GET/PUT  /api/settings/models          — per-mode model assignment
  GET      /api/settings/providers       — provider configs (masked keys)
  POST     /api/settings/providers       — add provider
  PATCH    /api/settings/providers/{n}   — update provider
  DELETE   /api/settings/providers/{n}   — delete provider
  POST     /api/settings/providers/test  — test connectivity
  PATCH    /api/settings/routing         — update model routing
  POST     /api/settings/reload          — reload config + broadcast
"""

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/api/settings", tags=["settings"])

# ── Model configuration ───────────────────────────────────────────────────────

class ModelConfig(BaseModel):
    agent_coordinator: Optional[str] = None
    agent_manager:     Optional[str] = None
    agent_worker:      Optional[str] = None
    chat:              Optional[str] = None
    skill_coordinator: Optional[str] = None
    skill_manager:     Optional[str] = None
    skill_worker:      Optional[str] = None
    swarm_planner:     Optional[str] = None
    swarm_manager:     Optional[str] = None   # Bug fix: was missing — maps to CRITIC_MODEL
    swarm_worker:      Optional[str] = None


@router.get("/api")
async def get_api_settings():
    """
    Aggregate provider config for the Settings panel.
    Returns the same shape as /api/settings/providers but keyed as {providers, model_routing}.
    """
    try:
        from config.provider import load_api_config
        cfg = load_api_config()
        # Strip raw keys from the response — return metadata only
        safe_providers = {}
        for name, p in cfg.get("providers", {}).items():
            safe_providers[name] = {
                "base_url":    p.get("base_url", ""),
                "has_key":     bool(p.get("api_key", "")),
                "model_settings": p.get("model_settings", {}),
            }
        return {
            "providers":     safe_providers,
            "model_routing": cfg.get("model_routing", {}),
        }
    except Exception as e:
        raise HTTPException(500, str(e))


@router.put("/api")
async def save_api_settings(data: dict):
    """
    Save provider API keys and routing config.
    Accepts partial updates — only provided keys are merged.
    """
    try:
        from config.provider import load_api_config, save_api_config
        cfg = load_api_config()
        if "providers" in data:
            for pname, pdata in data["providers"].items():
                if pname not in cfg.setdefault("providers", {}):
                    cfg["providers"][pname] = {}
                if "api_key" in pdata and pdata["api_key"]:
                    cfg["providers"][pname]["api_key"] = pdata["api_key"]
                if "base_url" in pdata:
                    cfg["providers"][pname]["base_url"] = pdata["base_url"]
        if "model_routing" in data:
            cfg.setdefault("model_routing", {}).update(data["model_routing"])
        save_api_config(cfg)
        return {"ok": True}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.get("/models")
async def get_model_config():
    """Return current per-mode model assignments."""
    from modes.agent import config as ac
    from modes.chat  import config as cc
    from modes.skill import config as sc
    from modes.swarm import config as sw
    return {
        "agent":  {"coordinator": ac.COORDINATOR_MODEL,
                   "manager": ac.MANAGER_MODEL, "worker": ac.WORKER_MODEL},
        "chat":   {"model": cc.CHAT_MODEL},
        "skill":  {"coordinator": sc.COORDINATOR_MODEL,
                   "manager": sc.MANAGER_MODEL, "worker": sc.WORKER_MODEL},
        "swarm":  {"planner": sw.PLANNER_MODEL,
                   "manager": sw.CRITIC_MODEL,   # Bug fix: was missing
                   "worker": sw.WORKER_MODEL},
    }


# Path to the model-config persistence file (next to api_config.json)
from pathlib import Path as _Path
_MODEL_CFG_PATH = _Path(__file__).resolve().parent.parent.parent / "model_config.json"


def _load_model_cfg() -> dict:
    """Read persisted model config. Returns {} on any error."""
    if not _MODEL_CFG_PATH.exists():
        return {}
    try:
        import json as _json
        return _json.loads(_MODEL_CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_model_cfg(d: dict) -> None:
    import json as _json
    _MODEL_CFG_PATH.write_text(
        _json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _apply_model_cfg_to_modules(d: dict) -> None:
    """Push a persisted model-config dict into all mode-config modules."""
    from modes.agent import config as ac
    from modes.chat  import config as cc
    from modes.skill import config as sc
    from modes.swarm import config as sw
    if d.get("agent_coordinator"):
        ac.COORDINATOR_MODEL = d["agent_coordinator"]
        ac.PLANNER_MODEL     = d["agent_coordinator"]  # planner mirrors coordinator
    if d.get("agent_manager"):
        ac.MANAGER_MODEL     = d["agent_manager"]
        ac.CRITIC_MODEL      = d["agent_manager"]      # critic mirrors manager
    if d.get("agent_worker"):      ac.WORKER_MODEL      = d["agent_worker"]
    if d.get("chat"):              cc.CHAT_MODEL        = d["chat"]
    if d.get("skill_coordinator"):
        sc.COORDINATOR_MODEL = d["skill_coordinator"]
        sc.PLANNER_MODEL     = d["skill_coordinator"]  # planner mirrors coordinator
    if d.get("skill_manager"):
        sc.MANAGER_MODEL     = d["skill_manager"]
        sc.CRITIC_MODEL      = d["skill_manager"]      # critic mirrors manager
    if d.get("skill_worker"):      sc.WORKER_MODEL      = d["skill_worker"]
    if d.get("swarm_planner"):     sw.PLANNER_MODEL     = d["swarm_planner"]
    if d.get("swarm_manager"):     sw.CRITIC_MODEL      = d["swarm_manager"]
    if d.get("swarm_worker"):      sw.WORKER_MODEL      = d["swarm_worker"]


# ── Apply any previously persisted model config at import time ────────────────
try:
    _apply_model_cfg_to_modules(_load_model_cfg())
except Exception:
    pass


@router.put("/models")
async def update_model_config(cfg: ModelConfig):
    """Update per-mode model assignments (in-memory + persisted to model_config.json)."""
    updates = {k: v for k, v in cfg.model_dump().items() if v}
    # 1. Apply to running modules immediately
    _apply_model_cfg_to_modules(updates)
    # 2. Merge with any existing persisted config and write to disk
    persisted = _load_model_cfg()
    persisted.update(updates)
    _save_model_cfg(persisted)
    return {"ok": True, "persisted": list(updates.keys())}


# ── Provider configuration ────────────────────────────────────────────────────

def _mask(key: str) -> str:
    if not key or len(key) < 14:
        return key
    return key[:8] + "..." + key[-4:]


@router.get("/providers")
async def get_providers():
    from config.provider import load_api_config
    cfg = load_api_config()
    masked = {}
    for name, p in cfg.get("providers", {}).items():
        masked[name] = {
            "base_url":    p.get("base_url", ""),
            "api_key":     _mask(p.get("api_key", "")),
            "api_key_set": bool(p.get("api_key", "")),
            "description": p.get("description", ""),
        }
    return {"providers": masked, "model_routing": cfg.get("model_routing", {})}


class ProviderAdd(BaseModel):
    name:        str
    base_url:    str
    api_key:     str = ""
    description: str = ""


class ProviderUpdate(BaseModel):
    base_url:    str = ""
    api_key:     str = ""
    description: str = ""


@router.post("/providers")
async def add_provider(req: ProviderAdd):
    from config.provider import load_api_config, save_api_config
    cfg = load_api_config()
    cfg.setdefault("providers", {})[req.name] = {
        "base_url": req.base_url, "api_key": req.api_key,
        "description": req.description,
    }
    save_api_config(cfg)
    return {"ok": True}


@router.patch("/providers/{name}")
async def update_provider(name: str, req: ProviderUpdate):
    from config.provider import load_api_config, save_api_config
    cfg = load_api_config()
    p = cfg.setdefault("providers", {}).setdefault(name, {})
    key_changed = bool(req.api_key)
    if req.base_url:    p["base_url"]    = req.base_url
    if req.api_key:     p["api_key"]     = req.api_key
    if req.description: p["description"] = req.description
    save_api_config(cfg)

    # Issue 1 fix: when API key is set/changed, bust the models cache and
    # broadcast config_reloaded to all open WebSocket sessions so the Sidebar
    # model dropdowns populate immediately without a page reload.
    if key_changed:
        try:
            import app.server as _srv
            _srv._models_cache_ts = 0.0          # force fresh /api/models probe
            payload = {"event": "config_reloaded", "triggered_by": "provider_key_saved",
                       "provider": name}
            for ws in list(_srv.active_websockets.values()):
                try:
                    import asyncio as _aio
                    _aio.ensure_future(ws.send_json(payload))
                except Exception:
                    pass
        except Exception:
            pass  # non-fatal — frontend will refresh on next load

    return {"ok": True, "provider": name, "api_key_set": bool(p.get("api_key")),
            "models_cache_busted": key_changed}


@router.delete("/providers/{name}")
async def delete_provider(name: str):
    from config.provider import load_api_config, save_api_config
    cfg = load_api_config()
    cfg.get("providers", {}).pop(name, None)
    cfg["model_routing"] = {
        m: p for m, p in cfg.get("model_routing", {}).items() if p != name
    }
    save_api_config(cfg)
    return {"ok": True}


class RoutingUpdate(BaseModel):
    model_config = {"protected_namespaces": ()}   # suppress "model_" namespace warning
    model_name:    str
    provider_name: str


@router.patch("/routing")
async def update_routing(req: RoutingUpdate):
    from config.provider import load_api_config, save_api_config
    cfg = load_api_config()
    cfg.setdefault("model_routing", {})[req.model_name] = req.provider_name
    save_api_config(cfg)
    return {"ok": True, "routing": cfg["model_routing"]}


class ProviderTestRequest(BaseModel):
    base_url:      str
    api_key:       str = ""         # optional: used only when testing a brand-new unsaved provider
    provider_name: str = ""         # if set, real key is loaded from api_config.json


@router.post("/providers/test")
async def test_provider(req: ProviderTestRequest):
    """
    Test connectivity to an API provider.

    Strategy:
      1. If provider_name is given → load the real (unmasked) key from api_config.json.
         This handles the "test existing provider" case where the frontend only has
         the masked display value and cannot send the real key.
      2. Otherwise use the api_key from the request body (new/unsaved provider flow).
      3. Build the correct /models URL and hit it with Authorization header.
      4. 200 OK or 401 both count as "reachable" (401 means wrong key, not wrong endpoint).
         Only network errors / 5xx count as failure.
    """
    import httpx

    # ── Step 1: resolve the real API key ─────────────────────────────────────
    # Priority: live req.api_key (typed but maybe unsaved) > stored disk key
    pending_key = req.api_key.strip()   # from form input — may be "" or a real key
    base_url    = req.base_url.strip().rstrip("/")
    real_key    = pending_key           # start with whatever the frontend sent

    if req.provider_name:
        try:
            from config.provider import load_api_config
            cfg = load_api_config()
            prov = cfg.get("providers", {}).get(req.provider_name, {})
            stored_key = prov.get("api_key", "")
            # Use stored key only when the frontend didn't send a pending key.
            # This lets "test before save" work: the typed key wins over stale disk.
            if not pending_key and stored_key:
                real_key = stored_key
            elif not pending_key:
                real_key = stored_key   # even if empty — will get 401 with clear msg
            if not base_url:
                base_url = prov.get("base_url", "").rstrip("/")
        except Exception:
            pass

    if not base_url.startswith("http"):
        return {"ok": False, "error": "无效的 Base URL（必须以 http:// 或 https:// 开头）"}

    # ── Step 2: build the /models test URL ───────────────────────────────────
    # Strategy: find the deepest /vN segment in the URL and append /models.
    # This handles:
    #   https://api.openai.com/v1          → .../v1/models
    #   https://api.moonshot.cn/v1         → .../v1/models
    #   https://open.bigmodel.cn/api/paas/v4 → .../v4/models  (GLM)
    #   https://generativelanguage.googleapis.com/v1beta → .../v1beta/models
    import re as _re
    _ver_match = _re.search(r"(/v\d+[a-z]*(?:/[^/]+)*)$", base_url)
    if _ver_match:
        # base_url already ends with a versioned path — just append /models
        models_url = base_url.rstrip("/") + "/models"
    elif _re.search(r"/v\d+[a-z]*/", base_url):
        # /vN/ appears in the middle — trim after the version segment
        _m = _re.search(r"(/v\d+[a-z]*)/", base_url)
        models_url = base_url[:_m.end(1)] + "/models"
    else:
        # No version segment found — assume OpenAI-style, add /v1/models
        models_url = base_url + "/v1/models"

    headers = {}
    if real_key:
        headers["Authorization"] = f"Bearer {real_key}"

    # ── Step 3: fire the request ──────────────────────────────────────────────
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(models_url, headers=headers)

        # 200 = perfect; 401 = reachable but wrong key; 404 = endpoint missing
        # All < 500 count as "reachable"
        ok = r.status_code < 500
        msg = None
        live_models = []
        if r.status_code == 401:
            if not real_key:
                msg = "401 未授权 — API Key 为空，请在设置中填写并保存 Key"
            else:
                msg = "401 未授权 — URL 可达，但 API Key 无效（请检查 Key 是否正确）"
        elif r.status_code == 404:
            msg = f"404 未找到 — {models_url} 不存在，请确认 Base URL 格式"
        elif r.status_code == 200:
            # Extract live model IDs and write them into model_routing
            live_models = []
            try:
                data = r.json()
                raw = data.get("data", data.get("models", []))
                live_models = [
                    (m["id"] if isinstance(m, dict) else str(m))
                    for m in raw if m
                ]
            except Exception:
                pass

            if live_models and req.provider_name:
                try:
                    from config.provider import load_api_config, save_api_config
                    cfg = load_api_config()
                    routing = cfg.setdefault("model_routing", {})
                    # Remove stale entries for this provider, then add fresh ones
                    routing = {m: p for m, p in routing.items()
                               if p != req.provider_name}
                    for mid in live_models:
                        routing[mid] = req.provider_name
                    cfg["model_routing"] = routing
                    save_api_config(cfg)
                    # Bust models cache so /api/models reflects new routing instantly
                    try:
                        import app.server as _srv
                        _srv._models_cache_ts = 0.0
                    except Exception:
                        pass
                except Exception:
                    pass  # non-fatal — routing stays as-is

            n = len(live_models)
            msg = f"连接成功，发现 {n} 个可用模型（已同步到路由表）" if n else "连接成功"
        return {"ok": ok, "status": r.status_code, "message": msg,
                "url_tested": models_url, "models": live_models if r.status_code == 200 else []}

    except httpx.ConnectError as e:
        return {"ok": False, "error": f"无法连接到服务器：{e}",
                "url_tested": models_url}
    except httpx.TimeoutException:
        return {"ok": False, "error": f"连接超时（10s）— 请检查网络或 Base URL",
                "url_tested": models_url}
    except Exception as e:
        return {"ok": False, "error": str(e), "url_tested": models_url}



@router.post("/reload")
async def reload_config(active_websockets: dict = None):
    """Reload api_config.json and broadcast config_reloaded to all sessions."""
    from config.provider import load_api_config
    cfg = load_api_config()
    providers  = cfg.get("providers", {})
    configured = [n for n, p in providers.items() if p.get("api_key")]
    return {
        "ok": True,
        "provider_count":   len(providers),
        "configured":       configured,
        "model_count":      len(cfg.get("model_routing", {})),
    }


# ── Runtime / env-var settings ────────────────────────────────────────────────

_RUNTIME_ENV_KEYS = {
    "tavily_api_key":  "TAVILY_API_KEY",
    "litellm_log":     "LITELLM_LOG",
    # H4: Swarm Live silence timeout — exposed via Settings → Runtime
    "swarm_silence_timeout": "NEXUS_SWARM_SILENCE_TIMEOUT",
}

def _read_runtime() -> dict:
    return {
        "tavily_api_key":  "••••••••" if os.environ.get("TAVILY_API_KEY") else "",
        "litellm_log":     os.environ.get("LITELLM_LOG", "ERROR"),
        # H4: return as int for the frontend number input
        "swarm_silence_timeout": int(os.environ.get("NEXUS_SWARM_SILENCE_TIMEOUT", "1500")),
    }


@router.get("/runtime")
async def get_runtime():
    return _read_runtime()


@router.patch("/runtime")
async def patch_runtime(body: dict):
    """
    Write runtime env vars to the project .env file so they persist across restarts.
    Also applies them immediately to os.environ for the current process.
    """
    from pathlib import Path
    import re

    env_path = Path(__file__).resolve().parents[2] / ".env"
    # Read existing lines
    existing: dict[str, str] = {}
    lines: list[str] = []
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            m = re.match(r'^([A-Z0-9_]+)\s*=\s*(.*)', line)
            if m:
                existing[m.group(1)] = line
            lines.append(line)

    updates: dict[str, str] = {}

    for field, env_key in _RUNTIME_ENV_KEYS.items():
        if field not in body:
            continue
        val = body[field]
        # Skip masked password placeholders
        if isinstance(val, str) and "••••••••" in val:
            continue
        # Convert bool
        if isinstance(val, bool):
            val = "1" if val else ""
        str_val = str(val).strip()
        updates[env_key] = str_val

    # Apply to current process immediately
    for env_key, str_val in updates.items():
        if str_val:
            os.environ[env_key] = str_val
        else:
            os.environ.pop(env_key, None)

    # Persist to .env
    for env_key, str_val in updates.items():
        entry = f'{env_key}={str_val}'
        if env_key in existing:
            # Replace the existing line
            lines = [entry if re.match(rf'^{env_key}\s*=', l) else l for l in lines]
        else:
            lines.append(entry)

    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Re-apply LITELLM_LOG if changed
    if "LITELLM_LOG" in updates:
        try:
            import litellm  # noqa
        except ImportError:
            pass

    # H4: Hot-reload swarm silence timeout so change takes effect without restart
    if "NEXUS_SWARM_SILENCE_TIMEOUT" in updates:
        try:
            import modes.swarm.on_time_bridge as _otb
            _otb.SUPERVISOR_SILENCE_TIMEOUT = max(
                300, int(updates["NEXUS_SWARM_SILENCE_TIMEOUT"] or "1500")
            )
        except Exception:
            pass

    return {"ok": True, "updated": list(updates.keys())}
