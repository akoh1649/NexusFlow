from modes.base import BaseAgentBridge, _fmt_err
"""
modes/chat/bridge.py — Chat mode WebSocket bridge.

INDEPENDENT MODULE — does not import from modes.agent.*.
All helpers (_build_user_message, _analysis_hint, _mode_cta) are local copies here.
No imports from modes/agent/ are used.

Changes vs previous version:
  • Removed cross-mode import of modes.agent.executor._build_user_message
  • Added per-session logger via core.logger.setup_session_logger()
  • Log file written to logs/chat_{session_id[:8]}_{timestamp}.log
"""

import asyncio
import base64
import queue
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

# _fmt_err is imported from modes.base (shared across all bridges)

# ── M4: Mode escalation detector ─────────────────────────────────────────────

# Phrases that reliably signal the LLM cannot fulfil the request in Chat mode.
# Grouped by the recommended target mode.
_ESCALATION_SIGNALS = {
    "agent": [
        # English
        "i cannot execute", "i can't execute",
        "i cannot run code", "i can't run code",
        "i cannot run this", "i can't run this",
        "i cannot access files", "i can't access files",
        "i cannot read files", "i can't read files",
        "i cannot write files", "i can't write files",
        "i don't have the ability to run",
        "i don't have access to a file system",
        "i am not able to execute",
        "i'm not able to execute",
        "as a language model, i cannot",
        "as an ai, i cannot execute",
        "i cannot directly execute",
        "not able to run code",
        "unable to execute",
        "unable to run",
        # Chinese
        "我无法执行", "我不能执行",
        "我无法运行", "我不能运行",
        "我无法访问文件", "我不能访问文件",
        "我无法读取文件", "我不能读取文件",
        "我无法写入文件", "我不能写入文件",
        "作为语言模型，我无法",
        "作为 AI，我无法执行",
        "我没有能力运行",
        "我没有文件系统访问权限",
    ],
    "swarm": [
        "this would require multiple parallel",
        "to do this in parallel",
        "simultaneously analysing",
        "simultaneously analyzing",
        "need to process several sources at once",
    ],
}

def _detect_mode_escalation(
    reply: str,
    attached_files: list,
    active_skills: list,
) -> dict | None:
    """
    M4: Inspect a Chat reply for signals that the task needs a more capable mode.

    Returns a dict suitable for spreading into a 'suggest_mode' event, or None.
    The returned dict contains: mode, reason_zh, reason_en, confidence (0.0–1.0).

    Heuristics (applied in priority order):
    1. Files are attached → execution-capable mode would process them
    2. Reply contains explicit inability phrases → Agent mode
    3. Reply mentions parallel processing need → Swarm DAG mode
    """
    reply_lower = reply.lower()

    # High-confidence: files are attached but Chat has no execution tools
    if attached_files and len(attached_files) > 0:
        fnames = ", ".join(Path(f).name for f in attached_files[:3])
        return {
            "mode": "agent",
            "confidence": 0.85,
            "reason_zh": f"检测到 {len(attached_files)} 个附件 ({fnames})，切换到 Agent 模式可以直接读取和处理文件。",
            "reason_en": f"{len(attached_files)} file(s) attached ({fnames}). Switch to Agent mode to read and process them directly.",
        }

    # High-confidence: explicit inability phrase in reply
    for phrase in _ESCALATION_SIGNALS["agent"]:
        if phrase in reply_lower:
            return {
                "mode": "agent",
                "confidence": 0.90,
                "reason_zh": "检测到 Chat 模式无法完成此任务（需要代码执行或文件访问），建议切换到 Agent 模式。",
                "reason_en": "Chat mode cannot execute code or access files for this task. Switch to Agent mode.",
            }

    # Medium-confidence: parallel processing hint
    for phrase in _ESCALATION_SIGNALS["swarm"]:
        if phrase in reply_lower:
            return {
                "mode": "swarm",
                "confidence": 0.70,
                "reason_zh": "此任务涉及多个并行工作流，建议切换到 Swarm 模式以提高效率。",
                "reason_en": "This task involves parallel workflows. Switch to Swarm mode for efficiency.",
            }

    return None




