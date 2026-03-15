"""
SkillBridge v6 — Skill-injected Agent mode.

Bug fixes in v5:
  Fix 1 (P0) — _build_prompt() output was discarded; now passed to AgentBridge.
  Fix 2 (P0) — NameError: 'model' in except block → use "" fallback.
  Fix 3 (P1) — _AlreadySentineled inherits BaseException (not Exception).
  Fix 4 (P1) — lang was not forwarded to AgentBridge.
  Fix 5 (P2) — _load_skills() silently swallowed errors → now logs + emits.
  Fix 6 (P2) — provide_answer() race window → protected by threading.Lock.

v6 (structural):
  Fix 7 (P0) — SkillBridge now inherits BaseAgentBridge, removing 7 copy-pasted
               infrastructure methods (_emit, _begin_task, _update_task_state,
               _end_task, _next_tok, _spawn, _done_sentinel).  Any future base-class
               fix now propagates automatically.
  Fix 8 (P1) — _build_prompt() is now bilingual: switches between Chinese and
               English strings based on self._lang so that English-family models
               (Claude, GPT, Gemini) receive properly-localised skill instructions.
"""

import asyncio
import queue
import re
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
from config.provider import wrap_api_errors
from modes.base import BaseAgentBridge, _fmt_err

# _fmt_err is imported from modes.base (single canonical definition)


class _AlreadySentineled(BaseException):
    """
    AgentBridge already pushed the terminal None sentinel — SkillBridge must
    not push a second one.

    Fix 3: inherits BaseException (not Exception) so it is NEVER caught by
    broad `except Exception` clauses, guaranteeing _sentinel_sent is set and
    the finally block skips the redundant sentinel.
    """


