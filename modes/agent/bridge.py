"""
modes/agent/bridge.py — Agent mode WebSocket bridge.

Extends BaseAgentBridge (modes/base.py).

Responsibilities:
  1. Build mode-local tool lists (file/web/skill/MCP/toolset/memory)
  2. Build Manager tools (TodoList + execute_task_with_worker)
  3. Apply model config from frontend model_config dict
  4. Patch task events → WebSocket events + AgentRegistry
  5. Patch ask_user → WebSocket
  6. Patch skill access → auto-approve + emit events
  7. Patch MCP tools → emit events
  8. Run PlanningAgent + await user confirmation
  9. Run agent system and emit final response
 10. Stop on request
"""

from __future__ import annotations
from config.provider import wrap_api_errors
from modes.base import BaseAgentBridge, _fmt_err

import asyncio
import logging
import queue
import re
import threading
import traceback
from typing import Any, Dict, List, Optional

# ── Mode-local config (no global state) ──────────────────────────────────────
from modes.agent import config as _cfg

# _fmt_err is imported from modes.base (single canonical definition)

# ── Logging ───────────────────────────────────────────────────────────────────

class WSLogHandler(logging.Handler):
    def __init__(self, callback):
        super().__init__()
        self._cb = callback

    def emit(self, record):
        try:
            self._cb({"event": "log", "level": record.levelname.lower(),
                      "message": self.format(record)})
        except Exception:
            pass


