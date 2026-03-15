"""
task/models.py — Formal task state machine with transition guards.

Every task moves through a strict FSM. No code path can skip states or
transition backward — violations raise InvalidTransition immediately.

TaskState FSM:
  CREATED → QUEUED → PLANNING → RUNNING → DONE
                                        → PAUSED → RUNNING
                                        → RETRYING → QUEUED
                                                   → FAILED
                               → FAILED
  Any live state → CANCELLED
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class TaskState(str, Enum):
    CREATED   = "created"
    QUEUED    = "queued"
    PLANNING  = "planning"
    RUNNING   = "running"
    PAUSED    = "paused"
    RETRYING  = "retrying"
    DONE      = "done"
    FAILED    = "failed"
    CANCELLED = "cancelled"


# Terminal states — no further transitions allowed
TERMINAL: frozenset[TaskState] = frozenset({
    TaskState.DONE, TaskState.FAILED, TaskState.CANCELLED,
})

# Legal forward transitions
TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    TaskState.CREATED:   frozenset({TaskState.QUEUED,   TaskState.CANCELLED}),
    TaskState.QUEUED:    frozenset({TaskState.PLANNING, TaskState.CANCELLED}),
    TaskState.PLANNING:  frozenset({TaskState.RUNNING,  TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.RUNNING:   frozenset({TaskState.DONE, TaskState.PAUSED,
                                    TaskState.RETRYING, TaskState.CANCELLED}),
    TaskState.PAUSED:    frozenset({TaskState.RUNNING,  TaskState.CANCELLED}),
    TaskState.RETRYING:  frozenset({TaskState.QUEUED,   TaskState.FAILED}),
    TaskState.DONE:      frozenset(),
    TaskState.FAILED:    frozenset(),
    TaskState.CANCELLED: frozenset(),
}


class InvalidTransition(ValueError):
    """Raised when code attempts an illegal state transition."""


@dataclass
class TaskRecord:
    """
    Canonical task record — single source of truth for one agent task.
    Created by TaskRegistry; held in memory for the session lifetime.
    """
    id:           str           = field(default_factory=lambda: str(uuid.uuid4()))
    session_id:   str           = ""
    mode:         str           = "agent"   # agent | chat | skill | swarm | swarm_live
    description:  str           = ""
    priority:     int           = 2         # 0=urgent … 4=batch
    state:        TaskState     = TaskState.CREATED

    # Result / error
    result:       str           = ""
    error:        str           = ""

    # Retry tracking
    retries:      int           = 0
    max_retries:  int           = 3

    # Timestamps (Unix float)
    created_at:   float         = field(default_factory=time.time)
    updated_at:   float         = field(default_factory=time.time)
    started_at:   Optional[float] = None
    finished_at:  Optional[float] = None

    # Subtask list (agent/swarm task decomposition)
    subtasks:     list[dict]    = field(default_factory=list)

    # Arbitrary metadata (model names, skill list, …)
    metadata:     dict[str, Any] = field(default_factory=dict)

    # ── State machine ─────────────────────────────────────────────────────────

    def transition(self, new_state: TaskState,
                   result: str = "", error: str = "") -> None:
        """Advance state — raises InvalidTransition for illegal moves."""
        allowed = TRANSITIONS.get(self.state, frozenset())
        if new_state not in allowed:
            raise InvalidTransition(
                f"Task {self.id[:8]}: {self.state} → {new_state} is not allowed"
            )
        self.state      = new_state
        self.updated_at = time.time()
        if result:
            self.result = result
        if error:
            self.error  = error
        if new_state == TaskState.RUNNING and self.started_at is None:
            self.started_at = self.updated_at
        if new_state in TERMINAL:
            self.finished_at = self.updated_at

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL

    @property
    def elapsed_seconds(self) -> float:
        if self.started_at is None:
            return 0.0
        end = self.finished_at or time.time()
        return round(end - self.started_at, 2)

    def to_dict(self) -> dict:
        return {
            "id":           self.id,
            "session_id":   self.session_id,
            "mode":         self.mode,
            "description":  self.description,
            "priority":     self.priority,
            "state":        self.state.value,
            "result":       self.result[:400] if self.result else "",
            "error":        self.error[:200]  if self.error  else "",
            "retries":      self.retries,
            "max_retries":  self.max_retries,
            "created_at":   self.created_at,
            "updated_at":   self.updated_at,
            "started_at":   self.started_at,
            "finished_at":  self.finished_at,
            "elapsed_s":    self.elapsed_seconds,
            "subtasks":     self.subtasks,
            "metadata":     self.metadata,
        }
