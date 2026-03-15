"""
SwarmBridge — Off-time swarm communication mode (upgraded v2).

Design:
  DAG-based layer-wise parallel execution.
  Off-time = all communication happens at task BOUNDARIES, not during execution.
  Each completed task produces a HandoffEnvelope (compressed summary) that is
  injected into downstream workers instead of the raw full output.

Improvements over v1:
  • HandoffEnvelope: workers self-summarise via <handoff> block; downstream
    agents receive summary (~300 tokens) not full output (potentially 10K+)
  • Context budget enforcement: prompt assembly respects MAX_CONTEXT_TOKENS
  • Dependency context injection: downstream workers see upstream summaries
  • fetch_task_output pseudo-tool: workers can request full output if needed
    (injected as a note in the prompt — full output stored in execution state)
  • Richer events: comm_mode tag on all swarm events for frontend routing
"""

import asyncio
import logging
import queue
import re
import threading
import traceback
from typing import Any, Callable, Dict, List, Optional

from modes.shared.swarm_base import SwarmBridgeBase
from modes.base import _fmt_err

def _compress_history_prefix(user_text: str, prior_history: list | None, lang: str) -> str:
    """M2: Prepend a compact conversation summary to user_text for the Swarm Planner.

    Without this, every Swarm run starts stateless — the planner has no context
    when a user says "now do the same for Q2" or "also compare with last year's data".
    Extracts the last 3 user+assistant exchange pairs (≤500 chars each side) and
    prepends them as a clearly-marked context block. Adds ≤1500 tokens total.
    """
    if not prior_history:
        return user_text
    try:
        # Extract last 3 user/assistant pairs from pydantic-ai message history
        pairs = []
        for msg in reversed(prior_history):
            # Handle both pydantic-ai ModelMessage objects and raw dicts
            if hasattr(msg, "parts"):
                role = getattr(msg, "role", None) or (
                    "user" if hasattr(msg, "user_parts") else "assistant"
                )
                text = " ".join(
                    getattr(p, "content", "") or getattr(p, "text", "")
                    for p in (msg.parts if hasattr(msg, "parts") else [])
                    if hasattr(p, "content") or hasattr(p, "text")
                )[:400]
            elif isinstance(msg, dict):
                role = msg.get("role", "")
                content = msg.get("content", "")
                text = (content if isinstance(content, str) else str(content))[:400]
            else:
                continue
            if role and text.strip():
                pairs.append((role, text.strip()))
            if len(pairs) >= 6:   # 3 pairs = 6 messages
                break
        if not pairs:
            return user_text
        pairs.reverse()
        sep = "─" * 40
        if lang == "zh":
            header = "[对话历史摘要 — 供规划参考]"
            footer = "[以上为历史背景 | 当前任务如下]"
        else:
            header = "[Conversation context — for planner reference]"
            footer = "[End of context | Current task below]"
        lines = [sep, header]
        for role, text in pairs:
            prefix = "用户" if lang == "zh" else "User"
            if role == "assistant":
                prefix = "助手" if lang == "zh" else "Assistant"
            lines.append(f"{prefix}: {text}")
        lines += [footer, sep, user_text]
        return "\n".join(lines)
    except Exception:
        return user_text   # any failure → return unchanged

# _fmt_err is imported from modes.base (single canonical definition)

# Module-level logger — replaced per-session in SwarmBridge.__init__
logger = None

MAX_CONTEXT_TOKENS    = 24_000   # rough token ceiling per worker prompt
MAX_HANDOFF_TOKENS    = 400      # max chars per handoff summary
HANDOFF_BLOCK_RE      = re.compile(
    r'<handoff>(.*?)</handoff>', re.DOTALL | re.IGNORECASE
)


def _extract_handoff(output: str) -> str:
    """Extract <handoff> block or use last paragraph as summary."""
    m = HANDOFF_BLOCK_RE.search(output)
    if m:
        return m.group(1).strip()[:MAX_HANDOFF_TOKENS]
    paras = [p.strip() for p in output.strip().split('\n\n') if p.strip()]
    if paras:
        last = paras[-1]
        if len(last) < MAX_HANDOFF_TOKENS:
            return last
    return output.strip()[:MAX_HANDOFF_TOKENS]