# ══════════════════════════════════════════════════════════════════════════════
#  Local copies of file-injection helpers (independent from agent mode)
# ══════════════════════════════════════════════════════════════════════════════

def _analysis_hint(attached_files: list, mode: str) -> str:
    ext_types = {Path(f).suffix.lower() for f in attached_files}
    if mode == "skill":
        hints = []
        for ext in ext_types:
            if ext in (".csv", ".xlsx", ".xls", ".xlsm"):
                hints.append("`excel-processing` or `data-analysis` skill")
            elif ext == ".pdf":
                hints.append("`pdf-processing` skill")
            elif ext in (".docx", ".doc"):
                hints.append("`report-writing` skill")
            elif ext in (".png", ".jpg", ".jpeg", ".webp"):
                hints.append("`analyze_local_image(path)` tool")
        if hints:
            return "📚 Skill-First Mode — recommended: " + " | ".join(dict.fromkeys(hints))
        return "📚 Skill-First Mode — use get_skill_instructions(name) for the pre-loaded skill."
    hints = []
    for ext in ext_types:
        if ext == ".csv":
            hints.append("pandas.read_csv(path)")
        elif ext in (".xlsx", ".xls", ".xlsm"):
            hints.append("pandas.read_excel(path) or openpyxl")
        elif ext == ".pdf":
            hints.append("PyMuPDF (fitz) or pdfplumber")
        elif ext in (".docx", ".doc"):
            hints.append("python-docx")
        elif ext in (".png", ".jpg", ".jpeg"):
            hints.append("analyze_local_image(path) tool")
    if hints:
        return "💻 Suggested libraries: " + " | ".join(dict.fromkeys(hints))
    return "💬 Chat Mode — tell me what you'd like to do with these files."


def _mode_cta(meta: list, mode: str) -> str:
    if mode == "skill":
        return ("📚 Skill-First Mode — call `list_uploaded_files()` for paths, "
                "then use get_skill_instructions(name) for the pre-loaded skill.")
    return ("💬 Use `list_uploaded_files()` or `read_uploaded_file(name)` "
            "to access these files.")


def _build_user_message(user_input: str, attached_files: list = None,
                        mode: str = "chat") -> str:
    """Enrich user message with context about attached/uploaded files."""
    try:
        from tools.extract import smart_file_summary, list_uploads_metadata, _WORK_DB_ROOT
        uploads_dir = _WORK_DB_ROOT / "uploads"
    except Exception:
        return user_input

    if attached_files:
        blocks, failed = [], []
        for fname in attached_files:
            fpath = uploads_dir / Path(fname).name
            if not fpath.exists():
                fpath = Path(fname)
            if not fpath.exists():
                failed.append(fname)
                continue
            size_kb = fpath.stat().st_size / 1024
            max_ch  = 12000 if size_kb < 100 else 6000
            try:
                blocks.append(smart_file_summary(fpath, max_chars=max_ch))
            except Exception as e:
                failed.append(f"{fname} ({e})")

        hint  = _analysis_hint(attached_files, mode)
        parts = ["=" * 64, f"ATTACHED FILES ({len(blocks)} file(s))", "=" * 64]
        if blocks:
            parts.append("\n".join(blocks))
        if failed:
            parts.append(f"⚠️  Could not find: {', '.join(failed)}")
        if hint:
            parts += ["", hint]
        parts += ["=" * 64, "USER REQUIREMENTS:", user_input]
        return "\n".join(parts)

    if not uploads_dir.exists():
        return user_input
    try:
        meta = list_uploads_metadata()
    except Exception:
        return user_input
    if not meta:
        return user_input

    cta   = _mode_cta(meta, mode)
    lines = ["─" * 64, f"AVAILABLE UPLOADED FILES ({len(meta)} file(s))", "─" * 64]
    for f in meta:
        lines.append(f"  📄  {f['name']}  [{f['type']}  {f['size_kb']} KB]")
        lines.append(f"       Path: {f['path']}")
    lines += ["─" * 64, cta, "", user_input]
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
#  ChatBridge
# ══════════════════════════════════════════════════════════════════════════════

