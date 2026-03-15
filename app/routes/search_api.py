"""
app/routes/search_api.py — Centralized search engine configuration API.

Provides a single source of truth for all search integrations used by
Skills, MCPs, and Agent worker tools.

Endpoints:
  GET    /api/settings/search           — get current search config
  PUT    /api/settings/search           — save search config
  POST   /api/settings/search/test/{id} — test specific engine connectivity
"""
from fastapi import APIRouter
from pydantic import BaseModel
from pathlib import Path
from typing import Optional, Dict, Any
import json, httpx, asyncio

router = APIRouter(prefix="/api/settings/search", tags=["search"])

_ROOT = Path(__file__).resolve().parent.parent.parent
_SEARCH_CFG_PATH = _ROOT / "search_config.json"

DEFAULT_CONFIG = {
    "active_engine": "bing_cn",
    "fallback_enabled": True,
    "fallback_chain": ["bing_cn", "baidu"],
    "max_results": 8,
    "timeout_s": 12,
    "engines": {},
}


def load_search_config() -> dict:
    if not _SEARCH_CFG_PATH.exists():
        return dict(DEFAULT_CONFIG)
    try:
        return json.loads(_SEARCH_CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_CONFIG)


def save_search_config(cfg: dict) -> None:
    _SEARCH_CFG_PATH.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def get_active_engine_config() -> dict:
    """
    Public helper — called by Skills, MCPs, and worker tools to get
    the currently configured search engine and its credentials.
    Returns a dict with: engine_id, api_key (if any), extra fields, fallback_enabled.
    """
    cfg = load_search_config()
    eid = cfg.get("active_engine", "duckduckgo")
    engine_cfg = cfg.get("engines", {}).get(eid, {})
    return {
        "engine_id": eid,
        "api_key": engine_cfg.get("api_key", ""),
        "extra": {k: v for k, v in engine_cfg.items() if k != "api_key"},
        "fallback_enabled": cfg.get("fallback_enabled", True),
        "max_results": cfg.get("max_results", 8),
        "timeout_s": cfg.get("timeout_s", 12),
    }


@router.get("")
async def get_search_config():
    return load_search_config()


class SearchConfig(BaseModel):
    active_engine:    Optional[str] = None
    fallback_enabled: Optional[bool] = None
    fallback_chain:   Optional[list] = None
    max_results:      Optional[int] = None
    timeout_s:        Optional[int] = None
    engines:          Optional[Dict[str, Any]] = None


@router.put("")
async def save_search_config_endpoint(cfg: SearchConfig):
    existing = load_search_config()
    updates = {k: v for k, v in cfg.model_dump().items() if v is not None}
    # Deep merge engines dict
    if "engines" in updates and "engines" in existing:
        for eid, ecfg in updates["engines"].items():
            existing["engines"][eid] = {**(existing["engines"].get(eid, {})), **ecfg}
        del updates["engines"]
    existing.update(updates)
    save_search_config(existing)
    return {"ok": True, "active_engine": existing.get("active_engine")}