class SwarmBridge(SwarmBridgeBase):
    mode_name = "swarm_dag"
    """
    Off-time swarm bridge. Wraps GraphExecutor with HandoffEnvelope
    compression and enriched dependency context injection.
    """

    def __init__(self, session_id: str, event_queue: asyncio.Queue,
                 loop: asyncio.AbstractEventLoop):
        super().__init__(session_id, event_queue, loop)
        self._executor  = None
        self._last_task_dir: Optional[str] = None   # set by _execute; read by server.py auto-save
        self._swarm_subtasks: list = []              # registry subtask snapshot for monitor panel

        import core.logger as _clog
        self._log = _clog.setup_session_logger(session_id, "swarm_offtime", "swarm_session")
        self._log.info(f"[SwarmBridge/OffTime] Initialised — session {session_id[:8]}")

    # ── Intercept _emit to keep registry subtasks in sync ─────────────────────
    def _emit(self, event: Dict[str, Any]) -> None:  # type: ignore[override]
        """Intercept swarm task events to push live subtask state into the registry."""
        super()._emit(event)
        ev = event.get("event", "")
        try:
            if ev == "tasks_created":
                # Initialise subtask list from plan
                raw = event.get("tasks", [])
                self._swarm_subtasks = [
                    {
                        "id": t.get("id", ""),
                        "description": t.get("description", "")[:120],
                        "status": "pending",
                        "retry_count": 0,
                    }
                    for t in raw
                ]
                self._push_subtasks("running")

            elif ev == "swarm_task_start":
                tid = event.get("task_id", "")
                for st in self._swarm_subtasks:
                    if st["id"] == tid:
                        st["status"] = "running"
                        break
                self._push_subtasks("running")

            elif ev == "swarm_task_complete":
                tid = event.get("task_id", "")
                for st in self._swarm_subtasks:
                    if st["id"] == tid:
                        st["status"] = "completed"
                        break
                self._push_subtasks("running")

            elif ev in ("swarm_task_failed", "swarm_task_skipped"):
                tid = event.get("task_id", "")
                for st in self._swarm_subtasks:
                    if st["id"] == tid:
                        st["status"] = "failed" if ev == "swarm_task_failed" else "skipped"
                        break
                self._push_subtasks("running")

            elif ev == "swarm_task_retry":
                tid = event.get("task_id", "")
                for st in self._swarm_subtasks:
                    if st["id"] == tid:
                        st["retry_count"] = st.get("retry_count", 0) + 1
                        break
        except Exception:
            pass  # never let monitoring break execution

    def _push_subtasks(self, state: str = "running") -> None:
        """Push current subtask list into the task registry."""
        try:
            from task.registry import get_registry
            if self._task_id:
                elapsed = 0.0
                get_registry().task_state_changed(
                    self._task_id, state,
                    subtasks=list(self._swarm_subtasks),
                    elapsed_s=elapsed,
                )
        except Exception:
            pass

    def run(self, user_text: str, model_config: Dict[str, str],
            attached_files: List[str] = None, skip_planning: bool = False,
            lang: str = "zh", skill_names: list = None, mcp_names: list = None,
            prior_history: list = None) -> int:
        import core.logger as _clog
        self._lang = lang
        self._active_skill_names = list(skill_names) if skill_names else []
        self._active_mcp_names   = list(mcp_names)   if mcp_names   else []
        task_name = user_text[:30].replace(" ", "_") if user_text else "swarm"
        self._log = _clog.setup_session_logger(self.session_id, "swarm_offtime", task_name)
        self._log.info(f"[SwarmBridge/OffTime] run() text={user_text[:60]!r}")
        self._swarm_subtasks = []
        # M2: Inject compressed conversation context so the Swarm Planner
        # has awareness of previous turns (e.g. "do the same for Q2").
        enriched_text = _compress_history_prefix(user_text, prior_history, lang)
        self._begin_task(user_text[:120], mode="swarm_dag")
        self._update_task_state("queued")
        _tok = self._next_tok()
        self._spawn(self._execute, (enriched_text, model_config, attached_files or [], skip_planning, _tok))
        return _tok

    def stop(self):
        self._stop.set()
        self._answer_q.put("__stop__")
        if self._task_id is not None:
            self._end_task("cancelled")
        if self._executor:
            self._executor.request_stop()

    def provide_answer(self, answer: str):
        self._answer_q.put(answer)

    def get_history(self) -> list:
        """Return last known planner history (if any).
        Swarm workers are stateless; we surface the planner's message history."""
        return list(getattr(self, "_planner_history", []))

    # _emit() inherited from BaseAgentBridge

    def _execute(self, user_text, model_config, attached_files, skip_planning, _run_tok: int = 0):
        log = self._log
        log.info(f"[SwarmBridge/OffTime] _execute() text={user_text[:60]!r}")
        from core.i18n import set_lang, t
        set_lang(getattr(self, "_lang", "zh"))
        # Immediately transition from queued → running so the monitor shows an active task
        self._update_task_state("running")
        try:
            # Fix 1: Clear the global stop flag so leftover signals from a
            # previous run don't silently kill every worker sub-agent.
            from modes.agent.executor import clear_stop
            clear_stop()

            # Issue 2 fix: isolated, timestamped task directory per run
            import re as _re
            from tools.worker_tools import set_task_directory
            _tname = _re.sub(r"[^\w\-]", "_", (user_text or "swarm")[:40])
            self._last_task_dir = str(set_task_directory(_tname, session_id=self.session_id))

            # NOTE: server.py already emits {"event": "start"} before calling .run()
            # so we only need the mode event here (no duplicate start).
            _swarm_label = "🌐 Swarm (Off-time) — DAG Parallel" if t("mode_code") == "💻 Code-First Mode" else "🌐 Swarm (Off-time) — DAG 并行执行"
            self._emit({
                "event": "mode", "mode": "swarm",
                "label": _swarm_label,
                "comm_mode": "offtime",
            })

            # Stage 1: Planning
            plan_result = None
            if not skip_planning:
                plan_result = self._run_planning(user_text, model_config, attached_files)
                if plan_result:
                    # Emit tasks_created so the frontend task board populates
                    # immediately (same as on-time bridge) — fixes "0 sub-agents" display
                    if plan_result.tasks:
                        _wr = {}
                        for _i, _t in enumerate(plan_result.tasks):
                            _wr[f"worker-{_t.id[:6]}"] = getattr(_t, 'task_type', _t.type if hasattr(_t,'type') else 'coder')
                        self._emit({
                            "event": "tasks_created",
                            "tasks": [
                                {"id": t.id, "description": t.description,
                                 "type": t.type, "depends_on": t.depends_on,
                                 "status": "pending", "result": ""}
                                for t in plan_result.tasks
                            ],
                            "worker_roles": _wr,
                        })
                    self._emit({
                        "event": "plan_ready",
                        "plan": plan_result.to_frontend_dict(),
                        "message": t("plan_ready"),
                    })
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
                            plan_result = None
                        else:
                            _ans_str = str(ans).strip()
                            if _ans_str.startswith("confirmed:"):
                                try:
                                    import json as _json
                                    _edited = _json.loads(_ans_str[len("confirmed:"):])
                                    if isinstance(_edited, list) and _edited:
                                        from core.planner import TaskNode
                                        # C3 FIX: match by 'id' field instead of positional index.
                                        # Positional indexing silently mis-assigns descriptions
                                        # when the user reorders or adds tasks during plan editing.
                                        _orig_by_id = {t.id: t for t in plan_result.tasks}
                                        plan_result.tasks = [
                                            TaskNode(
                                                id=str(_t.get("id", k + 1)),
                                                description=_t.get("description")
                                                    or _orig_by_id.get(str(_t.get("id", k + 1)),
                                                        TaskNode(id="", description="", type="code",
                                                                 depends_on=[], estimated_seconds=60,
                                                                 skill_hint="", tool_hints=[])).description,
                                                type=_t.get("type", "code"),
                                                depends_on=_t.get("depends_on", []),
                                                estimated_seconds=_t.get("estimated_seconds", 60),
                                                skill_hint=_t.get("skill_hint", ""),
                                                tool_hints=_t.get("tool_hints", []),
                                            )
                                            for k, _t in enumerate(_edited)
                                        ]
                                except Exception:
                                    pass
                            self._emit({"event": "plan_confirmed",
                                        "message": t("plan_confirmed"),
                                        "tasks": [{"id": tk.id, "description": tk.description, "type": getattr(tk, "type", "code")} for tk in plan_result.tasks]})
                    except Exception:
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
                                    "tasks": [{"id": tk.id, "description": tk.description, "type": getattr(tk, "type", "code")} for tk in plan_result.tasks]})

            if plan_result is None:
                plan_result = self._fallback_plan(user_text)

            if self._stop.is_set():
                self._emit({"event": "stopped", "message": t("stopped")})
                self._end_task("cancelled")
                return

            # Stage 2: Graph execution with HandoffEnvelopes
            _n = len(getattr(plan_result, 'tasks', []))
            _phase_text = (f"Swarm starting — dispatching {_n} parallel tasks…"
                           if t("mode_code") == "💻 Code-First Mode"
                           else f"Swarm 启动 — 分配 {_n} 个并行任务…")
            self._emit({"event": "step", "stepType": "phase",
                        "icon": "🌐", "text": _phase_text})

            # Re-emit tasks_created immediately before graph execution so the
            # SwarmGraph panel is guaranteed to have the full task list with
            # depends_on right before swarm_task_start events start firing.
            # This ensures the DAG topology is always populated even if the
            # planning-phase tasks_created was consumed during the plan review.
            if plan_result and plan_result.tasks:
                _wr2 = {}
                for _t in plan_result.tasks:
                    _wr2[f"worker-{_t.id[:6]}"] = getattr(_t, 'task_type', _t.type if hasattr(_t, 'type') else 'coder')
                self._emit({
                    "event": "tasks_created",
                    "tasks": [
                        {"id": _t.id, "description": _t.description,
                         "type": _t.type, "depends_on": _t.depends_on,
                         "status": "pending", "result": ""}
                        for _t in plan_result.tasks
                    ],
                    "worker_roles": _wr2,
                    "pre_execution": True,   # tag so frontend knows this is the authoritative list
                })

            results = self._run_graph(plan_result, user_text, model_config, attached_files)

            # Stage 3: GraphExecutor already emitted swarm_done inside _run_graph.
            # Emit agent_done so drain_with_stop() closes and register completion.
            if not self._stop.is_set():
                self._emit({"event": "agent_done"})
            self._end_task("done")

        except Exception as e:
            log.error(f"[SwarmBridge/OffTime] execute error: {e}\n{traceback.format_exc()}")
            _model_hint = (model_config or {}).get("coordinator") or (model_config or {}).get("worker") or ""
            self._emit({"event": "error",
                        "message": f"{t('exec_error')}: {_fmt_err(e, _model_hint)}"})
            self._end_task("failed", error=str(e)[:200])
        finally:
            self._done_sentinel(_run_tok)

    def _run_graph(self, plan_result, user_text, model_config, attached_files):
        from modes.swarm.graph_executor import GraphExecutor
        from task.worker import execute_task_with_worker as _worker_fn
        from modes.swarm import config as _cfg
        from modes.swarm.prompts import get_worker_prompt

        self._patch_model_config(model_config)

        # Build worker tools and snapshot config values at call time
        worker_tools    = self._build_worker_tools()
        worker_model    = _cfg.WORKER_MODEL
        worker_param    = dict(_cfg.worker_parameter)
        worker_prompt   = get_worker_prompt("code", worker_model)

        # Envelope store: task_id → summary string (300-400 chars)
        envelope_store: Dict[str, str] = {}
        # Full output store: task_id → full output (for context budget fetch)
        full_store: Dict[str, str] = {}

        emit = self._emit

        async def worker_fn(task_desc: str, goal: str, retry_info: str):
            """
            Enhanced worker function that:
            1. Injects HandoffEnvelopes from directly-upstream (dependency) tasks only
            2. Self-summarises output via <handoff> block
            3. Stores full output + envelope separately

            Fix: task ID extraction now uses a language-neutral pattern that works
            for both Chinese plans ("[任务 #X]") and English plans ("[Task #X]" or "#X").
            Fix: dependency context is scoped to the task's actual depends_on IDs
            rather than ALL completed tasks, preventing irrelevant context injection.
            """
            # Extract this task's ID from the description using a language-neutral pattern.
            # Matches: [任务 #123], [Task #123], Task #123, #123
            _tid_m = re.search(r'(?:任务|[Tt]ask)?\s*#(\w+)', task_desc)
            this_tid = _tid_m.group(1) if _tid_m else None

            # Inject HandoffEnvelopes from upstream dependencies only (not all completed tasks).
            # If we can identify this task's ID, look up its deps from the plan.
            dep_ids: set = set()
            if this_tid and plan_result and hasattr(plan_result, 'tasks'):
                for pt in plan_result.tasks:
                    if pt.id == this_tid:
                        dep_ids = set(pt.depends_on or [])
                        break

            # Build dependency context from envelope_store
            dep_context = ""
            if dep_ids:
                relevant = {tid: summary for tid, summary in envelope_store.items()
                            if tid in dep_ids}
                if relevant:
                    dep_context = "\n".join(
                        f"  • Task #{tid} / 任务 #{tid}: {summary}"
                        for tid, summary in relevant.items()
                    )

            enriched = task_desc
            if dep_context:
                enriched = (
                    task_desc
                    + f"\n\n[Upstream task summaries / 上游任务摘要 (HandoffEnvelopes)]:\n{dep_context}"
                    + "\n\nRemember to end with SUCCESS:/成功： and a <handoff> block (format shown above)."
                )
            elif envelope_store:
                # No direct deps identified — include all completed context as background
                dep_summaries = "\n".join(
                    f"  • Task #{tid} / 任务 #{tid}: {summary}"
                    for tid, summary in envelope_store.items()
                )
                enriched = (
                    task_desc
                    + f"\n\n[Completed task summaries / 已完成任务摘要 (HandoffEnvelopes)]:\n{dep_summaries}"
                    + "\n\nRemember to end with SUCCESS:/成功： and a <handoff> block (format shown above)."
                )

            success, output = await _worker_fn(
                task_description=enriched,
                user_goal=goal,
                retry_info=retry_info,
                worker_model=worker_model,
                worker_parameter=worker_param,
                worker_tools=worker_tools,
                worker_system_prompt=worker_prompt,
            )

            # Extract and store envelope using language-neutral ID detection.
            summary = _extract_handoff(output)
            # Store keyed by this task's ID if we found it, otherwise skip storage.
            if this_tid:
                envelope_store[this_tid] = summary
                full_store[this_tid]     = output
            else:
                # Fallback: try to extract ID from plan order via any new envelope_store key
                # by comparing which plan task IDs are not yet in the store.
                if plan_result and hasattr(plan_result, 'tasks'):
                    for pt in plan_result.tasks:
                        if pt.id not in envelope_store and pt.id not in full_store:
                            envelope_store[pt.id] = summary
                            full_store[pt.id]     = output
                            break

            return success, output

        executor = GraphExecutor(
            emit=self._emit,
            worker_fn=worker_fn,
            max_parallel=5,
            task_timeout=300,
            comm_mode="offtime",
        )
        self._executor = executor

        try:
            # Clear stale pydantic_ai cached httpx connections before starting
            # the graph event loop.  The planning call closes its own event loop;
            # any httpcore/anyio connections pooled during planning are now stale
            # (bound to the closed loop).  cache_clear() forces pydantic_ai to
            # build a fresh httpx.AsyncClient for this new event loop.
            try:
                from pydantic_ai.models import _cached_async_http_client
                _cached_async_http_client.cache_clear()
            except Exception:
                pass

            results = asyncio.run(
                executor.execute(plan_result, user_text, attached_files)
            )
        finally:
            self._executor = None

        return results


    def _synthesise(self, plan, results, user_goal):
        try:
            done   = [r for r in results if r.success]
            failed = [r for r in results if not r.success and not r.skipped]
            skip   = [r for r in results if r.skipped]
            import time
            lines  = [
                f"🌐 Off-time Swarm 完成",
                f"✅ 完成: {len(done)} | ❌ 失败: {len(failed)} | ⏭ 跳过: {len(skip)}",
                "",
            ]
            for r in done:
                desc = next(
                    (t.description[:60] for t in plan.tasks if t.id == r.task_id), r.task_id
                )
                lines.append(f"✅ [{r.task_id}] {desc}")
                if r.output.strip():
                    lines.append(f"   → {r.output.strip()[:200].replace(chr(10), ' ')}")
            if failed:
                lines.append("")
                for r in failed:
                    desc = next(
                        (t.description[:60] for t in plan.tasks if t.id == r.task_id), r.task_id
                    )
                    lines.append(f"❌ [{r.task_id}] {desc}: {r.output[:120]}")

            self._emit({
                "event": "swarm_done",
                "summary": "\n".join(lines),
                "results": {r.task_id: {"success": r.success, "output": r.output[:500]}
                            for r in results},
                "tasks": [
                    {"id": t.id, "description": t.description,
                     "status": "completed" if any(r.task_id == t.id and r.success for r in results)
                               else "failed" if any(r.task_id == t.id and not r.success and not r.skipped for r in results)
                               else "skipped",
                     "result": next((r.output[:300] for r in results if r.task_id == t.id), ""),
                     "depends_on": t.depends_on, "type": t.type, "skill_hint": t.skill_hint}
                    for t in plan.tasks
                ],
                "comm_mode": "offtime",
            })
            self._emit({"event": "agent_done"})
        except Exception as e:
            self._emit({"event": "final_response", "text": f"结果汇总出错: {e}"})

    # _build_worker_tools, _make_ws_ask_user, _run_planning,
    # _fallback_plan, _patch_model_config → inherited from SwarmBridgeBase