class ChatBridge(BaseAgentBridge):
    mode_name = "chat"
    """Bridge between WebSocket sessions and direct-LLM chat mode."""

    def __init__(self, session_id: str, event_queue: asyncio.Queue,
                 loop: asyncio.AbstractEventLoop):
        super().__init__(session_id, event_queue, loop)
        self._pai_history: list = []
        self._current_text:     str = ""
        self._current_images:   List[Dict] = []
        self._current_attached: List[str] = []

        import core.logger as _clog
        self._log = _clog.setup_session_logger(session_id, "chat", "chat_session")
        self._log.info(f"[ChatBridge] Initialised — session {session_id[:8]}")

    # ── Public API ────────────────────────────────────────────────────────────

    def run(self, user_text: str, model_config: Dict[str, str],
            images: Optional[List[Dict]] = None,
            prior_history: list = None,
            attached_files: Optional[List[str]] = None,
            skill_names: list = None,
            mcp_names: list = None) -> int:
        import core.logger as _clog
        task_name = user_text[:30].replace(" ", "_") if user_text else "chat"
        self._log = _clog.setup_session_logger(self.session_id, "chat", task_name)
        self._log.info(f"[ChatBridge] run() — text={user_text[:60]!r} "
                       f"images={len(images or [])} files={attached_files or []}")
        self._begin_task(user_text[:120], mode="chat")
        self._update_task_state("running")
        if prior_history is not None:
            self._pai_history = list(prior_history)
        self._current_text     = user_text
        self._current_images   = images or []
        self._current_attached = attached_files or []
        self._active_skill_names = list(skill_names) if skill_names else []
        self._active_mcp_names   = list(mcp_names)   if mcp_names   else []
        _tok = self._next_tok()
        self._spawn(self._execute, (model_config, _tok))
        return _tok

    def get_history(self) -> list:
        return list(self._pai_history)

    def stop(self):
        self._log.info("[ChatBridge] stop() called")
        self._stop.set()
        self._answer_q.put("__stop__")
        self._end_task("cancelled")
        try:
            from tools.session_context import get_context
            ctx = get_context()
            if ctx is not None and ctx.session_id == self.session_id:
                ctx.request_stop()
        except Exception:
            pass

    def reset_history(self):
        self._log.info("[ChatBridge] reset_history()")
        self._pai_history = []

    def provide_answer(self, answer: str):
        self._answer_q.put(answer)

    # ── Internal ──────────────────────────────────────────────────────────────

    # _emit() inherited from BaseAgentBridge

    def _execute(self, model_config: Dict[str, str], _run_tok: int = 0):
        log = self._log
        try:
            from config.provider import create_agent, wrap_api_errors
            from modes.chat import config as _chat_cfg
            _chat_cfg.apply_model_config(model_config)

            # Prefer the dedicated "chat" key; fall back to "coordinator" for backwards-compat with older frontends that only sent coordinator.
            model      = (model_config.get("chat")
                          or model_config.get("coordinator")
                          or _chat_cfg.CHAT_MODEL)
            chat_tools = self._build_chat_tools()

            _active_skills = getattr(self, "_active_skill_names", [])
            if _active_skills:
                _skill_list = ", ".join(_active_skills)
                skills_hint = (
                    f"\n\nThe user has enabled these Skills: {_skill_list}. "
                    "Use get_skill_instructions(name) before using a skill. "
                    "Only use skills from this list — do not access others."
                )
            else:
                skills_hint = ""

            _lang = getattr(self, "_lang", "zh") if hasattr(self, "_lang") else "zh"
            _use_en = _lang == "en"

            if _use_en:
                system_prompt = (
                    "You are NexusFlow, an intelligent AI assistant. "
                    "Respond helpfully, clearly, and concisely. "
                    "Match the user's language (Chinese or English). "
                    "\n\nCapabilities in Chat mode:"
                    "\n- Conversational Q&A, analysis, writing, translation, coding advice."
                    "\n- Reading and summarising uploaded files via list_uploaded_files() and read_uploaded_file()."
                    "\n- Running pre-loaded Skills via get_skill_instructions(name) when the user enables them."
                    "\n\nLimitations: Chat mode cannot execute code, run shell commands, or search the web. "
                    "If the user needs those capabilities, suggest switching to Agent mode."
                    + skills_hint
                )
            else:
                system_prompt = (
                    "你是 NexusFlow，一个智能 AI 助手。"
                    "请清晰、简洁、有帮助地回答问题。"
                    "根据用户使用的语言（中文或英文）进行回复。"
                    "\n\nChat 模式的能力："
                    "\n- 对话问答、分析、写作、翻译、编程建议。"
                    "\n- 通过 list_uploaded_files() 和 read_uploaded_file() 读取并总结已上传文件。"
                    "\n- 当用户启用 Skill 后，通过 get_skill_instructions(name) 调用预加载的 Skill。"
                    "\n\n限制：Chat 模式无法执行代码、运行 Shell 命令或搜索网络。"
                    "如果用户需要这些能力，建议切换到 Agent 模式。"
                    + skills_hint
                )

            log.info(f"[ChatBridge] model={model} tools={len(chat_tools)}")
            self._emit({"event": "chat_start", "model": model})

            # Check stop before we make any LLM call
            if self._stop.is_set():
                self._emit({"event": "stopped", "message": "Chat 已被用户停止"})
                return

            agent = create_agent(model, _chat_cfg.chat_parameter, chat_tools, system_prompt)

            user_text   = self._current_text
            user_images = self._current_images

            # Enrich with attached file context (local helper — no agent import)
            if self._current_attached:
                try:
                    user_text = _build_user_message(user_text, self._current_attached,
                                                    mode="chat")
                    log.info(f"[ChatBridge] file context injected, "
                             f"len={len(user_text)}")
                except Exception as fe:
                    log.warning(f"[ChatBridge] file injection failed: {fe}")

            if user_images:
                try:
                    from pydantic_ai import BinaryContent
                    content_parts = [user_text]
                    for img in user_images:
                        raw = base64.b64decode(img["data"])
                        content_parts.append(
                            BinaryContent(data=raw,
                                          media_type=img.get("mime", "image/jpeg")))
                    result = agent.run_sync(content_parts,
                                            message_history=self._pai_history)
                except Exception as img_err:
                    log.warning(f"[ChatBridge] multimodal failed ({img_err}), "
                                f"falling back to text-only")
                    result = agent.run_sync(user_text,
                                            message_history=self._pai_history)
            else:
                result = agent.run_sync(user_text, message_history=self._pai_history)

            if self._stop.is_set():
                self._emit({"event": "stopped", "message": "Chat 已被用户停止"})
                return

            self._pai_history = list(result.all_messages())
            reply = result.output or ""
            log.info(f"[ChatBridge] reply len={len(reply)}")

            # ── Token usage ────────────────────────────────────────────────
            try:
                u = result.usage()
                _in  = getattr(u, "input_tokens",  0) or 0
                _out = getattr(u, "output_tokens", 0) or 0
                self._emit({
                    "event":    "token_usage",
                    "input":    _in,
                    "output":   _out,
                    "total":    _in + _out,
                    "requests": 1,
                    "task_dir": "",
                })
            except Exception:
                pass  # usage() may not be available on all providers

            self._emit({"event": "chat_done", "text": reply})
            self._end_task("done")

            # M4: Detect when chat reply signals inability to execute — suggest Agent mode.
            # Keeps UX smooth: user doesn't need to know which mode to pick.
            _suggest = _detect_mode_escalation(reply, self._current_attached,
                                               getattr(self, "_active_skill_names", []))
            if _suggest:
                self._emit({"event": "suggest_mode", **_suggest})

        except Exception as e:
            log.error(f"[ChatBridge] execute error: {e}\n{traceback.format_exc()}")
            self._emit({"event": "error",
                        "message": _fmt_err(e, model)})
            self._end_task("failed", error=str(e)[:200])
        finally:
            self._done_sentinel(_run_tok)

    # ── Tool builders ─────────────────────────────────────────────────────────

    def _build_chat_tools(self) -> list:
        bridge = self
        log    = self._log

        def ws_ask_user(question: str) -> str:
            from config.app_settings import ASK_USER_TIMEOUT_S
            bridge._emit({"event": "ask_user", "question": question, "source": "chat", "worker": ""})
            log.info(f"[ChatBridge] ask_user: {question[:80]}")
            try:
                answer = bridge._answer_q.get(timeout=ASK_USER_TIMEOUT_S)
            except queue.Empty:
                answer = ""
                bridge._emit({
                    "event":   "ask_user_timeout",
                    "source":  "chat",
                    "timeout": ASK_USER_TIMEOUT_S,
                    "message": f"No answer received within {ASK_USER_TIMEOUT_S}s — continuing with empty response.",
                })
            bridge._emit({"event": "user_answered", "answer": answer})
            return answer

        def ws_request_skill(skill_name: str, task_description: str) -> str:
            _allowed = set(getattr(bridge, "_active_skill_names", []))
            if skill_name not in _allowed:
                return (f"Skill '{skill_name}' was not selected. "
                        f"Active skills: {', '.join(_allowed) or 'none'}. "
                        "Ask the user to enable it in the chat toolbar first.")
            try:
                from skills.manager import get_skills_manager
                mgr   = get_skills_manager()
                skill = mgr.get_skill(skill_name)
                if skill is None:
                    return f"Skill '{skill_name}' not found."
                log.info(f"[ChatBridge] skill_used: {skill_name}")
                bridge._emit({"event": "skill_used", "skill": skill_name,
                               "description": skill.description,
                               "task": task_description[:120]})
                instructions = mgr.load_skill_instructions(skill_name)
                return (f"Skill '{skill_name}' activated.\n\n"
                        f"# Skill: {skill_name}\n{'='*40}\n\n"
                        f"{instructions}\n\n{'='*40}\n"
                        "Follow the above instructions for your task.")
            except Exception as e:
                log.error(f"[ChatBridge] skill load error: {e}")
                return f"Error loading skill '{skill_name}': {e}"

        def ws_get_skill_instructions(skill_name: str) -> str:
            _allowed = set(getattr(bridge, "_active_skill_names", []))
            if skill_name not in _allowed:
                return (f"Skill '{skill_name}' not selected. "
                        f"Active: {', '.join(_allowed) or 'none'}.")
            try:
                from skills.manager import get_skills_manager
                mgr   = get_skills_manager()
                skill = mgr.get_skill(skill_name)
                if skill is None:
                    return f"Skill '{skill_name}' not found."
                log.info(f"[ChatBridge] get_skill_instructions: {skill_name}")
                bridge._emit({"event": "skill_used", "skill": skill_name,
                               "description": skill.description,
                               "task": "(loaded via get_skill_instructions)"})
                return (f"# Skill: {skill_name}\n"
                        f"Description: {skill.description}\n"
                        f"{'='*40}\n\n{mgr.load_skill_instructions(skill_name)}")
            except Exception as e:
                log.error(f"[ChatBridge] get_skill_instructions error: {e}")
                return f"Error: {e}"

        try:
            from tools.worker_tools import read_uploaded_file, list_uploaded_files
        except Exception as e:
            log.warning(f"[ChatBridge] worker_tools unavailable: {e}")
            read_uploaded_file = list_uploaded_files = None

        # Only expose skill tools if the user selected at least one skill
        _allowed_skills = set(getattr(self, "_active_skill_names", []))
        if _allowed_skills:
            tools = [ws_ask_user, ws_get_skill_instructions, ws_request_skill]
        else:
            tools = [ws_ask_user]

        for t in [read_uploaded_file, list_uploaded_files]:
            if t is not None:
                tools.append(t)
        return tools
