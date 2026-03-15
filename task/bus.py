"""
task/bus.py — Typed interaction bus (pub/sub).

All inter-component communication flows through this bus.
Publishers emit typed BusMessage subclasses; subscribers register
handlers per message type.

Design principles:
  • Indirection at every seam — agents never know who is listening
  • asyncio-native — all handlers are awaited concurrently
  • return_exceptions=True — one bad handler never kills others
  • Singleton per process — import get_bus() anywhere
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable

# ── Message types ─────────────────────────────────────────────────────────────

@dataclass
class BusMessage:
    task_id:    str = ""
    session_id: str = ""
    ts: float = field(default_factory=lambda: __import__("time").time())


@dataclass
class TaskSubmitted(BusMessage):
    mode:        str = "agent"
    description: str = ""
    priority:    int = 2


@dataclass
class TaskQueued(BusMessage):
    priority: int = 2


@dataclass
class TaskPlanning(BusMessage):
    pass


@dataclass
class TaskRunning(BusMessage):
    subtask_id: str = ""
    subtask_desc: str = ""


@dataclass
class TaskProgress(BusMessage):
    """Streaming progress — tool calls, steps, etc."""
    step:   str = ""
    token:  str = ""
    detail: Any = None


@dataclass
class TaskPaused(BusMessage):
    question: str = ""


@dataclass
class TaskResumed(BusMessage):
    answer: str = ""


@dataclass
class TaskRetrying(BusMessage):
    attempt: int = 1
    reason:  str = ""


@dataclass
class TaskCompleted(BusMessage):
    result:   str = ""
    elapsed_s: float = 0.0


@dataclass
class TaskFailed(BusMessage):
    error: str = ""


@dataclass
class TaskCancelled(BusMessage):
    pass


@dataclass
class SubtaskCreated(BusMessage):
    subtasks: list = field(default_factory=list)


@dataclass
class SubtaskStarted(BusMessage):
    subtask_id: str = ""
    description: str = ""


@dataclass
class SubtaskCompleted(BusMessage):
    subtask_id: str = ""
    result: str = ""


@dataclass
class SubtaskFailed(BusMessage):
    subtask_id: str = ""
    reason: str = ""


# ── Bus ───────────────────────────────────────────────────────────────────────

Handler = Callable[[BusMessage], Awaitable[None]]


class InteractionBus:
    """
    Async pub/sub bus.  Thread-safe publish via run_coroutine_threadsafe.
    Subscribers register per message type; each publish fans out to all
    handlers concurrently with return_exceptions=True.
    """

    def __init__(self) -> None:
        self._subs: dict[type, list[Handler]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, msg_type: type, handler: Handler) -> None:
        self._subs.setdefault(msg_type, []).append(handler)

    def unsubscribe(self, msg_type: type, handler: Handler) -> None:
        handlers = self._subs.get(msg_type, [])
        if handler in handlers:
            handlers.remove(handler)

    async def publish(self, msg: BusMessage) -> None:
        handlers = self._subs.get(type(msg), [])
        if handlers:
            await asyncio.gather(*(h(msg) for h in handlers),
                                 return_exceptions=True)

    def publish_sync(self, msg: BusMessage) -> None:
        """Publish from a non-async thread (e.g. bridge _execute thread)."""
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.publish(msg), self._loop)


# ── Singleton ──────────────────────────────────────────────────────────────────

_BUS: InteractionBus | None = None


def get_bus() -> InteractionBus:
    global _BUS
    if _BUS is None:
        _BUS = InteractionBus()
    return _BUS
