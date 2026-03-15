"""
SwarmInbox — File-based inbox + task board for On-time swarm communication.

Modelled after Claude Code's TeammateTool architecture (shipped Feb 2026):
  • Each agent has a JSON inbox file on disk (append-only list of messages)
  • Shared task board: one JSON file per task with status + ownership
  • All writes are atomic (tempfile → os.replace) — safe across asyncio tasks
  • Lead can message any worker; workers message only the lead
  • Workers self-claim available tasks by setting owner field

Directory layout:
  WorkDatabase/swarm/{session_id}/
    config.json            ← team metadata
    inboxes/
      team-lead.json       ← lead's inbox (workers report here)
      worker-1.json        ← worker inbox (lead sends tasks/instructions)
      worker-2.json
    tasks/
      1.json               ← task record
      2.json

Message schema (per inbox entry):
  {"id": uuid, "from": str, "to": str, "text": str,
   "timestamp": float, "read": bool}

Task schema:
  {"id": str, "description": str, "type": str, "depends_on": [...],
   "status": "pending"|"in_progress"|"completed"|"failed",
   "owner": str|null, "result": str, "elapsed_s": float,
   "skill_hint": str, "tool_hints": [...]}
"""

import asyncio
import json
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from core.planner import TaskNode

_ROOT    = Path(__file__).resolve().parent.parent
_WORK_DB = _ROOT / "WorkDatabase"