@router.post("/test/{engine_id}")
async def test_search_engine(engine_id: str):
    """Test connectivity for a specific search engine."""
    cfg = load_search_config()
    engine_cfg = cfg.get("engines", {}).get(engine_id, {})
    api_key = engine_cfg.get("api_key", "")

    TEST_QUERY = "NexusFlow AI test"

    try:
        async with httpx.AsyncClient(timeout=10) as c:
            if engine_id == "baidu":
                import urllib.parse
                params = urllib.parse.urlencode({"wd": TEST_QUERY, "ie": "utf-8"})
                r = await c.get(f"https://www.baidu.com/s?{params}", headers={"User-Agent": "Mozilla/5.0"})
                return {"ok": r.status_code < 400, "message": f"百度搜索响应 {r.status_code}"}

            elif engine_id == "bing_cn":
                import urllib.parse
                params = urllib.parse.urlencode({"q": TEST_QUERY, "cc": "CN"})
                r = await c.get(f"https://cn.bing.com/search?{params}", headers={"User-Agent": "Mozilla/5.0"})
                return {"ok": r.status_code < 400, "message": f"必应CN响应 {r.status_code}"}

            elif engine_id == "duckduckgo":
                r = await c.get("https://api.duckduckgo.com/", params={"q": TEST_QUERY, "format": "json"})
                return {"ok": r.status_code < 400, "message": f"DuckDuckGo 响应 {r.status_code}"}

            elif engine_id == "tavily":
                if not api_key:
                    return {"ok": False, "error": "未配置 API Key"}
                r = await c.post("https://api.tavily.com/search",
                    json={"api_key": api_key, "query": TEST_QUERY, "max_results": 1})
                if r.status_code == 200:
                    return {"ok": True, "message": "Tavily 连接成功"}
                return {"ok": False, "error": f"HTTP {r.status_code}: {r.text[:120]}"}

            elif engine_id == "serpapi":
                if not api_key:
                    return {"ok": False, "error": "未配置 API Key"}
                r = await c.get("https://serpapi.com/search",
                    params={"q": TEST_QUERY, "api_key": api_key, "engine": "google", "num": 1})
                if r.status_code == 200:
                    return {"ok": True, "message": "SerpAPI 连接成功"}
                return {"ok": False, "error": f"HTTP {r.status_code}"}

            elif engine_id == "brave":
                if not api_key:
                    return {"ok": False, "error": "未配置 API Key"}
                r = await c.get("https://api.search.brave.com/res/v1/web/search",
                    params={"q": TEST_QUERY}, headers={"Accept": "application/json",
                    "Accept-Encoding": "gzip", "X-Subscription-Token": api_key})
                if r.status_code == 200:
                    return {"ok": True, "message": "Brave Search 连接成功"}
                return {"ok": False, "error": f"HTTP {r.status_code}"}

            elif engine_id == "bing":
                if not api_key:
                    return {"ok": False, "error": "未配置 API Key"}
                endpoint = engine_cfg.get("endpoint", "https://api.bing.microsoft.com")
                r = await c.get(f"{endpoint.rstrip('/')}/v7.0/search",
                    params={"q": TEST_QUERY, "count": 1},
                    headers={"Ocp-Apim-Subscription-Key": api_key})
                if r.status_code == 200:
                    return {"ok": True, "message": "Bing Search 连接成功"}
                return {"ok": False, "error": f"HTTP {r.status_code}"}

            elif engine_id == "google_cse":
                if not api_key or not engine_cfg.get("cx"):
                    return {"ok": False, "error": "需要配置 API Key 和 CX (搜索引擎 ID)"}
                r = await c.get("https://www.googleapis.com/customsearch/v1",
                    params={"q": TEST_QUERY, "key": api_key, "cx": engine_cfg["cx"], "num": 1})
                if r.status_code == 200:
                    return {"ok": True, "message": "Google CSE 连接成功"}
                return {"ok": False, "error": f"HTTP {r.status_code}"}

            elif engine_id == "searx":
                base_url = engine_cfg.get("base_url", "")
                if not base_url:
                    return {"ok": False, "error": "未配置 SearXNG 实例 URL"}
                r = await c.get(f"{base_url.rstrip('/')}/search",
                    params={"q": TEST_QUERY, "format": "json"})
                if r.status_code == 200:
                    return {"ok": True, "message": f"SearXNG 连接成功：{base_url}"}
                return {"ok": False, "error": f"HTTP {r.status_code}"}

            else:
                return {"ok": False, "error": f"未知引擎 ID：{engine_id}"}

    except httpx.ConnectError as e:
        return {"ok": False, "error": f"连接失败：{e}"}
    except httpx.TimeoutException:
        return {"ok": False, "error": "连接超时（10s）"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
