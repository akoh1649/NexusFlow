"""
modes/base.py — BaseAgentBridge: shared interface for all mode bridges.

Every mode bridge (Agent, Chat, Skill, Swarm·DAG, Swarm·Live) inherits
from this base class.  It provides:

  1. Standard constructor signature
  2. _emit() — thread-safe event queue put
  3. _publish() — publish to the typed interaction bus + update registry
  4. _begin_task() / _end_task() — registry lifecycle hooks
  5. run_tok generation — prevents stale sentinel races
  6. stop() / provide_answer() — uniform control interface
  7. _fmt_err() — clean error formatting (no raw tracebacks in UI)

Subclasses implement:
  run(user_text, model_config, **kwargs) → int   (return run_tok)
  get_history() → list
  _execute(...)   (runs in a daemon thread)
"""
from __future__ import annotations

import asyncio
import logging
import queue
import threading
import traceback
import uuid
from typing import Any, Dict, Optional


def _fmt_err(e: Exception, model: str = "") -> str:
    """Return a clean, actionable error message — no raw tracebacks in UI.

    Defined at module level so every bridge can import it with:
        from modes.base import _fmt_err
    instead of maintaining five identical local copies.
    """
    try:
        from config.provider import wrap_api_errors
        msg = wrap_api_errors(e, model)
        if not msg.startswith("[API Error]"):
            return msg  # known error type — clean message
    except Exception:
        pass
    first_line = str(e).split("\n")[0][:300]
    return f"[Error] {type(e).__name__}: {first_line}"


class BaseAgentBridge:
    """
    Shared base for all NexusFlow mode bridges.
    Subclasses must call super().__init__() and implement run() + _execute().
    """

    mode_name: str = "base"   # override in subclass: "agent", "chat", "skill", …

    def __init__(self, session_id: str, event_queue: asyncio.Queue,
                 loop: asyncio.AbstractEventLoop) -> None:
        self.session_id = session_id
        self._eq        = event_queue
        self._loop      = loop
        self._stop      = threading.Event()
        self._thread:   Optional[threading.Thread] = None
        self._answer_q: queue.Queue = queue.Queue()
        self._history:  list = []
        self._run_tok:  int  = 0
        self._task_id:  Optional[str] = None   # current TaskRecord id in registry

        # Per-session logger (subclasses may override)
        import core.logger as _clog
        self._log = _clog.setup_session_logger(
            session_id, self.mode_name, f"{self.mode_name}_session"
        )

    # ── Public control API ────────────────────────────────────────────────────

    def stop(self) -> None:
        self._log.info(f"[{self.__class__.__name__}] stop() called")
        self._stop.set()
        self._answer_q.put("__stop__")

    def provide_answer(self, answer: str) -> None:
        self._answer_q.put(answer)

    def get_history(self) -> list:
        return list(self._history)

    # ── Emit helpers ──────────────────────────────────────────────────────────

    def _emit(self, event: Dict[str, Any]) -> None:
        """Put event onto the asyncio event queue (thread-safe)."""
        asyncio.run_coroutine_threadsafe(self._eq.put(event), self._loop)

    def _publish_bus(self, msg) -> None:
        """Publish to the global typed interaction bus (best-effort)."""
        try:
            from task.bus import get_bus
            get_bus().publish_sync(msg)
        except Exception:
            pass

    # ── Registry integration ──────────────────────────────────────────────────

    def _begin_task(self, description: str, mode: str = "", priority: int = 2) -> str:
        """Register a new task; returns task_id for tracking."""
        task_id = str(uuid.uuid4())
        self._task_id = task_id
        try:
            from task.registry import get_registry
            get_registry().task_submitted(
                self.session_id, task_id,
                mode or self.mode_name, description, priority,
            )
        except Exception:
            pass
        return task_id

    def _update_task_state(self, state: str, result: str = "",
                            error: str = "", subtasks: list | None = None) -> None:
        if not self._task_id:
            return
        try:
            from task.registry import get_registry
            get_registry().task_state_changed(
                self._task_id, state, result=result,
                error=error, subtasks=subtasks,
            )
        except Exception:
            pass

    def _end_task(self, state: str = "done",
                  result: str = "", error: str = "") -> None:
        self._update_task_state(state, result=result, error=error)
        self._task_id = None

    # ── Run token management ──────────────────────────────────────────────────

    def _next_tok(self) -> int:
        """Increment and return the run token; join any old thread first."""
        if self._thread is not None and self._thread.is_alive():
            self._log.info(f"[{self.__class__.__name__}] joining previous thread…")
            self._stop.set()
            self._answer_q.put("__stop__")
            # Reduced from 8s → 3s: stop-watcher coroutines now cancel asyncio
            # tasks within 0.25–0.5 s, so 3 s is generous even for cleanup paths.
            self._thread.join(timeout=3)
            if self._thread.is_alive():
                self._log.warning(
                    f"[{self.__class__.__name__}] previous thread did not exit in 3s — "
                    "proceeding anyway (old thread will see _stop on next check)"
                )
        self._run_tok += 1
        self._stop.clear()
        # Drain stale answers
        while not self._answer_q.empty():
            try:
                self._answer_q.get_nowait()
            except Exception:
                break
        return self._run_tok

    def _spawn(self, target, args=()) -> None:
        self._thread = threading.Thread(target=target, args=args, daemon=True)
        self._thread.start()

    # ── Error formatting ──────────────────────────────────────────────────────

    @staticmethod
    def _fmt_err(e: Exception, model: str = "") -> str:
        """Return a clean error message — no raw tracebacks in UI."""
        try:
            from config.provider import wrap_api_errors
            msg = wrap_api_errors(e, model)
            if not msg.startswith("[API Error]"):
                return msg
        except Exception:
            pass
        first_line = str(e).split("\n")[0][:300]
        return f"[Error] {type(e).__name__}: {first_line}"

    # ── Sentinel emission (called at end of _execute) ─────────────────────────

    def _done_sentinel(self, run_tok: int) -> None:
        """Emit the generation-token sentinel that drain_with_stop() waits for."""
        asyncio.run_coroutine_threadsafe(
            self._eq.put({"__done__": run_tok}), self._loop
        )
