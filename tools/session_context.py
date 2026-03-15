"""
session_context.py — Per-session isolated state via thread-local storage.

Every agent execution runs in its own daemon thread (spawned by AgentBridge /
ChatBridge / SkillBridge).  All previously-global mutable state lives here,
keyed by the running thread, so concurrent sessions can never interfere.

Key design principles:
  • No monkey-patching of global module state.
  • Global tool functions (ask_user, request_skill_usage, MCP stubs) call
    require_context() at *invocation time* to find the current session's overrides.
  • TaskManager instances are per-session; global wrapper functions in
    ManagementTools route to require_context().task_manager.
  • base_dir is thread-local (via BasicTools._base_dir_local).
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Callable, Dict, Optional

_thread_local = threading.local()
_WORK_DATABASE_ROOT = Path("./WorkDatabase")


class SessionContext:
    """
    Isolated state for one agent execution thread.

    Fields
    ------
    session_id          str
    task_manager        TaskManager — fresh instance per session
    base_dir            Path — set by set_task_directory(); read by BasicTools
    stop_event          threading.Event
    current_task        asyncio.Task | None — cancelled on stop()
    current_loop        asyncio.AbstractEventLoop | None
    model_override      dict — {"coordinator": ..., "manager": ..., "worker": ...}
    ask_user_fn         callable | None — replaces stdin ask_user for WS sessions
    mcp_emit_fn         callable | None — MCP tool event emitter for this session
    skill_fns           dict — overrides for request_skill_usage / get_skill_instructions
    """

    def __init__(self, session_id: str = ""):
        from tools.ManagementTools import TaskManager  # avoid circular at module load
        self.session_id    = session_id
        self.task_manager  = TaskManager()
        self.base_dir      = Path(_WORK_DATABASE_ROOT)
        self.stop_event    = threading.Event()
        self.current_task: Optional[asyncio.Task]                    = None
        self.current_loop: Optional[asyncio.AbstractEventLoop]       = None
        self._task_lock    = threading.Lock()
        self.model_override: Dict[str, str]                          = {}
        self.ask_user_fn:   Optional[Callable]                       = None
        self.mcp_emit_fn:   Optional[Callable]                       = None
        self.skill_fns:     Dict[str, Callable]                      = {}

    # ── Stop helpers ──────────────────────────────────────────────────────────

    def request_stop(self):
        self.stop_event.set()
        self._cancel_current_task()

    def clear_stop(self):
        self.stop_event.clear()

    def is_stop_requested(self) -> bool:
        return self.stop_event.is_set()

    def register_agent_task(self, task: asyncio.Task,
                             loop: Optional[asyncio.AbstractEventLoop] = None):
        with self._task_lock:
            self.current_task = task
            if loop is not None:
                self.current_loop = loop

    def _cancel_current_task(self):
        with self._task_lock:
            task = self.current_task
            loop = self.current_loop
            self.current_task = None
        if task and not task.done() and loop and loop.is_running():
            loop.call_soon_threadsafe(task.cancel)

    # ── Model resolution ──────────────────────────────────────────────────────

    def get_model(self, role: str, fallback: str) -> str:
        return self.model_override.get(role, fallback)


# ── Public API ────────────────────────────────────────────────────────────────

def setup_context(session_id: str = "") -> SessionContext:
    """Create a fresh SessionContext for the current thread."""
    ctx = SessionContext(session_id=session_id)
    _thread_local.ctx = ctx
    return ctx


def get_context() -> Optional[SessionContext]:
    """Return the current thread's SessionContext, or None if not set up."""
    return getattr(_thread_local, "ctx", None)


def require_context() -> SessionContext:
    """
    Return current thread's SessionContext.
    Creates a default (no-op) context if called outside a properly set-up
    agent thread (e.g. at module import time or in CLI mode).
    """
    ctx = getattr(_thread_local, "ctx", None)
    if ctx is None:
        ctx = SessionContext(session_id="__default__")
        _thread_local.ctx = ctx
    return ctx