# ── SwarmInbox ─────────────────────────────────────────────────────────────────
class SwarmInbox:
    """
    Thread-safe / asyncio-safe file-based inbox and task board.

    All writes are atomic via tempfile + os.replace.
    An asyncio.Lock guards in-process concurrent access within one session.
    """

    TEAM_LEAD = "team-lead"

    def __init__(self, session_id: str):
        self.session_id = session_id
        self._base      = _WORK_DB / "swarm" / session_id
        self._inboxes   = self._base / "inboxes"
        self._tasks_dir = self._base / "tasks"
        self._lock      = asyncio.Lock()
        self._base.mkdir(parents=True, exist_ok=True)
        self._inboxes.mkdir(exist_ok=True)
        self._tasks_dir.mkdir(exist_ok=True)

    # ── Lifecycle ──────────────────────────────────────────────────────────────
    def init_team(self, worker_names: List[str]):
        """Write config.json and create empty inboxes."""
        config = {
            "session_id": self.session_id,
            "members":    [self.TEAM_LEAD] + worker_names,
            "created_at": time.time(),
        }
        self._write_atomic(self._base / "config.json", config)
        # Create empty inboxes
        for name in [self.TEAM_LEAD] + worker_names:
            inbox_path = self._inboxes / f"{name}.json"
            if not inbox_path.exists():
                self._write_atomic(inbox_path, [])

    def init_tasks(self, tasks: List[TaskNode]):
        """Write initial task JSON files (all status=pending)."""
        for task in tasks:
            record = {
                "id":          task.id,
                "description": task.description,
                "type":        task.type,
                "depends_on":  task.depends_on,
                "skill_hint":  task.skill_hint,
                "tool_hints":  task.tool_hints,
                "status":      "pending",
                "owner":       None,
                "result":      "",
                "elapsed_s":   0.0,
                "created_at":  time.time(),
                "updated_at":  time.time(),
            }
            self._write_atomic(self._tasks_dir / f"{task.id}.json", record)

    def cleanup(self):
        """Remove the session directory after completion."""
        import shutil
        try:
            shutil.rmtree(self._base, ignore_errors=True)
        except Exception:
            pass

    # ── Messaging ──────────────────────────────────────────────────────────────
    async def send(self, from_agent: str, to_agent: str, text: str) -> str:
        """
        Send a plain-text message to another agent's inbox.
        Returns the message ID.
        Plain text only — no structured JSON payloads (Claude Code design rule).
        """
        msg_id = str(uuid.uuid4())[:8]
        msg = {
            "id":        msg_id,
            "from":      from_agent,
            "to":        to_agent,
            "text":      text,
            "timestamp": time.time(),
            "read":      False,
        }
        async with self._lock:
            inbox_path = self._inboxes / f"{to_agent}.json"
            messages   = self._read_json(inbox_path, [])
            messages.append(msg)
            self._write_atomic(inbox_path, messages)
        return msg_id

    async def read_inbox(self, agent: str, mark_read: bool = True) -> List[Dict]:
        """Read all unread messages for agent. Optionally marks them as read."""
        async with self._lock:
            inbox_path = self._inboxes / f"{agent}.json"
            messages   = self._read_json(inbox_path, [])
            unread     = [m for m in messages if not m["read"]]
            if mark_read and unread:
                for m in messages:
                    m["read"] = True
                self._write_atomic(inbox_path, messages)
        return unread

    async def broadcast(self, from_agent: str, text: str, workers: List[str]):
        """Send the same message to every worker's inbox."""
        for worker in workers:
            if worker != from_agent:
                await self.send(from_agent, worker, text)

    # ── Task board ─────────────────────────────────────────────────────────────
    async def list_tasks(self, status: Optional[str] = None) -> List[Dict]:
        """List all tasks, optionally filtered by status."""
        async with self._lock:
            tasks = []
            for f in sorted(self._tasks_dir.glob("*.json")):
                record = self._read_json(f, {})
                if record:
                    if status is None or record.get("status") == status:
                        tasks.append(record)
            return sorted(tasks, key=lambda t: (int(t["id"]) if str(t["id"]).isdigit() else 0, t["id"]))

    async def claim_task(self, task_id: str, worker: str) -> bool:
        """
        Atomically claim a task if it is still pending and unowned.
        Returns True if claim succeeded, False if race-lost or worker excluded.

        A worker is excluded from a task when it previously failed the quality
        gate for that task — the exclusion is recorded in record["excluded_workers"]
        by release_task(excluded_worker=...).  This prevents the same worker from
        re-claiming a task it already produced bad output for.
        """
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
            if not record:
                return False
            if record["status"] != "pending" or record["owner"] is not None:
                return False   # already claimed
            # Honour quality-gate exclusions
            excluded = record.get("excluded_workers") or []
            if worker in excluded:
                return False   # this worker already failed quality gate for this task
            record["status"]     = "in_progress"
            record["owner"]      = worker
            record["updated_at"] = time.time()
            self._write_atomic(path, record)
            return True

    async def complete_task(self, task_id: str, worker: str,
                            result: str, elapsed_s: float, success: bool = True):
        """Mark a task as completed or failed with the worker's result."""
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
            if not record:
                return
            record["status"]     = "completed" if success else "failed"
            record["result"]     = result[:2000]   # cap stored result
            record["elapsed_s"]  = round(elapsed_s, 2)
            record["updated_at"] = time.time()
            self._write_atomic(path, record)

    async def unblock_dependents(self, completed_task_id: str) -> List[str]:
        """
        After a task completes, find tasks that were blocked only by it.
        Returns list of newly unblocked task IDs.
        """
        async with self._lock:
            all_tasks = []
            for f in sorted(self._tasks_dir.glob("*.json")):
                record = self._read_json(f, {})
                if record:
                    all_tasks.append(record)

        completed_ids = {
            t["id"] for t in all_tasks
            if t["status"] in ("completed",)
        }
        completed_ids.add(completed_task_id)

        unblocked = []
        for t in all_tasks:
            if t["status"] != "pending" or t["owner"] is not None:
                continue
            deps = t.get("depends_on", [])
            if deps and all(d in completed_ids for d in deps):
                unblocked.append(t["id"])
        return unblocked

    async def get_task_result(self, task_id: str) -> Optional[str]:
        """Get the result of a completed task (for handoff context)."""
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
            if record and record.get("status") == "completed":
                return record.get("result", "")
        return None

    async def release_task(self, task_id: str, reason: str = "",
                           excluded_worker: str = "") -> bool:
        """
        Supervisor-only: reset an in_progress task back to pending so another
        worker can claim it. Clears owner. Returns True if the task was released.

        If excluded_worker is provided, that worker's name is stored in the
        record so claim_task() can refuse to re-assign the task to the same
        worker that just failed the quality gate.
        """
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
            if not record or record.get("status") != "in_progress":
                return False
            record["status"]     = "pending"
            record["owner"]      = None
            record["updated_at"] = time.time()
            if reason:
                record["rescue_note"] = reason[:300]
            if excluded_worker:
                # Accumulate exclusions so multiple failed workers are all blocked.
                existing = record.get("excluded_workers") or []
                if excluded_worker not in existing:
                    existing.append(excluded_worker)
                record["excluded_workers"] = existing
            self._write_atomic(path, record)
        return True

    async def fail_task(self, task_id: str, reason: str = "") -> bool:
        """
        Supervisor-only: mark any non-completed task as failed (e.g. deadlock).
        Returns True if the record was updated.
        """
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
            if not record or record.get("status") == "completed":
                return False
            record["status"]     = "failed"
            record["result"]     = reason[:300]
            record["updated_at"] = time.time()
            self._write_atomic(path, record)
        return True

    async def reopen_task(self, task_id: str) -> bool:
        """
        Supervisor-only: reset a failed or abandoned task back to 'pending'
        so workers can claim and retry it.  Never kills the swarm — just re-queues.
        Returns True if the record was updated.

        Clears excluded_workers on reopen: the next retry should be attempted by
        a fresh worker (or the original worker if no other is available), so we
        reset the exclusion list rather than permanently blacklisting workers.
        The quality-gate exclusion will be re-applied by release_task() if the
        new worker also fails the quality gate.
        """
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
            if not record or record.get("status") == "completed":
                return False   # completed tasks are immutable
            record["status"]           = "pending"
            record["owner"]            = None
            record["result"]           = ""   # use empty string, not None, to avoid null propagation
            record["excluded_workers"] = []   # clear stale exclusions on reopen
            record["updated_at"]       = time.time()
            self._write_atomic(path, record)
        return True

    async def get_task_updated_at(self, task_id: str) -> float:
        """Return the updated_at timestamp of a task (0.0 if not found)."""
        async with self._lock:
            path   = self._tasks_dir / f"{task_id}.json"
            record = self._read_json(path, {})
        return record.get("updated_at", 0.0) if record else 0.0


    async def snapshot(self) -> dict:
        """Return {task_id: record} snapshot of the full task board."""
        async with self._lock:
            snap = {}
            for f in sorted(self._tasks_dir.glob("*.json")):
                record = self._read_json(f, {})
                if record:
                    snap[record["id"]] = record
        return snap

    # ── Helpers ────────────────────────────────────────────────────────────────
    def _read_json(self, path: Path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    def _write_atomic(self, path: Path, data):
        """Write JSON atomically using tempfile → rename."""
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=path.parent, prefix=".tmp_", suffix=".json"
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
            raise
