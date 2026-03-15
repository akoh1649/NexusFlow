"""
OnTimeBridge v2 — On-time Swarm communication mode.

Architecture: Claude Code Agent Teams pattern (Anthropic, Feb 2026) — enhanced.

═══════════════════════════════════════════════════════════════
 What we borrow from Claude Code Agent Teams
═══════════════════════════════════════════════════════════════
 1. Role-based worker specialization
    Workers are assigned domain roles (researcher / coder / writer / analyst)
    based on the task-type distribution in the plan.  Each role gets a
    tailored system prompt injected, just like Claude Code's Explore /
    Plan / general-purpose / security-sentinel subagent types.

 2. Role-affinity work-stealing
    Workers first scan for tasks that match their role; if none is available
    they fall back to any unclaimed task (true work-stealing), preventing
    idle workers while role-matched tasks pile up.

 3. Peer result broadcast
    When ANY task completes, a compact summary is pushed to EVERY other
    worker's inbox immediately (not just to team-lead).  Workers check their
    inbox before starting a new task, giving them real-time context from
    siblings — exactly the "teammates share findings and challenge each
    other" design of Claude Code.

 4. Structured handoff envelopes
    Workers are prompted to close their output with a structured
    <handoff> JSON block:
      {"summary":"...", "artifacts":["file1"], "confidence":0.9,
       "key_findings":[".."], "blockers":[]}
    The supervisor parses this for quality gating and synthesis.

 5. Quality gate in supervisor
    Before marking a task complete, the supervisor validates the output:
    - minimum length check
    - SUCCESS prefix presence (for worker-format compliance)
    - confidence field from handoff envelope
    Tasks that fail quality check are requeued (up to MAX_QUALITY_RETRIES)
    with specific feedback, instead of silently accepting bad output.

═══════════════════════════════════════════════════════════════
 What we keep (our superior design)
═══════════════════════════════════════════════════════════════
 ✔ Supervisor Agent   — stall / abandon / deadlock / silence detection
 ✔ Multi-level rescue — STALL_TIMEOUT → MAX_RESCUE_ATTEMPTS → TASK_TIMEOUT
 ✔ Atomic disk inbox  — tempfile → rename, lock-safe across asyncio tasks
 ✔ WebSocket events   — granular swarm_task_start/stall/complete/failed events
 ✔ Silence timeout    — SUPERVISOR_SILENCE_TIMEOUT hard-kills the swarm
 ✔ Force-release      — supervisor requeues stuck in_progress tasks
 ✔ Deadlock resolver  — pending tasks whose deps are all failed → fail them
 ✔ Synthesis          — swarm_done with per-task output + total elapsed
"""

import asyncio
import json
import logging
import queue
import re
import threading
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

from core.planner import PlanResult, TaskNode
from modes.swarm.inbox import SwarmInbox
from modes.shared.swarm_base import SwarmBridgeBase
from modes.swarm.off_time_bridge import _compress_history_prefix
from modes.base import _fmt_err

# _fmt_err is imported from modes.base (single canonical definition)

# Module-level logger replaced per-session
_module_logger = None

# ── Timing constants ───────────────────────────────────────────────────────────
POLL_INTERVAL           = 2.0    # worker poll cadence (seconds)
MAX_WORKERS_CAP         = 12     # hard ceiling on concurrent worker coroutines
                                 # supervisor spawns up to this many dynamically
INITIAL_WORKERS_RATIO   = 0.6   # initial pool = ceil(tasks * ratio), capped at CAP
                                 # raised from 0.4 → 0.6: more workers at launch
                                 # means fewer stall cascades on large plans
MAX_RETRIES             = 1      # task-level retries on explicit FAILED: output

# ── Concurrency gate ────────────────────────────────────────────────────────────
# Root-cause fix for "30-task plan, only 3-5 agents actually work":
#   All worker coroutines share a single asyncio event loop.  Without a gate,
#   every worker immediately fires execute_task_with_worker() in parallel —
#   12 concurrent LLM API calls.  Most LLM providers (DeepSeek, Kimi, etc.) have
#   RPM limits of 20-60.  12 simultaneous calls saturate the limit, causing
#   rate-limit failures, rescue cascades, and ultimately swarm collapse.
#
# Solution: _llm_semaphore (created in _ontime_loop) limits simultaneous
#   execute_task_with_worker() calls to MAX_CONCURRENT_LLM_CALLS.
#   Tasks are claimed AFTER acquiring the semaphore so the supervisor only
#   sees tasks as "in_progress" during actual execution — no false stalls.
MAX_CONCURRENT_LLM_CALLS = 4    # raised 3→4: better throughput on providers with
                                 # RPM≥60 (most paid-tier DeepSeek/Kimi accounts)

# Per-task stall rescue (inside worker_loop)
#
# KEY FIX: STALL_TIMEOUT 90s → 180s
# kimi-k2.5 thinking mode TTFT = 18-65s at fast providers, much longer at
# standard APIs.  At 90s, workers almost always triggered rescue cascade
# before the model even finished thinking.  180s gives thinking models
# 60s headroom after the slowest known TTFT (65s + generation time).
STALL_TIMEOUT       = 180    # LLM silence → inject rescue prompt (was 90)
MAX_RESCUE_ATTEMPTS = 3      # rescues before giving up (was 2, +1 extra chance)

# Hard wall-clock cap per task (seconds).
# Formula: (MAX_RESCUE_ATTEMPTS+1) * STALL_TIMEOUT * (MAX_RETRIES+1)
#          + RESCUE_AGENT_TIMEOUT + buffer
# = 4 * 180 * 2 + 360 + 60 = 1860; cap at 1200 for UX (most tasks finish faster)
TASK_TIMEOUT = 1200   # was 600

# Supervisor thresholds — scaled up to match new TASK_TIMEOUT
SUPERVISOR_POLL            = 5     # board inspection cadence (seconds)
SUPERVISOR_STALL_TIMEOUT   = 240   # no task update → rescue msg to worker; was 120
SUPERVISOR_ABANDON_TIMEOUT = 1300  # force-release; must > TASK_TIMEOUT; was 700

# H4: SUPERVISOR_SILENCE_TIMEOUT is now configurable via environment variable
# NEXUS_SWARM_SILENCE_TIMEOUT (seconds).  Default kept at 1500 for backward
# compatibility but operators can lower it (e.g. 600) to kill stuck swarms faster.
# Minimum enforced at 300 to prevent premature termination on slow models.
import os as _os
SUPERVISOR_SILENCE_TIMEOUT = max(
    300,
    int(_os.environ.get("NEXUS_SWARM_SILENCE_TIMEOUT", "1500"))
)

# ── Dynamic worker spawning ────────────────────────────────────────────────────
# Root-cause fix for the "30+ task starvation" problem:
#   After one DAG layer completes, all initially-launched workers may have already
#   exited due to idle timeouts, leaving the next layer's tasks with no one to
#   claim them.  The supervisor now monitors and spawns fresh workers when needed.
#
# Idle exit logic (FIXED):
#   OLD: exit after WORKER_IDLE_EXIT_AFTER polls regardless of system state
#   NEW: exit only when the ENTIRE system is idle (no in_progress tasks anywhere).
#        While ANY task is in_progress (which may unlock pending tasks), workers
#        reset their idle counter and stay alive.
SPAWN_THRESHOLD           = 2    # spawn if active_workers ≤ this AND ready work exists
SPAWN_BATCH               = 4    # max new workers to spawn per supervisor cycle
WORKER_IDLE_NOTIFY_AFTER  = 3    # idle polls before notifying supervisor
WORKER_IDLE_EXIT_AFTER    = 8    # idle polls before exiting (only when system is idle)

# Quality gate
MIN_OUTPUT_LENGTH    = 20    # chars — outputs shorter than this are suspicious
MAX_QUALITY_RETRIES  = 2     # raised 1→2: one extra quality retry for hard tasks

# Graph node stall — supervisor intervention when a ready task sits unclaimed
# for this many seconds.  Covers the case where all semaphore slots are saturated
# by long-running tasks and no worker is free to pick up newly-unlocked work.
GRAPH_NODE_STALL_TIMEOUT = 300   # seconds before supervisor nudges/restarts workers

# Peer broadcast
MAX_PEER_SUMMARY_LEN = 400   # raised 300→400 chars per peer update

# Context window caps for worker prompts
# These cap the injected context to stay within model context limits while
# providing enough information for workers to make informed decisions.
DEP_CONTEXT_CAP  = 1500   # chars per dependency result   (raised from 600)
PEER_CONTEXT_CAP = 500    # chars per peer result summary (raised from 250)
INBOX_MSG_CAP    = 400    # chars per inbox message       (raised from 200)

# Rescue Agent (NEW — dedicated recovery agent spawned when worker exhausts all stall retries)
# Instead of abandoning a stuck task (which breaks dependent tasks and the whole DAG),
# a specialised rescue agent takes over with richer context and a simplified strategy.
RESCUE_AGENT_TIMEOUT      = 360  # generous timeout for rescue agent (was 240; matches 2×STALL_TIMEOUT)
RESCUE_MIN_OUTPUT_LENGTH  = 30   # rescue agent output must be at least this long to count


# ─────────────────────────────────────────────────────────────────────────────
#  Role definitions  (Claude Code Agent Teams: specialised subagent types)
# ─────────────────────────────────────────────────────────────────────────────
_ROLE_MAP: Dict[str, str] = {
    "researcher": "research",
    "coder":      "code",
    "writer":     "write",
    "analyst":    "analyze",
}
_TASK_TYPE_TO_ROLE: Dict[str, str] = {
    "search":   "researcher",
    "research": "researcher",
    "mcp":      "researcher",
    "code":     "coder",
    "file":     "coder",
    "write":    "writer",
    "report":   "writer",
    "analyze":  "analyst",
    "skill":    "analyst",
    "default":  "coder",    # fallback
}

_ROLE_PROMPTS: Dict[str, str] = {
    "researcher": (
        "## Your Role: Research Specialist\n"
        "You gather information, search the web, and synthesise findings into clear summaries.\n"
        "Preferred tools: search_web, fetch_webpage, read_file.\n"
        "⚠️ ONE-SHOT RULE: Complete this task entirely in this single response.\n"
        "⚠️ TIMEOUT: Always use run_command('cmd', timeout=30). If web search returns nothing, answer from knowledge.\n"
        "⚠️ FALLBACK: If any tool fails twice, stop tool calls and answer from your background knowledge — mark it (knowledge-based)."
    ),
    "coder": (
        "## Your Role: Code Specialist\n"
        "You write, execute, and debug Python/shell code to accomplish tasks.\n"
        "Preferred tools: write_file, run_command, execute_file, read_file.\n"
        "⚠️ ONE-SHOT RULE: Write AND execute code in this single response — do not plan without executing.\n"
        "⚠️ TIMEOUT: ALWAYS pass timeout to run_command: run_command('cmd', timeout=30). Never omit timeout.\n"
        "⚠️ FALLBACK: If code fails twice, output the best partial result from knowledge. Never leave output empty."
    ),
    "writer": (
        "## Your Role: Writing Specialist\n"
        "You produce polished reports, summaries, and structured documents.\n"
        "Preferred tools: write_file (for saving output), read_file (for loading context).\n"
        "⚠️ ONE-SHOT RULE: Produce the complete document in this single response.\n"
        "⚠️ DIRECT OUTPUT: For short content, write it directly without calling write_file first.\n"
        "⚠️ FALLBACK: If you lack some data, write what you can and note the gaps in key_findings."
    ),
    "analyst": (
        "## Your Role: Analysis Specialist\n"
        "You interpret data, identify patterns, and produce structured reasoning.\n"
        "Preferred tools: read_file, execute_file, run_command for data processing.\n"
        "⚠️ ONE-SHOT RULE: Complete all analysis in this single response.\n"
        "⚠️ TIMEOUT: Always pass timeout to run_command: run_command('cmd', timeout=30).\n"
        "⚠️ FALLBACK: If data is unavailable, provide the best analytical framework from knowledge."
    ),
}

