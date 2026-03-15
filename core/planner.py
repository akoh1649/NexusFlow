"""
PlanningAgent — Multi-LLM collaborative task planner with Planner + Critic architecture.

Design principles (from 2025 research):
  • Planner generates initial DAG-structured plan
  • Critic reviews completeness, feasibility, dependency validity
  • If Critic score < 0.70 → automatic replan with critique feedback
  • Max 2 replan iterations to prevent infinite loops
  • Output is always a validated PlanResult with structured fields

Architecture:
  User Query
      │
      ▼
  ┌──────────┐     ┌──────────┐
  │  PLANNER │────▶│  CRITIC  │
  │  (LLM 1) │     │  (LLM 2) │
  └──────────┘     └────┬─────┘
                        │ score ≥ 0.70?
                    ┌───┴───┐
                   YES      NO ──▶ Replan (max 2x)
                    │
                    ▼
              PlanResult (structured)

References:
  Anthropic Building Effective Agents (2024)
  Planner-Critic-Executor Framework (EMNLP 2025)
  LLMCompiler: Parallel Function Calling
  DAG-Plan: Directed Acyclic Graph Task Decomposition
"""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Data structures ────────────────────────────────────────────────────────────

@dataclass
class TaskNode:
    """A single node in the execution DAG."""
    id:               str
    description:      str
    type:             str   = "code"   # search|analyze|code|write|mcp|skill|file
    depends_on:       List[str] = field(default_factory=list)
    estimated_seconds: int  = 30
    skill_hint:       str   = ""       # suggest a skill if relevant
    tool_hints:       List[str] = field(default_factory=list)


@dataclass
class PlanResult:
    """
    Full structured output from the Planning Agent.
    This is emitted to the frontend as a 'plan_ready' event.
    """
    complexity:              int        # 1–10
    estimated_minutes:       float      # wall-clock estimate
    recommended_mode:        str        # agent | swarm | skill | chat
    plan_summary:            str        # 1 paragraph human-readable summary
    key_challenges:          List[str]  = field(default_factory=list)
    tasks:                   List[TaskNode] = field(default_factory=list)
    skill_hints:             List[str]  = field(default_factory=list)
    tool_hints:              List[str]  = field(default_factory=list)
    parallelizable_groups:   List[List[str]] = field(default_factory=list)
    confidence:              float      = 0.8   # 0.0–1.0
    critic_score:            float      = 0.0   # 0.0–1.0
    critic_feedback:         str        = ""
    replan_count:            int        = 0
    planner_model:           str        = ""
    critic_model:            str        = ""
    planning_time_s:         float      = 0.0

    def to_frontend_dict(self) -> Dict[str, Any]:
        """Convert to a JSON-serialisable dict for WebSocket emission."""
        return {
            "complexity":            self.complexity,
            "estimated_minutes":     self.estimated_minutes,
            "recommended_mode":      self.recommended_mode,
            "plan_summary":          self.plan_summary,
            "key_challenges":        self.key_challenges,
            "tasks":                 [
                {
                    "id":               t.id,
                    "description":      t.description,
                    "type":             t.type,
                    "depends_on":       t.depends_on,
                    "estimated_seconds": t.estimated_seconds,
                    "skill_hint":       t.skill_hint,
                } for t in self.tasks
            ],
            "skill_hints":           self.skill_hints,
            "tool_hints":            self.tool_hints,
            "parallelizable_groups": self.parallelizable_groups,
            "confidence":            self.confidence,
            "critic_score":          self.critic_score,
            "replan_count":          self.replan_count,
        }


@dataclass
class CritiqueResult:
    score:    float         # 0.0–1.0
    approved: bool
    feedback: str
    issues:   List[str] = field(default_factory=list)


# ── System prompts ─────────────────────────────────────────────────────────────
_PLANNER_SYSTEM = """\
You are an expert Task Planning Agent for NexusFlow, a multi-agent AI system.
Your role: Analyse user requests and produce structured execution plans as JSON.

IMPORTANT: Output ONLY the JSON object below. Do NOT include any explanation, preamble,
chain-of-thought text, or markdown before or after the JSON — even if you are a
reasoning/thinking model. Your entire response must be parseable JSON.

## Planning Philosophy (from Anthropic, OpenAI Swarm, LLMCompiler 2025)
1. ALWAYS decompose into a DAG (not a linear list) — identify parallelism
2. Each task node must be atomic: one clear objective
3. Be specific: vague tasks lead to poor execution
4. Estimate realistically: over-optimism causes user frustration
5. Recommend mode based on complexity:
   - complexity 1-3  → "chat" or direct execution
   - complexity 4-6  → "agent" (3-tier hierarchy)
   - complexity 7-10 → "agent" (for now; "swarm" in future)

## Complexity Calibration
- 1-2: Single operation (read file, simple answer, list directory)
- 3-4: 2-4 sequential steps, single domain, well-defined
- 5-6: 5-8 steps, some domain-crossing, needs planning
- 7-8: Complex multi-step, 3+ parallel branches, external APIs, data analysis
- 9-10: Research-grade, 10+ steps, iterative, uncertain scope

## Output Format (STRICT JSON — no markdown, no extra text, NO preamble)
You MUST output ONLY valid JSON matching this schema exactly:

{
  "complexity": <integer 1-10>,
  "estimated_minutes": <number>,
  "recommended_mode": <"agent"|"skill"|"chat">,
  "plan_summary": <"one paragraph in Chinese + English: what will be done and why">,
  "key_challenges": [<string>, ...],
  "tasks": [
    {
      "id": <"1">,
      "description": <"detailed actionable description">,
      "type": <"search"|"analyze"|"code"|"write"|"mcp"|"skill"|"file">,
      "depends_on": [<id>, ...],
      "estimated_seconds": <integer>,
      "skill_hint": <"skill-name or empty string">,
      "tool_hints": [<"tool_name">, ...]
    }
  ],
  "skill_hints": [<skill-name>, ...],
  "tool_hints": [<tool-name>, ...],
  "parallelizable_groups": [[<id>, ...], ...],
  "confidence": <float 0.0-1.0>
}

IMPORTANT: tasks must be a valid DAG (no circular dependencies).
IMPORTANT: if tasks can run in parallel, put them in the same parallelizable_groups entry.
"""