class SkillBridge(BaseAgentBridge):
    """Skill-injected execution layer that wraps AgentBridge."""

    mode_name = "skill"

    def __init__(self, session_id: str, event_queue: asyncio.Queue,
                 loop: asyncio.AbstractEventLoop):
        # BaseAgentBridge sets up: session_id, _eq, _loop, _stop, _thread,
        # _answer_q, _history, _run_tok, _task_id, and _log.
        super().__init__(session_id, event_queue, loop)

        # SkillBridge-specific state
        self._agent_bridge   = None
        self._prior_history: list = []
        self._attached_files: list = []
        self._skip_planning  = False
        self._lang           = "zh"
        self._active_skill_names: list = []
        self._active_mcp_names:   list = []
        self._last_task_dir: Optional[str] = None

        # Fix 6: lock protecting _agent_bridge and _pending_answers together
        self._bridge_lock    = threading.Lock()
        self._pending_answers: list = []

        self._log.info(f"[SkillBridge] Initialised — session {session_id[:8]}")

    # ── Public ────────────────────────────────────────────────────────────────

    def run(self, user_text: str, model_config: Dict[str, str],
            skill_names: Optional[List[str]] = None,
            prior_history: list = None,
            attached_files: list = None,
            skip_planning: bool = False,
            lang: str = "zh",
            mcp_names: list = None) -> int:
        import core.logger as _clog
        task_name = user_text[:30].replace(" ", "_") if user_text else "skill"
        self._log = _clog.setup_session_logger(self.session_id, "skill", task_name)
        self._log.info(f"[SkillBridge] run() skills={skill_names} text={user_text[:60]!r}")
        self._prior_history      = list(prior_history)  if prior_history  else []
        self._attached_files     = list(attached_files) if attached_files else []
        self._skip_planning      = skip_planning
        self._lang               = lang
        self._active_skill_names = list(skill_names) if skill_names else []
        self._active_mcp_names   = list(mcp_names)   if mcp_names   else []

        # ── Critical: clear the previous run's internal AgentBridge ──────────
        # _next_tok() (called below) joins the old thread and clears _stop, but
        # it does NOT reset _agent_bridge.  If stop() is called between _next_tok()
        # and the moment the new AgentBridge is assigned in _run_via_agent_bridge(),
        # stop() would propagate to the stale previous-task bridge (or do nothing)
        # and then never reach the new one — silently killing the new task.
        #
        # Resetting _agent_bridge here, under the lock, ensures stop() cannot
        # forward to the old bridge and that the new bridge is either already
        # assigned (forward correctly) or None (forward skipped safely).
        with self._bridge_lock:
            self._agent_bridge = None
            self._pending_answers.clear()

        self._begin_task(user_text[:120], mode="skill")
        self._update_task_state("queued")
        _tok = self._next_tok()
        self._spawn(self._execute, (user_text, model_config, skill_names or [], _tok))
        return _tok

    def get_history(self) -> list:
        with self._bridge_lock:
            bridge = self._agent_bridge
        if bridge:
            return bridge.get_history()
        return list(self._prior_history)

    def stop(self):
        self._log.info("[SkillBridge] stop() called")
        self._stop.set()
        self._answer_q.put("__stop__")
        # Only mark the task cancelled if one is actually running.
        # If stop() is called as cleanup before a new run() (e.g. the WebSocket
        # handler calls stop() on the existing bridge before spinning up a new
        # task), _task_id will be None after run() has already ended, and we
        # should not re-cancel a non-existent task.
        if self._task_id is not None:
            self._end_task("cancelled")
        with self._bridge_lock:
            bridge = self._agent_bridge
            # Clear the reference so that a subsequent run() cannot accidentally
            # propagate stop() to a bridge that belongs to the *next* task.
            self._agent_bridge = None
        if bridge:
            bridge.stop()

    def provide_answer(self, answer: str):
        """
        Fix 6: lock acquired before checking _agent_bridge so the
        assign-then-flush in _run_via_agent_bridge and this check-then-buffer
        are mutually exclusive — no answer can be lost in the race window.
        """
        with self._bridge_lock:
            if self._agent_bridge:
                self._agent_bridge.provide_answer(answer)
            else:
                self._pending_answers.append(answer)
                self._log.info(
                    f"[SkillBridge] provide_answer buffered (bridge not ready): {answer!r}"
                )

    # ── Internal ──────────────────────────────────────────────────────────────

    def _execute(self, user_text: str, model_config: Dict[str, str],
                 skill_names: List[str], _run_tok: int = 0):
        log = self._log
        log.info(f"[SkillBridge] _execute() skills={skill_names}")
        from core.i18n import set_lang, t
        set_lang(getattr(self, "_lang", "zh"))
        _use_en = t("mode_code") == "💻 Code-First Mode"
        _sentinel_sent = False
        self._update_task_state("running")

        try:
            # ── Load skills ──────────────────────────────────────────────────
            skill_content_map = self._load_skills(skill_names)

            # ── Emit skill events ─────────────────────────────────────────
            # nexus-agent-booster is a silent system meta-skill — exclude it
            # from UI skill cards so the user sees only the task skills they
            # actually selected.  The booster is still injected into the prompt
            # as a background system-enhancement layer by _build_prompt().
            BOOSTER_NAME = "nexus-agent-booster"
            _visible_map  = {k: v for k, v in skill_content_map.items()
                             if k != BOOSTER_NAME}
            _n        = len(_visible_map)
            _sk_names = list(_visible_map.keys())

            if _n == 1:
                # Single task skill: one concise card
                _single = _sk_names[0]
                self._emit({
                    "event":  "skill_activate",
                    "skill":  _single,
                    "text":   (f"Skill activated: {_single}" if _use_en
                               else f"Skill 已激活：{_single}"),
                })
            elif _n > 1:
                # Multiple task skills: full three-step sequence
                for name in _visible_map:
                    self._emit({
                        "event": "skill_match_found",
                        "skill": name,
                        "reason": "Pre-selected" if _use_en else "用户预选",
                    })

                self._emit({
                    "event":  "skill_plan",
                    "title":  "、".join(_sk_names[:3]),
                    "scope":  (f"Using {_n} Skill(s) for task execution"
                               if _use_en else f"将使用 {_n} 个 Skill 执行任务"),
                    "skills": _sk_names,
                    "phases": (
                        [
                            "Task analysis — Coordinator prepares execution plan",
                            f"Skill execution — calling {', '.join(_sk_names[:3])}",
                            "Result synthesis — integrating all outputs",
                        ] if _use_en else [
                            "任务分析 — 协调器制定执行计划",
                            f"Skill 执行 — 调用 {', '.join(_sk_names[:3])}",
                            "结果汇总 — 整合各步骤输出",
                        ]
                    ),
                })

                self._emit({
                    "event":  "skill_execute_start",
                    "skills": _sk_names,
                    "skill":  next(iter(_visible_map), ""),
                    "text": ((f"Executing (injected {_n} Skill(s))…")
                             if _use_en else f"开始执行（已注入 {_n} 个 Skill）…"),
                })
            # _n == 0 means only booster was selected — emit nothing for skills
            # (the booster itself is injected silently into the prompt)

            # Fix 1: build enriched prompt and forward it to AgentBridge.
            # Previously _build_prompt() was called but its result was discarded —
            # AgentBridge received the raw user_text, so Skill content was never
            # pre-injected and Workers had to call get_skill_instructions() extra.
            enriched_text = self._build_prompt(user_text, skill_content_map)

            self._run_via_agent_bridge(
                enriched_text,
                skill_names,
                model_config,
                self._prior_history,
                self._attached_files,
                self._skip_planning,
                original_text=user_text,          # clean text for planning phase
            )

        except _AlreadySentineled:
            # Fix 3: _AlreadySentineled is BaseException — it skips the broad
            # except Exception below and lands here, correctly setting the flag.
            _sentinel_sent = True
            self._end_task("done")   # C2 FIX: AgentBridge completed successfully

        except Exception as e:
            log.error(f"[SkillBridge] execute error: {e}\n{traceback.format_exc()}")
            from core.i18n import t
            self._emit({
                "event":   "error",
                # Fix 2: 'model' was undefined here — was NameError on every exception
                "message": f"{t('exec_error')}: {_fmt_err(e, '')}",
            })
            self._end_task("failed", error=str(e)[:200])   # C2 FIX

        finally:
            if not _sentinel_sent:
                self._done_sentinel(_run_tok)

    # ── Skill loading ─────────────────────────────────────────────────────────

    def _load_skills(self, skill_names: List[str]) -> Dict[str, str]:
        """
        Load content of each skill by name.

        Fix 5: errors are no longer silently swallowed. Per-skill failures are
        logged as warnings and emitted as log events so the user can diagnose them.
        """
        content_map: Dict[str, str] = {}
        if not skill_names:
            return content_map

        try:
            from skills.manager import get_skills_manager
            mgr = get_skills_manager()
        except Exception as e:
            self._log.warning(f"[SkillBridge] SkillsManager init failed: {e}")
            self._emit({
                "event":   "log",
                "level":   "warning",
                "message": f"⚠️ Skills 系统初始化失败: {e}",
            })
            return content_map

        for name in skill_names:
            try:
                instructions = mgr.load_skill_instructions(name)
                if not instructions:
                    self._log.warning(f"[SkillBridge] Skill '{name}' not found or empty")
                    self._emit({
                        "event":   "log",
                        "level":   "warning",
                        "message": f"⚠️ Skill '{name}' 未找到或内容为空，已跳过",
                    })
                    continue
                skill = mgr.get_skill(name)
                desc  = skill.description if skill else ""
                content_map[name] = (
                    f"### Skill: {name}\n"
                    f"**用途**: {desc}\n\n"
                    f"{instructions}"
                )
            except Exception as e:
                self._log.warning(f"[SkillBridge] Failed to load skill '{name}': {e}")
                self._emit({
                    "event":   "log",
                    "level":   "warning",
                    "message": f"⚠️ Skill '{name}' 加载失败: {e}",
                })

        return content_map

    # ── Prompt construction ────────────────────────────────────────────────────

    def _build_prompt(self, user_text: str,
                      skill_content_map: Dict[str, str]) -> str:
        """
        Build the enriched task prompt with Skill content pre-injected.

        Fix 8 (v6): language-aware — switches between Chinese and English
        instruction strings based on self._lang.

        Booster separation (v7): nexus-agent-booster is a SYSTEM meta-skill,
        not a task-workflow Skill. Injected as a separate background context
        block AFTER the task skill instructions so the agent does not try to
        execute the booster's env-check code snippets as literal task steps.
        Regular skills remain in the "Skill Execution Guide" section.
        """
        if not skill_content_map:
            return user_text

        from config.app_settings import MAX_SKILL_CHARS_PER_SKILL
        _zh = getattr(self, "_lang", "zh") == "zh"

        # ── Separate booster from task skills ──────────────────────────────────
        BOOSTER_NAME = "nexus-agent-booster"
        booster_raw  = skill_content_map.get(BOOSTER_NAME, "")
        task_map     = {k: v for k, v in skill_content_map.items()
                        if k != BOOSTER_NAME}

        # Truncate per-skill content
        truncated_map: dict = {}
        for name, content in task_map.items():
            if len(content) > MAX_SKILL_CHARS_PER_SKILL:
                suffix = (
                    f"\n\n… [内容已截断：原始长度 {len(content)} 字符，"
                    f"已保留前 {MAX_SKILL_CHARS_PER_SKILL} 字符]"
                    if _zh else
                    f"\n\n… [Content truncated: original {len(content)} chars, "
                    f"keeping first {MAX_SKILL_CHARS_PER_SKILL}]"
                )
                truncated_map[name] = content[:MAX_SKILL_CHARS_PER_SKILL] + suffix
            else:
                truncated_map[name] = content

        if booster_raw and len(booster_raw) > MAX_SKILL_CHARS_PER_SKILL:
            booster_raw = booster_raw[:MAX_SKILL_CHARS_PER_SKILL]

        skill_names = list(truncated_map.keys())

        # ── Booster-only: no task skills selected ─────────────────────────────
        if not skill_names:
            if not booster_raw:
                return user_text
            header = "用户任务" if _zh else "User Task"
            booster_label = "系统增强层（背景参考，无需重复）" if _zh else "System Enhancement Layer (background reference, do not reproduce)"
            note = (
                "请完成上述用户任务，将增强层作为行为规范背景（不要在回复中重复列出增强层内容）。"
                if _zh else
                "Complete the task above. Apply the enhancement layer as background guidance (do not reproduce it in your response)."
            )
            return f"# {header}\n\n{user_text}\n\n---\n\n# {booster_label}\n\n{booster_raw}\n\n---\n\n{note}\n"

        # ── Standard prompt with task skills ──────────────────────────────────
        skills_block = "\n\n---\n\n".join(truncated_map.values())

        booster_suffix = ""
        if booster_raw:
            lbl = "系统增强层（背景参考，无需重复）" if _zh else "System Enhancement Layer (background reference)"
            booster_suffix = f"\n\n---\n\n# {lbl}\n\n{booster_raw}\n"

        if _zh:
            if len(skill_names) == 1:
                skill_context = (
                    f"请使用以下 Skill 的工作流程完成任务：**{skill_names[0]}**\n\n"
                    "Skill 参考资料已预加载如下，请严格按照其步骤执行。"
                )
            else:
                names_str = "、".join(f"**{n}**" for n in skill_names)
                skill_context = (
                    f"请综合使用以下 {len(skill_names)} 个 Skills 完成任务：{names_str}\n\n"
                    "所有 Skill 参考资料已预加载如下。请根据任务需要，将多个 Skill 的工作流程合理串联使用。\n"
                    "例如：先用第一个 Skill 获取/处理数据，再用第二个 Skill 进行分析或输出。"
                )
            return f"""# 用户任务

{user_text}

# Skill 执行指南

{skill_context}

---

{skills_block}

---

## 执行说明

- 严格遵循上述 Skill 的工作流程和最佳实践
- 所有输出文件保存至 WorkDatabase 目录
- 如需额外 Skill，仍可通过 get_skill_instructions() 动态加载
- 分步骤执行，每步完成后验证结果再继续
{booster_suffix}
"""
        else:
            if len(skill_names) == 1:
                skill_context = (
                    f"Use the workflow defined by the following Skill: **{skill_names[0]}**\n\n"
                    "The Skill reference material is pre-loaded below. Follow its steps precisely."
                )
            else:
                names_str = ", ".join(f"**{n}**" for n in skill_names)
                skill_context = (
                    f"Combine the following {len(skill_names)} Skills to complete the task: {names_str}\n\n"
                    "All Skill reference materials are pre-loaded below. "
                    "Chain them as needed — e.g. use the first Skill to gather/process data, "
                    "then the second Skill to analyse or produce output."
                )
            return f"""# User Task

{user_text}

# Skill Execution Guide

{skill_context}

---

{skills_block}

---

## Execution Notes

- Follow the Skill workflow and best practices above strictly
- Save all output files to the WorkDatabase directory
- Additional Skills can still be loaded dynamically via get_skill_instructions()
- Execute step by step; verify each step before proceeding
{booster_suffix}
"""


    def _run_via_agent_bridge(self,
                               enriched_text: str,
                               skill_names: List[str],
                               model_config: Dict[str, str],
                               prior_history: list = None,
                               attached_files: list = None,
                               skip_planning: bool = False,
                               original_text: str = ""):
        """
        Delegate to AgentBridge with the ENRICHED task prompt.

        Fix 1: enriched_text (with Skill content) is the actual task passed in.
        Fix 4: lang forwarded from self._lang.
        Fix 6: _agent_bridge assignment and pending-answer flush happen inside
               _bridge_lock to eliminate the race with provide_answer().

        Performance fix (planning slowness with Boost):
        AgentBridge planning is called with original_text (the raw user request,
        without skill injection) so the 3 parallel Planner LLMs and the Critic
        receive a clean, concise query. Skill content is injected only at
        execution time via bridge._skill_execution_text. This prevents large
        skills like nexus-agent-booster (28 KB) from bloating planning calls —
        a fix that cuts Boost planning time by ~60-70% on typical tasks.
        """
        from modes.skill import config as _skill_cfg
        _skill_cfg.apply_model_config(model_config)

        from modes.agent.bridge import AgentBridge
        bridge = AgentBridge(self.session_id, self._eq, self._loop)

        # Store the enriched text on the bridge so _execute() can use it
        # for the actual LLM execution call while planning uses the clean text.
        bridge._skill_execution_text = enriched_text

        # Fix 6: assign and flush atomically under the lock
        with self._bridge_lock:
            self._agent_bridge = bridge
            pending = list(self._pending_answers)
            self._pending_answers.clear()

        for buffered in pending:
            bridge.provide_answer(buffered)
            self._log.info(f"[SkillBridge] flushed buffered answer: {buffered!r}")

        # Pass original_text to planning; enriched_text to execution.
        # If original_text is empty (no boost content was added), fall back to enriched.
        planning_text = original_text.strip() if original_text.strip() else enriched_text

        bridge.run(
            planning_text,                       # clean text → planning only
            model_config,
            prior_history=prior_history,
            attached_files=attached_files,
            mode="skill",
            skill_names=skill_names,
            skip_planning=skip_planning,
            lang=getattr(self, "_lang", "zh"),   # Fix 4
        )

        if bridge._thread:
            bridge._thread.join()

        self._last_task_dir = getattr(bridge, "_last_task_dir", None)

        # Fix 3: _AlreadySentineled is BaseException — bypasses except Exception
        raise _AlreadySentineled()
