"""app/routes/mcp_api.py — MCP server management API."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


@router.get("/servers")
async def list_mcp_servers():
    try:
        from mcp.client import get_server_status
        return {"servers": get_server_status()}
    except Exception as e:
        return {"servers": [], "error": str(e)}


class MCPToggleRequest(BaseModel):
    enabled: bool


class MCPServerAdd(BaseModel):
    name: str; command: str = ""; args: list = []; description: str = ""
    type: str = "stdio"; url: str = ""


@router.patch("/servers/{name}")
async def toggle_mcp_server(name: str, req: MCPToggleRequest):
    from mcp.settings.config import load_mcp_config, save_mcp_config
    from mcp.client import reload_servers
    cfg = load_mcp_config()
    if name not in cfg.get("mcpServers", {}):
        raise HTTPException(404, f"Server '{name}' not found")
    cfg["mcpServers"][name]["enabled"] = req.enabled
    save_mcp_config(cfg)
    return {"servers": reload_servers()}


@router.post("/servers")
async def add_mcp_server(req: MCPServerAdd):
    from mcp.settings.config import load_mcp_config, save_mcp_config
    from mcp.client import reload_servers
    cfg = load_mcp_config()
    entry: dict = {"type": req.type, "description": req.description, "enabled": True}
    if req.type == "http":
        entry["url"] = req.url
    else:
        entry["command"] = req.command; entry["args"] = req.args
    cfg["mcpServers"][req.name] = entry
    save_mcp_config(cfg)
    return {"servers": reload_servers()}


@router.delete("/servers/{name}")
async def delete_mcp_server(name: str):
    from mcp.settings.config import load_mcp_config, save_mcp_config
    from mcp.client import reload_servers
    cfg = load_mcp_config()
    cfg.get("mcpServers", {}).pop(name, None)
    save_mcp_config(cfg)
    return {"servers": reload_servers()}


@router.post("/reload")
async def reload_mcp_servers():
    try:
        from mcp.client import reload_servers
        return {"servers": reload_servers()}
    except Exception as e:
        raise HTTPException(500, str(e))
