"""
modes/shared/swarm_base.py — Base class for SwarmBridge and OnTimeBridge.

Centralises the five methods that were copy-pasted verbatim between
modes/swarm/off_time_bridge.py and modes/swarm/on_time_bridge.py:

  • _build_worker_tools()   — worker tool list (file/web/skill/mcp/toolset)
  • _make_ws_ask_user()     — WebSocket-aware ask_user factory
  • _run_planning()         — PlanningAgent call + asyncio.run wrapper
  • _fallback_plan()        — single-task emergency plan
  • _patch_model_config()   — apply UI model choices to swarm config module

Subclasses must provide:
  self._emit(event)       — put event onto WebSocket queue
  self._answer_q          — queue.Queue for plan-confirm / ask_user answers
  self._stop              — threading.Event
  self.session_id         — str
  self._log               — logger
"""

from __future__ import annotations

import asyncio
import queue
from typing import Any, Dict, List, Optional
from modes.base import BaseAgentBridge


class SwarmBridgeBase(BaseAgentBridge):
    """
    Shared utilities for off-time and on-time swarm bridges.
    Not instantiated directly — subclasses must implement _emit().
    """

    # ── Abstract interface (provided by BaseAgentBridge) ──────────────────────
    # session_id, _stop, _answer_q, _log, _emit() are all inherited

    # ── Shared: worker tool list ──────────────────────────────────────────────

    def _build_worker_tools(self) -> list:
        """Worker tool list for swarm workers (file/web/skill/mcp/toolset).
        Skills and MCP tools are only included if the user selected them."""
        from tools.worker_tools import (
            list_files, read_file, write_file, append_to_file, delete_file,
            create_directory, delete_directory, search_in_files, search_web,
            fetch_webpage, run_command, execute_file, generate_image,
            read_uploaded_file, list_uploaded_files,
        )
        from tools.extract import extract_text

        tools = [
            list_files, read_file, write_file, append_to_file, delete_file,
            create_directory, delete_directory, search_in_files, search_web,
            fetch_webpage, run_command, execute_file, generate_image,
            self._make_ws_ask_user(), read_uploaded_file, list_uploaded_files,
            extract_text,
        ]
        _active_skills = set(getattr(self, "_active_skill_names", []))
        if _active_skills:
            try:
                from skills.tools import (
                    get_skill_instructions, request_skill_usage, load_skill_resource,
                )
                tools.extend([get_skill_instructions, request_skill_usage, load_skill_resource])
            except Exception:
                pass
        try:
            from toolset.manager import toolset_tools
            tools.extend(toolset_tools)
        except Exception:
            pass
        _active_mcp = set(getattr(self, "_active_mcp_names", []))
        if _active_mcp:
            try:
                from mcp.client import load_mcp_tools
                bridge = self
                def _emit_mcp(server: str, tool: str, args: dict):
                    bridge._emit({"event": "mcp_tool_used", "server": server,
                                   "tool": tool,
                                   "args": {k: str(v)[:120] for k, v in args.items()}})
                all_mcp = load_mcp_tools(emit_callback=_emit_mcp) or []
                filtered = [t for t in all_mcp
                            if getattr(t, "__mcp_server__", None) in _active_mcp]
                tools.extend(filtered if filtered else all_mcp)
            except Exception:
                pass
        return tools

    # ── Shared: WebSocket ask_user factory ────────────────────────────────────

    def _make_ws_ask_user(self):
        """Return a WebSocket-aware ask_user that emits events instead of blocking."""
        bridge = self

        def ws_ask_user(question: str) -> str:
            from config.app_settings import ASK_USER_TIMEOUT_S
            bridge._emit({"event": "ask_user", "question": question, "source": "swarm"})
            try:
                answer = bridge._answer_q.get(timeout=ASK_USER_TIMEOUT_S)
            except queue.Empty:
                answer = ""
                bridge._emit({
                    "event":   "ask_user_timeout",
                    "source":  "swarm",
                    "timeout": ASK_USER_TIMEOUT_S,
                    "message": f"No answer received within {ASK_USER_TIMEOUT_S}s — continuing with empty response.",
                })
            bridge._emit({"event": "user_answered", "answer": answer})
            return answer

        ws_ask_user.__name__ = "ask_user"
        return ws_ask_user

    # ── Shared: planning ──────────────────────────────────────────────────────

    def _run_planning(self, user_text: str, model_config: Dict,
                      attached_files: List[str]):
        """
        Run the PlanningAgent for swarm mode and return a PlanResult, or None on error.

        Clears the stale pydantic_ai cached httpx client before each asyncio.run()
        call.  pydantic_ai caches one httpx.AsyncClient per provider via
        functools.lru_cache; connections pooled in a previous event loop are invalid
        in the next one → APIConnectionError.  cache_clear() forces a fresh client.
        """
        try:
            from core.planner import create_planning_agent
            from modes.swarm import config as _cfg

            # Apply frontend model choices before reading _cfg.PLANNER_MODEL
            _cfg.apply_model_config(model_config)
            planner_model = (
                model_config.get("coordinator")
                or model_config.get("manager")
                or _cfg.PLANNER_MODEL
            )
            critic_model = model_config.get("manager") or planner_model

            planner = create_planning_agent(
                planner_model=planner_model,
                critic_model=critic_model,
                emit_callback=self._emit,
                lang=getattr(self, "_lang", "zh"),
            )

            async def _plan():
                return await planner.analyze(
                    query=user_text,
                    mode="swarm",
                    attached_files=attached_files,
                )

            # Clear stale httpx connections before starting the new event loop.
            try:
                from pydantic_ai.models import _cached_async_http_client
                _cached_async_http_client.cache_clear()
            except Exception:
                pass

            return asyncio.run(_plan())

        except Exception as e:
            self._emit({"event": "log", "level": "warning",
                        "message": f"[Swarm] Planning failed: {e}"})
            return None

    # ── Shared: fallback plan ─────────────────────────────────────────────────

    def _fallback_plan(self, user_text: str):
        """Single-task emergency plan when planning fails or is skipped."""
        from core.planner import PlanResult, TaskNode
        return PlanResult(
            complexity=5, estimated_minutes=5.0,
            recommended_mode="swarm",
            plan_summary=f"直接执行: {user_text[:100]}",
            tasks=[TaskNode(id="1", description=user_text, type="code", depends_on=[])],
        )

    # ── Shared: model config application ─────────────────────────────────────

    def _patch_model_config(self, model_config: Dict) -> None:
        """Apply UI-selected model choices to the swarm mode-local config module."""
        if not model_config:
            return
        from modes.swarm import config as _cfg
        _cfg.apply_model_config(model_config)
