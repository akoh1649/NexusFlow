"""
MCPClient — Model Context Protocol client for NexusFlow.

Implements MCP stdio transport (JSON-RPC 2.0 over subprocess stdin/stdout).
Also supports HTTP/SSE transport for remote servers.

Each server is a long-lived subprocess. Calls are serialized via a threading.Lock.
Tool wrappers are regular Python functions with typed signatures, fully compatible
with pydantic_ai's tool introspection system.

Config file: <project_root>/mcp_servers.json
Format mirrors Claude Desktop's mcpServers format:
{
  "mcpServers": {
    "sqlite": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-sqlite", "./WorkDatabase/nexus.db"],
      "description": "SQLite database queries",
      "enabled": true
    },
    "fetch": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-fetch"],
      "description": "Enhanced web content fetching",
      "enabled": true
    }
  }
}
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

import core.logger as logger

# ── Config ────────────────────────────────────────────────────────────────────
from mcp.settings.config import MCP_CONFIG_PATH as CONFIG_PATH
ROOT_DIR = Path(__file__).resolve().parent.parent

_REGISTRY: Dict[str, "MCPStdioServer"] = {}   # name → server instance
_TOOLS:    List[Any]                   = []    # pydantic_ai-compatible tool fns
_loaded                                = False
_load_lock                             = threading.Lock()


# ── Stdio MCP server ──────────────────────────────────────────────────────────

class MCPStdioServer:
    """A single MCP server running as a subprocess (stdio transport)."""

    def __init__(self, name: str, command: str, args: List[str],
                 description: str = ""):
        self.name        = name
        self.description = description
        self._command    = command
        self._args       = args
        self._proc:  Optional[subprocess.Popen] = None
        self._lock   = threading.Lock()
        self._req_id = 0
        self.connected   = False
        self.tools: List[Dict] = []     # raw MCP tool definitions

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def connect(self) -> bool:
        """Start subprocess and complete MCP initialize handshake."""
        # ── Pre-flight: check command / script exists before spawning ─────────
        # WinError 2 / FileNotFoundError = npx/uvx not installed, or script path wrong.
        # Log at INFO (not WARNING) — these are expected on fresh installs.
        if self._command in ("npx", "uvx", "node"):
            import shutil
            if not shutil.which(self._command):
                logger.info(
                    f"[MCP] {self.name}: skipped — '{self._command}' not found "
                    f"(install Node.js / uv to enable)"
                )
                self.connected = False
                return False

        # For python-based servers, verify the script file exists
        if self._command in ("python", "python3") and self._args:
            script = self._args[0]
            # Resolve relative to project root
            script_path = (ROOT_DIR / script) if not Path(script).is_absolute() else Path(script)
            if not script_path.exists():
                logger.info(
                    f"[MCP] {self.name}: skipped — script not found: {script} "
                    f"(expected at {script_path})"
                )
                self.connected = False
                return False

        try:
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            kwargs: Dict[str, Any] = {
                "stdin":  subprocess.PIPE,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "env":    env,
                "bufsize": 0,
            }
            if platform.system() == "Windows":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            self._proc = subprocess.Popen(
                [self._command] + self._args, **kwargs)

            # MCP initialize request
            init_resp = self._request("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities":    {},
                "clientInfo":      {"name": "NexusFlow", "version": "1.0"},
            })
            if "error" in init_resp:
                raise RuntimeError(f"initialize error: {init_resp['error']}")

            # Notification (no id, no response)
            self._notify("notifications/initialized")

            # Discover tools
            tools_resp = self._request("tools/list")
            self.tools = tools_resp.get("result", {}).get("tools", [])
            self.connected = True
            logger.info(f"[MCP] {self.name}: connected, {len(self.tools)} tools")
            return True

        except FileNotFoundError as e:
            # Command not found on PATH — expected for optional tools
            logger.info(f"[MCP] {self.name}: not available — {e}")
            self.connected = False
            return False
        except Exception as e:
            # Unexpected failure — keep as WARNING so real errors surface
            logger.warning(f"[MCP] {self.name}: connect failed — {e}")
            self.connected = False
            return False

    def disconnect(self):
        if self._proc:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                pass
            self._proc = None
        self.connected = False

    # ── Tool call ─────────────────────────────────────────────────────────────

    def call_tool(self, tool_name: str, arguments: Dict) -> str:
        """Call an MCP tool synchronously. Returns text result."""
        with self._lock:
            try:
                resp = self._request("tools/call", {
                    "name":      tool_name,
                    "arguments": arguments,
                })
                if "error" in resp:
                    return f"MCP error: {resp['error']}"

                result = resp.get("result", {})
                # MCP returns content array [{type, text}, ...]
                content = result.get("content", [])
                parts   = [c.get("text", "") for c in content
                           if c.get("type") == "text"]
                return "\n".join(parts) if parts else str(result)

            except Exception as e:
                return f"MCP call_tool '{tool_name}' failed: {e}"

    # ── JSON-RPC helpers ──────────────────────────────────────────────────────

    def _request(self, method: str, params: Optional[Dict] = None) -> Dict:
        """Send a JSON-RPC request and return its response."""
        self._req_id += 1
        req_id = self._req_id
        msg: Dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        self._write(msg)
        return self._read_until(req_id)

    def _notify(self, method: str, params: Optional[Dict] = None):
        """Send a JSON-RPC notification (no response expected)."""
        msg: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._write(msg)

    def _write(self, msg: Dict):
        line = json.dumps(msg, ensure_ascii=False) + "\n"
        self._proc.stdin.write(line.encode("utf-8"))
        self._proc.stdin.flush()

    def _read_until(self, req_id: int, timeout: float = 30.0) -> Dict:
        """Read stdout lines until we find the response matching req_id."""
        import select
        deadline = __import__("time").time() + timeout
        while __import__("time").time() < deadline:
            # Non-blocking readline with timeout
            if platform.system() != "Windows":
                r, _, _ = select.select([self._proc.stdout], [], [], 1.0)
                if not r:
                    continue
            line = self._proc.stdout.readline()
            if not line:
                raise EOFError(f"[MCP] {self.name}: server closed stdout")
            line = line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if msg.get("id") == req_id:
                    return msg
                # else: it's a notification or another response, ignore
            except json.JSONDecodeError:
                continue
        raise TimeoutError(f"[MCP] {self.name}: no response to request {req_id} in {timeout}s")


# ── HTTP/SSE MCP server ───────────────────────────────────────────────────────

class MCPHttpServer:
    """Remote MCP server over HTTP+SSE transport."""

    def __init__(self, name: str, url: str, description: str = ""):
        self.name        = name
        self.description = description
        self._url        = url.rstrip("/")
        self._lock       = threading.Lock()
        self._req_id     = 0
        self.connected   = False
        self.tools: List[Dict] = []

    def connect(self) -> bool:
        try:
            import requests as req
            # Initialize
            self._req_id += 1
            resp = req.post(f"{self._url}/message", json={
                "jsonrpc": "2.0", "id": self._req_id,
                "method":  "initialize",
                "params":  {
                    "protocolVersion": "2024-11-05",
                    "capabilities":    {},
                    "clientInfo":      {"name": "NexusFlow", "version": "1.0"},
                },
            }, timeout=10)
            resp.raise_for_status()

            # List tools
            self._req_id += 1
            resp2 = req.post(f"{self._url}/message", json={
                "jsonrpc": "2.0", "id": self._req_id,
                "method":  "tools/list",
            }, timeout=10)
            resp2.raise_for_status()
            self.tools = resp2.json().get("result", {}).get("tools", [])
            self.connected = True
            logger.info(f"[MCP] {self.name}: HTTP connected, {len(self.tools)} tools")
            return True
        except Exception as e:
            logger.warning(f"[MCP] {self.name}: HTTP connect failed — {e}")
            return False

    def disconnect(self):
        self.connected = False

    def call_tool(self, tool_name: str, arguments: Dict) -> str:
        with self._lock:
            try:
                import requests as req
                self._req_id += 1
                resp = req.post(f"{self._url}/message", json={
                    "jsonrpc": "2.0", "id": self._req_id,
                    "method":  "tools/call",
                    "params":  {"name": tool_name, "arguments": arguments},
                }, timeout=30)
                resp.raise_for_status()
                result  = resp.json().get("result", {})
                content = result.get("content", [])
                parts   = [c.get("text", "") for c in content if c.get("type") == "text"]
                return "\n".join(parts) if parts else str(result)
            except Exception as e:
                return f"MCP HTTP call_tool '{tool_name}' failed: {e}"


# ── Tool wrapper factory ──────────────────────────────────────────────────────

_PYTYPE = {"string": "str", "integer": "int", "number": "float",
           "boolean": "bool", "object": "str", "array": "str"}


def _make_tool_fn(server: Any, tool_def: Dict,
                  emit_callback=None) -> Any:
    """
    Create a pydantic_ai-compatible Python function for one MCP tool.

    Uses exec() to produce a function with a real signature (not **kwargs),
    so pydantic_ai's inspect-based schema generation works correctly.

    emit_callback: optional callable(server_name, tool_name, arguments) for
                   frontend event emission.
    """
    raw_name  = tool_def.get("name", "unknown")
    desc      = tool_def.get("description", f"MCP tool: {raw_name}")
    schema    = tool_def.get("inputSchema", {})
    props     = schema.get("properties", {})
    required  = set(schema.get("required", []))

    # Sanitize function name
    fn_name = f"mcp_{server.name}_{raw_name}".replace("-", "_").replace(" ", "_")

    # Build parameter list with types
    param_decls = []
    param_uses  = []
    annotations_src = []

    for pname, pschema in props.items():
        ptype_str = _PYTYPE.get(pschema.get("type", "string"), "str")
        safe_p    = pname.replace("-", "_")
        if pname in required:
            param_decls.append(f"{safe_p}: {ptype_str}")
        else:
            param_decls.append(f"{safe_p}: {ptype_str} = None")
        param_uses.append(f'"{pname}": {safe_p}')
        annotations_src.append(f'"{safe_p}": {ptype_str}')

    params_str    = ", ".join(param_decls) if param_decls else ""
    args_dict_str = "{" + ", ".join(param_uses) + "}" if param_uses else "{}"

    # The function calls server.call_tool() synchronously
    code = f"""