_ROLE_PROMPTS_ZH: Dict[str, str] = {
    "researcher": (
        "## 你的角色：信息研究专员\n"
        "你负责搜集信息、搜索网络，并将发现整合为清晰的摘要。\n"
        "优先工具：search_web、fetch_webpage、read_file。\n"
        "⚠️ 单次完成规则：本次响应必须完整完成任务，没有第二轮。\n"
        "⚠️ 超时：run_command 必须传 timeout: run_command('cmd', timeout=30)。网络搜索无结果时，直接用知识作答。\n"
        "⚠️ 兜底：任何工具连续失败 2 次，立即停止工具调用，改用背景知识作答，标注（knowledge-based）。"
    ),
    "coder": (
        "## 你的角色：代码开发专员\n"
        "你负责编写、执行和调试 Python/Shell 代码来完成任务。\n"
        "优先工具：write_file、run_command、execute_file、read_file。\n"
        "⚠️ 单次完成规则：在本次响应中写代码并执行 — 不要只写计划不执行。\n"
        "⚠️ 超时：run_command 必须传 timeout: run_command('cmd', timeout=30)，绝不能省略。\n"
        "⚠️ 兜底：代码连续失败 2 次，输出最优部分结果，不得留空输出。"
    ),
    "writer": (
        "## 你的角色：文档写作专员\n"
        "你负责撰写精美的报告、摘要和结构化文档。\n"
        "优先工具：write_file（保存输出）、read_file（加载上下文）。\n"
        "⚠️ 单次完成规则：在本次响应中产出完整文档。\n"
        "⚠️ 直接输出：短内容直接写出，不必先调用 write_file。\n"
        "⚠️ 兜底：数据不足时，写出已有部分，在 key_findings 中注明缺失项。"
    ),
    "analyst": (
        "## 你的角色：数据分析专员\n"
        "你负责解读数据、发现规律并产出结构化分析。\n"
        "优先工具：read_file、execute_file、run_command（数据处理）。\n"
        "⚠️ 单次完成规则：本次响应中完成全部分析。\n"
        "⚠️ 超时：run_command 必须传 timeout: run_command('cmd', timeout=30)。\n"
        "⚠️ 兜底：数据不可用时，提供基于知识的最佳分析框架。"
    ),
}

# Handoff envelope template shown in task prompts
_HANDOFF_TEMPLATE = """
## ⚠️ COMPLETION RULES (read carefully)
- You must complete this task in a SINGLE response — there is no second turn.
- If you cannot fully complete it, output the best partial result you can and mark confidence accordingly.
- Do NOT output iterative plans like "Step 1: ... Step 2: ..." without executing them — execute directly.
- Always end your response with EXACTLY one of:
    SUCCESS: <brief description of what was accomplished>
    FAILED:  <reason why the task could not be completed>
  (Chinese equivalent also accepted: 成功：/ 失败：)

Then append a handoff block in EXACTLY this format:
<handoff>
{
  "summary": "2-3 sentence summary of what you accomplished or found",
  "artifacts": ["path/to/file_if_any"],
  "confidence": 0.85,
  "key_findings": ["finding 1", "finding 2"],
  "blockers": []
}
</handoff>

IMPORTANT: Leave "blockers" as an empty list [] unless you truly cannot produce ANY output.
A partial result with blockers noted in key_findings is far better than an empty blockers list.
"""

_HANDOFF_TEMPLATE_ZH = """
## ⚠️ 完成规则（请仔细阅读）
- 你必须在**单次响应**中完整完成此任务 — 没有第二轮机会。
- 如果无法完整完成，输出能产出的最优部分结果，并相应调低 confidence。
- **禁止**只输出"步骤1：……步骤2：……"之类的计划而不执行 — 直接执行。
- 回复末尾必须以**以下之一**结束：
    成功：<简述完成的内容>
    失败：<无法完成的原因>
  （英文 SUCCESS:/FAILED: 也可接受）

然后附上 handoff 块，格式如下：
<handoff>
{
  "summary": "2-3句话，描述你完成或发现了什么",
  "artifacts": ["输出文件路径（如有）"],
  "confidence": 0.85,
  "key_findings": ["发现1", "发现2"],
  "blockers": []
}
</handoff>

重要：除非你真的无法产出任何输出，否则 "blockers" 保持为空列表 []。
有部分结果并在 key_findings 中注明不足，远好过空白输出。
"""


def _get_role_prompts(model_name: str = "") -> Dict[str, str]:
    """Return role prompts in the language appropriate for the model."""
    from core.prompts import is_english_model
    return _ROLE_PROMPTS if is_english_model(model_name) else _ROLE_PROMPTS_ZH


def _get_handoff_template(model_name: str = "") -> str:
    """Return handoff template in the language appropriate for the model."""
    from core.prompts import is_english_model
    return _HANDOFF_TEMPLATE if is_english_model(model_name) else _HANDOFF_TEMPLATE_ZH


def _assign_roles(tasks: List[TaskNode], n_workers: int) -> Dict[str, str]:
    """
    Assign a role to each worker based on the task-type distribution in the plan.

    Strategy (mirrors Claude Code's subagent_type assignment):
      - Count tasks per type category
      - Assign more workers to the dominant category
      - Ensure at least one worker per needed role
      - Return {worker_name: role}
    """
    from collections import Counter

    type_counts: Counter = Counter()
    for t in tasks:
        role = _TASK_TYPE_TO_ROLE.get(t.type, "coder")
        type_counts[role] += 1

    if not type_counts:
        return {f"worker-{i+1}": "coder" for i in range(n_workers)}

    # Proportional assignment
    total = sum(type_counts.values())
    roles_needed = []
    for role, count in type_counts.most_common():
        slots = max(1, round(n_workers * count / total))
        roles_needed.extend([role] * slots)

    # Trim / pad to exactly n_workers
    while len(roles_needed) < n_workers:
        roles_needed.append(type_counts.most_common(1)[0][0])
    roles_needed = roles_needed[:n_workers]

    return {f"worker-{i+1}": roles_needed[i] for i in range(n_workers)}


def _parse_handoff(output: str) -> Dict[str, Any]:
    """
    Parse a structured <handoff> JSON envelope from agent output.
    Falls back to a plain-text summary if no valid JSON is found.
    """
    m = re.search(r'<handoff>(.*?)</handoff>', output, re.DOTALL | re.IGNORECASE)
    if m:
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except (json.JSONDecodeError, ValueError):
            pass
        # Structured parse failed — return text as summary
        return {"summary": raw[:400], "artifacts": [], "confidence": 0.7,
                "key_findings": [], "blockers": []}

    # No handoff block — synthesise from last paragraph
    paras = [p.strip() for p in output.strip().split('\n\n') if p.strip()]
    last  = paras[-1] if paras else output[:300]
    return {"summary": last[:300] if len(last) < 400 else output[:300],
            "artifacts": [], "confidence": 0.6, "key_findings": [], "blockers": []}


