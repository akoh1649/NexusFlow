"""
GraphExecutor — Asynchronous DAG-based parallel task executor.

Architecture (per LLMCompiler + DAG-Plan research, 2024-2025):

  PlanResult DAG
       │
       ▼
  ┌─────────────────────────────────────────┐
  │          GraphExecutor                  │
  │                                         │
  │  Topological sort → Layer 0 (no deps)  │
  │       All Layer-0 tasks → asyncio.gather│
  │  Layer 1 (Layer-0 done) → gather       │
  │  ...until all tasks complete           │
  └─────────────────────────────────────────┘
       │
       ▼
  TaskResult {success, output, elapsed_s}

Design principles:
  • Max parallel agents at once: MAX_PARALLEL (default 5, configurable)
  • Each task gets an isolated worker agent call
  • Failed tasks propagate: downstream dependents are marked 'skipped'
  • Timeout per task: 300s (configurable)
  • Structured event stream emitted via callback
  • Shared read-only context: all agents see same initial user_goal + file list

References:
  LLMCompiler: Parallel Function Calling (2024)
  DAG-Plan: Directed Acyclic Graph Planning (2024)
  Advancing Agentic Systems: Dynamic Task Decomposition (2024)
"""

import asyncio
import logging
import time
from contextvars import copy_context
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set

from core.planner import PlanResult, TaskNode

logger = logging.getLogger(__name__)

# ── Configuration ──────────────────────────────────────────────────────────────
MAX_PARALLEL       = 5     # max concurrent agent calls
TASK_TIMEOUT_S     = 300   # hard wall-clock limit per task (entire rescue loop)
# ── Rescue mechanism ───────────────────────────────────────────────────────────
# When a task produces no result for STALL_TIMEOUT_S seconds it is considered
# stalled.  The current coroutine is cancelled and restarted with an enriched
# rescue prompt.  Up to MAX_RESCUE_ATTEMPTS rescues are attempted per retry
# slot before the task is marked failed.  The hard cap TASK_TIMEOUT_S still
# applies over the entire rescue loop.
STALL_TIMEOUT_S    = 180   # seconds with no response → rescue injection
                           # 90s was too short for thinking models (kimi-k2, deepseek-reasoner
                           # have TTFT of 18-65s; 90s fired before they finished thinking)
MAX_RESCUE_ATTEMPTS = 2    # max rescue injections before giving up on this attempt
MAX_TASK_RETRIES   = 1     # max retries on explicit failure (FAILED: prefix)
                           # was 2 — workers already retry internally; 2 outer retries
                           # compound that into excessive wait time


# ── Data structures ────────────────────────────────────────────────────────────
@dataclass
class TaskResult:
    task_id:    str
    success:    bool
    output:     str
    elapsed_s:  float = 0.0
    retries:    int   = 0
    skipped:    bool  = False    # skipped because a dependency failed


@dataclass
class ExecutionState:
    """Mutable execution state shared across all tasks in a swarm run."""
    results:    Dict[str, TaskResult]  = field(default_factory=dict)
    statuses:   Dict[str, str]         = field(default_factory=dict)   # pending/running/completed/failed/skipped
    start_time: float                  = field(default_factory=time.time)


