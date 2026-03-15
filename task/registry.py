"""
task/registry.py — Global agent and task registry.

Single source of truth for all active/recent sessions and their tasks.
The frontend polls /api/agents/status to get a live view of every agent
running across all sessions — this is what "check all agents by frontend" means.

Design:
  • AgentEntry — one per WebSocket session (5 bridges = 1 session)
  • TaskEntry  — one per submitted task (maps to TaskRecord)
  • Registry.snapshot() — serialisable dict the API route returns
  • max 200 completed entries retained (LRU by finish time)
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Optional

MAX_HISTORY = 200   # max completed tasks kept in memory


@dataclass
class AgentEntry:
    """Tracks one WebSocket session (all modes share it)."""
    session_id:   str
    connected_at: float = field(default_factory=time.time)
    last_seen:    float = field(default_factory=time.time)
    # Current mode being executed (None if idle)
    active_mode:  Optional[str]  = None
    active_task:  Optional[str]  = None   # task_id
    # Counters
    total_tasks:  int = 0
    done_tasks:   int = 0
    failed_tasks: int = 0

    def to_dict(self) -> dict:
        return {
            "session_id":   self.session_id,
            "connected_at": self.connected_at,
            "last_seen":    self.last_seen,
            "active_mode":  self.active_mode,
            "active_task":  self.active_task,
            "total_tasks":  self.total_tasks,
            "done_tasks":   self.done_tasks,
            "failed_tasks": self.failed_tasks,
            "idle":         self.active_task is None,
        }


@dataclass
class TaskEntry:
    """Lightweight task record for the registry (from TaskRecord.to_dict)."""
    task_id:     str
    session_id:  str
    mode:        str
    description: str
    priority:    int
    state:       str    # TaskState.value
    created_at:  float
    updated_at:  float
    elapsed_s:   float
    subtasks:    list   = field(default_factory=list)
    metadata:    dict   = field(default_factory=dict)
    result_preview: str = ""
    error_preview:  str = ""

    def to_dict(self) -> dict:
        return {
            "task_id":      self.task_id,
            "session_id":   self.session_id,
            "mode":         self.mode,
            "description":  self.description,
            "priority":     self.priority,
            "state":        self.state,
            "created_at":   self.created_at,
            "updated_at":   self.updated_at,
            "elapsed_s":    self.elapsed_s,
            "subtasks":     self.subtasks,
            "result_preview": self.result_preview,
            "error_preview":  self.error_preview,
        }


class AgentRegistry:
    """
    Thread-safe registry of all sessions and their tasks.
    Imported as a singleton via get_registry().
    """

    def __init__(self) -> None:
        self._lock    = threading.Lock()
        self._agents: dict[str, AgentEntry]         = {}     # session_id → entry
        self._active: dict[str, TaskEntry]          = {}     # task_id → entry (live)
        self._history: OrderedDict[str, TaskEntry]  = OrderedDict()  # LRU

    # ── Session lifecycle ─────────────────────────────────────────────────────

    def register_session(self, session_id: str) -> AgentEntry:
        with self._lock:
            entry = AgentEntry(session_id=session_id)
            self._agents[session_id] = entry
            return entry

    def unregister_session(self, session_id: str) -> None:
        with self._lock:
            self._agents.pop(session_id, None)

    def touch_session(self, session_id: str) -> None:
        with self._lock:
            if session_id in self._agents:
                self._agents[session_id].last_seen = time.time()

    # ── Task lifecycle ────────────────────────────────────────────────────────

    def task_submitted(self, session_id: str, task_id: str, mode: str,
                       description: str, priority: int = 2) -> None:
        entry = TaskEntry(
            task_id=task_id, session_id=session_id, mode=mode,
            description=description, priority=priority,
            state="created", created_at=time.time(),
            updated_at=time.time(), elapsed_s=0.0,
        )
        with self._lock:
            self._active[task_id] = entry
            if session_id in self._agents:
                ag = self._agents[session_id]
                ag.total_tasks += 1
                ag.active_mode = mode
                ag.active_task = task_id

    def task_state_changed(self, task_id: str, new_state: str,
                           elapsed_s: float = 0.0,
                           result: str = "", error: str = "",
                           subtasks: list | None = None) -> None:
        with self._lock:
            entry = self._active.get(task_id)
            if not entry:
                return
            entry.state      = new_state
            entry.updated_at = time.time()
            entry.elapsed_s  = elapsed_s
            if result:
                entry.result_preview = result[:300]
            if error:
                entry.error_preview  = error[:200]
            if subtasks is not None:
                entry.subtasks = subtasks

            terminal = new_state in ("done", "failed", "cancelled")
            if terminal:
                # Move to history
                self._history[task_id] = entry
                self._active.pop(task_id, None)
                # Trim history
                while len(self._history) > MAX_HISTORY:
                    self._history.popitem(last=False)
                # Update agent counters
                sid = entry.session_id
                if sid in self._agents:
                    ag = self._agents[sid]
                    if new_state == "done":
                        ag.done_tasks += 1
                    elif new_state in ("failed", "cancelled"):
                        ag.failed_tasks += 1
                    if ag.active_task == task_id:
                        ag.active_task = None
                        ag.active_mode = None

    def update_subtasks(self, task_id: str, subtasks: list) -> None:
        with self._lock:
            entry = self._active.get(task_id)
            if entry:
                entry.subtasks = subtasks

    # ── Query ─────────────────────────────────────────────────────────────────

    def snapshot(self) -> dict:
        """
        Full serialisable snapshot — returned by /api/agents/status.
        """
        with self._lock:
            agents  = [a.to_dict() for a in self._agents.values()]
            active  = [t.to_dict() for t in self._active.values()]
            history = [t.to_dict() for t in
                       list(self._history.values())[-50:]]  # last 50

        active.sort(key=lambda t: t["updated_at"], reverse=True)
        history.sort(key=lambda t: t["updated_at"], reverse=True)

        return {
            "agents":       agents,
            "active_tasks": active,
            "recent_tasks": history,
            "counts": {
                "sessions":     len(agents),
                "active_tasks": len(active),
                "idle_sessions": sum(1 for a in agents if a["idle"]),
            },
            "ts": time.time(),
        }

    def get_task(self, task_id: str) -> dict | None:
        with self._lock:
            entry = self._active.get(task_id) or self._history.get(task_id)
            return entry.to_dict() if entry else None


# ── Singleton ─────────────────────────────────────────────────────────────────

_REGISTRY: AgentRegistry | None = None


def get_registry() -> AgentRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = AgentRegistry()
    return _REGISTRY