def {fn_name}({params_str}) -> str:
    _args = {args_dict_str}
    _args = {{k: v for k, v in _args.items() if v is not None}}
    if _emit_cb is not None:
        try:
            _emit_cb(_server_name, "{raw_name}", _args)
        except Exception:
            pass
    return _server.call_tool("{raw_name}", _args)
"""
    ns: Dict[str, Any] = {
        "_server":      server,
        "_server_name": server.name,
        "_emit_cb":     emit_callback,
    }
    exec(code, ns)
    fn          = ns[fn_name]
    fn.__doc__  = desc
    fn.__name__ = fn_name
    return fn


# ── Public API ────────────────────────────────────────────────────────────────

def _ensure_servers_connected() -> None:
    """Connect all enabled MCP servers (idempotent — skips already-connected ones).

    Separated from wrapper creation so that:
      • Server connections are cached across all callers (expensive subprocess + handshake).
      • Tool wrappers are always built fresh with the caller's emit_callback (cheap closure).
    """
    global _loaded, _REGISTRY

    if _loaded:
        return

    if not CONFIG_PATH.exists():
        _loaded = True
        return

    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"[MCP] failed to read {CONFIG_PATH}: {e}")
        _loaded = True
        return

    for name, cfg in config.get("mcpServers", {}).items():
        if not cfg.get("enabled", True):
            continue
        if name in _REGISTRY and _REGISTRY[name].connected:
            continue   # already up

        server_type = cfg.get("type", "stdio")
        if server_type == "http":
            server = MCPHttpServer(
                name=name,
                url=cfg["url"],
                description=cfg.get("description", ""),
            )
        else:
            server = MCPStdioServer(
                name=name,
                command=cfg.get("command", "npx"),
                args=cfg.get("args", []),
                description=cfg.get("description", ""),
            )

        if server.connect():
            _REGISTRY[name] = server

    _loaded = True
    logger.info(f"[MCP] connected {len(_REGISTRY)} server(s)")


def load_mcp_tools(emit_callback=None) -> List[Any]:
    """
    Ensure MCP servers are connected, then build and return tool wrapper functions.

    Server connections are cached (one subprocess per server across all calls).
    Wrapper functions are always rebuilt fresh with the supplied emit_callback so
    that each caller gets correctly-bound event hooks — no stale callbacks.

    emit_callback: optional callable(server_name, tool_name, args) invoked
                   before every MCP tool call — used to emit frontend events.
    """
    with _load_lock:
        _ensure_servers_connected()

        tools: List[Any] = []
        for server in _REGISTRY.values():
            if not server.connected:
                continue
            for td in server.tools:
                tools.append(_make_tool_fn(server, td, emit_callback))

        logger.debug(f"[MCP] returning {len(tools)} tool wrappers "
                     f"(emit_callback={'yes' if emit_callback else 'no'})")
        return tools


def get_server_status() -> List[Dict]:
    """Return connection status of all configured servers (for REST API)."""
    if not CONFIG_PATH.exists():
        return []
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []

    result = []
    for name, cfg in config.get("mcpServers", {}).items():
        srv    = _REGISTRY.get(name)
        enabled = cfg.get("enabled", True)

        if not enabled:
            status = "disabled"
        elif srv and srv.connected:
            status = "connected"
        else:
            # Check why it's not connected — distinguish "not installed" from "failed"
            status = "disconnected"
            cmd = cfg.get("command", "")
            args = cfg.get("args", [])
            if cmd in ("npx", "uvx", "node"):
                import shutil
                if not shutil.which(cmd):
                    status = "not_installed"
            elif cmd in ("python", "python3") and args:
                script = args[0]
                script_path = (ROOT_DIR / script) if not Path(script).is_absolute() else Path(script)
                if not script_path.exists():
                    status = "not_installed"

        result.append({
            "name":        name,
            "description": cfg.get("description", ""),
            "type":        cfg.get("type", "stdio"),
            "status":      status,
            "tool_count":  len(srv.tools) if srv else 0,
            "enabled":     enabled,
        })
    return result


def reload_servers() -> List[Dict]:
    """Force-disconnect all servers and reload from config."""
    global _loaded, _REGISTRY, _TOOLS
    with _load_lock:
        for srv in _REGISTRY.values():
            try:
                srv.disconnect()
            except Exception:
                pass
        _REGISTRY.clear()
        _TOOLS  = []   # legacy field kept for safety
        _loaded = False
    load_mcp_tools()
    return get_server_status()