# ── GraphExecutor ──────────────────────────────────────────────────────────────
class GraphExecutor:
    """
    Executes a PlanResult DAG using topological layer-wise parallel dispatch.

    Layer-wise execution:
      1. Compute topological order — nodes at depth 0 have no dependencies.
      2. Execute all nodes at depth 0 in parallel (asyncio.gather with semaphore).
      3. Advance to next layer once current layer is fully resolved.
      4. Skip nodes whose dependencies have failed.
      5. After all layers, merge results into a final summary.

    Usage:
        executor = GraphExecutor(
            emit=websocket_emit_fn,
            worker_fn=run_worker_agent_fn,
        )
        results = await executor.execute(plan, user_goal, attached_files)
    """

    def __init__(
        self,
        emit:       Callable[[Dict], None],
        worker_fn:  Callable[[str, str, str], Any],   # async fn(task_desc, goal, retry_info) → (bool, str)
        max_parallel: int = MAX_PARALLEL,
        task_timeout: int = TASK_TIMEOUT_S,
        comm_mode:   str  = "offtime",
    ):
        self._emit          = emit
        self._worker_fn     = worker_fn
        self._max_parallel  = max_parallel
        self._task_timeout  = task_timeout
        self._comm_mode     = comm_mode
        self._semaphore     = asyncio.Semaphore(max_parallel)
        self._stop_event    = asyncio.Event()

    def request_stop(self):
        self._stop_event.set()

    def clear_stop(self):
        self._stop_event.clear()

    async def execute(
        self,
        plan:           PlanResult,
        user_goal:      str,
        attached_files: List[str] = None,
    ) -> List[TaskResult]:
        """
        Execute the plan DAG and return all task results.

        Parameters:
            plan:           Validated PlanResult from PlanningAgent
            user_goal:      Original user query (context for all worker agents)
            attached_files: Uploaded files available to all workers
        """
        self.clear_stop()
        state = ExecutionState()

        if not plan.tasks:
            return []

        # Initialise all tasks as pending
        for task in plan.tasks:
            state.statuses[task.id] = 'pending'

        # Build a simple role map so the frontend team-intro card works
        _roles = {}
        for _i, _t in enumerate(plan.tasks):
            _wname = f"worker-{_t.id[:6]}"
            _roles[_wname] = getattr(_t, 'task_type', 'coder')
        self._emit({
            "event":        "swarm_start", "comm_mode": self._comm_mode,
            "message":      f"🌐 Swarm 执行开始 — {len(plan.tasks)} 个 Agent 任务",
            "tasks":        self._tasks_snapshot(plan.tasks, state),
            "worker_roles": _roles,
        })

        # Build topological layers
        layers = self._compute_layers(plan.tasks)
        logger.info("[GraphExecutor] %d tasks across %d layers", len(plan.tasks), len(layers))

        # Layer-wise execution
        for layer_idx, layer_ids in enumerate(layers):
            if self._stop_event.is_set():
                self._emit({"event": "swarm_stopped", "message": "执行被用户中止"})
                break

            self._emit({
                "event":   "swarm_layer", "comm_mode": self._comm_mode,
                "layer":   layer_idx,
                "tasks":   layer_ids,
                "message": f"▶ 执行第 {layer_idx + 1} 层 ({len(layer_ids)} 个并行任务)",
            })

            # Check which tasks in this layer can actually run
            runnable, skippable = [], []
            for tid in layer_ids:
                task = self._get_task(plan, tid)
                if not task:
                    continue
                # Skip if any dependency failed
                dep_failed = any(
                    state.statuses.get(dep) in ('failed', 'skipped')
                    for dep in task.depends_on
                )
                if dep_failed:
                    skippable.append(tid)
                else:
                    runnable.append(tid)

            # Mark skipped tasks
            for tid in skippable:
                state.statuses[tid] = 'skipped'
                state.results[tid] = TaskResult(task_id=tid, success=False,
                                                 output="已跳过 (依赖任务失败)", skipped=True)
                task = self._get_task(plan, tid)
                self._emit({
                    "event":   "swarm_task_skipped", "comm_mode": self._comm_mode,
                    "task_id": tid,
                    "description": task.description if task else tid,
                    "tasks":   self._tasks_snapshot(plan.tasks, state),
                })

            if not runnable:
                continue

            # Execute runnable tasks in parallel (bounded by semaphore)
            # Wrap gather in a task so we can cancel it when stop is requested.
            coros = [
                self._run_task(self._get_task(plan, tid), state, user_goal, attached_files or [])
                for tid in runnable
            ]
            layer_task = asyncio.ensure_future(asyncio.gather(*coros, return_exceptions=False))

            # Poll for external stop signal every 250 ms — allows stop latency < 0.5 s
            # even when workers are blocked on a long LLM call inside asyncio.wait_for.
            while not layer_task.done():
                if self._stop_event.is_set():
                    layer_task.cancel()
                    try:
                        await layer_task
                    except (asyncio.CancelledError, Exception):
                        pass
                    self._emit({"event": "swarm_stopped", "message": "执行被用户中止"})
                    return list(state.results.values())
                try:
                    await asyncio.wait_for(asyncio.shield(layer_task), timeout=0.25)
                except asyncio.TimeoutError:
                    pass  # poll again
                except (asyncio.CancelledError, Exception):
                    break

            if not layer_task.done():
                await layer_task

        # Synthesise final output
        final_summary = self._synthesise(plan, state)

        self._emit({
            "event":   "swarm_done", "comm_mode": self._comm_mode,
            "summary": final_summary,
            "results": {tid: {"success": r.success, "output": r.output[:2000]}
                         for tid, r in state.results.items()},
            "tasks":   self._tasks_snapshot(plan.tasks, state),
        })

        return list(state.results.values())

    # ── Private ────────────────────────────────────────────────────────────────
    async def _run_task(
        self,
        task:           TaskNode,
        state:          ExecutionState,
        user_goal:      str,
        attached_files: List[str],
    ):
        """
        Execute a single task with retry support, stall-rescue, and a hard timeout.

        Two-tier timeout model
        ──────────────────────
        • STALL_TIMEOUT_S  (90 s)  — no response in this window → stall detected,
          cancel the current call and re-run with a rescue prompt.
          Up to MAX_RESCUE_ATTEMPTS rescues are made per attempt slot.
        • TASK_TIMEOUT_S (300 s)  — hard wall-clock cap across the entire rescue loop.
          Exceeding this marks the task failed regardless of rescue count.
        """
        if task is None or self._stop_event.is_set():
            return

        tid = task.id
        retry_info = ""

        for attempt in range(MAX_TASK_RETRIES + 1):
            if self._stop_event.is_set():
                break

            state.statuses[tid] = 'running'
            self._emit({
                "event":       "swarm_task_start",
                "task_id":     tid,
                "description": task.description,
                "attempt":     attempt + 1,
                "tasks":       self._tasks_snapshot_minimal(state),
                "worker":      f"worker-{tid[:6]}",
                "role":        task.task_type if hasattr(task, 'task_type') else "coder",
            })

            t0 = time.time()
            success = False
            output  = ""

            # ── Stall-rescue inner loop ────────────────────────────────────────
            rescue_retry_info = retry_info  # carries failure context into each rescue
            for rescue in range(MAX_RESCUE_ATTEMPTS + 1):
                if self._stop_event.is_set():
                    break

                # Check hard wall-clock cap
                if time.time() - t0 >= self._task_timeout:
                    success = False
                    output  = f"任务超时：已达硬性时限 {self._task_timeout}s"
                    break

                # Remaining budget for this rescue slot
                remaining = self._task_timeout - (time.time() - t0)
                slot_timeout = min(STALL_TIMEOUT_S, remaining)

                try:
                    async with self._semaphore:
                        enriched_desc = self._enrich_task(task, attached_files,
                                                           user_goal=user_goal)
                        # copy_context() snapshots ContextVar state (incl.
                        # _task_dir_var) for this worker.  asyncio.create_task
                        # propagates the copied context into the new Task so that
                        # set_task_directory() writes stay local to this worker —
                        # sibling workers are completely unaffected even if they
                        # yield between set and read.
                        ctx = copy_context()
                        worker_task = asyncio.get_event_loop().create_task(
                            self._worker_fn(enriched_desc, user_goal, rescue_retry_info),
                            context=ctx,
                        )
                        success, output = await asyncio.wait_for(
                            worker_task,
                            timeout=slot_timeout,
                        )
                    break  # completed within slot — exit rescue loop

                except asyncio.TimeoutError:
                    # Cancel the underlying Task to free its HTTP stream and
                    # event-loop resources before starting a rescue attempt.
                    try:
                        if not worker_task.done():
                            worker_task.cancel()
                            try:
                                await worker_task
                            except (asyncio.CancelledError, Exception):
                                pass
                    except NameError:
                        pass  # worker_task may not exist if semaphore raised
                    elapsed_so_far = round(time.time() - t0, 1)
                    if rescue >= MAX_RESCUE_ATTEMPTS:
                        success = False
                        output  = (
                            f"任务无响应：{MAX_RESCUE_ATTEMPTS + 1} 次尝试均在 "
                            f"{STALL_TIMEOUT_S}s 内无结果 (总耗时 {elapsed_so_far}s)"
                        )
                        break

                    # ── Emit stall event → frontend shows ⚠️ ─────────────────
                    self._emit({
                        "event":    "swarm_task_stall",
                        "comm_mode": self._comm_mode,
                        "task_id":  tid,
                        "attempt":  attempt + 1,
                        "rescue":   rescue + 1,
                        "elapsed":  elapsed_so_far,
                        "message":  (
                            f"⚠️ 任务 #{tid} 已运行 {elapsed_so_far}s 无响应，"
                            f"注入救援提示 (第 {rescue + 1}/{MAX_RESCUE_ATTEMPTS} 次)…"
                        ),
                        "tasks":    self._tasks_snapshot_minimal(state),
                    })
                    logger.warning(
                        "[GraphExecutor] Task #%s stalled after %.0fs — rescue %d/%d",
                        tid, elapsed_so_far, rescue + 1, MAX_RESCUE_ATTEMPTS
                    )

                    # Build bilingual rescue prompt
                    rescue_retry_info = (
                        f"⚠️ RESCUE NOTICE {rescue + 1}/{MAX_RESCUE_ATTEMPTS} / "
                        f"救援通知 (第 {rescue + 1}/{MAX_RESCUE_ATTEMPTS} 次):\n"
                        f"Your previous attempt did not return within {STALL_TIMEOUT_S}s. "
                        f"上次尝试在 {STALL_TIMEOUT_S}s 内未返回结果。\n\n"
                        f"IMMEDIATE ACTION / 立刻换方式:\n"
                        f"  • Skip slow operations — use your knowledge instead\n"
                        f"    跳过耗时请求，用已有知识估算\n"
                        f"  • run_command must have timeout=15 max; skip if it fails\n"
                        f"    命令加 timeout=15，失败就跳过\n"
                        f"  • Output whatever partial result you have RIGHT NOW\n"
                        f"    立即输出当前已有结果，哪怕不完整\n"
                        f"  • End with SUCCESS:/成功： and <handoff> block\n"
                        f"    末尾必须有 SUCCESS:/成功： 和 <handoff> 块\n"
                        f"  • Complete in this single response — no planning\n"
                        f"    单次完成，不要写计划\n\n"
                        f"Prior failure context: {retry_info or '(first attempt)'}"
                    )
                    # brief pause to let any pending I/O settle
                    await asyncio.sleep(0.5)

                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    success = False
                    output  = f"执行异常: {e}"
                    break
            # ── End stall-rescue inner loop ────────────────────────────────────

            elapsed = time.time() - t0

            if success:
                state.statuses[tid] = 'completed'
                state.results[tid]  = TaskResult(task_id=tid, success=True,
                                                   output=output, elapsed_s=elapsed,
                                                   retries=attempt)
                self._emit({
                    "event":       "swarm_task_complete", "comm_mode": self._comm_mode,
                    "task_id":     tid,
                    "description": task.description,   # needed for fallback card creation
                    "result":      output[:2000],
                    "elapsed":     round(elapsed, 1),
                    "tasks":       self._tasks_snapshot_minimal(state),
                })
                return
            else:
                retry_info = f"尝试 {attempt+1} 失败: {output[:200]}"
                if attempt < MAX_TASK_RETRIES:
                    self._emit({
                        "event":    "swarm_task_retry", "comm_mode": self._comm_mode,
                        "task_id":  tid,
                        "attempt":  attempt + 1,
                        "reason":   output[:200],
                    })
                    await asyncio.sleep(1.5 * (attempt + 1))  # back-off

        # All retries exhausted
        state.statuses[tid] = 'failed'
        state.results[tid]  = TaskResult(task_id=tid, success=False,
                                           output=output, elapsed_s=time.time() - t0,
                                           retries=MAX_TASK_RETRIES)
        self._emit({
            "event":       "swarm_task_failed", "comm_mode": self._comm_mode,
            "task_id":     tid,
            "description": task.description if task else tid,   # needed for fallback card
            "reason":      output[:1000],
            "tasks":       self._tasks_snapshot_minimal(state),
        })

    def _compute_layers(self, tasks: List[TaskNode]) -> List[List[str]]:
        """Compute topological layers (nodes at the same depth execute in parallel)."""
        by_id = {t.id: t for t in tasks}
        depths = {}

        def depth(tid: str, visiting: Set[str] = None) -> int:
            if visiting is None:
                visiting = set()
            if tid in depths:
                return depths[tid]
            if tid in visiting:
                return 0   # cycle guard
            visiting.add(tid)
            task = by_id.get(tid)
            if not task or not task.depends_on:
                depths[tid] = 0
                return 0
            d = max((depth(dep, visiting) for dep in task.depends_on if dep in by_id), default=-1) + 1
            depths[tid] = d
            visiting.discard(tid)
            return d

        for task in tasks:
            depth(task.id)

        max_depth = max(depths.values(), default=0)
        layers: List[List[str]] = [[] for _ in range(max_depth + 1)]
        for tid, d in depths.items():
            layers[d].append(tid)

        return [l for l in layers if l]   # filter empty layers

    def _get_task(self, plan: PlanResult, task_id: str) -> Optional[TaskNode]:
        for t in plan.tasks:
            if t.id == task_id:
                return t
        return None

    def _enrich_task(self, task: TaskNode, attached_files: List[str],
                     user_goal: str = "") -> str:
        """Build a complete task description for the worker agent."""
        parts = [
            "## ⚡ ONE-SHOT RULE / 单次完成规则",
            "Complete this task ENTIRELY in this single response. "
            "Execute immediately — no planning, no 'I will now...'.",
            "单次响应中完整完成任务。直接执行，不要写计划。",
            "",
            "## ⚠️ TIMEOUT RULE / 超时规则 (MANDATORY)",
            "ALWAYS pass timeout to run_command: run_command('cmd', timeout=30)",
            "Tools fail twice → STOP, answer from knowledge. Mark it (knowledge-based).",
            "工具连续失败 2 次 → 停止工具调用，用已有知识作答。",
            "",
        ]
        # Always include the original user request so workers never lose sight
        # of the overarching goal when operating on sub-tasks deep in the DAG.
        if user_goal:
            parts += [
                "## 用户原始请求 / Original User Request",
                user_goal,
                "",
            ]
        parts += [
            f"## Task / 任务 #{task.id}",
            task.description,
            f"## 文件输出提示 / File Output Hint",
            f"Save files with a task-specific prefix to avoid conflicts with parallel workers.",
            f"建议文件名前缀: task{task.id}_  (例: write_file('task{task.id}_result.csv', ...))",
        ]
        if task.skill_hint:
            parts.append(f"\n建议使用 Skill / Suggested skill: {task.skill_hint}")
        if task.tool_hints:
            parts.append(f"建议工具 / Suggested tools: {', '.join(task.tool_hints)}")
        if attached_files:
            parts.append(f"\n可用上传文件 / Available files: {', '.join(attached_files)}")
        parts += [
            "",
            "## Output / 输出格式",
            "End with EXACTLY ONE of / 末尾以以下之一结束:",
            "  SUCCESS: [what was accomplished]  OR  成功：[完成的内容]",
            "  FAILED:  [reason]                 OR  失败：[原因]",
            "",
            "Then append / 然后附上:",
            "<handoff>",
            '{',
            '  "summary": "2-3 sentence summary of what you accomplished",',
            '  "artifacts": ["path/to/file_if_any"],',
            '  "confidence": 0.85,',
            '  "key_findings": ["finding 1"],',
            '  "blockers": []',
            '}',
            '</handoff>',
            "",
            'Leave "blockers" as [] unless you truly cannot produce ANY output.',
        ]
        return "\n".join(parts)

    def _tasks_snapshot(self, tasks: List[TaskNode], state: ExecutionState) -> List[Dict]:
        """Full snapshot for initial/final events."""
        return [
            {
                "id":          t.id,
                "description": t.description,
                "status":      state.statuses.get(t.id, 'pending'),
                "result":      state.results[t.id].output[:1200] if t.id in state.results else "",
                "depends_on":  t.depends_on,
                "type":        t.type,
                "skill_hint":  t.skill_hint,
            }
            for t in tasks
        ]

    def _tasks_snapshot_minimal(self, state: ExecutionState) -> Dict[str, str]:
        """Minimal {id: status} snapshot for frequent update events."""
        return dict(state.statuses)

    def _synthesise(self, plan: PlanResult, state: ExecutionState) -> str:
        """Build a human-readable summary of all task outcomes."""
        completed = [r for r in state.results.values() if r.success]
        failed    = [r for r in state.results.values() if not r.success and not r.skipped]
        skipped   = [r for r in state.results.values() if r.skipped]

        total_elapsed = time.time() - state.start_time
        lines = [
            f"🌐 Swarm 执行完成 — 耗时 {total_elapsed:.1f}s",
            f"✅ 完成: {len(completed)} | ❌ 失败: {len(failed)} | ⏭ 跳过: {len(skipped)}",
            "",
        ]

        for r in completed:
            task_desc = next(
                (t.description[:60] for t in plan.tasks if t.id == r.task_id), r.task_id
            )
            lines.append(f"✅ [{r.task_id}] {task_desc}")
            if r.output and r.output.strip():
                snippet = r.output.strip()[:200].replace('\n', ' ')
                lines.append(f"   → {snippet}")

        if failed:
            lines.append("")
            for r in failed:
                task_desc = next(
                    (t.description[:60] for t in plan.tasks if t.id == r.task_id), r.task_id
                )
                lines.append(f"❌ [{r.task_id}] {task_desc}: {r.output[:150]}")

        return "\n".join(lines)