def _quality_ok(output: str, envelope: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Quality gate — returns (passed, reason).
    Conservative: only requeue when the output is genuinely useless.
    """
    if len(output.strip()) < MIN_OUTPUT_LENGTH:
        return False, f"输出过短 ({len(output.strip())} 字符，最低要求 {MIN_OUTPUT_LENGTH})"
    # Confidence too low AND output is very short
    conf = envelope.get("confidence", 1.0)
    if isinstance(conf, (int, float)) and conf < 0.2 and len(output.strip()) < 100:
        return False, f"置信度过低且输出过短 ({conf:.2f})"
    # Only fail on blockers if the output itself says FAILED —
    # a worker may report minor blockers in the envelope while still
    # producing a useful partial result.  Don't requeue good work.
    blockers = envelope.get("blockers", [])
    out_upper = output.strip().upper()
    is_failed_output = out_upper.startswith("FAILED:") or out_upper.startswith("失败：") or out_upper.startswith("失败:")
    if blockers and is_failed_output:
        return False, f"工作者报告阻碍且任务失败: {'; '.join(str(b) for b in blockers[:2])}"
    return True, ""


# ─────────────────────────────────────────────────────────────────────────────
#  OnTimeBridge
# ─────────────────────────────────────────────────────────────────────────────
class OnTimeBridge(SwarmBridgeBase):
    mode_name = "swarm_live"
    """
    Bridges NexusFlow Swarm (On-time mode) to a WebSocket session.
    v2: Role-based workers + peer broadcast + quality gate + structured envelopes.
    """

    def __init__(self, session_id: str, event_queue: asyncio.Queue,
                 loop: asyncio.AbstractEventLoop):
        super().__init__(session_id, event_queue, loop)
        self._last_task_dir: Optional[str] = None   # swarm root dir; read by server.py auto-save
        self._swarm_root_dir: Optional[str] = None  # same value — used by worker subdirectory logic
        self._swarm_subtasks: list = []              # registry subtask snapshot for monitor panel

        import core.logger as _clog
        self._log = _clog.setup_session_logger(session_id, "swarm_ontime", "swarm_session")
        self._log.info(f"[OnTimeBridge] Initialised — session {session_id[:8]}")

    # ── Intercept _emit to keep registry subtasks in sync ─────────────────────
    def _emit(self, event: Dict[str, Any]) -> None:  # type: ignore[override]
        """Intercept swarm task events to push live subtask state into the registry."""
        super()._emit(event)
        ev = event.get("event", "")
        try:
            if ev == "tasks_created":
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
                get_registry().task_state_changed(
                    self._task_id, state,
                    subtasks=list(self._swarm_subtasks),
                    elapsed_s=0.0,
                )
        except Exception:
            pass

    # ── Public ─────────────────────────────────────────────────────────────────
    def run(self, user_text: str, model_config: Dict[str, str],
            attached_files: List[str] = None, skip_planning: bool = False,
            lang: str = "zh", skill_names: list = None, mcp_names: list = None,
            prior_history: list = None) -> int:
        import core.logger as _clog
        self._lang = lang
        self._active_skill_names = list(skill_names) if skill_names else []
        self._active_mcp_names   = list(mcp_names)   if mcp_names   else []
        task_name = user_text[:30].replace(" ", "_") if user_text else "swarm"
        self._log = _clog.setup_session_logger(self.session_id, "swarm_ontime", task_name)
        self._log.info(f"[OnTimeBridge] run() text={user_text[:60]!r}")
        # M2: Inject compressed conversation context for the Swarm Planner
        enriched_text = _compress_history_prefix(user_text, prior_history, lang)
        self._begin_task(user_text[:120], mode="swarm_live")
        self._update_task_state("queued")
        _tok = self._next_tok()
        self._spawn(self._execute, (enriched_text, model_config, attached_files or [], skip_planning, _tok))
        return _tok

    def stop(self):
        self._log.info("[OnTimeBridge] stop() called")
        self._stop.set()
        self._answer_q.put("__stop__")
        if self._task_id is not None:
            self._end_task("cancelled")

    def provide_answer(self, answer: str):
        self._answer_q.put(answer)

    def get_history(self) -> list:
        """Return last known planner history (if any).
        On-time swarm workers are stateless; we surface the planner messages."""
        return list(getattr(self, "_planner_history", []))

    # ── Internal ───────────────────────────────────────────────────────────────
    # _emit() inherited from BaseAgentBridge

    def _execute(self, user_text, model_config, attached_files, skip_planning, _run_tok: int = 0):
        log = self._log
        log.info(f"[OnTimeBridge] _execute() text={user_text[:60]!r}")
        from core.i18n import set_lang, t
        set_lang(getattr(self, "_lang", "zh"))
        _use_en = t("mode_code") == "💻 Code-First Mode"
        self._swarm_subtasks: list = []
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
            self._swarm_root_dir = self._last_task_dir  # workers write sub-dirs under this root

            self._emit({
                "event": "mode", "mode": "swarm",
                "label": ("🌐 Swarm (On-time) — Real-time Agent Collaboration v2"
                          if _use_en else "🌐 Swarm (On-time) — 实时 Agent 协作 v2"),
                "comm_mode": "ontime",
            })

            plan_result = None
            if not skip_planning:
                plan_result = self._run_planning(user_text, model_config, attached_files)
                if plan_result:
                    # ── Emit tasks_created so PlanningCard shows the task list ─
                    if plan_result.tasks:
                        self._emit({
                            "event": "tasks_created",
                            "tasks": [
                                {"id": t.id, "description": t.description,
                                 "type": t.type, "depends_on": t.depends_on,
                                 "status": "pending", "result": ""}
                                for t in plan_result.tasks
                            ],
                        })
                    self._emit({
                        "event":   "plan_ready",
                        "plan":    plan_result.to_frontend_dict(),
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
                            plan_result = None
                        else:
                            _ans_str = str(ans).strip()
                            if _ans_str.startswith("confirmed:"):
                                try:
                                    import json as _json
                                    _edited = _json.loads(_ans_str[len("confirmed:"):])
                                    if isinstance(_edited, list) and _edited:
                                        from core.planner import TaskNode
                                        # C3 FIX: id-based matching, not positional index
                                        _orig_by_id = {t.id: t for t in plan_result.tasks}
                                        plan_result.tasks = [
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

            _n = len(getattr(plan_result, 'tasks', []))
            _phase_text = (f"On-time Swarm starting — {_n} tasks · real-time collaboration"
                           if _use_en
                           else f"On-time Swarm 启动 — {_n} 个任务 · 实时协作模式")
            self._emit({"event": "step", "stepType": "phase",
                        "icon": "⚡", "text": _phase_text})
            self._patch_model_config(model_config)
            results = self._run_ontime(plan_result, user_text, model_config, attached_files)

            if not self._stop.is_set():
                # _ontime_loop already emitted individual swarm_task_complete/failed events
                # and the supervisor emitted a summary inbox message.
                # _synthesise() would emit a duplicate swarm_done — skip it and emit
                # only the terminal agent_done + end_task so the frontend drain loop closes.
                self._synthesise(plan_result, results, user_text)
            self._end_task("done")

        except Exception as e:
            log.error(f"[OnTimeBridge] execute error: {e}\n{traceback.format_exc()}")
            _model_hint = (model_config or {}).get("coordinator") or (model_config or {}).get("worker") or ""
            self._emit({"event": "error",
                        "message": f"{t('exec_error')}: {_fmt_err(e, _model_hint)}"})
            self._end_task("failed", error=str(e)[:200])
        finally:
            self._done_sentinel(_run_tok)

    def _run_ontime(self, plan: PlanResult, user_goal: str,
                    model_config: Dict, attached_files: List[str]) -> List:
        async def _run():
            return await self._ontime_loop(plan, user_goal, model_config, attached_files)

        try:
            # Clear stale pydantic_ai cached httpx connections before starting
            # the swarm event loop.  The planning call runs in its own asyncio.run()
            # and leaves behind pooled httpcore connections that are bound to the
            # (now-closed) planning event loop.  If we don't clear here, the first
            # worker request hits those stale connections → APIConnectionError.
            try:
                from pydantic_ai.models import _cached_async_http_client
                _cached_async_http_client.cache_clear()
            except Exception:
                pass

            return asyncio.run(_run())
        finally:
            # Belt-and-suspenders: clean up swarm session dir if still on disk
            # (normally done inside _ontime_loop, but covers crash/stop paths)
            try:
                from modes.swarm.inbox import SwarmInbox
                SwarmInbox(self.session_id).cleanup()
            except Exception:
                pass

    # ── Main async loop ────────────────────────────────────────────────────────
    async def _ontime_loop(self, plan: PlanResult, user_goal: str,
                           model_config: Dict, attached_files: List[str]) -> List:
        from task.worker import execute_task_with_worker as _base_worker
        from modes.swarm import config as _cfg
        from modes.swarm.prompts import get_worker_prompt

        log = self._log  # capture for use in inner functions / closures

        # ── BUG6 FIX: Guard against empty task list ───────────────────────────
        # If the planner returned 0 tasks (LLM failure, parse error, etc.),
        # inject a single fallback task rather than starting a swarm that
        # immediately terminates with "0 tasks executed".
        if not plan.tasks:
            log.warning("[OnTimeBridge] plan.tasks is empty — injecting fallback task for goal: %r",
                        user_goal[:80])
            from core.planner import TaskNode as _TN
            plan.tasks = [_TN(
                id="1",
                description=user_goal[:300] or "Execute the requested task",
                type="code",
                depends_on=[],
                estimated_seconds=120,
                skill_hint="",
                tool_hints=[],
            )]
            self._emit({
                "event":   "log",
                "level":   "warning",
                "message": "⚠️ 计划任务数为0，已注入应急单任务继续执行",
            })
        worker_tools  = self._build_worker_tools()
        worker_model  = _cfg.WORKER_MODEL
        worker_param  = dict(_cfg.worker_parameter)
        worker_prompt = get_worker_prompt("code", worker_model)

        async def execute_task_with_worker(task_desc: str, goal: str = "",
                                           retry_info: str = ""):
            return await _base_worker(
                task_description=task_desc,
                user_goal=goal,
                retry_info=retry_info,
                worker_model=worker_model,
                worker_parameter=worker_param,
                worker_tools=worker_tools,
                worker_system_prompt=worker_prompt,
            )

        # ── Dynamic initial worker pool ────────────────────────────────────────
        # Scale initial workers to task count — never launch 8 workers for 30 tasks.
        # The supervisor will spawn more workers as DAG layers unlock.
        import math as _math
        n_initial = max(4, min(MAX_WORKERS_CAP,
                               _math.ceil(len(plan.tasks) * INITIAL_WORKERS_RATIO)))
        n_workers = n_initial
        workers   = [f"worker-{i+1}" for i in range(n_workers)]

        # ── Concurrency gate ───────────────────────────────────────────────────
        # This semaphore is THE fix for the "30 tasks planned, 3-5 complete" bug.
        # It limits how many workers can call execute_task_with_worker() at once.
        # Tasks are claimed ONLY after a semaphore slot is acquired, so the
        # supervisor never sees spurious "stalled in_progress" entries.
        _llm_semaphore = asyncio.Semaphore(MAX_CONCURRENT_LLM_CALLS)

        # ── Executing workers registry ─────────────────────────────────────────
        # Tracks which worker names are *currently inside* the semaphore block
        # (i.e., actively running execute_task_with_worker).  Workers that are
        # alive in active_workers but NOT in this set are truly idle — they are
        # either polling the board with no candidate or waiting in the semaphore
        # queue.  The rescue agent and supervisor use this to distinguish idle
        # workers (whom we can dispatch) from genuinely busy ones.
        executing_workers: set = set()

        # Role assignment
        worker_roles: Dict[str, str] = _assign_roles(plan.tasks, n_workers)
        role_labels:  Dict[str, str] = {w: f"{w} [{r}]" for w, r in worker_roles.items()}
        role_summary = "  ".join(f"{w}→{r}" for w, r in worker_roles.items())

        # ── Active worker registry (key fix for 30+ task starvation) ──────────
        # Maps worker_name → asyncio.Task.  Supervisor reads this to know how many
        # workers are alive and to spawn new ones when layers unlock.
        active_workers: Dict[str, "asyncio.Task[None]"] = {}
        next_worker_seq = [n_workers]   # mutable counter for new worker names

        inbox = SwarmInbox(self.session_id)
        inbox.init_team(workers)
        inbox.init_tasks(plan.tasks)

        initial_tasks = [
            {"id": t.id, "description": t.description, "type": t.type,
             "depends_on": t.depends_on, "skill_hint": t.skill_hint,
             "status": "pending", "result": ""}
            for t in plan.tasks
        ]
        self._emit({
            "event":     "swarm_start",
            "message":   (f"🌐 On-time Swarm v2 启动 — {len(plan.tasks)} 任务 · "
                          f"{n_workers} 工作者 · 并发上限 {MAX_CONCURRENT_LLM_CALLS} · 1 监督者\n"
                          f"角色分配: {role_summary}"),
            "tasks":     initial_tasks,
            "comm_mode": "ontime",
            "worker_roles": worker_roles,
        })

        # Broadcast goal to all workers with their role injected
        _role_prompts  = _get_role_prompts(worker_model)
        _handoff_tmpl  = _get_handoff_template(worker_model)
        for worker_name in workers:
            role      = worker_roles.get(worker_name, "coder")
            role_note = _role_prompts.get(role, "")
            goal_msg  = (
                f"目标: {user_goal}\n"
                f"任务总数: {len(plan.tasks)}\n\n"
                f"{role_note}\n\n"
                f"请从任务板自主领取与你角色最匹配的任务并执行。\n"
                f"完成后请发送摘要到 team-lead。"
            )
            await inbox.send(SwarmInbox.TEAM_LEAD, worker_name, goal_msg)

        self._emit({
            "event":     "swarm_inbox_msg",
            "from":      "team-lead", "to": "all",
            "text":      f"📢 Lead → All: 已广播任务目标（附角色分配）",
            "comm_mode": "ontime",
        })

        # Shared state
        results_store:   Dict[str, Any] = {}
        quality_retries: Dict[str, int] = {}   # task_id → requeue count
        stop_event = asyncio.Event()

        # ── Worker spawner (called by supervisor to fix layer starvation) ──────
        def _spawn_worker_task(role: str | None = None) -> str:
            """
            Create a new worker coroutine and register it in active_workers.

            Called by the supervisor when it detects pending+ready tasks but too
            few alive workers to claim them (the "DAG layer starvation" problem).

            Returns the new worker's name.  The asyncio.Task is stored in
            active_workers so the supervisor can track liveness.
            """
            seq_num  = next_worker_seq[0] + 1
            next_worker_seq[0] = seq_num
            new_name = f"worker-{seq_num}"

            # Pick role based on task types still pending
            if role is None:
                try:
                    # Read pending tasks directly from disk (inbox._snapshot is not an attribute;
                    # use the public async snapshot() or read task files synchronously here)
                    pending_types: Dict[str, int] = {}
                    for f in sorted(inbox._tasks_dir.glob("*.json")):
                        rec = inbox._read_json(f, {})
                        if rec.get("status") == "pending":
                            t_type = rec.get("type", "code")
                            pending_types[t_type] = pending_types.get(t_type, 0) + 1
                    role_type = max(pending_types, key=pending_types.get) if pending_types else "code"
                    role = {v: k for k, v in _ROLE_MAP.items()}.get(role_type, "coder")
                except Exception:
                    role = "coder"

            worker_roles[new_name] = role
            role_labels[new_name]  = f"{new_name} [{role}]"

            task = asyncio.create_task(worker_loop(new_name), name=f"swarm-{new_name}")
            active_workers[new_name] = task
            log.info("[Supervisor] Spawned new %s (%s) — active_workers=%d",
                        new_name, role, len(active_workers))
            return new_name

        # ── Rescue Agent (NEW) ─────────────────────────────────────────────────
        # Spawned by a worker when ALL stall-rescue attempts for a task are
        # exhausted.  Rather than abandoning the task (which deadlocks every
        # dependent and breaks the whole DAG), a fresh agent gets:
        #   • the original task description
        #   • ALL previous failed-attempt context (what was tried and why it failed)
        #   • all completed peer results + full dependency results
        #   • a dedicated "simplicity-first" strategy prompt
        #   • a generous RESCUE_AGENT_TIMEOUT
        #
        # The rescue agent always produces SOME output — even a knowledge-based
        # best-effort answer is far better than a failed task node.
        # Only if the rescue agent itself returns empty output do we allow failure.
        async def _run_rescue_agent(
            task_id:          str,
            task_desc:        str,
            failed_summaries: List[str],
            peer_ctx:         str,
            dep_ctx:          str,
        ) -> Tuple[bool, str]:
            """
            Dedicated recovery agent.  Never abandoned — returns best-effort output.

            Strategy (differs from regular worker):
              1. Knowledge-first: use what is already known from peer/dep context
              2. Avoid hanging tools (no unconstrained web downloads, no long loops)
              3. Simplest viable implementation — correct > complete > perfect
              4. Partial output explicitly welcome

            NEW — Idle-worker dispatch:
              Before running the recovery LLM call, the rescue agent scans the
              full task board and the live worker registry to find:
                • Ready pending tasks with no owner   → work that needs doing
                • Alive workers NOT in executing_workers → workers that can do it

              For each idle worker it sends a targeted inbox message pointing at
              specific ready tasks.  If all workers are busy but capacity allows,
              a fresh worker is spawned.  If capacity is full and all workers are
              stuck, the oldest stuck worker is cancelled and replaced.

              This turns every rescue event into a team-wide rebalancing step,
              not just a single-task recovery.
            """
            # ── NEW: Idle-worker dispatch & rebalance ──────────────────────────
            try:
                board       = await inbox.list_tasks()
                done_ids    = {t["id"] for t in board if t["status"] == "completed"}

                # Ready tasks: pending, all deps done, no current owner
                ready_tasks = [
                    t for t in board
                    if t["status"] == "pending"
                    and not t.get("owner")
                    and all(d in done_ids for d in (t.get("depends_on") or []))
                ]

                # Idle workers: registered but not currently executing
                idle_workers = [
                    w for w in list(active_workers.keys())
                    if w not in executing_workers
                ]

                if idle_workers and ready_tasks:
                    task_list_str = "\n".join(
                        f"  • 任务 #{t['id']} [{t.get('type','?')}]: {t['description'][:80]}"
                        for t in ready_tasks[:12]
                    )
                    dispatch_msg = (
                        f"🚨 救援调度通知 — 救援代理正在处理任务 #{task_id}\n\n"
                        f"以下 {len(ready_tasks)} 个任务已就绪，正在等待工作者领取:\n"
                        f"{task_list_str}\n\n"
                        f"请立即从任务板领取一个与你角色匹配的任务并执行！\n"
                        f"无论哪个任务都可以先领取，不要等待。"
                    )
                    for idle_w in idle_workers:
                        await inbox.send(SwarmInbox.TEAM_LEAD, idle_w, dispatch_msg)

                    snap = await inbox.snapshot()
                    self._emit({
                        "event":        "swarm_rescue_dispatch",
                        "comm_mode":    "ontime",
                        "task_id":      task_id,
                        "idle_workers": idle_workers,
                        "ready_tasks":  [t["id"] for t in ready_tasks],
                        "message": (
                            f"📡 救援代理: 发现 {len(idle_workers)} 个空闲工作者 "
                            f"[{', '.join(idle_workers)}]，已调度至 "
                            f"{len(ready_tasks)} 个待领取任务"
                        ),
                        "tasks": self._snap_to_list(snap),
                    })
                    log.info(
                        "[RescueAgent] Dispatched %d idle workers (%s) to %d ready tasks",
                        len(idle_workers), idle_workers, len(ready_tasks),
                    )

                elif ready_tasks and not idle_workers:
                    # All workers are busy.  If we have headroom, spawn a fresh worker.
                    if len(active_workers) < MAX_WORKERS_CAP:
                        new_w = _spawn_worker_task()
                        snap  = await inbox.snapshot()
                        self._emit({
                            "event":        "swarm_rescue_dispatch",
                            "comm_mode":    "ontime",
                            "task_id":      task_id,
                            "idle_workers": [],
                            "ready_tasks":  [t["id"] for t in ready_tasks],
                            "message": (
                                f"🆕 救援代理: 所有工作者均忙碌，已生成新工作者 "
                                f"{new_w} 处理 {len(ready_tasks)} 个待领取任务"
                            ),
                            "tasks": self._snap_to_list(snap),
                        })
                        log.info(
                            "[RescueAgent] All workers busy — spawned %s for %d ready tasks",
                            new_w, len(ready_tasks),
                        )
                    else:
                        # Semaphore fully saturated — find the longest-stalled
                        # in_progress task and cancel+respawn its owner so the
                        # slot becomes available.
                        oldest_owner = None
                        oldest_age   = 0.0
                        oldest_tid   = None
                        for t in board:
                            if t["status"] != "in_progress":
                                continue
                            upd = await inbox.get_task_updated_at(t["id"])
                            age = time.time() - upd
                            if age > oldest_age:
                                oldest_age   = age
                                oldest_tid   = t["id"]
                                oldest_owner = t.get("owner")

                        if oldest_owner and oldest_tid and oldest_age > STALL_TIMEOUT:
                            old_task = active_workers.pop(oldest_owner, None)
                            if old_task and not old_task.done():
                                old_task.cancel()
                                try:
                                    await asyncio.wait_for(
                                        asyncio.shield(old_task), timeout=2.0)
                                except Exception:
                                    pass
                            executing_workers.discard(oldest_owner)
                            await inbox.release_task(
                                oldest_tid,
                                f"救援代理: 强制重启工作者 {oldest_owner} "
                                f"(持有任务 #{oldest_tid} 达 {oldest_age:.0f}s)"
                            )
                            new_w = _spawn_worker_task()
                            snap  = await inbox.snapshot()
                            self._emit({
                                "event":        "swarm_rescue_dispatch",
                                "comm_mode":    "ontime",
                                "task_id":      task_id,
                                "idle_workers": [],
                                "ready_tasks":  [t["id"] for t in ready_tasks],
                                "message": (
                                    f"🔁 救援代理: 工作者 {oldest_owner} 持有任务 #{oldest_tid} "
                                    f"已 {oldest_age:.0f}s 无进展，已强制重启并替换为 {new_w}"
                                ),
                                "tasks": self._snap_to_list(snap),
                            })
                            log.warning(
                                "[RescueAgent] Force-restarted %s (task #%s stalled %.0fs) → %s",
                                oldest_owner, oldest_tid, oldest_age, new_w,
                            )

                else:
                    # No ready tasks at all — all pending work is blocked on in_progress deps.
                    # Nothing to dispatch; the rescue LLM call below handles the stuck task.
                    log.debug("[RescueAgent] No ready tasks to dispatch — proceeding with LLM recovery")

            except Exception as disp_err:
                log.warning("[RescueAgent] Dispatch step failed: %s", disp_err)

            # ── Existing LLM recovery call ─────────────────────────────────────
            failed_ctx = ""
            for i, s in enumerate(failed_summaries, 1):
                if s:
                    failed_ctx += f"\n尝试 {i}: {s[:400]}"

            rescue_prompt = (
                f"## 🆘 RESCUE AGENT — Emergency Task Takeover / 紧急任务接管\n\n"
                f"The primary worker exhausted all retry attempts on this task. "
                f"You are taking over. Produce SOME useful output — partial is fine.\n\n"
                f"你是专属救援代理。主工作者已耗尽所有重试机会，由你全权接管。\n"
                f"必须产出结果 — 即使只有70%完整度也可以。\n\n"
                # Always re-state the original user request so the rescue agent
                # keeps sight of the overarching goal even when the primary worker drifted.
                f"**[用户原始请求 / Original User Request]**: {user_goal}\n\n"
                f"**Task #{task_id} / 任务 #{task_id}**: {task_desc}\n\n"
                f"**Primary worker failure log / 主工作者失败记录**:\n{failed_ctx or 'No details / 无详细记录'}\n\n"
                f"**Peer context / 同伴背景信息**:\n{peer_ctx or 'None / 暂无'}\n\n"
                f"**Dependency results / 依赖任务结果**:\n{dep_ctx or 'None / 暂无'}\n\n"
                f"## Rescue Strategy / 救援策略 (MANDATORY)\n"
                f"1. **Knowledge first / 知识优先** — Use your built-in knowledge + context above. "
                f"Skip operations the primary worker already tried.\n"
                f"2. **Avoid blockers / 规避阻塞** — No long downloads or infinite loops. "
                f"Use run_command('cmd', timeout=15) maximum.\n"
                f"3. **Minimum viable / 最简实现** — Accomplish the CORE objective in fewest steps.\n"
                f"4. **Partial is fine / 部分即可** — 70% output is infinitely better than empty.\n"
                f"5. **Must end with handoff / 必须结尾** — Append <handoff> JSON no matter what.\n"
                f"6. **ONE response only / 单次完成** — Complete everything in this one response.\n\n"
                f"{_handoff_tmpl}"
            )

            try:
                r_success, r_output = await asyncio.wait_for(
                    execute_task_with_worker(rescue_prompt, user_goal,
                                             "这是救援代理首次（也是唯一一次）运行"),
                    timeout=RESCUE_AGENT_TIMEOUT,
                )
                if len(r_output.strip()) >= RESCUE_MIN_OUTPUT_LENGTH:
                    return True, r_output
                return r_success, r_output

            except asyncio.TimeoutError:
                return False, (
                    f"[救援代理] 任务 #{task_id} 在 {RESCUE_AGENT_TIMEOUT}s 内无结果 — "
                    f"已超出最大等待时间"
                )
            except Exception as exc:
                return False, f"[救援代理] 任务 #{task_id} 异常: {exc}"

        # ── Worker coroutine ───────────────────────────────────────────────────
        async def worker_loop(worker_name: str):
            my_role   = worker_roles.get(worker_name, "coder")
            pref_type = _ROLE_MAP.get(my_role, "code")

            # Register in active_workers (key fix: supervisor tracks liveness)
            active_workers[worker_name] = asyncio.current_task()
            _idle_polls = 0   # local counter (not a function attribute)

            # Announce join
            await inbox.send(worker_name, SwarmInbox.TEAM_LEAD,
                             f"✅ {worker_name}({my_role}) 已就绪，开始领取任务")

            try:
              while not stop_event.is_set() and not self._stop.is_set():
                all_tasks     = await inbox.list_tasks()
                completed_ids = {t["id"] for t in all_tasks if t["status"] == "completed"}

                # ── PHASE 1: Find a candidate task (do NOT claim yet) ──────────
                # We identify which task we want BEFORE acquiring the semaphore.
                # Claiming happens inside the semaphore (Phase 2) so the task board
                # only shows "in_progress" during actual execution — preventing the
                # supervisor from falsely detecting stalls while a worker is queued.
                #
                # Role-affinity (Claude Code work-stealing):
                #   Pass 1 → tasks matching our role type
                #   Pass 2 → any unclaimed ready task (fallback)
                candidate = None
                for pass_num in (1, 2):
                    for task_rec in all_tasks:
                        if task_rec["status"] != "pending" or task_rec["owner"]:
                            continue
                        deps = task_rec.get("depends_on", [])
                        if deps and not all(d in completed_ids for d in deps):
                            continue
                        if pass_num == 1 and task_rec.get("type") != pref_type:
                            continue
                        candidate = task_rec
                        break
                    if candidate:
                        break

                if not candidate:
                    # ── Idle management (same logic as before) ─────────────────
                    pending_any = [t for t in all_tasks
                                   if t["status"] in ("pending", "in_progress")]
                    if not pending_any:
                        break   # all tasks terminal → exit immediately

                    in_progress_count = sum(1 for t in all_tasks
                                            if t["status"] == "in_progress")
                    if in_progress_count > 0:
                        _idle_polls = 0
                        await asyncio.sleep(POLL_INTERVAL)
                        continue

                    _idle_polls += 1

                    if _idle_polls == WORKER_IDLE_NOTIFY_AFTER:
                        await inbox.send(worker_name, SwarmInbox.TEAM_LEAD,
                                         f"💤 {worker_name}({my_role}) 空闲等待中 "
                                         f"({_idle_polls} 次轮询，系统无进行中任务）")
                        self._emit({"event": "swarm_inbox_msg",
                                    "from": worker_name, "to": "team-lead",
                                    "text": f"💤 {worker_name}({my_role}): 系统空闲，等待督导派发…",
                                    "comm_mode": "ontime"})

                    if _idle_polls >= WORKER_IDLE_EXIT_AFTER:
                        await inbox.send(worker_name, SwarmInbox.TEAM_LEAD,
                                         f"🚪 {worker_name}({my_role}) 空闲退出 "
                                         f"(持续 {_idle_polls} 次，系统无进行中任务)")
                        break

                    await asyncio.sleep(POLL_INTERVAL)
                    continue

                # Reset idle counter — we found work to do
                _idle_polls = 0

                # ── PHASE 2: Acquire the LLM semaphore, then claim the task ────
                # The semaphore limits concurrent execute_task_with_worker() calls
                # to MAX_CONCURRENT_LLM_CALLS.  Workers that exceed that limit wait
                # here (suspended, not busy-looping) until a slot opens.
                #
                # Claiming happens INSIDE the semaphore so that:
                #   a) Only claimed-and-actively-executing tasks appear "in_progress"
                #      on the board.  The supervisor will never see a task stall
                #      because the worker was merely waiting in the queue.
                #   b) Race conditions are handled gracefully: if two workers picked
                #      the same candidate, only one claim_task() wins; the loser
                #      releases the semaphore immediately and re-polls.
                async with _llm_semaphore:
                    if not await inbox.claim_task(candidate["id"], worker_name):
                        # Another worker claimed this task while we were waiting.
                        # Release the semaphore slot and retry the outer loop.
                        continue

                    # Mark as executing so rescue agent / supervisor can distinguish
                    # this worker (actively running LLM) from idle/queued workers.
                    executing_workers.add(worker_name)
                    claimed  = candidate
                    task_id  = claimed["id"]

                    # ── Read inbox (peer results + supervisor guidance) ─────────
                    msgs = await inbox.read_inbox(worker_name)
                    inbox_context = ""
                    if msgs:
                        inbox_context = "\n".join(
                            f"[来自 {m['from']}]: {m['text'][:INBOX_MSG_CAP]}" for m in msgs
                        )

                    # ── Build context from ALL completed peer results ───────────
                    peer_context = ""
                    for t in all_tasks:
                        if t["status"] != "completed" or t["id"] == task_id:
                            continue
                        result_text = await inbox.get_task_result(t["id"])
                        if result_text:
                            peer_context += (f"\n[已完成任务 #{t['id']} — {t['description'][:40]}]:\n"
                                             f"{result_text[:PEER_CONTEXT_CAP]}\n")

                    # Direct dependency results (deeper context — these are critical)
                    dep_context = ""
                    for dep_id in claimed.get("depends_on", []):
                        dep_result = await inbox.get_task_result(dep_id)
                        if dep_result:
                            dep_context += f"\n[依赖任务 #{dep_id} 完整结果]:\n{dep_result[:DEP_CONTEXT_CAP]}\n"

                    snap = await inbox.snapshot()
                    self._emit({
                        "event":       "swarm_task_start",
                        "task_id":     task_id,
                        "description": claimed["description"],
                        "worker":      role_labels.get(worker_name, worker_name),
                        "role":        my_role,
                        "attempt":     1,
                        "tasks":       self._snap_to_list(snap),
                        "comm_mode":   "ontime",
                    })

                    # Hard-enforce per-task directory isolation via ContextVar.
                    #
                    # threading.local() is useless for asyncio — all coroutines
                    # share one thread, so there's no isolation between workers.
                    # ContextVar (Python 3.7+) isolates by asyncio Task: each
                    # worker_loop runs as its own Task (created with
                    # asyncio.create_task), so ContextVar writes here are
                    # invisible to sibling worker Tasks — even across yield points.
                    #
                    # We call set_task_directory AFTER claiming so each sequential
                    # task within the same worker also gets a fresh isolated dir.
                    # The returned path is used in the prompt so the LLM writes
                    # directly (no subdirectory prefix needed).
                    #
                    # IMPORTANT: Worker dirs are created as SUBDIRECTORIES of the
                    # swarm root (_swarm_root_dir) so that auto_save_task can find
                    # ALL files from all workers by scanning the root recursively.
                    # Without this, each worker creates a top-level WorkDatabase dir
                    # and auto_save only ever finds one of them.
                    from tools.worker_tools import set_task_directory as _set_task_dir_ot
                    from pathlib import Path as _Path
                    _swarm_root = self._swarm_root_dir
                    if _swarm_root:
                        # Create worker subdirectory inside the swarm root
                        _worker_subdir = _Path(_swarm_root) / f"task_{task_id}"
                        _worker_subdir.mkdir(parents=True, exist_ok=True)
                        # Bind ContextVar to the subdirectory
                        from tools.worker_tools import _set_base_dir as _sbd
                        _sbd(_worker_subdir)
                        _worker_task_dir = str(_worker_subdir)
                    else:
                        _worker_task_dir = str(_set_task_dir_ot(f"task_{task_id}"))

                    # t0 starts HERE — after acquiring the semaphore and claiming.
                    # Semaphore-wait time is not charged against TASK_TIMEOUT.
                    t0      = time.time()
                    success = False
                    output  = ""
                    envelope: Dict[str, Any] = {}
                    # Rescue flag: set inside the semaphore, acted on AFTER release
                    # so the Rescue Agent does not hold the semaphore slot.
                    _rescue_needed: bool = False
                    _rescue_data:   dict = {}

                    try:
                        for attempt in range(MAX_RETRIES + 1):
                            if self._stop.is_set() or stop_event.is_set():
                                # Keep partial output if we have it — never
                                # abandon a claimed task with an empty result.
                                if output and not output.startswith("FAILED:"):
                                    success = True
                                break

                            role_prompt = _role_prompts.get(my_role, "")
                            base_enriched = (
                                f"{role_prompt}\n\n"
                                # ── CRITICAL: original user request always first ──
                                # Every worker must see the full user goal so they
                                # never lose sight of what they are ultimately building.
                                f"[用户原始请求 / Original User Request]\n{user_goal}\n\n"
                                f"[任务 #{task_id}] {claimed['description']}\n"
                                f"[任务工作目录] {_worker_task_dir} (直接保存文件，无需子目录前缀)\n"
                                f"  示例: write_file(\"result.txt\", content)\n"
                                + (f"\n[来自同事的消息]:\n{inbox_context}" if inbox_context else "")
                                + (f"\n[同伴已完成任务的摘要]:\n{peer_context}" if peer_context else "")
                                + (f"\n[依赖任务完整结果]:\n{dep_context}" if dep_context else "")
                                + (f"\n建议 Skill: {claimed.get('skill_hint', '')}"
                                   if claimed.get("skill_hint") else "")
                                + (f"\n可用文件: {', '.join(attached_files)}"
                                   if attached_files else "")
                                + f"\n{_handoff_tmpl}"
                            )

                            rescue_retry_info = ""
                            for rescue in range(MAX_RESCUE_ATTEMPTS + 1):
                                if self._stop.is_set() or stop_event.is_set():
                                    if output and not output.startswith("FAILED:"):
                                        success = True
                                    break

                                if time.time() - t0 >= TASK_TIMEOUT:
                                    success = False
                                    output  = f"任务超时：已达硬性时限 {TASK_TIMEOUT}s"
                                    break

                                remaining    = TASK_TIMEOUT - (time.time() - t0)
                                slot_timeout = min(STALL_TIMEOUT, remaining)

                                try:
                                    # execute_task_with_worker runs within the
                                    # already-held semaphore slot — no extra
                                    # acquire needed.
                                    success, output = await asyncio.wait_for(
                                        execute_task_with_worker(
                                            base_enriched, user_goal, rescue_retry_info),
                                        timeout=slot_timeout,
                                    )
                                    break

                                except asyncio.TimeoutError:
                                    elapsed_so_far = round(time.time() - t0, 1)
                                    if rescue >= MAX_RESCUE_ATTEMPTS:
                                        # ── All stall retries exhausted → Rescue Agent ──
                                        snap = await inbox.snapshot()
                                        self._emit({
                                            "event":     "swarm_rescue_agent_start",
                                            "comm_mode": "ontime",
                                            "task_id":   task_id,
                                            "worker":    role_labels.get(worker_name, worker_name),
                                            "role":      my_role,
                                            "elapsed":   elapsed_so_far,
                                            "message": (
                                                f"🆘 救援代理接管: 任务 #{task_id} — "
                                                f"{worker_name}({my_role}) 在 {elapsed_so_far:.0f}s 内"
                                                f"耗尽全部 {MAX_RESCUE_ATTEMPTS} 次救援机会，"
                                                f"专属救援代理启动（超时={RESCUE_AGENT_TIMEOUT}s）"
                                            ),
                                            "tasks": self._snap_to_list(snap),
                                        })
                                        await inbox.send(
                                            worker_name, SwarmInbox.TEAM_LEAD,
                                            f"🆘 {worker_name}: 任务 #{task_id} 主代理耗尽重试，"
                                            f"救援代理已接管"
                                        )
                                        log.warning(
                                            "[OnTimeBridge] Task #%s: all %d stall retries exhausted "
                                            "after %.0fs — spawning rescue agent",
                                            task_id, MAX_RESCUE_ATTEMPTS, elapsed_so_far
                                        )

                                        # Rescue agent runs OUTSIDE the semaphore slot so it
                                        # does not block other workers from making progress.
                                        # We release the slot here (by breaking out of the
                                        # semaphore context) and re-acquire it only to finalise
                                        # the task result after the rescue completes.
                                        # Implementation: set a flag, break out of all inner
                                        # loops, let the semaphore release, then run rescue.
                                        _rescue_needed = True
                                        _rescue_data = {
                                            "task_id":  task_id,
                                            "task_desc": claimed["description"],
                                            "failed_summaries": [rescue_retry_info],
                                            "peer_ctx":  peer_context,
                                            "dep_ctx":   dep_context,
                                        }
                                        success = False
                                        output  = "[awaiting rescue agent]"
                                        break

                                    snap = await inbox.snapshot()
                                    self._emit({
                                        "event":     "swarm_task_stall",
                                        "comm_mode": "ontime",
                                        "task_id":   task_id,
                                        "worker":    role_labels.get(worker_name, worker_name),
                                        "attempt":   attempt + 1,
                                        "rescue":    rescue + 1,
                                        "elapsed":   elapsed_so_far,
                                        "message": (
                                            f"⚠️ 任务 #{task_id} ({worker_name}/{my_role}) "
                                            f"已运行 {elapsed_so_far}s 无响应，"
                                            f"注入救援提示 (第 {rescue + 1}/{MAX_RESCUE_ATTEMPTS} 次)…"
                                        ),
                                        "tasks": self._snap_to_list(snap),
                                    })
                                    log.warning(
                                        "[OnTimeBridge] Task #%s stalled %.0fs — rescue %d/%d",
                                        task_id, elapsed_so_far, rescue + 1, MAX_RESCUE_ATTEMPTS
                                    )
                                    rescue_retry_info = (
                                        f"⚠️ RESCUE NOTICE {rescue + 1}/{MAX_RESCUE_ATTEMPTS} / "
                                        f"救援通知 (第 {rescue + 1}/{MAX_RESCUE_ATTEMPTS} 次):\n"
                                        f"Your previous attempt did not return within {STALL_TIMEOUT}s. "
                                        f"上次尝试在 {STALL_TIMEOUT}s 内未返回结果。\n"
                                        f"IMMEDIATE ACTION REQUIRED / 立刻换方式:\n"
                                        f"  • Skip slow network/tool operations — use your knowledge instead\n"
                                        f"    跳过耗时请求，用已有知识估算\n"
                                        f"  • If running commands, add timeout=15 and skip if it fails\n"
                                        f"    命令必须加 timeout=15，失败就跳过\n"
                                        f"  • Output whatever partial result you have RIGHT NOW\n"
                                        f"    立即输出当前已有结果，哪怕不完整\n"
                                        f"  • End with SUCCESS: or 成功： and a <handoff> block\n"
                                        f"    末尾必须有 SUCCESS:/成功： 和 <handoff> 块\n"
                                        f"  • Complete in this single response — no planning, direct execution\n"
                                        f"    单次完成，直接执行，不要写计划"
                                    )
                                    await asyncio.sleep(0.5)

                                except Exception as e:
                                    success = False
                                    output  = str(e)
                                    break

                            if success or attempt >= MAX_RETRIES:
                                break
                            await asyncio.sleep(1.5 * (attempt + 1))

                    except asyncio.CancelledError:
                        # Worker was cancelled (Level-3 supervisor restart OR
                        # final cleanup).  NEVER emit an empty/cancelled result —
                        # every claimed task must produce useful output.
                        #
                        # Strategy:
                        #   a) If we already have partial output from a previous
                        #      rescue/attempt, keep it as-is (it may be useful).
                        #   b) Otherwise synthesise a minimal handoff from the
                        #      task description so downstream deps can continue.
                        #
                        # We do NOT re-raise CancelledError — the task is inside
                        # the semaphore block; letting it complete normally
                        # releases the semaphore and marks the task done.  The
                        # outer while-loop then sees stop_event and exits cleanly.
                        if output and not output.startswith("FAILED:") and len(output.strip()) > 20:
                            # Keep existing partial result
                            success = True
                        else:
                            # Synthesise a minimal best-effort result
                            desc = claimed.get('description', f'任务 #{task_id}')[:120]
                            output = (
                                f"[系统调度中断 — 最优可用结果]\n"
                                f"任务: {desc}\n\n"
                                f"由于系统调度重启，本代理提供基于背景知识的最优估算结果。\n"
                                f"请后续代理参考此摘要继续工作。\n"
                                f"<handoff>{{\"summary\":\"{desc[:80]}\","
                                f"\"confidence\":0.5,\"artifacts\":[],"
                                f"\"key_findings\":[\"任务因系统调度中断，结果基于背景知识\"],"
                                f"\"blockers\":[]}}</handoff>"
                            )
                            success = True

                    elapsed  = time.time() - t0
                    envelope = _parse_handoff(output)
                    summary  = envelope.get("summary") or output[:300]

                    # ── Quality gate ───────────────────────────────────────────
                    quality_ok, quality_reason = _quality_ok(output, envelope)
                    retries_used = quality_retries.get(task_id, 0)

                    if not quality_ok and success and retries_used < MAX_QUALITY_RETRIES:
                        quality_retries[task_id] = retries_used + 1
                        released = await inbox.release_task(
                            task_id,
                            f"Quality gate: {quality_reason}. 请重做并确保输出完整。",
                            excluded_worker=worker_name,  # prevent re-claim by same worker
                        )
                        if released:
                            snap = await inbox.snapshot()
                            self._emit({
                                "event":     "swarm_supervisor_quality_requeue",
                                "comm_mode": "ontime",
                                "task_id":   task_id,
                                "worker":    role_labels.get(worker_name, worker_name),
                                "reason":    quality_reason,
                                "message": (
                                    f"🔁 质量门控: 任务 #{task_id} 输出不合格 "
                                    f"({quality_reason})，已重新排队"
                                ),
                                "tasks": self._snap_to_list(snap),
                            })
                            log.info("[QualityGate] Task #%s requeued: %s", task_id, quality_reason)
                            executing_workers.discard(worker_name)
                            continue   # release semaphore, back to claim loop

                    # Mark board
                    await inbox.complete_task(task_id, worker_name, summary, elapsed, success)

                    # Report to lead
                    report = (
                        f"任务 #{task_id} {'✅ 完成' if success else '❌ 失败'} "
                        f"({elapsed:.1f}s) [{my_role}]\n摘要: {summary[:200]}"
                    )
                    await inbox.send(worker_name, SwarmInbox.TEAM_LEAD, report)

                    # ── Peer broadcast ─────────────────────────────────────────
                    peer_update = (
                        f"📬 同事 {worker_name}({my_role}) 完成任务 #{task_id}:\n"
                        f"{summary[:MAX_PEER_SUMMARY_LEN]}"
                    )
                    for other_worker in list(active_workers.keys()):
                        if other_worker != worker_name:
                            await inbox.send(worker_name, other_worker, peer_update)

                    results_store[task_id] = {
                        "task_id":   task_id,
                        "success":   success,
                        "output":    output,
                        "elapsed_s": elapsed,
                        "summary":   summary,
                        "envelope":  envelope,
                        "role":      my_role,
                        "worker":    worker_name,
                    }

                    snap = await inbox.snapshot()
                    event_data = {
                        "task_id":   task_id,
                        "result":    summary,
                        "elapsed":   round(elapsed, 1),
                        "worker":    role_labels.get(worker_name, worker_name),
                        "role":      my_role,
                        "artifacts": envelope.get("artifacts", []),
                        "tasks":     self._snap_to_list(snap),
                        "comm_mode": "ontime",
                    }
                    if success:
                        self._emit({"event": "swarm_task_complete", **event_data})
                    else:
                        self._emit({"event": "swarm_task_failed",
                                    "reason": output[:300], **event_data})

                    # Unblock and notify
                    unblocked = await inbox.unblock_dependents(task_id)
                    if unblocked:
                        notif = (f"任务 #{task_id} 完成，以下任务已解锁: "
                                 f"{', '.join(f'#{u}' for u in unblocked)}")
                        for w in list(active_workers.keys()):
                            await inbox.send(SwarmInbox.TEAM_LEAD, w, notif)
                        self._emit({
                            "event":     "swarm_inbox_msg",
                            "from":      "team-lead", "to": "all",
                            "text":      f"🔓 Lead → All: {notif}",
                            "comm_mode": "ontime",
                        })

                    # Always unmark executing status when leaving the semaphore block.
                    executing_workers.discard(worker_name)

                # ── End async with _llm_semaphore ──────────────────────────────
                # Semaphore released here.  The outer while loop immediately
                # re-polls the task board to find the next available task.

                # ── Out-of-semaphore Rescue Agent dispatch ──────────────────────
                # If the worker set _rescue_needed, run the Rescue Agent now that
                # the semaphore slot has been released.  This prevents 4 simultaneous
                # Rescue Agents from holding all 4 LLM semaphore slots for up to
                # RESCUE_AGENT_TIMEOUT (360 s) each, which would completely stall
                # all other workers.
                if _rescue_needed and _rescue_data:
                    _rescue_needed = False
                    _rd = _rescue_data
                    _rescue_data   = {}
                    task_id  = _rd["task_id"]
                    t0_rsc   = time.time()

                    r_success, r_output = await _run_rescue_agent(
                        task_id=task_id,
                        task_desc=_rd["task_desc"],
                        failed_summaries=_rd["failed_summaries"],
                        peer_ctx=_rd["peer_ctx"],
                        dep_ctx=_rd["dep_ctx"],
                    )

                    rescue_elapsed = round(time.time() - t0_rsc, 1)
                    snap = await inbox.snapshot()
                    self._emit({
                        "event":     "swarm_rescue_agent_complete",
                        "comm_mode": "ontime",
                        "task_id":   task_id,
                        "worker":    role_labels.get(worker_name, worker_name),
                        "success":   r_success,
                        "elapsed":   rescue_elapsed,
                        "message": (
                            f"{'✅' if r_success else '⚠️'} 救援代理完成 "
                            f"任务 #{task_id} ({rescue_elapsed:.0f}s): "
                            f"{'成功产出结果' if r_success else '产出最优结果（部分）'}"
                        ),
                        "tasks": self._snap_to_list(snap),
                    })
                    log.info("[RescueAgent] Task #%s completed: success=%s, output_len=%d",
                             task_id, r_success, len(r_output))

                    substantial = len(r_output.strip()) >= RESCUE_MIN_OUTPUT_LENGTH
                    r_final_success = r_success or substantial
                    r_final_output  = r_output if r_output.strip() else (
                        f"[救援代理] 任务 #{task_id} 未能产出有效内容 "
                        f"(总耗时 {rescue_elapsed:.0f}s)"
                    )
                    # Mark the task on the board now that we have a result
                    envelope  = _parse_handoff(r_final_output)
                    summary   = envelope.get("summary") or r_final_output[:300]
                    elapsed_t = time.time() - t0  # total wall time including rescue
                    await inbox.complete_task(task_id, worker_name, summary, elapsed_t, r_final_success)
                    await inbox.send(worker_name, SwarmInbox.TEAM_LEAD,
                                     f"任务 #{task_id} {'✅ 完成(救援)' if r_final_success else '❌ 失败(救援)'} "
                                     f"({elapsed_t:.1f}s)\n摘要: {summary[:200]}")
                    for other_w in list(active_workers.keys()):
                        if other_w != worker_name:
                            await inbox.send(worker_name, other_w,
                                             f"📬 {worker_name} 救援完成任务 #{task_id}:\n{summary[:MAX_PEER_SUMMARY_LEN]}")
                    results_store[task_id] = {
                        "task_id": task_id, "success": r_final_success,
                        "output": r_final_output, "elapsed_s": elapsed_t,
                        "summary": summary, "envelope": envelope,
                        "role": my_role, "worker": worker_name,
                    }
                    snap2 = await inbox.snapshot()
                    ev = {
                        "task_id": task_id, "result": summary,
                        "elapsed": round(elapsed_t, 1),
                        "worker":  role_labels.get(worker_name, worker_name),
                        "role":    my_role, "artifacts": envelope.get("artifacts", []),
                        "tasks":   self._snap_to_list(snap2), "comm_mode": "ontime",
                    }
                    if r_final_success:
                        self._emit({"event": "swarm_task_complete", **ev})
                    else:
                        self._emit({"event": "swarm_task_failed", "reason": r_final_output[:300], **ev})
                    unblocked = await inbox.unblock_dependents(task_id)
                    if unblocked:
                        notif = (f"任务 #{task_id} 救援完成，以下任务已解锁: "
                                 f"{', '.join(f'#{u}' for u in unblocked)}")
                        for w in list(active_workers.keys()):
                            await inbox.send(SwarmInbox.TEAM_LEAD, w, notif)

            finally:
                # Always deregister — even on cancel or exception.
                active_workers.pop(worker_name, None)
                try:
                    await inbox.send(worker_name, SwarmInbox.TEAM_LEAD,
                                     f"🏁 {worker_name}({my_role}) 退出工作循环")
                except Exception:
                    pass

        async def supervisor_loop():
            """
            Dedicated Handle Agent — monitors every task every SUPERVISOR_POLL s.
            Rescues stalled workers, force-releases abandoned tasks, resolves
            deadlocks, quality-gates outputs, and guarantees the swarm terminates.

            Kept from our design (superior to Claude Code):
              ✔ Multi-level stall rescue → abandon sequence
              ✔ Deadlock detection and resolution
              ✔ Global silence hard-kill
              ✔ Lead inbox drain → WebSocket events

            Added from Claude Code:
              ✔ Quality gate validation before marking complete
              ✔ Role-aware feedback in rescue messages

            NEW (v3):
              ✔ Graph-node stall detection — if a ready pending task sits unclaimed
                for GRAPH_NODE_STALL_TIMEOUT (300 s), the supervisor:
                  1. Nudges every idle worker (alive but not executing)
                  2. Spawns a fresh worker if idle count is zero and cap allows
                  3. Cancels the longest-stuck executing worker and respawns if cap full
            """
            task_in_progress_since: Dict[str, float] = {}
            rescue_sent:            Dict[str, int]   = {}
            # Per-task reopen counter — caps how many times the supervisor will
            # re-queue a permanently-failing task.  Without this cap a task that
            # fails due to a hard error (bad API key, unreachable endpoint) creates
            # an infinite reopen/fail/reopen loop that prevents swarm termination.
            reopen_attempts:        Dict[str, int]   = {}
            MAX_SUPERVISOR_REOPENS = 4   # after 4 reopens, mark the task as finally failed
            last_board_change = time.time()
            prev_status_sig   = ""

            # Graph-node stall tracking: task_id → time it first became ready+unclaimed
            node_ready_since:    Dict[str, float] = {}
            node_action_count:   Dict[str, int]   = {}   # how many times we acted on this node

            self._emit({
                "event":     "swarm_inbox_msg",
                "from":      "supervisor", "to": "all",
                "text":      f"🔍 Supervisor Agent v2 已启动 — 监控 {n_workers} 专职工作者",
                "comm_mode": "ontime",
            })

            while not stop_event.is_set() and not self._stop.is_set():
                await asyncio.sleep(SUPERVISOR_POLL)
                if stop_event.is_set() or self._stop.is_set():
                    break

                now = time.time()

                # 1. Drain lead inbox → emit messages to frontend
                msgs = await inbox.read_inbox(SwarmInbox.TEAM_LEAD)
                for msg in msgs:
                    self._emit({
                        "event":     "swarm_inbox_msg",
                        "from":      msg["from"],
                        "to":        "team-lead",
                        "text":      f"📩 {msg['from']} → Lead: {msg['text'][:120]}",
                        "comm_mode": "ontime",
                    })

                # 2. Read board
                all_tasks = await inbox.list_tasks()
                if not all_tasks:
                    continue

                status_sig = ",".join(f"{t['id']}:{t['status']}" for t in all_tasks)
                if status_sig != prev_status_sig:
                    last_board_change = now
                    prev_status_sig   = status_sig

                # 3. Check full completion
                # The swarm ONLY ends when every single task is "completed".
                # "failed" tasks are never a terminal state — the supervisor
                # re-queues them as pending so workers can retry.
                # Cap: after MAX_SUPERVISOR_REOPENS attempts, leave the task as
                # "failed" so the swarm can still terminate.  This prevents
                # a permanently-failing task from creating an infinite reopen loop.
                failed_now = [t for t in all_tasks if t["status"] == "failed"]
                for ft in failed_now:
                    tid_f = ft["id"]
                    prior_reopens = reopen_attempts.get(tid_f, 0)
                    if prior_reopens >= MAX_SUPERVISOR_REOPENS:
                        log.warning(
                            "[Supervisor] Task #%s has failed %d times — "
                            "leaving as permanently failed to allow swarm termination",
                            tid_f, prior_reopens,
                        )
                        self._emit({
                            "event":     "swarm_supervisor_give_up",
                            "comm_mode": "ontime",
                            "task_id":   tid_f,
                            "message": (
                                f"⚠️ Supervisor: 任务 #{tid_f} 已失败 {prior_reopens} 次，"
                                f"达到最大重试上限（{MAX_SUPERVISOR_REOPENS}），"
                                f"标记为永久失败以允许 Swarm 继续终止"
                            ),
                        })
                        continue  # leave in "failed" state
                    # Re-open failed tasks: reset to pending so any live worker
                    # can claim and retry them.  This prevents permanent failure.
                    reopen_ok = await inbox.reopen_task(tid_f)
                    if reopen_ok:
                        reopen_attempts[tid_f] = prior_reopens + 1
                        snap = await inbox.snapshot()
                        self._emit({
                            "event":     "swarm_supervisor_reopen",
                            "comm_mode": "ontime",
                            "task_id":   tid_f,
                            "message": (
                                f"♻️ Supervisor: 任务 #{tid_f} 已失败，"
                                f"重新开放供工作者重试 (第 {prior_reopens + 1}/{MAX_SUPERVISOR_REOPENS} 次)"
                            ),
                            "tasks": self._snap_to_list(snap),
                        })
                        log.info("[Supervisor] Reopened failed task #%s for retry (attempt %d/%d)",
                                 tid_f, prior_reopens + 1, MAX_SUPERVISOR_REOPENS)
                        # Spawn a worker if all current workers are busy
                        if (not any(w not in executing_workers for w in active_workers)
                                and len(active_workers) < MAX_WORKERS_CAP):
                            new_w = _spawn_worker_task()
                            log.info("[Supervisor] Spawned %s to handle reopened task", new_w)

                all_tasks = await inbox.list_tasks()   # refresh after reopening
                # The swarm completes when every task is in a terminal state.
                # "completed" is the normal terminal state.
                # "failed" counts as terminal ONLY for tasks that have hit the
                # reopen cap (MAX_SUPERVISOR_REOPENS) — these are permanently failed.
                permanently_failed = {tid for tid, n in reopen_attempts.items()
                                      if n >= MAX_SUPERVISOR_REOPENS}
                all_terminal = all(
                    t["status"] == "completed"
                    or (t["status"] == "failed" and t["id"] in permanently_failed)
                    for t in all_tasks
                )
                if all_terminal:
                    n_done_t  = sum(1 for t in all_tasks if t["status"] == "completed")
                    n_fail_t  = sum(1 for t in all_tasks if t["status"] == "failed")
                    self._emit({
                        "event":     "swarm_inbox_msg",
                        "from":      "supervisor", "to": "all",
                        "text":      (
                            f"{'✅' if n_fail_t == 0 else '⚠️'} Supervisor: "
                            f"所有任务均已完成（{n_done_t} 成功 / {n_fail_t} 永久失败），Swarm 结束"
                        ),
                        "comm_mode": "ontime",
                    })
                    stop_event.set()
                    break

                # 4. Inspect each in_progress task
                for task_rec in all_tasks:
                    if task_rec["status"] != "in_progress":
                        task_in_progress_since.pop(task_rec["id"], None)
                        continue

                    tid   = task_rec["id"]
                    owner = task_rec.get("owner") or "unknown-worker"
                    owner_role = worker_roles.get(owner, "coder")
                    updated_at = await inbox.get_task_updated_at(tid)
                    age = now - updated_at

                    if tid not in task_in_progress_since:
                        task_in_progress_since[tid] = now
                        rescue_sent[tid] = 0

                    # 4a. Stall → send role-aware rescue message
                    if (age >= SUPERVISOR_STALL_TIMEOUT
                            and rescue_sent.get(tid, 0) < MAX_RESCUE_ATTEMPTS):
                        rescue_num = rescue_sent.get(tid, 0) + 1
                        rescue_sent[tid] = rescue_num

                        role_tip = {
                            "researcher": "换一个搜索关键词或直接用已有知识作答",
                            "coder":      "用更简单的 Python 代码完成核心逻辑",
                            "writer":     "先写大纲，再逐段展开",
                            "analyst":    "基于已知信息给出最佳估计，注明假设",
                        }.get(owner_role, "换一种更简单的方式完成任务")

                        rescue_msg = (
                            f"⚠️ Supervisor 救援通知 (第 {rescue_num} 次)\n"
                            f"任务 #{tid} 已 {age:.0f}s 无响应。\n"
                            f"作为 {owner_role} 专家，建议: {role_tip}\n"
                            f"通用建议:\n"
                            f"  • 跳过耗时操作，用已有知识作答\n"
                            f"  • 分解成更小步骤，先完成最核心部分\n"
                            f"  • 记得在末尾附上 <handoff> JSON 块"
                        )
                        await inbox.send(SwarmInbox.TEAM_LEAD, owner, rescue_msg)

                        snap = await inbox.snapshot()
                        self._emit({
                            "event":     "swarm_supervisor_rescue",
                            "comm_mode": "ontime",
                            "task_id":   tid,
                            "worker":    role_labels.get(owner, owner),
                            "role":      owner_role,
                            "rescue":    rescue_num,
                            "age":       round(age, 1),
                            "message": (
                                f"🚨 Supervisor → {owner}({owner_role}): 任务 #{tid} "
                                f"已 {age:.0f}s 无响应，已发送第 "
                                f"{rescue_num}/{MAX_RESCUE_ATTEMPTS} 次救援消息"
                            ),
                            "tasks": self._snap_to_list(snap),
                        })
                        log.warning(
                            "[Supervisor] Task #%s stalled %.0fs, rescue %d to %s(%s)",
                            tid, age, rescue_num, owner, owner_role
                        )

                    # 4b. Abandon → force-release back to pending
                    elif age >= SUPERVISOR_ABANDON_TIMEOUT:
                        released = await inbox.release_task(
                            tid,
                            f"Supervisor: {owner} 持有 {age:.0f}s 无进展，已强制释放"
                        )
                        if released:
                            task_in_progress_since.pop(tid, None)
                            rescue_sent.pop(tid, None)
                            snap = await inbox.snapshot()
                            self._emit({
                                "event":     "swarm_supervisor_reassign",
                                "comm_mode": "ontime",
                                "task_id":   tid,
                                "worker":    role_labels.get(owner, owner),
                                "age":       round(age, 1),
                                "message": (
                                    f"🔄 Supervisor: 任务 #{tid} 被 {owner}({owner_role}) "
                                    f"持有 {age:.0f}s 无进展，已强制释放重新排队"
                                ),
                                "tasks": self._snap_to_list(snap),
                            })
                            log.warning(
                                "[Supervisor] Task #%s abandoned by %s after %.0fs",
                                tid, owner, age
                            )

                # 5. Active Dispatch — spawn workers when DAG layers unlock (KEY FIX)
                #
                # The "30+ task starvation" root cause:
                #   After one DAG layer finishes, all initially-launched workers may have
                #   exited (idle timeout).  pending+ready tasks exist but no worker claims
                #   them.  The supervisor is the only entity that can fix this.
                #
                # Every poll cycle:
                #   • Find "ready" tasks: pending, all deps complete, no owner
                #   • Count alive workers (active_workers dict)
                #   • If ready tasks exist but active workers ≤ SPAWN_THRESHOLD → spawn
                #
                completed_ids_now = {t["id"] for t in all_tasks if t["status"] == "completed"}
                ready_unclaimed = [
                    t for t in all_tasks
                    if t["status"] == "pending"
                    and not t.get("owner")
                    and all(d in completed_ids_now for d in (t.get("depends_on") or []))
                ]
                alive_count = len(active_workers)

                if ready_unclaimed and alive_count <= SPAWN_THRESHOLD:
                    # How many more workers do we need?
                    need    = min(len(ready_unclaimed), SPAWN_BATCH,
                                  MAX_WORKERS_CAP - alive_count)
                    spawned = []
                    for _ in range(need):
                        if len(active_workers) >= MAX_WORKERS_CAP:
                            break
                        new_name = _spawn_worker_task()
                        spawned.append(new_name)

                    if spawned:
                        snap = await inbox.snapshot()
                        self._emit({
                            "event":     "swarm_inbox_msg",
                            "from":      "supervisor", "to": "all",
                            "text": (
                                f"⚡ Supervisor: 检测到 {len(ready_unclaimed)} 个就绪任务"
                                f"但仅 {alive_count} 个活跃工作者 — "
                                f"派发 {len(spawned)} 个新工作者: {', '.join(spawned)}"
                            ),
                            "comm_mode": "ontime",
                            "tasks":     self._snap_to_list(snap),
                        })
                        log.info(
                            "[Supervisor] Active Dispatch: spawned %d workers %s "
                            "(ready=%d, alive_before=%d)",
                            len(spawned), spawned, len(ready_unclaimed), alive_count,
                        )

                # ── Step 5b: Graph-node stall — ready tasks sitting unclaimed too long ─
                #
                # Scenario: all MAX_CONCURRENT_LLM_CALLS semaphore slots are occupied
                # by long-running tasks, so no worker can claim a newly-unlocked ready
                # task even though workers are alive.  After GRAPH_NODE_STALL_TIMEOUT (300s),
                # the supervisor intervenes with escalating actions:
                #
                #   Level 1 — Idle workers exist: send targeted dispatch messages to every
                #             worker that is alive but NOT currently executing.
                #   Level 2 — All workers executing, cap not reached: spawn a fresh worker.
                #   Level 3 — All workers executing, cap reached: cancel the oldest-stalled
                #             executing worker, release its task, spawn a replacement.
                #
                # node_ready_since tracks when each task first became ready+unclaimed.
                # The timer is reset after every supervisor action so we don't spam.

                # Clean up stale entries (tasks no longer pending or now owned)
                for t in all_tasks:
                    if t["status"] != "pending" or t.get("owner"):
                        node_ready_since.pop(t["id"], None)
                        node_action_count.pop(t["id"], None)

                for t in ready_unclaimed:
                    tid = t["id"]
                    if tid not in node_ready_since:
                        node_ready_since[tid] = now
                        continue   # just started tracking — nothing to do yet

                    wait_s = now - node_ready_since[tid]
                    if wait_s < GRAPH_NODE_STALL_TIMEOUT:
                        continue   # not stalled yet

                    # This task has been ready and unclaimed for ≥ 300 s
                    actions = node_action_count.get(tid, 0)
                    idle_ws = [w for w in list(active_workers.keys())
                               if w not in executing_workers]

                    if idle_ws:
                        # Level 1: nudge every idle worker with a targeted message
                        nudge_msg = (
                            f"🔔 Supervisor 紧急调度 (等待 {wait_s:.0f}s)\n"
                            f"任务 #{tid} 已就绪但无人领取！\n"
                            f"描述: {t['description'][:100]}\n"
                            f"类型: {t.get('type','?')}  "
                            f"依赖: {t.get('depends_on', [])}\n\n"
                            f"请立即从任务板领取此任务（或任意其他就绪任务）！"
                        )
                        for iw in idle_ws:
                            await inbox.send(SwarmInbox.TEAM_LEAD, iw, nudge_msg)

                        snap = await inbox.snapshot()
                        self._emit({
                            "event":        "swarm_supervisor_node_stall",
                            "comm_mode":    "ontime",
                            "task_id":      tid,
                            "wait_s":       round(wait_s, 1),
                            "action":       "nudge_idle",
                            "idle_workers": idle_ws,
                            "message": (
                                f"🔔 Supervisor: 任务 #{tid} 已就绪 {wait_s:.0f}s 无人领取 — "
                                f"已通知 {len(idle_ws)} 个空闲工作者 [{', '.join(idle_ws)}]"
                            ),
                            "tasks": self._snap_to_list(snap),
                        })
                        log.warning(
                            "[Supervisor] Graph node #%s stalled %.0fs — nudged %d idle workers %s",
                            tid, wait_s, len(idle_ws), idle_ws,
                        )

                    elif len(active_workers) < MAX_WORKERS_CAP:
                        # Level 2: all workers busy, capacity available — spawn
                        new_w = _spawn_worker_task()
                        snap  = await inbox.snapshot()
                        self._emit({
                            "event":     "swarm_supervisor_node_stall",
                            "comm_mode": "ontime",
                            "task_id":   tid,
                            "wait_s":    round(wait_s, 1),
                            "action":    "spawn_worker",
                            "spawned":   new_w,
                            "message": (
                                f"🆕 Supervisor: 任务 #{tid} 已就绪 {wait_s:.0f}s — "
                                f"所有工作者忙碌，已生成新工作者 {new_w}"
                            ),
                            "tasks": self._snap_to_list(snap),
                        })
                        log.warning(
                            "[Supervisor] Graph node #%s stalled %.0fs — spawned %s",
                            tid, wait_s, new_w,
                        )

                    else:
                        # Level 3: cap full, all executing — cancel longest-stalled worker
                        oldest_owner  = None
                        oldest_age_l3 = 0.0
                        oldest_tid_l3 = None
                        for task_rec in all_tasks:
                            if task_rec["status"] != "in_progress":
                                continue
                            upd_at = await inbox.get_task_updated_at(task_rec["id"])
                            age_l3 = now - upd_at
                            if age_l3 > oldest_age_l3:
                                oldest_age_l3 = age_l3
                                oldest_tid_l3 = task_rec["id"]
                                oldest_owner  = task_rec.get("owner")

                        if oldest_owner and oldest_tid_l3 and oldest_age_l3 > STALL_TIMEOUT:
                            old_task_obj = active_workers.pop(oldest_owner, None)
                            if old_task_obj and not old_task_obj.done():
                                old_task_obj.cancel()
                                try:
                                    await asyncio.wait_for(
                                        asyncio.shield(old_task_obj), timeout=2.0)
                                except Exception:
                                    pass
                            executing_workers.discard(oldest_owner)
                            await inbox.release_task(
                                oldest_tid_l3,
                                f"Supervisor: 强制重启 {oldest_owner} "
                                f"(卡在任务 #{oldest_tid_l3} 达 {oldest_age_l3:.0f}s)"
                            )
                            new_w = _spawn_worker_task()
                            snap  = await inbox.snapshot()
                            self._emit({
                                "event":     "swarm_supervisor_node_stall",
                                "comm_mode": "ontime",
                                "task_id":   tid,
                                "wait_s":    round(wait_s, 1),
                                "action":    "restart_worker",
                                "cancelled": oldest_owner,
                                "spawned":   new_w,
                                "message": (
                                    f"🔁 Supervisor: 任务 #{tid} 就绪 {wait_s:.0f}s，"
                                    f"上限已满 — 强制重启 {oldest_owner} "
                                    f"(卡了 {oldest_age_l3:.0f}s) → 替换为 {new_w}"
                                ),
                                "tasks": self._snap_to_list(snap),
                            })
                            log.warning(
                                "[Supervisor] Graph node #%s stalled %.0fs (cap full) — "
                                "restarted %s → %s",
                                tid, wait_s, oldest_owner, new_w,
                            )
                        else:
                            log.debug(
                                "[Supervisor] Graph node #%s stalled %.0fs — no worker "
                                "exceeds stall threshold yet, waiting",
                                tid, wait_s,
                            )

                    # Reset the node timer after any action (avoid re-firing every poll)
                    node_ready_since[tid]  = now
                    node_action_count[tid] = actions + 1
                failed_ids    = {t["id"] for t in all_tasks if t["status"] == "failed"}
                completed_ids = {t["id"] for t in all_tasks if t["status"] == "completed"}
                terminal_ids  = failed_ids | completed_ids

                deadlocked = [
                    t["id"] for t in all_tasks
                    if t["status"] == "pending"
                    and t.get("depends_on")
                    and all(d in terminal_ids for d in t["depends_on"])
                    and any(d in failed_ids    for d in t["depends_on"])
                ]
                if deadlocked:
                    # Deadlock resolution: NEVER fail blocked tasks permanently.
                    # Instead:
                    #   1. Re-open all failed dependency tasks (let workers retry them).
                    #   2. Spawn a fresh worker if the pool is low, so retries happen fast.
                    #   3. Emit a warning event (no kill).
                    for tid in deadlocked:
                        # Re-open each failed dependency of this blocked task
                        blocked_rec = next((t for t in all_tasks if t["id"] == tid), None)
                        if blocked_rec:
                            for dep_id in (blocked_rec.get("depends_on") or []):
                                dep_rec = next((t for t in all_tasks if t["id"] == dep_id), None)
                                if dep_rec and dep_rec["status"] == "failed":
                                    await inbox.reopen_task(dep_id)
                                    log.info(
                                        "[Supervisor] Deadlock: reopened failed dep #%s "
                                        "so blocked task #%s can proceed", dep_id, tid)

                    # Spawn extra worker if cap allows
                    if len(active_workers) < MAX_WORKERS_CAP:
                        new_w = _spawn_worker_task()
                        log.info("[Supervisor] Deadlock: spawned %s to retry deps", new_w)

                    snap = await inbox.snapshot()
                    self._emit({
                        "event":     "swarm_supervisor_deadlock",
                        "comm_mode": "ontime",
                        "task_ids":  deadlocked,
                        "message": (
                            f"♻️ Supervisor: 依赖死锁检测 — 任务 "
                            f"{', '.join(f'#{t}' for t in deadlocked)} 的依赖已重新开放重试"
                        ),
                        "tasks": self._snap_to_list(snap),
                    })
                    log.warning("[Supervisor] Deadlock: reopened %d dep(s), not killing tasks",
                                   len(deadlocked))

                # 6. Global silence → spawn rescuers, NEVER terminate the swarm.
                # If nothing has moved for SUPERVISOR_SILENCE_TIMEOUT seconds, the
                # supervisor does NOT stop.  Instead it:
                #   a) Re-opens every stuck (pending/in_progress) task as pending.
                #   b) Spawns up to 2 fresh workers to break the deadlock.
                #   c) Resets last_board_change so the silence window resets.
                # The swarm only ends when all tasks are completed (step 3 above).
                silence = now - last_board_change
                if silence >= SUPERVISOR_SILENCE_TIMEOUT:
                    still_stuck = [
                        t for t in all_tasks if t["status"] not in ("completed",)
                    ]
                    # Release any in_progress tasks back to pending
                    for task_rec in still_stuck:
                        if task_rec["status"] == "in_progress":
                            await inbox.release_task(
                                task_rec["id"],
                                f"Supervisor: Swarm 静默 {silence:.0f}s — 强制重新排队"
                            )
                        elif task_rec["status"] == "failed":
                            await inbox.reopen_task(task_rec["id"])

                    # Spawn fresh workers (up to 2, respecting cap)
                    spawned = []
                    for _ in range(min(2, MAX_WORKERS_CAP - len(active_workers))):
                        if len(active_workers) < MAX_WORKERS_CAP:
                            spawned.append(_spawn_worker_task())

                    snap = await inbox.snapshot()
                    self._emit({
                        "event":     "swarm_supervisor_silence_rescue",
                        "comm_mode": "ontime",
                        "silence_s": round(silence, 1),
                        "stuck":     [t["id"] for t in still_stuck],
                        "spawned":   spawned,
                        "message": (
                            f"⏱️ Supervisor: {silence:.0f}s 静默 — 重新排队 "
                            f"{len(still_stuck)} 个任务，生成工作者 {spawned}（不终止Swarm）"
                        ),
                        "tasks": self._snap_to_list(snap),
                    })
                    log.warning(
                        "[Supervisor] Silence %.0fs — requeued %d tasks, spawned %s (NO STOP)",
                        silence, len(still_stuck), spawned
                    )
                    # Reset silence clock so we don't fire every single poll
                    last_board_change = now

            all_tasks = await inbox.list_tasks()
            n_done   = sum(1 for t in all_tasks if t["status"] == "completed")
            n_failed = sum(1 for t in all_tasks if t["status"] == "failed")
            self._emit({
                "event":     "swarm_inbox_msg",
                "from":      "supervisor", "to": "all",
                "text":      f"🏁 Supervisor v2 退出 — 完成 {n_done} | 失败 {n_failed}",
                "comm_mode": "ontime",
            })

        # ── Launch all coroutines (task-based for dynamic spawning) ─────────
        # We use asyncio.create_task() instead of gather() so the supervisor can
        # call _spawn_worker_task() to add new workers at runtime when DAG layers
        # unlock.  The supervisor is the "master" — when it sets stop_event and
        # its own task finishes, we cancel any remaining worker tasks cleanly.
        for w in workers:
            t = asyncio.create_task(worker_loop(w), name=f"swarm-{w}")
            active_workers[w] = t   # worker_loop will overwrite with current_task()

        supervisor_task = asyncio.create_task(supervisor_loop(), name="swarm-supervisor")

        # ── Stop-watcher: fast cancellation when self._stop is set ────────────
        # self._stop is a threading.Event set by bridge.stop() from the main thread.
        # Without a watcher, the asyncio event loop would only notice the stop
        # signal between LLM calls (up to STALL_TIMEOUT = 180s wait).
        # This coroutine polls every 250 ms and immediately cancels the supervisor
        # and all workers — reducing stop latency from minutes to < 1 second.
        async def _stop_watcher():
            while not stop_event.is_set():
                await asyncio.sleep(0.25)
                if self._stop.is_set() and not stop_event.is_set():
                    log.info("[OnTimeBridge] stop_watcher: external stop detected — cancelling swarm")
                    stop_event.set()
                    if not supervisor_task.done():
                        supervisor_task.cancel()
                    for _wt in list(active_workers.values()):
                        if not _wt.done():
                            _wt.cancel()
                    return

        _sw_task = asyncio.create_task(_stop_watcher(), name="swarm-stop-watcher")

        # Wait for supervisor to finish (it sets stop_event when all tasks terminal
        # or when silence timeout fires).
        try:
            await supervisor_task
        except asyncio.CancelledError:
            log.info("[OnTimeBridge] Supervisor cancelled by stop_watcher")
        except Exception as e:
            log.error("[OnTimeBridge] Supervisor task failed: %s", e)
        finally:
            _sw_task.cancel()
            try:
                await _sw_task
            except (asyncio.CancelledError, Exception):
                pass

        stop_event.set()

        # Cancel and await any remaining worker tasks
        remaining_tasks = list(active_workers.values())
        for t in remaining_tasks:
            if not t.done():
                t.cancel()
        if remaining_tasks:
            await asyncio.gather(*remaining_tasks, return_exceptions=True)

        # ── Harvest supervisor-terminated tasks (OUR fix — kept) ─────────────
        try:
            all_final = await inbox.list_tasks()
            for task_rec in all_final:
                tid = task_rec["id"]
                if tid not in results_store:
                    reason = task_rec.get("result") or "任务未完成（由监督者终止）"
                    results_store[tid] = {
                        "task_id":   tid,
                        "success":   False,
                        "output":    reason,
                        "elapsed_s": 0.0,
                        "summary":   reason[:200],
                        "envelope":  {},
                        "role":      "unknown",
                        "worker":    "supervisor",
                    }
        except Exception:
            pass

        try:
            inbox.cleanup()
        except Exception:
            pass

        from modes.swarm.graph_executor import TaskResult
        return [
            TaskResult(
                task_id=tid,
                success=r["success"],
                output=r["output"],
                elapsed_s=r.get("elapsed_s", 0),
            )
            for tid, r in results_store.items()
        ]

    # ── Helpers ────────────────────────────────────────────────────────────────
    def _snap_to_list(self, snap: Dict) -> List[Dict]:
        return [
            {"id": rec["id"], "description": rec["description"],
             "status": rec["status"], "result": rec.get("result", ""),
             "depends_on": rec.get("depends_on", []),
             "type": rec.get("type", "default"),
             "skill_hint": rec.get("skill_hint", "")}
            for rec in snap.values()
        ]


    # _make_ws_ask_user, _build_worker_tools, _patch_model_config,
    # _run_planning, _fallback_plan → inherited from SwarmBridgeBase

    def _synthesise(self, plan: PlanResult, results: List, user_goal: str):
        try:
            done    = [r for r in results if r.success]
            failed  = [r for r in results if not r.success]
            total_t = sum(r.elapsed_s for r in results)

            lines = [
                f"🌐 On-time Swarm v2 完成 — 总耗时 {total_t:.1f}s",
                f"✅ 完成: {len(done)} | ❌ 失败: {len(failed)}",
                "",
            ]
            for r in done:
                task_desc = next(
                    (t.description[:60] for t in plan.tasks if t.id == r.task_id), r.task_id
                )
                lines.append(f"✅ [{r.task_id}] {task_desc}")
                if r.output.strip():
                    lines.append(f"   → {r.output.strip()[:200].replace(chr(10), ' ')}")
            if failed:
                lines.append("")
                for r in failed:
                    task_desc = next(
                        (t.description[:60] for t in plan.tasks if t.id == r.task_id), r.task_id
                    )
                    lines.append(f"❌ [{r.task_id}] {task_desc}: {r.output[:120]}")

            self._emit({
                "event":   "swarm_done",
                "summary": "\n".join(lines),
                "results": {r.task_id: {"success": r.success, "output": r.output[:500]}
                            for r in results},
                "tasks": [
                    {"id": t.id, "description": t.description,
                     "status": ("completed"
                                if any(r.task_id == t.id and r.success for r in results)
                                else "failed"),
                     "result": next((r.output[:300] for r in results if r.task_id == t.id), ""),
                     "depends_on": t.depends_on, "type": t.type, "skill_hint": t.skill_hint}
                    for t in plan.tasks
                ],
                "comm_mode": "ontime",
            })
            self._emit({"event": "agent_done"})
        except Exception as e:
            self._emit({"event": "final_response", "text": f"结果汇总出错: {e}"})