class AgentBridge(BaseAgentBridge):
    """Bridge between WebSocket sessions and the 3-tier agent system."""
    mode_name = "agent"
    """Bridge between WebSocket sessions and the 3-tier agent system."""

    def __init__(self, session_id: str, event_queue: asyncio.Queue,
                 loop: asyncio.AbstractEventLoop):
        super().__init__(session_id, event_queue, loop)
        self._current_task_id: Optional[str] = None
        self._last_task_dir:   Optional[str] = None   # persisted per conv for continuity
        self._token_stats: dict = {"input": 0, "output": 0, "total": 0, "requests": 0}
        self._continuation_dir: Optional[str] = None  # set by server for follow-up runs
        self._active_skill_names: list = []  # skills chosen by user this run (empty = none)
        self._active_mcp_names:   list = []  # MCP servers chosen by user (empty = none)
        self._log.info(f"[AgentBridge] Initialised — session {session_id[:8]}")

    # ── Public API ────────────────────────────────────────────────────────────

    def run(self, user_text: str, model_config: Dict[str, str],
            prior_history: list = None, attached_files: list = None,
            mode: str = "code", skill_names: list = None,
            skip_planning: bool = False, lang: str = "zh",
            continuation_dir: str = None,
            mcp_names: list = None) -> int:
        import core.logger as _clog
        self._lang = lang
        task_name = user_text[:30].replace(" ", "_") if user_text else "agent"
        self._log = _clog.setup_session_logger(self.session_id, "agent", task_name)
        self._log.info(f"[AgentBridge] run() mode={mode} text={user_text[:60]!r}")
        # Register task in global registry
        self._begin_task(user_text[:120], mode=f"agent_{mode}")
        self._update_task_state("queued")
        # Join old thread + get fresh run token
        _tok = self._next_tok()
        self._mode = mode
        self._continuation_dir = continuation_dir
        self._active_skill_names = list(skill_names) if skill_names else []
        self._active_mcp_names   = list(mcp_names)   if mcp_names   else []
        if prior_history is not None:
            self._history = list(prior_history)
        self._spawn(
            self._execute,
            (user_text, model_config, attached_files, mode, skill_names, skip_planning, _tok),
        )
        return _tok

    def get_history(self) -> list:
        return list(self._history)

    def stop(self):
        self._log.info("[AgentBridge] stop() called")
        self._stop.set()
        self._answer_q.put("__stop__")
        if self._task_id is not None:
            self._end_task("cancelled")
        try:
            from modes.agent.executor import request_stop
            request_stop()
        except Exception:
            pass

    def provide_answer(self, answer: str):
        self._answer_q.put(answer)

    # ── Internal ──────────────────────────────────────────────────────────────

    # _emit() inherited from BaseAgentBridge

    def _execute(self, user_text, model_config, attached_files, mode,
                 skill_names, skip_planning, _run_tok: int = 0):
        log = self._log
        log.info(f"[AgentBridge] _execute() mode={mode} text={user_text[:60]!r}")
        # Set language for this thread
        from core.i18n import set_lang, t
        set_lang(getattr(self, "_lang", "zh"))
        try:
            from modes.agent.executor import (
                run_agent_system, StopRequested, clear_stop,
            )
            clear_stop()
            self._token_stats = {"input": 0, "output": 0, "total": 0, "requests": 0}

            # Apply model config to local module vars
            _cfg.apply_model_config(model_config)

            # Build tool lists (mode-local)
            worker_tools    = self._build_worker_tools(mode)
            worker_tools    = self._patch_worker_tools(worker_tools)  # Fix 4: emit tool events
            manager_tools   = self._build_manager_tools(worker_tools, mode)
            coordinator_tools = self._build_coordinator_tools(manager_tools, worker_tools)

            # Set up logging
            import core.logger as agent_logger
            from tools.worker_tools import set_task_directory, _set_base_dir
            task_name = re.sub(r"[^\w\-]", "_", user_text[:30])
            agent_logger.setup_task_logger(task_name)
            # ── Continuation: reuse the same working dir as the previous run ──
            _cdir = getattr(self, "_continuation_dir", None)
            if _cdir:
                from pathlib import Path as _Path
                _cd = _Path(_cdir)
                if _cd.exists():
                    _set_base_dir(_cd)
                    self._last_task_dir = str(_cd)
                    log.info(f"[AgentBridge] Continuation — reusing task dir: {_cd.name}")
                else:
                    self._last_task_dir = str(set_task_directory(task_name, session_id=self.session_id))
            else:
                self._last_task_dir = str(set_task_directory(task_name, session_id=self.session_id))
            self._patch_logging()

            from task.task_manager import task_manager as tm
            tm.reset()

            self._emit({"event": "step", "stepType": "phase",
                        "icon": "🤖", "text": t("phase_coordinator_start")})
            self._emit({"event": "mode", "mode": mode,
                        "label": t(f"mode_{mode}", mode=mode)})

            # ── Planning ──────────────────────────────────────────────────────
            if not skip_planning and user_text.strip():
                plan = self._run_planning(user_text, mode, skill_names or [],
                                         attached_files or [])
                if plan is not None:
                    self._emit({"event": "plan_ready",
                                "plan": plan.to_frontend_dict(),
                                "message": t("plan_ready")})
                    try:
                        from config.app_settings import PLAN_CONFIRM_TIMEOUT_S
                        ans = self._answer_q.get(timeout=PLAN_CONFIRM_TIMEOUT_S)
                        if str(ans).strip() == "__stop__" or self._stop.is_set():
                            self._emit({"event": "stopped", "message": t("stopped")})
                            self._end_task("cancelled")
                            return
                        if str(ans).strip().lower() in ("skip", "cancel", "取消"):
                            self._emit({"event": "plan_skipped",
                                        "message": t("plan_skipped")})
                        else:
                            # Accept edited tasks if the answer contains JSON tasks
                            _ans_str = str(ans).strip()
                            if _ans_str.startswith("confirmed:"):
                                try:
                                    import json as _json
                                    _edited = _json.loads(_ans_str[len("confirmed:"):])
                                    if isinstance(_edited, list) and _edited:
                                        from core.planner import TaskNode
                                        # C3 FIX: match by id field, not positional index.
                                        # Positional indexing silently mis-assigns descriptions
                                        # when the user reorders or adds tasks in the plan editor.
                                        _orig_by_id = {t.id: t for t in plan.tasks}
                                        plan.tasks = [
                                            TaskNode(
                                                id=str(_t.get("id", k + 1)),
                                                description=_t.get("description")
                                                    or _orig_by_id.get(str(_t.get("id", k+1)),
                                                       TaskNode(id="", description="")).description,
                                                type=_t.get("type")
                                                    or _orig_by_id.get(str(_t.get("id", k+1)),
                                                       TaskNode(id="", description="")).type,
                                                depends_on=_t.get("depends_on", []),
                                                estimated_seconds=_t.get("estimated_seconds", 60),
                                                skill_hint=_t.get("skill_hint", ""),
                                                tool_hints=_t.get("tool_hints", []),
                                            )
                                            for k, _t in enumerate(_edited)
                                        ]
                                except Exception:
                                    pass  # ignore parse errors, use original plan
                            self._emit({"event": "plan_confirmed",
                                        "message": t("plan_confirmed"),
                                        "tasks": [{"id": tk.id, "description": tk.description, "type": getattr(tk, "type", "code")} for tk in plan.tasks]})
                    except Exception:
                        # queue.Empty (timeout) or any other error — auto-confirm
                        # but notify the frontend so users know why execution started.
                        from config.app_settings import PLAN_CONFIRM_TIMEOUT_S
                        self._emit({
                            "event":   "plan_timeout_notice",
                            "timeout": PLAN_CONFIRM_TIMEOUT_S,
                            "message": (
                                f"计划确认超时（{PLAN_CONFIRM_TIMEOUT_S}s），已自动确认并继续执行。"
                                if getattr(self, "_lang", "zh") == "zh"
                                else f"Plan confirmation timed out after {PLAN_CONFIRM_TIMEOUT_S}s — auto-confirmed."
                            ),
                        })
                        self._emit({"event": "plan_confirmed",
                                    "message": t("plan_timeout"),
                                    "tasks": [{"id": tk.id, "description": tk.description, "type": getattr(tk, "type", "code")} for tk in plan.tasks]})

            # ── Skill execution text injection ────────────────────────────────
            # When called from SkillBridge, _skill_execution_text holds the full
            # skill-enriched prompt (booster + task instructions).  Planning used
            # the original clean user_text; we now swap to the enriched version
            # so the Coordinator and Workers receive the full skill context.
            _exec_text = getattr(self, "_skill_execution_text", None)
            if _exec_text:
                user_text = _exec_text
                log.info("[AgentBridge] Skill execution text injected (%d chars)", len(user_text))

            # Coordinator is now running — single status emit
            self._emit({"event": "step", "stepType": "phase",
                        "icon": "🧭", "text": t("phase_coordinator_dispatch")})

            import asyncio as _aio
            try:
                _msgs, _usage = run_agent_system(
                    user_text, self._history,
                    attached_files=attached_files or [],
                    mode=mode,
                    coordinator_model=_cfg.COORDINATOR_MODEL,
                    coordinator_parameter=_cfg.coordinator_parameter,
                    coordinator_tools=coordinator_tools,
                )
                self._history = _msgs
                self._token_stats["input"]    += _usage.get("input_tokens",  0)
                self._token_stats["output"]   += _usage.get("output_tokens", 0)
                self._token_stats["total"]    += _usage.get("total_tokens",  0)
                self._token_stats["requests"] += _usage.get("requests",      0)
            except (StopRequested, _aio.CancelledError):
                self._emit({"event": "stopped", "message": t("stopped")})
                self._end_task("cancelled")
                return

            self._emit_final_response()
            self._emit({"event": "token_usage",
                        "input":    self._token_stats["input"],
                        "output":   self._token_stats["output"],
                        "total":    self._token_stats["total"],
                        "requests": self._token_stats["requests"],
                        "task_dir": self._last_task_dir or ""})
            self._emit({"event": "agent_done"})
            self._end_task("done")

        except asyncio.CancelledError:
            log.info("[AgentBridge] cancelled by stop signal")
            self._emit({"event": "stopped", "message": t("stopped")})
            self._end_task("cancelled")
        except Exception as e:
            log.error(f"[AgentBridge] execute error: {e}\n{traceback.format_exc()}")
            self._emit({"event": "error",
                        "message": f"{t('exec_error')}: {_fmt_err(e, model)}"})
            self._end_task("failed", error=str(e)[:200])
        finally:
            # Remove the per-run WS log handler to prevent handler accumulation
            # across multiple tasks in the same session.
            try:
                import core.logger as _cl
                _l = _cl.get_logger()
                if hasattr(self, "_ws_log_handler") and self._ws_log_handler in _l.handlers:
                    _l.removeHandler(self._ws_log_handler)
            except Exception:
                pass
            # Restore task_manager singleton methods to their originals so that
            # the next session's patches don't stack on top of this session's patches.
            try:
                if hasattr(self, "_tm_originals"):
                    _tm, _oc, _oip, _ocp, _of = self._tm_originals
                    _tm.create_todo_list      = _oc
                    _tm.mark_task_in_progress = _oip
                    _tm.mark_task_complete    = _ocp
                    _tm.mark_task_failed      = _of
                    del self._tm_originals
            except Exception:
                pass
            self._done_sentinel(_run_tok)

    # ── Tool list builders ────────────────────────────────────────────────────

    def _build_worker_tools(self, mode: str) -> list:
        """Build the Worker tool list with patched skill/ask_user/MCP tools."""
        from tools.worker_tools import (
            list_files, read_file, write_file, append_to_file, delete_file,
            create_directory, delete_directory, search_in_files, search_web,
            fetch_webpage, run_command, execute_file, generate_image,
            ask_user as _orig_ask_user, read_uploaded_file, list_uploaded_files,
        )
        from tools.extract import extract_text

        tools = [
            list_files, read_file, write_file, append_to_file, delete_file,
            create_directory, delete_directory, search_in_files, search_web,
            fetch_webpage, run_command, execute_file, generate_image,
            self._make_ws_ask_user(), read_uploaded_file, list_uploaded_files,
            extract_text,
        ]

        # Skill tools (patched)
        tools.extend(self._make_skill_tools())

        # Toolset tools
        try:
            from toolset.manager import toolset_tools
            tools.extend(toolset_tools)
        except Exception:
            pass

        # Memory tools
        try:
            from tools.memory_manager import memory_tools
            tools.extend(memory_tools)
        except Exception:
            pass

        # MCP tools (patched with emit)
        tools.extend(self._make_mcp_tools())

        return tools

    def _build_manager_tools(self, worker_tools: list, mode: str) -> list:
        """Build Manager tools: TodoList management + execute_task_with_worker wrapper."""
        from task.task_manager import (
            create_todo_list, get_todo_list, mark_task_complete,
            mark_task_failed, get_final_summary, get_next_pending_task,
            check_task_can_retry,
        )

        bridge = self
        mode_ref = [mode]  # mutable for closure

        # Patch TodoList event emitters
        _orig_create      = create_todo_list
        _orig_in_progress = None  # will be patched on task_manager
        _orig_complete    = mark_task_complete
        _orig_failed      = mark_task_failed

        from task.task_manager import task_manager as tm

        def snap():
            return [{"id": t.id, "description": t.description,
                     "status": t.status.value, "result": t.result,
                     "retry_count": t.retry_count}
                    for tid in tm.task_order for t in [tm.tasks[tid]]]

        # Snapshot originals BEFORE patching — prevents infinite recursion
        # (each patch would otherwise call tm.X which is already the patch itself)
        _orig_create      = tm.create_todo_list
        _orig_in_progress = tm.mark_task_in_progress
        _orig_complete    = tm.mark_task_complete
        _orig_failed      = tm.mark_task_failed

        def patched_create(tasks_json):
            r = _orig_create(tasks_json)
            _snap = snap()
            bridge._emit({"event": "tasks_created", "tasks": _snap})
            bridge._update_task_state("running", subtasks=_snap)
            return r

        def patched_in_progress(task_id):
            r = _orig_in_progress(task_id)
            s = snap()
            task = next((t for t in s if t["id"] == task_id), {})
            bridge._current_task_id = task_id  # Fix 4: track for worker_tool_call routing
            bridge._emit({"event": "task_started", "task_id": task_id,
                          "description": task.get("description", ""), "tasks": s})
            return r

        def patched_complete(task_id, result=""):
            r = _orig_complete(task_id, result)
            if bridge._current_task_id == task_id:
                bridge._current_task_id = None
            bridge._emit({"event": "task_completed", "task_id": task_id,
                          "result": result[:300], "tasks": snap()})
            return r

        def patched_failed(task_id, reason=""):
            r = _orig_failed(task_id, reason)
            if bridge._current_task_id == task_id:
                bridge._current_task_id = None
            bridge._emit({"event": "task_failed", "task_id": task_id,
                          "reason": reason[:300], "tasks": snap()})
            return r

        tm.create_todo_list      = patched_create
        tm.mark_task_in_progress = patched_in_progress
        tm.mark_task_complete    = patched_complete
        tm.mark_task_failed      = patched_failed
        # Save originals on the bridge so _execute can restore them in its finally block.
        # Without this, concurrent sessions overwrite each other's singleton patches.
        self._tm_originals = (tm, _orig_create, _orig_in_progress, _orig_complete, _orig_failed)

        # execute_task_with_worker closure (captures mode-local config)
        from modes.agent.prompts import get_worker_prompt

        async def execute_task_with_worker(
            task_description: str, user_goal: str = "", retry_info: str = "",
            task_id: str = "",
        ):
            """Run a Worker agent for the given task.

            Args:
                task_description: What to do (full description with context).
                user_goal:        The overarching user request — always pass this.
                retry_info:       Optional retry context if reattempting a failed task.
                task_id:          TodoList task ID.  Always pass this so the Agent
                                  Monitor and plan card update in real time.
            """
            from task.worker import execute_task_with_worker as _exec
            from modes.agent.executor import (
                is_stop_requested, StopRequested, register_agent_task,
            )
            # Auto-emit task_started if caller passed task_id.
            # This ensures step cards appear even when Manager calls
            # execute_task_with_worker() directly without going through
            # get_next_pending_task() first.
            if task_id:
                _t = tm.tasks.get(str(task_id))
                if _t and _t.status.value == "pending":
                    patched_in_progress(str(task_id))
            return await _exec(
                task_description=task_description,
                user_goal=user_goal,
                retry_info=retry_info,
                worker_model=_cfg.WORKER_MODEL,
                worker_parameter=_cfg.worker_parameter,
                worker_tools=worker_tools,
                worker_system_prompt=get_worker_prompt(mode_ref[0], _cfg.WORKER_MODEL),
                stop_checker=is_stop_requested,
                stop_exception_cls=StopRequested,
                register_task_fn=register_agent_task,
            )

        # M1: Parallel batch executor — dispatches all ready tasks simultaneously.
        # When the TodoList has multiple independent tasks (same dependency level),
        # the Manager can call this instead of execute_task_with_worker one-at-a-time
        # to get true parallelism and reduce wall-clock time by up to N×.
        #
        # FIX (v26 evaluation): pydantic-ai Manager tools are invoked in a sync
        # thread executor, not inside an asyncio event loop.  The original `async def`
        # was never awaitable from that context and would silently return a coroutine
        # object instead of executing.  This wrapper uses asyncio.run() to create a
        # fresh event loop for the parallel batch, making it callable from the sync
        # Manager thread while still using asyncio.gather() internally.
        def execute_parallel_batch(
            task_ids: list, user_goal: str = ""
        ) -> str:
            """
            Execute multiple independent tasks simultaneously using asyncio.gather.
            Use when get_all_ready_tasks() returns 2+ tasks with no mutual dependencies.

            Parameters:
                task_ids: List of task IDs (strings) to dispatch in parallel.
                          All must be PENDING with satisfied dependencies.
                user_goal: The overarching user objective (injected into every worker).

            Returns a JSON summary of results keyed by task_id.
            """
            import asyncio as _asyncio
            import json as _json
            from task.worker import execute_task_with_worker as _exec
            from modes.agent.executor import is_stop_requested, StopRequested, register_agent_task

            if not task_ids:
                return "No task IDs provided."

            # Validate and collect task objects
            tasks_to_run = []
            for tid in task_ids:
                t = tm.tasks.get(str(tid))
                if not t:
                    bridge._emit({"event": "log", "level": "warning",
                                  "message": f"⚠️ Parallel batch: task '{tid}' not found — skipped"})
                    continue
                if t.status.value != "pending":
                    bridge._emit({"event": "log", "level": "warning",
                                  "message": f"⚠️ Parallel batch: task '{tid}' is {t.status.value} — skipped"})
                    continue
                tasks_to_run.append(t)

            if not tasks_to_run:
                return "No valid pending tasks to execute in parallel."

            # Mark all as in-progress before dispatch (prevents double-claiming)
            for t in tasks_to_run:
                patched_in_progress(t.id)

            bridge._emit({
                "event": "step", "stepType": "phase", "icon": "⚡",
                "text": f"并行执行 {len(tasks_to_run)} 个任务…" if bridge._lang != "en"
                        else f"Dispatching {len(tasks_to_run)} tasks in parallel…",
            })

            _prompt = get_worker_prompt(mode_ref[0], _cfg.WORKER_MODEL)

            async def _run_one(task):
                try:
                    ok, result = await _exec(
                        task_description=task.description,
                        user_goal=user_goal,
                        retry_info="",
                        worker_model=_cfg.WORKER_MODEL,
                        worker_parameter=_cfg.worker_parameter,
                        worker_tools=worker_tools,
                        worker_system_prompt=_prompt,
                        stop_checker=is_stop_requested,
                        stop_exception_cls=StopRequested,
                        register_task_fn=register_agent_task,
                    )
                    if ok:
                        patched_complete(task.id, result[:300])
                    else:
                        patched_failed(task.id, result[:200])
                    return {"id": task.id, "ok": ok, "result": (result or "")[:400]}
                except StopRequested:
                    patched_failed(task.id, "Stopped by user")
                    return {"id": task.id, "ok": False, "result": "Stopped by user"}
                except Exception as e:
                    patched_failed(task.id, str(e)[:200])
                    return {"id": task.id, "ok": False, "result": str(e)[:200]}

            async def _gather():
                return await _asyncio.gather(*[_run_one(t) for t in tasks_to_run])

            # Clear stale pydantic_ai httpx client before creating a new event loop
            try:
                from pydantic_ai.models import _cached_async_http_client
                _cached_async_http_client.cache_clear()
            except Exception:
                pass

            results = _asyncio.run(_gather())
            done_count    = sum(1 for r in results if r["ok"])
            failed_count  = sum(1 for r in results if not r["ok"])
            summary = {r["id"]: {"ok": r["ok"], "result": r["result"]} for r in results}
            return (f"Parallel batch complete: {done_count} succeeded, {failed_count} failed.\n"
                    + _json.dumps(summary, ensure_ascii=False, indent=2))

        # Stop-aware get_next
        def stop_aware_get_next() -> str:
            from modes.agent.executor import is_stop_requested, StopRequested
            if bridge._stop.is_set() or is_stop_requested():
                raise StopRequested("Stop requested between tasks")
            task = tm.get_next_task()
            if task:
                patched_in_progress(task.id)
                return (f"Next Task:\nID: {task.id}\nDescription: {task.description}\n"
                        + (f"Retry: {task.retry_count}/{task.max_retries}"
                           if task.retry_count > 0 else ""))
            if tm.is_all_completed():
                return "All tasks completed!"
            if tm.has_failed_tasks():
                return "Some tasks could not be completed."
            return "No executable tasks at the moment."

        # M1: Wrapper so Manager can call get_all_ready_tasks via a named tool
        def get_all_ready_tasks_tool() -> str:
            """Return all PENDING tasks with satisfied dependencies as JSON.
            Use before execute_parallel_batch to identify which tasks can run in parallel."""
            import json as _j
            ready = tm.get_all_ready_tasks()
            if not ready:
                return "No tasks are ready to execute right now."
            return _j.dumps(
                [{"id": t.id, "description": t.description} for t in ready],
                ensure_ascii=False, indent=2
            )

        return [
            patched_create, get_todo_list, stop_aware_get_next,
            self._make_ws_ask_user(), patched_complete, patched_failed,
            get_final_summary, check_task_can_retry,
            execute_task_with_worker,
            execute_parallel_batch,       # M1: parallel dispatch
            get_all_ready_tasks_tool,     # M1: find parallelisable batch
        ]

    def _build_coordinator_tools(self, manager_tools, worker_tools) -> list:
        """Coordinator uses execute_task_with_manager and execute_task_with_worker."""
        bridge = self

        async def execute_task_with_manager(
            user_input: str, continue_from_previous: bool = False
        ) -> str:
            from modes.agent.executor import execute_task_with_manager as _etm
            return await _etm(
                user_input=user_input,
                continue_from_previous=continue_from_previous,
                manager_model=_cfg.MANAGER_MODEL,
                manager_parameter=_cfg.manager_parameter,
                manager_tools=manager_tools,
            )

        # Single-task worker (direct, no manager overhead)
        async def execute_task_with_worker(
            task_description: str, user_goal: str = "", retry_info: str = ""
        ):
            from task.worker import execute_task_with_worker as _exec
            from modes.agent.executor import (
                is_stop_requested, StopRequested, register_agent_task,
            )
            from modes.agent.prompts import get_worker_prompt
            return await _exec(
                task_description=task_description,
                user_goal=user_goal,
                retry_info=retry_info,
                worker_model=_cfg.WORKER_MODEL,
                worker_parameter=_cfg.worker_parameter,
                worker_tools=worker_tools,
                worker_system_prompt=get_worker_prompt(self._mode, _cfg.WORKER_MODEL),
                stop_checker=is_stop_requested,
                stop_exception_cls=StopRequested,
                register_task_fn=register_agent_task,
            )

        return [execute_task_with_manager, execute_task_with_worker,
                self._make_ws_ask_user()]

    # ── Patched tool factories ─────────────────────────────────────────────────

    def _make_ws_ask_user(self):
        bridge = self

        def ws_ask_user(question: str) -> str:
            from config.app_settings import ASK_USER_TIMEOUT_S
            bridge._emit({
                "event":    "ask_user",
                "question": question,
                "source":   "agent",
                "worker":   f"task-{bridge._current_task_id}" if bridge._current_task_id else "",
            })
            try:
                answer = bridge._answer_q.get(timeout=ASK_USER_TIMEOUT_S)
            except queue.Empty:
                answer = ""
                bridge._emit({
                    "event":   "ask_user_timeout",
                    "source":  "agent",
                    "timeout": ASK_USER_TIMEOUT_S,
                    "message": f"No answer received within {ASK_USER_TIMEOUT_S}s — continuing with empty response.",
                })
            bridge._emit({"event": "user_answered", "answer": answer})
            return answer

        ws_ask_user.__name__ = "ask_user"
        return ws_ask_user

    def _make_skill_tools(self) -> list:
        """Return skill tools only for the skills the user explicitly selected.
        If no skills are selected, return an empty list — agents get no skill access."""
        if not self._active_skill_names:
            return []
        bridge = self
        _allowed = set(self._active_skill_names)

        def ws_request_skill(skill_name: str, task_description: str) -> str:
            try:
                if skill_name not in _allowed:
                    return (f"Skill '{skill_name}' was not selected for this session. "
                            f"Selected skills: {', '.join(_allowed) or 'none'}. "
                            "Ask the user to enable it in the chat toolbar first.")
                from skills.manager import get_skills_manager
                mgr   = get_skills_manager()
                skill = mgr.get_skill(skill_name)
                if not skill:
                    return f"Skill '{skill_name}' not found."
                bridge._emit({"event": "skill_used", "skill": skill_name,
                               "description": skill.description,
                               "task": task_description[:120]})
                instructions = mgr.load_skill_instructions(skill_name)
                return (f"Skill '{skill_name}' activated.\n\n"
                        f"# Skill: {skill_name}\n{'='*50}\n\n"
                        f"{instructions}\n\n{'='*50}\n请按照上述指令完成任务。")
            except Exception as e:
                return wrap_api_errors(e, getattr(locals(), "model_name", str(e)))

        def ws_get_skill_instructions(skill_name: str) -> str:
            try:
                if skill_name not in _allowed:
                    return (f"Skill '{skill_name}' was not selected. "
                            f"Selected: {', '.join(_allowed) or 'none'}.")
                from skills.manager import get_skills_manager
                mgr   = get_skills_manager()
                skill = mgr.get_skill(skill_name)
                if not skill:
                    return f"Skill '{skill_name}' not found."
                bridge._emit({"event": "skill_used", "skill": skill_name,
                               "description": skill.description, "task": "(loaded)"})
                return (f"# Skill: {skill_name}\n"
                        f"{mgr.load_skill_instructions(skill_name)}")
            except Exception as e:
                return wrap_api_errors(e, getattr(locals(), "model_name", str(e)))

        # Only return tools for the allowed skills
        return [ws_get_skill_instructions, ws_request_skill]

    def _make_mcp_tools(self) -> list:
        """Return MCP tools only for the servers the user explicitly selected.
        If mcp_names is empty, return [] — no MCP access."""
        if not self._active_mcp_names:
            return []
        bridge = self
        _allowed_mcp = set(self._active_mcp_names)

        def emit_mcp(server: str, tool: str, args: dict):
            bridge._emit({"event": "mcp_tool_used", "server": server,
                          "tool": tool,
                          "args": {k: str(v)[:120] for k, v in args.items()}})

        try:
            from mcp.client import load_mcp_tools
            all_tools = load_mcp_tools(emit_callback=emit_mcp) or []
            # Filter to only tools from the selected MCP servers
            filtered = [t for t in all_tools
                        if getattr(t, "__mcp_server__", None) in _allowed_mcp]
            return filtered if filtered else all_tools  # fallback: if metadata missing, allow all selected
        except Exception:
            return []

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _run_planning(self, user_text, mode, skill_names, attached_files):
        try:
            from core.planner import create_planning_agent
            planner = create_planning_agent(
                planner_model=_cfg.PLANNER_MODEL,
                critic_model=_cfg.CRITIC_MODEL,
                emit_callback=self._emit,
                lang=getattr(self, "_lang", "zh"),
            )

            async def _plan():
                return await planner.analyze(
                    query=user_text, mode=mode,
                    skill_names=skill_names,
                    attached_files=attached_files,
                )

            # Clear any stale pydantic_ai cached httpx client that was bound
            # to a previous event loop — same pattern used by swarm bridges.
            try:
                from pydantic_ai.models import _cached_async_http_client
                _cached_async_http_client.cache_clear()
            except Exception:
                pass

            import asyncio as _aio
            return _aio.run(_plan())

        except Exception as e:
            self._emit({"event": "log", "level": "warning",
                        "message": f"[Planning] failed: {e}"})
            return None

    def _emit_final_response(self):
        try:
            from pydantic_ai.messages import ModelResponse, TextPart
            for msg in reversed(self._history):
                if isinstance(msg, ModelResponse):
                    texts = [p.content for p in msg.parts
                             if isinstance(p, TextPart) and p.content.strip()]
                    if texts:
                        self._emit({"event": "final_response",
                                    "text": "\n\n".join(texts)})
                    break
        except Exception:
            pass

    def _patch_logging(self):
        import core.logger as agent_logger
        log = agent_logger.get_logger()
        # Remove any WS handler we added in a prior run on this same bridge instance
        # (prevents handler accumulation when the same session issues multiple tasks).
        if hasattr(self, "_ws_log_handler") and self._ws_log_handler in log.handlers:
            log.removeHandler(self._ws_log_handler)
        for h in log.handlers[:]:
            if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                log.removeHandler(h)
        wh = WSLogHandler(self._emit)
        wh.setFormatter(logging.Formatter("%(message)s"))
        wh.setLevel(logging.DEBUG)
        log.addHandler(wh)
        self._ws_log_handler = wh  # track for removal at end of _execute

    def _patch_worker_tools(self, worker_tools: list) -> list:
        """Wrap named worker tools with shims that emit worker_tool_call events.

        Emits twice per call:
          1. On entry  — ok=None  (pending / spinner)
          2. On exit   — ok=True/False + short result preview

        CRITICAL: functools.wraps preserves the original function signature so
        pydantic-ai can build a correct JSON schema for each tool. Without it,
        models like Kimi/Moonshot receive empty tool schemas and reject all calls.
        """
        import functools, asyncio as _aio

        _TOOL_ICONS = {
            "search_web": "🔍", "fetch_webpage": "🌐",
            "run_command": "⚙️", "execute_file": "▶️",
            "write_file": "✏️", "append_to_file": "✏️", "read_file": "📖",
            "read_uploaded_file": "📎", "list_files": "📂",
            "list_uploaded_files": "📂", "create_directory": "📁",
            "delete_file": "🗑️", "delete_directory": "🗑️",
            "search_in_files": "🔎", "generate_image": "🎨",
            "extract_text": "📄",
            "search_toolset": "🗂️", "save_to_toolset": "💾",
            "load_tool_code": "📦", "list_toolset_stats": "📊",
        }

        # Toolset functions that need their own WS events in addition to worker_tool_call
        _TOOLSET_NAMES = {"search_toolset", "save_to_toolset"}

        # Skip these tools — they have their own UI or are internal
        _SKIP = {"ask_user", "execute_task_with_worker"}

        def _args_preview(kwargs: dict) -> str:
            parts = []
            for k, v in list(kwargs.items())[:2]:
                s = str(v)
                parts.append(f"{k}={s[:60]!r}" if len(s) > 60 else f"{k}={s!r}")
            return ", ".join(parts)

        def _result_preview(result) -> str:
            s = str(result) if result is not None else ""
            return s[:120] + ("…" if len(s) > 120 else "")

        def _emit_toolset_event(name: str, kwargs: dict, result: str, emit) -> None:
            """Emit a high-level toolset_* event from a toolset call's result."""
            if name == "search_toolset":
                task_desc = kwargs.get("task_description", "")
                # Determine recommendation from result text
                rec = "reuse" if "REUSE" in result.upper() else "modify" if "MODIFY" in result.upper() else "new"
                if rec == "reuse":
                    # Extract tool name from result line like "Name: foo_bar"
                    import re as _re
                    nm = _re.search(r"Name:\s*([^\n]+)", result)
                    emit({"event": "toolset_reuse",
                          "tool_name": (nm.group(1).strip() if nm else task_desc[:40]),
                          "similarity": 0.9,
                          "message": f"♻️ 找到可复用工具"})
                else:
                    emit({"event": "toolset_search",
                          "message": f"🗂️ 工具库搜索: {task_desc[:60]}",
                          "found": rec != "new",
                          "similarity": 0.6 if rec == "modify" else 0.0})
            elif name == "save_to_toolset":
                tool_name = kwargs.get("name", "unknown")
                emit({"event": "toolset_register",
                      "tool_name": tool_name,
                      "message": f"💾 新工具已注册: {tool_name}"})

        def _make_shim(tool):
            name = getattr(tool, "__name__", None) or getattr(tool, "name", "tool")
            if name in _SKIP:
                return tool
            icon = _TOOL_ICONS.get(name, "🔧")
            emit = self._emit
            is_toolset = name in _TOOLSET_NAMES

            if _aio.iscoroutinefunction(tool):
                @functools.wraps(tool)
                async def async_shim(*args, **kwargs):
                    step_id = self._current_task_id
                    emit({"event": "worker_tool_call", "step_id": step_id,
                          "tool": name, "icon": icon,
                          "args": _args_preview(kwargs), "ok": None})
                    try:
                        result = await tool(*args, **kwargs)
                        emit({"event": "worker_tool_call", "step_id": step_id,
                              "tool": name, "icon": icon,
                              "args": _args_preview(kwargs),
                              "ok": True, "result": _result_preview(result)})
                        if is_toolset:
                            _emit_toolset_event(name, kwargs, str(result), emit)
                        return result
                    except Exception as exc:
                        emit({"event": "worker_tool_call", "step_id": step_id,
                              "tool": name, "icon": icon,
                              "args": _args_preview(kwargs),
                              "ok": False, "result": str(exc)[:120]})
                        raise
                return async_shim
            else:
                @functools.wraps(tool)
                def sync_shim(*args, **kwargs):
                    step_id = self._current_task_id
                    emit({"event": "worker_tool_call", "step_id": step_id,
                          "tool": name, "icon": icon,
                          "args": _args_preview(kwargs), "ok": None})
                    try:
                        result = tool(*args, **kwargs)
                        emit({"event": "worker_tool_call", "step_id": step_id,
                              "tool": name, "icon": icon,
                              "args": _args_preview(kwargs),
                              "ok": True, "result": _result_preview(result)})
                        if is_toolset:
                            _emit_toolset_event(name, kwargs, str(result), emit)
                        return result
                    except Exception as exc:
                        emit({"event": "worker_tool_call", "step_id": step_id,
                              "tool": name, "icon": icon,
                              "args": _args_preview(kwargs),
                              "ok": False, "result": str(exc)[:120]})
                        raise
                return sync_shim

        return [_make_shim(t) for t in worker_tools]