_PLANNER_SYSTEM_ZH = """\
You are an expert Task Planning Agent for NexusFlow, a multi-agent AI system.
Your role: Analyse user requests and produce structured execution plans as JSON.
LANGUAGE: The user interface is set to Chinese. Write ALL human-readable text fields
(plan_summary, task descriptions, key_challenges, feedback) in Chinese.

IMPORTANT: Output ONLY the JSON object below. Do NOT include any explanation, preamble,
chain-of-thought text, or markdown before or after the JSON — even if you are a
reasoning/thinking model. Your entire response must be parseable JSON.

## Planning Philosophy (from Anthropic, OpenAI Swarm, LLMCompiler 2025)
1. ALWAYS decompose into a DAG (not a linear list) — identify parallelism
2. Each task node must be atomic: one clear objective
3. Be specific: vague tasks lead to poor execution
4. Estimate realistically: over-optimism causes user frustration
5. Recommend mode based on complexity:
   - complexity 1-3  → "chat" or direct execution
   - complexity 4-6  → "agent" (3-tier hierarchy)
   - complexity 7-10 → "agent" (for now; "swarm" in future)

## Complexity Calibration
- 1-2: Single operation (read file, simple answer, list directory)
- 3-4: 2-4 sequential steps, single domain, well-defined
- 5-6: 5-8 steps, some domain-crossing, needs planning
- 7-8: Complex multi-step, 3+ parallel branches, external APIs, data analysis
- 9-10: Research-grade, 10+ steps, iterative, uncertain scope

## Output Format (STRICT JSON — no markdown, no extra text, NO preamble)
You MUST output ONLY valid JSON matching this schema exactly:

{
  "complexity": <integer 1-10>,
  "estimated_minutes": <number>,
  "recommended_mode": <"agent"|"skill"|"chat">,
  "plan_summary": <"用中文写：一段话说明将要做什么以及为什么这样做">,
  "key_challenges": [<"用中文描述挑战">, ...],
  "tasks": [
    {
      "id": <"1">,
      "description": <"用中文写详细可执行的任务描述">,
      "type": <"search"|"analyze"|"code"|"write"|"mcp"|"skill"|"file">,
      "depends_on": [<id>, ...],
      "estimated_seconds": <integer>,
      "skill_hint": <"skill-name or empty string">,
      "tool_hints": [<"tool_name">, ...]
    }
  ],
  "skill_hints": [<skill-name>, ...],
  "tool_hints": [<tool-name>, ...],
  "parallelizable_groups": [[<id>, ...], ...],
  "confidence": <float 0.0-1.0>
}

IMPORTANT: tasks must be a valid DAG (no circular dependencies).
IMPORTANT: if tasks can run in parallel, put them in the same parallelizable_groups entry.
"""

_CRITIC_SYSTEM_ZH = """\
You are a Plan Quality Critic for NexusFlow. Your role: review execution plans for quality.
LANGUAGE: Write ALL human-readable text fields (feedback, issues) in Chinese.

IMPORTANT: Output ONLY the JSON object below. Do NOT add any explanation, preamble, or
chain-of-thought text before or after the JSON — even if you are a reasoning/thinking model.
Your entire response must be parseable JSON. Internalize your reasoning silently.

Evaluate plans on 5 dimensions (20 points each):
1. COMPLETENESS  — does the plan cover all steps to achieve the goal?
2. FEASIBILITY   — can each task realistically be executed by an AI agent with tools?
3. DAG VALIDITY  — are all dependency references valid? no circular deps? no orphans?
4. GRANULARITY   — are tasks atomic enough? (not too vague, not too fine-grained)
5. ACCURACY      — is the complexity/time estimate reasonable?

If the plan is for SWARM MODE (CURRENT MODE: swarm appears in the query), apply this extra rule:
PARALLELISM — every intermediate layer of the DAG must have 2+ parallel tasks.
  A plan where layers 2, 3, 4 each contain only a single task is a SERIOUS defect.
  If you see this pattern, set score <= 0.60, mark approved=false, and demand the planner
  split those bottleneck tasks into parallel sub-tasks with a final merge step.

## Scoring rules
- MINIMUM score is 0.30 — even a poor plan gets 30 points for effort.
- A plan that is FUNDAMENTALLY correct but has minor issues should score 0.65-0.75.
- A good plan with sound structure scores 0.75-0.90.
- An excellent plan with clear DAG, good parallelism, and accurate estimates scores 0.90+.
- NEVER output score = 0. If the plan is unusable, the minimum is 0.30.

## Output Format (STRICT JSON — no markdown, no extra text, NO preamble)
{
  "score": <float 0.30-1.0>,
  "approved": <true if score >= 0.70>,
  "feedback": <"用中文写：具体可操作的反馈，1-3句话">,
  "issues": [<"用中文描述具体问题">, ...]
}

Be constructive. Point out SPECIFIC issues. Output ONLY the JSON object.
"""


_CRITIC_SYSTEM = """\
IMPORTANT: Output ONLY the JSON object below. Do NOT add any explanation, preamble, or
chain-of-thought text before or after the JSON — even if you are a reasoning/thinking model.
Your entire response must be parseable JSON. Internalize your reasoning silently.

Evaluate plans on 5 dimensions (20 points each):
1. COMPLETENESS  — does the plan cover all steps to achieve the goal?
2. FEASIBILITY   — can each task realistically be executed by an AI agent with tools?
3. DAG VALIDITY  — are all dependency references valid? no circular deps? no orphans?
4. GRANULARITY   — are tasks atomic enough? (not too vague, not too fine-grained)
5. ACCURACY      — is the complexity/time estimate reasonable?

If the plan is for SWARM MODE (CURRENT MODE: swarm appears in the query), apply this extra rule:
PARALLELISM — every intermediate layer of the DAG must have 2+ parallel tasks.
  A plan where layers 2, 3, 4 each contain only a single task is a SERIOUS defect.
  If you see this pattern, set score <= 0.60, mark approved=false, and demand the planner
  split those bottleneck tasks into parallel sub-tasks with a final merge step.

## Scoring rules
- MINIMUM score is 0.30 — even a poor plan gets 30 points for effort.
- A plan that is FUNDAMENTALLY correct but has minor issues should score 0.65-0.75.
- A good plan with sound structure scores 0.75-0.90.
- An excellent plan with clear DAG, good parallelism, and accurate estimates scores 0.90+.
- NEVER output score = 0. If the plan is unusable, the minimum is 0.30.

## Output Format (STRICT JSON — no markdown, no extra text, NO preamble)
{
  "score": <float 0.30-1.0>,
  "approved": <true if score >= 0.70>,
  "feedback": <"specific actionable feedback in 1-3 sentences">,
  "issues": [<"specific issue description">, ...]
}

Be constructive. Point out SPECIFIC issues (e.g., "Task 3 depends on Task 5 which hasn't been created yet").
Remember: output ONLY the JSON object. Nothing before it, nothing after it.
"""


_REPLAN_TEMPLATE = """\
ORIGINAL PLAN (needs improvement):
{original_plan}

CRITIC FEEDBACK (score: {score:.2f}/1.0):
{feedback}

SPECIFIC ISSUES:
{issues}

USER QUERY:
{query}

Please generate an improved plan that addresses all the critic's feedback.
Output ONLY the JSON plan — same schema as before. No explanations.
"""


