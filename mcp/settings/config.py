"""
mcp/settings/config.py — MCP server configuration.

Reads/writes mcp_servers.json (in project root).
Provides the canonical path for all MCP config access.
"""
from pathlib import Path
import json

_ROOT = Path(__file__).resolve().parent.parent.parent
MCP_CONFIG_PATH = _ROOT / "mcp_servers.json"


def load_mcp_config() -> dict:
    if not MCP_CONFIG_PATH.exists():
        return {"mcpServers": {}}
    try:
        return json.loads(MCP_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"mcpServers": {}}


def save_mcp_config(cfg: dict) -> None:
    MCP_CONFIG_PATH.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8"
    )