# ── PlanningAgent ──────────────────────────────────────────────────────────────
class PlanningAgent:
    """
    Two-stage planning: Planner LLM → Critic LLM.

    Integrates with NexusFlow's pydantic_ai infrastructure via BasicFunction.create_model().
    Falls back gracefully if model calls fail.
    """

    def __init__(
        self,
        planner_model: str,
        critic_model:  Optional[str] = None,
        emit_callback: Optional[Callable[[Dict], None]] = None,
        lang:          str = "zh",
    ):
        self.planner_model = planner_model
        self.critic_model  = critic_model or planner_model
        self._emit         = emit_callback or (lambda evt: None)
        self._max_replans  = 1   # one pass is enough 95% of the time

        # Auto-derive lang from model name:
        # Gemini / Claude / GPT families → English; everything else → Chinese (default).
        from core.prompts import is_english_model
        if is_english_model(planner_model):
            self._lang = "en"
        else:
            self._lang = lang  # honour caller's preference (zh by default)

    def _planner_system(self) -> str:
        return _PLANNER_SYSTEM_ZH if self._lang == "zh" else _PLANNER_SYSTEM

    def _critic_system(self) -> str:
        return _CRITIC_SYSTEM_ZH if self._lang == "zh" else _CRITIC_SYSTEM

    async def analyze(
        self,
        query:          str,
        mode:           str       = "agent",
        skill_names:    List[str] = None,
        attached_files: List[str] = None,
        lang:           str       = None,  # override instance lang if provided
    ) -> PlanResult:
        """
        Main entry point. Runs 3 Planners in PARALLEL → Critic selects best → optional Replan.

        Architecture (Parallel Planning Ensemble):
            ┌─ Planner-A (creative, temp=0.5) ─┐
            ├─ Planner-B (balanced, temp=0.3) ──┼─▶ Critic selects best ──▶ [optional Replan]
            └─ Planner-C (conservative, temp=0.1)┘

        All three planners run concurrently.  The Critic compares all three and picks
        the highest-quality plan.  This triples parallelism and eliminates the sequential
        Planner→Critic→Replan bottleneck that caused the "stuck on queued" UX.

        Parameters:
            query:          The user's task description
            mode:           Current UI mode (agent/skill/chat) — used as hint to planner
            skill_names:    Pre-selected skill names (for skill mode)
            attached_files: Uploaded file names attached to this message
            lang:           "zh" or "en" (overrides instance lang if provided)

        Returns:
            Validated PlanResult ready to emit to frontend
        """
        if lang is not None:
            self._lang = lang
        elif not hasattr(self, '_lang_locked'):
            # Re-derive from critic model too — if critic is an English model, prefer English
            from core.prompts import is_english_model
            if is_english_model(self.critic_model):
                self._lang = "en"
        _zh = self._lang == "zh"
        start = time.time()

        self._emit({"event": "planning_start",
                    "message": "🧠 3 个 Planning Agent 并行分析任务…" if _zh
                    else "🧠 3 Planning Agents analyzing in parallel…"})

        # Build enriched query with context
        enriched = self._build_query(query, mode, skill_names or [], attached_files or [])

        # ── Stage 1: Launch 3 Planners in PARALLEL ────────────────────────────
        # Three planners with different temperatures give diverse, complementary plans.
        # Using asyncio.gather() they run concurrently — total wait = slowest single call,
        # NOT 3× sequential.
        self._emit({"event": "planning_thinking",
                    "message": (f"📋 三路并行规划中 (model: {self.planner_model})…" if _zh
                                else f"📋 3-way parallel planning (model: {self.planner_model})…")})

        async def _planner_a():
            """Creative planner — higher temperature, explores broader task decomposition."""
            return await self._call_planner(enriched, temperature=0.5, label="A")

        async def _planner_b():
            """Balanced planner — standard temperature, reliable baseline."""
            return await self._call_planner(enriched, temperature=0.3, label="B")

        async def _planner_c():
            """Conservative planner — low temperature, focused and precise."""
            return await self._call_planner(enriched, temperature=0.1, label="C")

        plans_raw = await asyncio.gather(
            _planner_a(), _planner_b(), _planner_c(),
            return_exceptions=True,
        )

        # Filter out failed plans — keep at least one (fallback if all fail)
        valid_plans = [p for p in plans_raw if isinstance(p, dict)]
        if not valid_plans:
            logger.warning("[PlanningAgent] All 3 planners failed — using fallback plan")
            valid_plans = [self._fallback_plan(enriched)]

        n_valid = len(valid_plans)
        self._emit({"event": "planning_thinking",
                    "message": (f"✅ {n_valid}/3 个计划生成完毕，Critic 正在选优…" if _zh
                                else f"✅ {n_valid}/3 plans ready — Critic selecting best…")})

        # ── Stage 2: Critic selects the best plan ─────────────────────────────
        # If only one valid plan exists, fall back to standard single-plan critique.
        if len(valid_plans) == 1:
            best_plan = valid_plans[0]
            critique  = await self._call_critic(best_plan, enriched)
        else:
            best_plan, critique = await self._call_critic_select(valid_plans, enriched)

        replan_count = 0

        # ── Stage 3: Optional single replan if Critic not satisfied ───────────
        # With 3 plans to choose from the Critic's bar is higher, so replan
        # is only needed in edge cases.
        if not critique.approved:
            replan_count = 1
            self._emit({"event": "planning_thinking",
                        "message": (f"🔄 Critic 评分 {critique.score:.0%}，优化最佳计划…" if _zh
                                    else f"🔄 Critic score {critique.score:.0%}, refining best plan…")})
            best_plan = await self._call_replan(best_plan, critique, enriched)
            critique  = await self._call_critic(best_plan, enriched)

        result = self._build_plan_result(
            best_plan, critique, replan_count, time.time() - start
        )

        self._emit({"event": "planning_done",
                    "message": (f"✅ 计划完成 (复杂度 {result.complexity}/10, 预计 {result.estimated_minutes:.0f} 分钟, "
                                f"耗时 {result.planning_time_s:.1f}s)"
                                if _zh else
                                f"✅ Plan ready (complexity {result.complexity}/10, "
                                f"est. {result.estimated_minutes:.0f} min, took {result.planning_time_s:.1f}s)")})
        logger.info("[PlanningAgent] Plan ready: complexity=%d, tasks=%d, replan=%d, time=%.1fs",
                    result.complexity, len(result.tasks), replan_count, result.planning_time_s)
        return result

    # ── LLM calls ─────────────────────────────────────────────────────────────

    # Hard ceiling: auto-extend max_tokens at most 4× the original value per call.
    # Prevents runaway costs on misconfigured prompts.
    _MAX_TOKEN_MULTIPLIER = 4

    def _is_token_limit_error(self, exc: Exception) -> bool:
        """True if pydantic_ai raised because finish_reason == 'length'."""
        try:
            from pydantic_ai.exceptions import UnexpectedModelBehavior, IncompleteToolCall
            if isinstance(exc, (UnexpectedModelBehavior, IncompleteToolCall)):
                msg = str(exc).lower()
                return "token limit" in msg and "exceeded" in msg
        except ImportError:
            pass
        msg = str(exc).lower()
        return "token limit" in msg and "exceeded" in msg

    def _is_retryable(self, exc: Exception) -> bool:
        """
        True if the exception is a transient error worth retrying.

        Type-based classification:
          - ModelHTTPError 429 / 5xx  → retry (rate-limit / server error)
          - ModelHTTPError 4xx≠429    → do NOT retry (bad request, auth error)
          - ModelAPIError (non-HTTP)  → always retry (transient connection drop)
          - RuntimeError from _raw_llm_call with connection keywords → retry
          - ValueError (JSON parse failure) → retry (LLM may return valid JSON next time)
          - Token-limit errors        → NOT retried here; handled separately
                                        in _call_with_retry with auto-doubled max_tokens
          - Other exceptions          → keyword-based fallback
        """
        if self._is_token_limit_error(exc):
            return False   # handled via token-limit axis, not transient axis
        # JSON parse failures: LLM sometimes returns junk on first call; worth retrying
        if isinstance(exc, (ValueError, json.JSONDecodeError)):
            return True
        try:
            from pydantic_ai.exceptions import ModelHTTPError, ModelAPIError
            if isinstance(exc, ModelHTTPError):
                return exc.status_code == 429 or exc.status_code >= 500
            if isinstance(exc, ModelAPIError):
                return True   # connection-level, always transient
        except ImportError:
            pass
        _TRANSIENT_KEYWORDS = (
            "connection", "connect", "network", "socket", "ssl", "tls",
            "timeout", "timed out", "time out", "eof", "broken pipe",
            "refused", "unreachable", "reset", "recv", "send",
            "429", "500", "502", "503", "504",
            "rate", "quota", "throttl", "too many",
            "empty content",   # our own RuntimeError from _raw_llm_call when content=""
        )
        return any(kw in str(exc).lower() for kw in _TRANSIENT_KEYWORDS)

    async def _call_with_retry(
        self,
        label:              str,
        coro_factory,               # callable(max_tokens: int) → coroutine
        max_attempts:       int   = 3,
        base_delay:         float = 2.0,
        initial_max_tokens: int   = 4096,
    ):
        """
        Call coro_factory(max_tokens) up to max_attempts times.

        Two independent retry axes:

        1. Transient errors (connection drops, rate-limits):
           → exponential backoff: 2 s → 4 s → 8 s
           → shows full diagnostic: error type, HTTP status/body, API message

        2. Token-limit errors (finish_reason == 'length'):
           → auto-doubles max_tokens on each attempt
           → ceiling: initial_max_tokens × _MAX_TOKEN_MULTIPLIER (default 4×)
           → retries immediately (no sleep needed — the LLM responded, just too short)
           → emits a UI notice so the user can see the extension happening
           → if already at ceiling, gives up and re-raises

        The two axes are independent: a token-limit retry does not consume
        a transient-retry slot.
        """
        max_tokens    = initial_max_tokens
        token_ceiling = initial_max_tokens * self._MAX_TOKEN_MULTIPLIER
        last_exc      = None

        for attempt in range(1, max_attempts + 1):
            try:
                return await coro_factory(max_tokens)

            except Exception as exc:
                last_exc = exc

                # ── Axis 2: Token-limit — auto-extend and retry ──────────────
                if self._is_token_limit_error(exc):
                    new_max = min(max_tokens * 2, token_ceiling)
                    if new_max > max_tokens:
                        self._emit({
                            "event":   "planning_thinking",
                            "message": (
                                f"⚠️ {label} token上限不足 "
                                f"(max_tokens {max_tokens} → 自动扩展至 {new_max})，"
                                f"重新生成… (第 {attempt}/{max_attempts} 次)"
                            ),
                        })
                        logger.info(
                            "[PlanningAgent] %s token limit hit — auto-extending "
                            "max_tokens %d → %d (ceiling=%d)",
                            label, max_tokens, new_max, token_ceiling,
                        )
                        max_tokens = new_max
                        continue   # retry immediately; do NOT increment transient counter
                    else:
                        self._emit({
                            "event":   "planning_thinking",
                            "message": (
                                f"⚠️ {label} 已达 token 最大上限 {token_ceiling}，"
                                f"无法继续扩展，使用当前计划继续"
                            ),
                        })
                        raise

                # ── Axis 1: Transient error — backoff and retry ──────────────
                if not self._is_retryable(exc) or attempt == max_attempts:
                    raise

                delay = base_delay * (2 ** (attempt - 1))   # 2 → 4 → 8 s

                try:
                    from pydantic_ai.exceptions import ModelHTTPError, ModelAPIError
                    if isinstance(exc, ModelHTTPError):
                        exc_detail = (
                            f"HTTP {exc.status_code}"
                            + (f" — {str(exc.body)[:120]}" if exc.body else "")
                        )
                    elif isinstance(exc, ModelAPIError):
                        exc_detail = f"API错误: {exc.message[:120]}"
                    else:
                        exc_detail = str(exc)[:140]
                except Exception:
                    exc_detail = str(exc)[:140]

                self._emit({
                    "event":   "planning_thinking",
                    "message": (
                        f"⚠️ {label} 暂时性错误 (第 {attempt}/{max_attempts} 次)，"
                        f"{delay:.0f}s 后重试…\n"
                        f"  错误类型: {exc.__class__.__name__}\n"
                        f"  错误详情: {exc_detail}"
                    ),
                })
                await asyncio.sleep(delay)

        raise last_exc  # unreachable; satisfies type checkers
    async def _call_planner(self, enriched_query: str, temperature: float = 0.3, label: str = "") -> Dict:
        """Call the Planner LLM and parse its JSON output (with retry + auto token extension).

        Uses the raw OpenAI-compatible client directly (bypassing pydantic_ai Agent)
        so that kimi-k2.5 / deepseek-reasoner thinking models never trigger
        multi-turn tool-call paths that cause 400 'reasoning_content missing' errors.

        Args:
            enriched_query: Query with full context built by _build_query().
            temperature:    Sampling temperature (varied across parallel planners).
            label:          Short label like "A"/"B"/"C" for log messages.
        """
        _label = f"Planner-{label}" if label else "Planner"
        async def _once(max_tokens: int):
            text = await self._raw_llm_call(
                model=self.planner_model,
                system=self._planner_system(),
                user=enriched_query,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return self._parse_json(text)

        min_tokens = max(4096, self._thinking_model_min_tokens(self.planner_model) if self._is_thinking_model(self.planner_model) else 4096)
        try:
            return await self._call_with_retry(_label, _once, initial_max_tokens=min_tokens)
        except Exception as e:
            # Surface the actual error body so the user can diagnose
            try:
                from pydantic_ai.exceptions import ModelHTTPError
                if isinstance(e, ModelHTTPError):
                    err_detail = f"HTTP {e.status_code} — {str(e.body)[:200]}"
                else:
                    err_detail = str(e)[:200]
            except Exception:
                err_detail = str(e)[:200]
            logger.warning("[PlanningAgent] %s LLM failed after retries: %s — using fallback plan", _label, e)
            self._emit({
                "event":   "planning_thinking",
                "message": f"⚠️ {_label} 无法完成 ({e.__class__.__name__})，使用默认计划继续\n  详情: {err_detail}",
            })
            return self._fallback_plan(enriched_query)

    async def _call_critic_select(self, plans: List[Dict], original_query: str) -> tuple:
        """
        Multi-plan Critic — compare up to 3 plans and return (best_plan, CritiqueResult).

        Called when parallel planners produced 2–3 valid plans.  The Critic receives
        all plans in a single prompt and selects the best one, returning its index
        and a critique of the winner.  This is cheaper than critiquing each plan
        individually and produces a more calibrated score.
        """
        _zh = self._lang == "zh"

        # Build the multi-plan critique prompt
        plans_block = "\n\n".join(
            f"=== 方案 {chr(65+i)} / PLAN {chr(65+i)} ===\n{json.dumps(p, ensure_ascii=False, indent=2)}"
            for i, p in enumerate(plans)
        )

        selector_system = (
            self._critic_system() + "\n\n"
            "## 多方案选优 / Multi-Plan Selection\n"
            "You are given multiple plans (A, B, C…) generated in parallel.  "
            "Compare them on the 5 quality dimensions above and:\n"
            "  1. Pick the BEST plan overall (highest quality).\n"
            "  2. Return its letter as `best_plan` (\"A\", \"B\", or \"C\").\n"
            "  3. Score and critique the WINNER only.\n\n"
            "Output ONLY JSON with this schema (NO extra text):\n"
            "{\n"
            "  \"best_plan\": \"A\",\n"
            "  \"score\": <float 0.30-1.0>,\n"
            "  \"approved\": <true if score >= 0.70>,\n"
            "  \"feedback\": \"<1-3 sentences, Chinese if lang=zh>\",\n"
            "  \"issues\": [\"<specific issue>\", ...]\n"
            "}"
        )

        payload = (
            f"USER QUERY:\n{original_query}\n\n"
            f"PLANS TO COMPARE:\n{plans_block}"
        )

        async def _once(max_tokens: int):
            text = await self._raw_llm_call(
                model=self.critic_model,
                system=selector_system,
                user=payload,
                temperature=0.1,
                max_tokens=max_tokens,
            )
            parsed = self._parse_json(text)
            raw_score_val = parsed.get("score", 0.75)
            try:
                raw_score = float(raw_score_val) if raw_score_val is not None else 0.75
            except (TypeError, ValueError):
                raw_score = 0.75
            score = max(0.30, min(1.0, raw_score))

            # Which plan was selected?
            best_letter = str(parsed.get("best_plan", "A")).strip().upper()
            best_idx = ord(best_letter) - ord("A") if best_letter in "ABC" else 0
            best_idx = min(best_idx, len(plans) - 1)

            return plans[best_idx], CritiqueResult(
                score=score,
                approved=bool(parsed.get("approved", score >= 0.65)),
                feedback=str(parsed.get("feedback", "")),
                issues=list(parsed.get("issues", [])),
            )

        try:
            critic_initial_tokens = 1024
            if self._is_thinking_model(self.critic_model):
                critic_initial_tokens = max(critic_initial_tokens,
                                            self._thinking_model_min_tokens(self.critic_model))
            return await self._call_with_retry("Critic-Select", _once,
                                               initial_max_tokens=critic_initial_tokens)
        except Exception as e:
            logger.warning("[PlanningAgent] Critic-Select failed: %s — picking plan B (balanced)", e)
            self._emit({
                "event":   "planning_thinking",
                "message": (f"⚠️ Critic 选优失败，自动选用平衡方案" if _zh
                            else "⚠️ Critic-Select failed — using balanced plan"),
            })
            # Fall back: pick the middle plan (B, index 1) as the balanced option
            best_idx = min(1, len(plans) - 1)
            return plans[best_idx], CritiqueResult(
                score=0.75, approved=True,
                feedback="Critic-Select unavailable — balanced plan auto-selected.",
                issues=[],
            )

    async def _call_critic(self, plan: Dict, original_query: str) -> CritiqueResult:
        """Call the Critic LLM to score the plan (with retry).

        Uses raw OpenAI-compatible client to avoid pydantic_ai Agent multi-turn issues.
        """
        payload = (
            f"USER QUERY:\n{original_query}\n\n"
            f"PLAN TO REVIEW:\n{json.dumps(plan, ensure_ascii=False, indent=2)}"
        )

        async def _once(max_tokens: int):
            text = await self._raw_llm_call(
                model=self.critic_model,
                system=self._critic_system(),
                user=payload,
                temperature=0.1,
                max_tokens=max_tokens,
            )
            parsed = self._parse_json(text)
            # Safe float conversion — LLM may return string, null, or non-numeric value
            raw_score_val = parsed.get("score", 0.75)
            try:
                raw_score = float(raw_score_val) if raw_score_val is not None else 0.75
            except (TypeError, ValueError):
                raw_score = 0.75
            # Enforce minimum score 0.30 — a score of 0 is nonsensical
            # and causes the UI to show "0%" even after replanning.
            score = max(0.30, min(1.0, raw_score))
            return CritiqueResult(
                score=score,
                approved=bool(parsed.get("approved", score >= 0.65)),
                feedback=str(parsed.get("feedback", "")),
                issues=list(parsed.get("issues", [])),
            )

        try:
            # Thinking models (Kimi-k2, Moonshot, DeepSeek-R1, QwQ, o1/o3)
            # consume hundreds–thousands of tokens on internal chain-of-thought
            # before writing their JSON answer. 1024 tokens is not enough —
            # the model uses all its budget on reasoning and never emits JSON.
            # We boost initial_max_tokens to the per-model floor so the JSON
            # always has room to appear.
            critic_initial_tokens = 1024
            if self._is_thinking_model(self.critic_model):
                critic_initial_tokens = max(
                    critic_initial_tokens,
                    self._thinking_model_min_tokens(self.critic_model),
                )
            return await self._call_with_retry("Critic", _once, initial_max_tokens=critic_initial_tokens)
        except Exception as e:
            logger.warning("[PlanningAgent] Critic LLM failed after retries: %s — auto-approving plan", e)
            # Classify the failure for a more user-friendly message
            if isinstance(e, (ValueError, json.JSONDecodeError)):
                fail_reason = "响应格式解析失败"
            elif "connect" in str(e).lower() or "connection" in str(e).lower():
                fail_reason = "网络连接失败"
            else:
                fail_reason = f"调用失败 ({e.__class__.__name__})"
            self._emit({
                "event":   "planning_thinking",
                "message": f"⚠️ Critic {fail_reason}，计划自动通过",
            })
            return CritiqueResult(
                score=0.75, approved=True,
                feedback=f"Critic unavailable ({e.__class__.__name__}) — plan auto-approved.",
                issues=[],
            )

    async def _call_replan(self, original_plan: Dict, critique: CritiqueResult,
                            query: str) -> Dict:
        """Call the Planner again with Critic feedback (with retry).

        Uses raw OpenAI-compatible client to avoid multi-turn/thinking issues.
        """
        prompt = _REPLAN_TEMPLATE.format(
            original_plan=json.dumps(original_plan, ensure_ascii=False, indent=2),
            score=critique.score,
            feedback=critique.feedback,
            issues="\n".join(f"- {i}" for i in critique.issues),
            query=query,
        )

        async def _once(max_tokens: int):
            text = await self._raw_llm_call(
                model=self.planner_model,
                system=self._planner_system(),
                user=prompt,
                temperature=0.4,
                max_tokens=max_tokens,
            )
            return self._parse_json(text)

        try:
            replan_tokens = max(4096, self._thinking_model_min_tokens(self.planner_model) if self._is_thinking_model(self.planner_model) else 4096)
            improved = await self._call_with_retry("Replan", _once,
                                                    max_attempts=3, base_delay=2.0,
                                                    initial_max_tokens=replan_tokens)
            if improved and improved.get("tasks"):
                return improved
            logger.warning("[PlanningAgent] Replan returned empty plan — keeping original")
            return original_plan
        except Exception as e:
            logger.warning("[PlanningAgent] Replan LLM failed after retries: %s — keeping original plan", e)
            self._emit({
                "event":   "planning_thinking",
                "message": (
                    f"⚠️ 计划优化失败 ({e.__class__.__name__})，"
                    "将使用当前版本计划继续执行"
                ),
            })
            return original_plan

    # ── Thinking-model name fragments that reject 'temperature' parameter ────
    _THINKING_MODEL_PREFIXES = (
        "kimi-k", "moonshot-v", "deepseek-reasoner",
        "qwq", "o1-", "o3-", "o1\"", "o3\"",  # covers o1, o3 families
    )

    def _is_thinking_model(self, model_name: str) -> bool:
        """Return True if model_name belongs to a reasoning/thinking family
        that does not accept the 'temperature' request parameter."""
        ml = model_name.lower()
        return any(p in ml for p in self._THINKING_MODEL_PREFIXES)

    def _thinking_model_min_tokens(self, model_name: str) -> int:
        """Return the minimum max_tokens that gives a thinking model enough
        budget to finish its reasoning chain AND output the JSON payload.

        Thinking models (Kimi-k2, Moonshot-v*, DeepSeek-R1, QwQ, o1/o3)
        consume hundreds to thousands of tokens on internal chain-of-thought
        before writing their final response. If max_tokens is too small the
        model exhausts its budget on reasoning and never emits JSON.

        Conservative floor: 4096 for most, 8192 for Kimi-k2 (very verbose).
        """
        ml = model_name.lower()
        if "kimi-k2" in ml or "kimi-k1" in ml:
            return 8192
        if "moonshot" in ml or "kimi" in ml:
            return 4096
        if "deepseek-reasoner" in ml or "qwq" in ml:
            return 4096
        return 4096  # safe default for any other thinking model

    # ── Models that do NOT support response_format={"type":"json_object"} ────
    # Pure reasoning/o-series models reject this parameter entirely.
    _NO_JSON_FORMAT_PREFIXES = (
        "deepseek-reasoner",
        "o1-", "o3-", "o1\"", "o3\"",  # OpenAI o1/o3
    )

    def _supports_json_object_format(self, model_name: str) -> bool:
        """Return True if the model accepts response_format={"type":"json_object"}.

        All standard OpenAI-compatible chat models support this (GPT-4, Claude
        via proxy, DeepSeek-chat, Kimi/Moonshot, Qwen, etc.).
        Pure reasoning/chain-of-thought only models (deepseek-reasoner, o1, o3)
        do NOT accept this parameter and will return HTTP 400 if it is sent.
        """
        ml = model_name.lower()
        return not any(p in ml for p in self._NO_JSON_FORMAT_PREFIXES)

    async def _raw_llm_call(
        self,
        model:       str,
        system:      str,
        user:        str,
        temperature: float = 0.3,
        max_tokens:  int   = 4096,
    ) -> str:
        """
        Make a SINGLE-TURN API call via LiteLLM.

        Bypasses pydantic_ai Agent entirely — no tools, no multi-turn, no
        thinking-history replay.  This is the only safe way to call kimi-k2.5
        and other always-on thinking models from the planner, because those
        models return reasoning_content alongside their response.

        NexusFlow's api_config.json remains the single source of truth:
        resolve_provider() supplies (base_url, api_key), which are forwarded
        to LiteLLM as api_base/api_key overrides — NexusFlow's endpoint and
        credential config always wins over LiteLLM's defaults.

        LiteLLM adds:
          • Unified exception surface across all providers
          • Auto-drop of unsupported params (temperature on o1/o3, etc.)
          • Token usage logging at DEBUG level
          • No manual client lifecycle (no open/close dance)

        THINKING MODEL HANDLING:
        kimi-k*, moonshot-v*, deepseek-reasoner, o1/o3 do NOT accept the
        'temperature' parameter.  NexusFlow's _is_thinking_model() detects
        these and omits temperature; LiteLLM's drop_params=True is a
        belt-and-suspenders backup for unknown thinking models.
        """
        from config.provider import resolve_provider, load_api_config
        from core import litellm_client
        import openai  # litellm exceptions inherit from openai — keep import

        cfg      = load_api_config()
        base_url, api_key, provider_settings = resolve_provider(model, cfg)

        # Use the provider's configured max_tokens as a floor.
        provider_max     = int(provider_settings.get("max_tokens", max_tokens))
        final_max_tokens = max(max_tokens, provider_max)

        # Thinking/reasoning models reject 'temperature' — omit it entirely.
        temp_arg = None if self._is_thinking_model(model) else temperature

        # Force JSON-only output for models that support it.
        fmt_arg = (
            {"type": "json_object"} if self._supports_json_object_format(model) else None
        )

        try:
            response = await litellm_client.acompletion(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user",   "content": user},
                ],
                api_base=base_url,
                api_key=api_key,
                max_tokens=final_max_tokens,
                timeout=120.0,
                temperature=temp_arg,
                response_format=fmt_arg,
            )

            msg     = response.choices[0].message
            content = msg.content or ""

            # Some thinking/reasoning models (e.g. DeepSeek-R1, Kimi-k2)
            # emit their response in `reasoning_content` and leave `content`
            # as None.  Fall back to that field when available.
            if not content:
                rc = getattr(msg, "reasoning_content", None)
                if not rc:
                    try:
                        rc = (msg.model_extra or {}).get("reasoning_content")
                    except Exception:
                        rc = None
                if rc:
                    content = rc

            if not content:
                finish = getattr(response.choices[0], "finish_reason", "unknown")
                raise RuntimeError(
                    f"LLM returned empty content (finish_reason={finish!r}). "
                    f"Model: {model}. Retrying may help."
                )
            return content

        except openai.BadRequestError as e:
            body_str = str(getattr(e, "body", e))[:300]
            try:
                from pydantic_ai.exceptions import ModelHTTPError
                raise ModelHTTPError(
                    status_code=e.status_code,
                    model_name=model,
                    body=e.body,
                ) from e
            except (ImportError, TypeError):
                raise RuntimeError(
                    f"HTTP {e.status_code} from {model}: {body_str}"
                ) from e
        except openai.RateLimitError as e:
            try:
                from pydantic_ai.exceptions import ModelHTTPError
                raise ModelHTTPError(
                    status_code=429,
                    model_name=model,
                    body={"message": str(e)},
                ) from e
            except (ImportError, TypeError):
                raise RuntimeError(f"Rate limit from {model}: {e}") from e
        except openai.APIConnectionError as e:
            raise RuntimeError(f"Connection error calling {model}: {e}") from e

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _build_query(self, query: str, mode: str, skills: List[str],
                     files: List[str]) -> str:
        """Enrich the query with available context."""
        parts = [f"USER TASK:\n{query}"]
        if mode == "swarm":
            parts.append(
                "CURRENT MODE: swarm\n"
                "\n"
                "SWARM PARALLELISM REQUIREMENT (CRITICAL):\n"
                "This plan will be executed by a pool of concurrent sub-agents (workers). "
                "You MUST maximise parallelism at EVERY layer of the DAG — not just the first.\n"
                "Common mistake to AVOID: fan-out (parallel gather) → single synthesise → single write.\n"
                "Instead, break synthesis AND writing into parallel sub-tasks too. Examples:\n"
                "  • 'Analyse findings' → 'Analyse technical breakthroughs' + 'Analyse industry landscape' + 'Analyse policy impact'\n"
                "  • 'Write report' → 'Write background section' + 'Write findings section' + 'Write conclusions section'\n"
                "  • 'Summarise' → 'Summarise domain A' + 'Summarise domain B' (then merge)\n"
                "Each layer should ideally have 2+ parallel tasks. "
                "A sequential chain (A→B→C→D) is WRONG for swarm mode — rewrite it as a wide DAG.\n"
                "Final merge/integration task(s) may be single, but all intermediate layers must be parallel."
            )
        elif mode != "agent":
            parts.append(f"CURRENT MODE: {mode}")
        if skills:
            parts.append(f"PRE-SELECTED SKILLS: {', '.join(skills)}")
        if files:
            parts.append(f"ATTACHED FILES: {', '.join(files)}")
        parts.append(
            "\nIMPORTANT: Output ONLY valid JSON, no markdown, no explanations."
        )
        return "\n\n".join(parts)

    def _parse_json(self, text: str) -> Dict:
        """Extract and parse JSON from LLM output, handling markdown code fences and
        reasoning-model preamble.

        Many thinking/reasoning models (DeepSeek-R1, Kimi-k2, QwQ, etc.) prefix their
        response with a natural-language chain-of-thought before outputting the JSON.
        The naive greedy regex r"\\{[\\s\\S]+\\}" matches from the FIRST '{' in that
        prose all the way to the last '}', producing an unparseable blob.

        Strategy (most-specific first):
          1. Direct JSON parse (clean output)
          2. Strip markdown fences, retry
          3. Find the LAST '{' … '}' balanced block — reasoning text comes first,
             so the actual JSON is almost always the last outermost object.
          4. Walk all '{' positions and try to parse from each; collect valid dicts
             and return the one with the most keys (most complete plan).
          5. json_repair as a last resort before giving up.
        """
        original = text.strip()

        # ── Pass 0: strip <think>…</think> reasoning wrappers ─────────────────
        # Kimi-k2, DeepSeek-R1, QwQ and similar thinking models sometimes wrap
        # their chain-of-thought in <think>…</think> tags (or <thinking>, <|thinking|>
        # etc.) before the final JSON.  Remove ALL such blocks first so the JSON
        # extraction passes can work on a clean string.
        def _strip_think_tags(s: str) -> str:
            # Remove <think>…</think>, <thinking>…</thinking>, <|thinking|>…<|/thinking|>
            s = re.sub(r"<\|?think(?:ing)?\|?>.*?</?\|?think(?:ing)?\|?>",
                       "", s, flags=re.DOTALL | re.IGNORECASE)
            # Also remove lone opening tags with no matching close
            s = re.sub(r"<\|?think(?:ing)?\|?>.*$", "", s,
                       flags=re.DOTALL | re.IGNORECASE)
            return s.strip()

        # Only strip if tags are actually present (avoid touching clean JSON)
        if re.search(r"<\|?think(?:ing)?\|?>", original, re.IGNORECASE):
            stripped = _strip_think_tags(original)
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                # Continue with the stripped text in subsequent passes
                original = stripped if stripped else original

        # ── Pass 0.5: strip untagged leading prose ────────────────────────────
        # Some thinking models (e.g. Kimi-k2.5) leak chain-of-thought as plain
        # natural language BEFORE the JSON — without any <think> wrapper.
        # Detect this by checking if the text starts with a word character
        # (sentence) rather than '{'.  If so, advance 'original' to the first '{'.
        if original and original[0] != '{':
            first_brace = original.find('{')
            if first_brace > 0:
                prose_stripped = original[first_brace:]
                try:
                    return json.loads(prose_stripped)
                except json.JSONDecodeError:
                    original = prose_stripped  # still helps later passes

        # ── Pass 1: direct parse ───────────────────────────────────────────────
        try:
            return json.loads(original)
        except json.JSONDecodeError:
            pass

        # ── Pass 2: strip markdown code fences ────────────────────────────────
        cleaned = re.sub(r"```(?:json)?\s*", "", original)
        cleaned = re.sub(r"```", "", cleaned).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # ── Pass 3: find the LAST balanced { … } block ────────────────────────
        # Reasoning text precedes JSON; scan from the right for the last '{'.
        # Walk backwards to find the '{' that opens the final outermost object.
        def _last_balanced_json(s: str) -> str | None:
            """Return the last outermost { … } block in s, or None."""
            end = s.rfind("}")
            if end == -1:
                return None
            depth = 0
            for i in range(end, -1, -1):
                if s[i] == "}":
                    depth += 1
                elif s[i] == "{":
                    depth -= 1
                    if depth == 0:
                        return s[i:end + 1]
            return None

        last_block = _last_balanced_json(cleaned)
        if last_block:
            try:
                parsed = json.loads(last_block)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        # ── Pass 4: try every '{' start, keep the dict with the most keys ─────
        best: Dict | None = None
        for m in re.finditer(r"\{", cleaned):
            candidate = cleaned[m.start():]
            # Find matching closing brace
            depth = 0
            end_idx = None
            for i, ch in enumerate(candidate):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end_idx = i
                        break
            if end_idx is None:
                continue
            snippet = candidate[:end_idx + 1]
            try:
                parsed = json.loads(snippet)
                if isinstance(parsed, dict):
                    if best is None or len(parsed) > len(best):
                        best = parsed
            except json.JSONDecodeError:
                pass
        if best is not None:
            return best

        # ── Pass 5: json_repair as last resort ────────────────────────────────
        try:
            import json_repair
            repaired = json_repair.loads(cleaned)
            if isinstance(repaired, dict):
                return repaired
        except Exception:
            pass

        logger.warning("[PlanningAgent] Could not parse JSON from LLM output: %r", original[:200])
        raise ValueError(f"LLM returned non-JSON output (length={len(original)}): {original[:120]!r}")

    def _fallback_plan(self, query: str) -> Dict:
        """Minimal valid plan for when Planner LLM is unavailable.

        'query' may be the enriched query (containing 'USER TASK:\\n...' preamble
        added by _build_query).  We strip that preamble so the task description
        that reaches the worker is the raw user text, not the full injected prompt.
        """
        # Strip enriched-query preamble (added by _build_query)
        # Pattern: "USER TASK:\n<raw>\n\nCURRENT MODE: ..." or similar
        raw_task = query
        if "USER TASK:" in query:
            # Extract just the part between "USER TASK:\n" and the first double-newline
            m = re.search(r"USER TASK:\s*\n(.*?)(?:\n\n|\Z)", query, re.DOTALL)
            if m:
                raw_task = m.group(1).strip()
        raw_task = raw_task[:300]  # cap length
        return {
            "complexity": 5,
            "estimated_minutes": 5.0,
            "recommended_mode": "agent",
            "plan_summary": f"Execute the requested task: {raw_task[:100]}",
            "key_challenges": ["Unable to analyse — proceeding with standard execution"],
            "tasks": [
                {
                    "id": "1",
                    "description": raw_task,
                    "type": "code",
                    "depends_on": [],
                    "estimated_seconds": 60,
                    "skill_hint": "",
                    "tool_hints": [],
                }
            ],
            "skill_hints": [],
            "tool_hints": [],
            "parallelizable_groups": [["1"]],
            "confidence": 0.4,
        }

    def _build_plan_result(
        self,
        plan: Dict,
        critique: CritiqueResult,
        replan_count: int,
        elapsed: float,
    ) -> PlanResult:
        """Convert raw plan dict + critique into a validated PlanResult."""
        tasks_raw = plan.get("tasks", [])
        tasks = []
        for t in tasks_raw:
            tasks.append(TaskNode(
                id=str(t.get("id", len(tasks) + 1)),
                description=str(t.get("description", "")),
                type=str(t.get("type", "code")),
                depends_on=[str(d) for d in t.get("depends_on", [])],
                estimated_seconds=int(t.get("estimated_seconds", 30)),
                skill_hint=str(t.get("skill_hint", "")),
                tool_hints=list(t.get("tool_hints", [])),
            ))

        # Validate DAG (remove circular refs — simple cycle detection)
        tasks = self._validate_dag(tasks)

        # ── BUG2 FIX: Guard against empty task list ───────────────────────────
        # If the LLM produced a valid JSON plan but included zero tasks (or all
        # task entries were malformed and got dropped), fall back to a single
        # "execute the full goal" task so the swarm never starts with 0 work items.
        if not tasks:
            logger.warning("[PlanningAgent] LLM returned 0 tasks — inserting single fallback task")
            raw_query = plan.get("plan_summary") or ""
            tasks = [TaskNode(
                id="1", description=raw_query[:200] if raw_query else "Execute the requested task",
                type="code", depends_on=[],
                estimated_seconds=120, skill_hint="", tool_hints=[],
            )]

        complexity  = max(1, min(10, int(plan.get("complexity", 5))))
        est_minutes = max(0.5, float(plan.get("estimated_minutes", 5.0)))

        # Auto-correct mode recommendation
        rec_mode = str(plan.get("recommended_mode", "agent"))
        if rec_mode not in ("agent", "skill", "chat"):
            rec_mode = "agent"

        return PlanResult(
            complexity=complexity,
            estimated_minutes=round(est_minutes, 1),
            recommended_mode=rec_mode,
            plan_summary=str(plan.get("plan_summary", "")),
            key_challenges=list(plan.get("key_challenges", [])),
            tasks=tasks,
            skill_hints=list(plan.get("skill_hints", [])),
            tool_hints=list(plan.get("tool_hints", [])),
            parallelizable_groups=list(plan.get("parallelizable_groups", [])),
            confidence=max(0.0, min(1.0, float(plan.get("confidence", 0.7)))),
            critic_score=critique.score,
            critic_feedback=critique.feedback,
            replan_count=replan_count,
            planner_model=self.planner_model,
            critic_model=self.critic_model,
            planning_time_s=round(elapsed, 2),
        )

    def _validate_dag(self, tasks: List[TaskNode]) -> List[TaskNode]:
        """Remove invalid dependency references and break detected cycles."""
        valid_ids = {t.id for t in tasks}
        cleaned = []
        for task in tasks:
            # Remove references to non-existent tasks
            task.depends_on = [d for d in task.depends_on if d in valid_ids and d != task.id]
            cleaned.append(task)

        # Simple cycle detection using DFS — break by removing back-edges
        visited  = set()
        on_stack = set()
        id_to_task = {t.id: t for t in cleaned}

        def dfs(node_id: str) -> bool:
            visited.add(node_id)
            on_stack.add(node_id)
            task = id_to_task.get(node_id)
            if not task:
                on_stack.discard(node_id)
                return False
            new_deps = []
            for dep in task.depends_on:
                if dep in on_stack:
                    logger.warning("[PlanningAgent] Cycle detected: %s → %s — removing edge",
                                   node_id, dep)
                    continue   # skip back-edge
                if dep not in visited:
                    dfs(dep)
                new_deps.append(dep)
            task.depends_on = new_deps
            on_stack.discard(node_id)
            return False

        for task in cleaned:
            if task.id not in visited:
                dfs(task.id)

        return cleaned


# ── Convenience factory ────────────────────────────────────────────────────────
def create_planning_agent(
    planner_model:  str,
    critic_model:   Optional[str] = None,
    emit_callback:  Optional[Callable[[Dict], None]] = None,
    lang:           str = "zh",
) -> PlanningAgent:
    """
    Create a PlanningAgent instance with the specified models.

    Parameters:
        planner_model:  Model name for task planning (e.g., "deepseek-chat")
        critic_model:   Model name for plan critique (defaults to planner_model)
        emit_callback:  Async-safe callback for emitting planning events to WebSocket
        lang:           "zh" or "en" — controls plan language (task descriptions, summaries)
    """
    return PlanningAgent(
        planner_model=planner_model,
        critic_model=critic_model,
        emit_callback=emit_callback,
        lang=lang,
    )
